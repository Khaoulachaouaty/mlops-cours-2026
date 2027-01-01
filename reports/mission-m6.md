# Mission Lab 6 : une régression que la chaîne ne voit pas

Binôme : Khaoula & Hamza

## 1. Le problème

La chaîne CI/CD du Lab 6 (ruff, pytest, build de l'image, test de fumée, commit GitOps vers staging)
vérifie que l'API *fonctionne*, pas que le modèle *décide bien*.

Régression introduite volontairement (branche `lab/m6-mission`, PR #9) : le seuil de décision du
modèle versionné passe de `0.3182` (champion v12) à `0.9` dans `packaging/model/metadata.json`.

Conséquence métier : un client n'est refusé que si le modèle est sûr à 90 % qu'il ne remboursera pas.
Or, d'après `dataset.yaml`, accorder un crédit à tort (faux négatif) coûte **5**, alors que le refuser
à tort (faux positif) coûte **1**. Le modèle accorderait donc massivement des crédits à de mauvais payeurs.

Résultat : **CI scoring #9 entièrement vert**. Les 10 tests de `test_serve.py` passent
(le test de l'énoncé vérifie seulement `0 < seuil < 1`), l'image est construite et publiée sur GHCR,
et le déploiement en staging est commité. Rien n'a arrêté la régression.

## 2. La démarche

Idée : le seuil ne doit pas être un nombre libre, il doit être **cohérent avec la matrice de coûts**
déjà déclarée dans `dataset.yaml`. Si un faux négatif coûte plus cher qu'un faux positif, il faut
refuser plus tôt, donc le seuil doit être **strictement inférieur à 0,5**. La borne est *dérivée* de la
configuration, et non codée en dur : si la matrice change, le contrôle suit.

Ajout de `tests/test_garde_fous.py` (les fichiers de l'énoncé ne sont pas modifiés) :
- `test_seuil_coherent_avec_la_matrice_de_couts` : lit `cost_matrix` dans `dataset.yaml` et
  `threshold` dans `metadata.json`, puis échoue si le seuil est ≥ 0,5 alors que FN > FP ;
- `test_modele_onnx_integre` : recalcule le SHA-256 de `model.onnx` et le compare à `onnx_sha256`
  dans `metadata.json` (un modèle remplacé sans ré-export des métadonnées est bloqué).

Ce test tourne dans le job `Lint + tests`, **avant** le build de l'image : une régression est
arrêtée avant d'être publiée ou déployée.

## 3. La preuve

| Run | Contenu | Résultat |
|---|---|---|
| CI scoring #9 (PR #9) | seuil 0.9, sans garde-fou | ✅ vert : image construite, commit GitOps staging |
| CI scoring #10 (PR #10) | seuil 0.9 + garde-fou | ❌ rouge en 35 s : `seuil 0.9 >= 0.5`, image et staging *skipped* |
| CI scoring #11 (PR #10) | seuil remis à 0.3182 + garde-fou | ✅ vert |

Captures : (à ajouter) checks verts de la PR #9, échec du test dans le run #10, checks verts du run #11.

## 4. Les limites

- Le garde-fou vérifie un **sens** (seuil < 0,5), pas la **valeur optimale** : un seuil de 0,45 passerait
  alors qu'il est probablement moins bon que 0,3182. Un contrôle plus fin rejouerait l'évaluation
  (coût métier sur un jeu de validation) et comparerait au champion dans MLflow.
- Le bouton *Merge* restait cliquable malgré la CI rouge : sans **protection de branche** sur `main`
  (« Require status checks to pass »), le garde-fou alerte mais n'empêche pas de fusionner.
  C'est d'ailleurs ainsi que la PR #9 a été fusionnée.
- L'intégrité SHA-256 garantit que `model.onnx` correspond à `metadata.json`, pas que ces deux
  fichiers correspondent au champion réellement enregistré dans MLflow.
- Le contrôle ne voit que le commit : une dérive des données en production relève du monitoring
  (Evidently, webhook CT), pas de la CI.
