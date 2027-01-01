# Rapport — Lab 6 : CI/CD/CT de bout en bout

Binôme : Khaoula & Hamza · Fork : `Khaoulachaouaty/mlops-cours-2026` · Dataset : `german-credit` ·
Image en prod à la fin du lab : `ghcr.io/khaoulachaouaty/mlops-cours-2026/scoring-api:2.1.7` · `@champion` : v12

## 1. Architecture

```
                 (push / merge sur main)
 Développeur ───────────────────────────► GitHub (repo)
                                              │  déclenche
                                              ▼
                                   GitHub Actions « CI scoring »
                         ruff + pytest ─► build image + test de fumée ─► push GHCR
                                              │                 (Actions POUSSE l'image)
                                              │ commit gitops(staging) dans k8s/overlays/staging
                                              ▼
                                   Git : k8s/overlays/{staging,prod}
                                              ▲
                                              │ Argo CD TIRE (poll du repo, sync + selfHeal)
                                              │
                              Argo CD ──► KServe InferenceService
                                           scoring-staging (scale-to-zero)
                                           scoring (prod, canary PREV/LATEST)
                                              ▲
                                              │ kubelet TIRE l'image depuis GHCR (image publique)

 CT (poste) :
 lot récent ─► Evidently (detect) ─► rapport + lot rangés dans MLflow (expérience scoring-drift)
                     │ POST /drift (jeton CT_WEBHOOK_TOKEN)
                     ▼
              webhook trigger_ct (127.0.0.1:8095) ─► lance le run KFP ct-pipeline
                                                     ingest → train → evaluate → register → promotion-gate
                                                     │ la gate ÉCRIT l'alias @champion dans MLflow
                                                     ▼
              gitops.release (ou à la main) : export ONNX du champion ─► commit packaging/model/ ─► CI (ci-dessus)
              puis gitops deploy --env prod --canary 10 ─► commit overlay prod ─► gitops promote ─► 100 %
```

Qui pousse, qui tire :
- **GitHub Actions pousse** l'image vers GHCR et **pousse** le commit `gitops(staging)` dans Git.
- **Argo CD tire** l'état désiré depuis Git (overlays Kustomize) et l'applique au cluster ; il ne reçoit
  aucun accès depuis GitHub (aucun identifiant du cluster n'est dans la CI).
- **Les nœuds tirent** l'image depuis GHCR.
- **Evidently pousse** un événement de dérive au webhook ; **le webhook pousse** un run vers KFP.
- **La gate KFP écrit** l'alias `@champion` dans MLflow ; l'export du modèle le **lit**.
- Les mises en prod (`gitops deploy/promote`) sont des **commits dans Git**, jamais des `kubectl apply`.

## 2. Temps du cycle

> La démo automatique de l'étape 9.3 (webhook en mode `CT_AUTO_RELEASE` par défaut) n'a **pas pu être
> menée jusqu'au bout** : après un redémarrage de la VM, Docker a réattribué les IP des nœuds kind,
> `worker2` a perdu ses routes (pod kindnet bloqué), et le plan de contrôle (kube-apiserver, etcd) s'est
> retrouvé en surcharge (charge 40 à 80, redémarrages en boucle), puis le réseau NAT de la VM a cessé
> de répondre. Le tableau reprend donc le **même cycle exécuté pas à pas** aux étapes 7 et 8, avec les
> horodatages réels (`git log --format='%ci %s'`, onglet Actions, UI KFP). Heures locales (UTC+1), 1er janvier 2027.

| Étape | Début | Fin | Durée |
|---|---|---|---|
| Dérive détectée → run KFP lancé | événement Evidently (drift_share 0.15) | run `ct-pipeline-95ghr` créé | quelques secondes (webhook) |
| Pipeline CT (ingest → gate) | début du run `ct-pipeline-95ghr` | gate PROMUE, v12 `@champion` | ≈ 13 min (UI KFP) |
| Commit du modèle → image publiée (CI) | 17:09:43 (`Lab 6: modèle ré-entraîné`) | 17:11:37 (`gitops(staging) 2.1.7`) | 1 min 54 s |
| Image publiée → staging servi | 17:11:37 | `/version` → `2.1.7`, modèle 12 | ≈ 2 min 15 s (sync Argo CD + démarrage à froid, mesuré à 133 s à l'étape 5) |
| Canary 10 % → promotion 100 % | 17:17:07 (`gitops(prod): canary 10% 2.1.7`) | 17:23:56 (`gitops(prod): promote 100% 2.1.7`) | 6 min 49 s |
| **Cycle complet** | détection de la dérive | promotion à 100 % | **≈ 30 min** (dont ≈ 5 min d'attente humaine entre les étapes manuelles) |

Quelle étape domine, et comment la raccourcir ?
Le **ré-entraînement KFP (≈ 13 min)** domine, alors que le modèle est petit : l'essentiel du temps
part dans le démarrage des pods (téléchargement des images, installation de dépendances) sur un
cluster local chargé, pas dans le calcul. On le réduirait avec des images de composants pré-construites
(aucun `pip install` à l'exécution), du cache KFP sur les étapes inchangées (ingest), et des nœuds
moins chargés. Vient ensuite le **canary (≈ 7 min)**, volontairement long ici car exécuté à la main :
en mode automatique (`gitops.release`), l'analyse naïve (50 prédictions) prend moins d'une minute, mais une
vraie analyse devrait au contraire durer plus longtemps pour observer assez de trafic.

## 3. Gates et décisions

- **Gate de promotion** (KFP, `promotion-gate`) : métrique primaire `roc_auc` (seuil minimal 0.70 de
  `dataset.yaml`) et coût métier (FN = 5, FP = 1) du challenger comparés à ceux du champion, sur les
  données récentes. Les valeurs exactes (roc_auc et coût du challenger et du champion v11) n'ont pas pu être
  relevées : le cluster est devenu inaccessible après le run (voir section 2). Elles figurent dans
  le rapport de la gate du run `ct-pipeline-95ghr`.
  Décision : **PROMUE** ; v12 devient `@champion`, avec les tags MLflow
  `promotion=passed`, `previous_champion=11`, `ct_trigger=evidently-drift`, seuil de décision 0.3182.
- **Canary** : 10 % du trafic sur la nouvelle révision (`2.1.7`, modèle v12), 90 % sur l'ancienne (`2.0.0`).
  Sur 200 requêtes : 175 servies par 2.0.0 et 25 par 2.1.7, **aucune erreur**. Décision : **promotion** à
  100 % (`gitops promote --push`), vérifiée ensuite par 200/200 réponses en 2.1.7.
  Argo CD `selfHeal` a aussi été vérifié : un changement manuel du split (50/50) a été annulé par Argo CD,
  qui a remis l'état de Git (100 %).

## 4. Points d'attention

- **Sécurité du webhook** : il refuse toute requête sans le jeton `CT_WEBHOOK_TOKEN` (401 vérifié). Il
  n'écoute que sur `127.0.0.1` ; l'exposer au réseau demanderait TLS, un jeton long et renouvelé, et une
  limitation du débit (un attaquant pourrait sinon lancer des ré-entraînements en boucle). Un délai minimal
  entre deux ré-entraînements limite déjà ce risque.
- **Gate humaine ou automatique sur le CT** : ici la gate est automatique (métrique + coût). Pour un
  modèle de crédit, une validation humaine avant la prod est préférable (équité, conformité). Le mode
  `CT_AUTO_PROMOTE=0` laisse le canary à 10 % en attendant une décision humaine ; une PR à la place du
  commit direct donnerait aussi une revue.
- **Retour arrière** : trois niveaux. Trafic : `gitops rollback` remet 100 % sur la révision précédente
  (commit Git, appliqué par Argo CD). Modèle : le tag `previous_champion` permet de réattribuer `@champion`
  dans MLflow. Git : `git revert` d'un commit `gitops(...)` restaure l'état précédent, qu'Argo CD applique.
- **Secrets** : `CT_WEBHOOK_TOKEN` est dans `.env` (jamais commité, ignoré par Git). La CI utilise le
  `GITHUB_TOKEN` éphémère fourni par GitHub pour pousser sur GHCR et dans Git. L'image GHCR est publique :
  aucun secret de registre dans le cluster. Le bot (webhook) pousse avec **mes** droits Git : c'est le
  point le plus faible.
- **Contrôles qualité du modèle** (cf. mission) : la CI vérifiait que l'API fonctionne, pas que le modèle
  décide bien ; un seuil de 0.9 passait jusqu'au staging. Ajout de `tests/test_garde_fous.py` (seuil
  cohérent avec la matrice de coûts, intégrité SHA-256 du modèle). Il faut aussi une protection de branche
  sur `main` pour rendre le contrôle bloquant.

## 5. Différences avec la prod

- **Secrets managés** (Vault, Sealed Secrets, External Secrets) au lieu d'un `.env` sur un poste.
- **Bot dans le cluster** avec un compte de service et un jeton GitHub limité (GitHub App, droits sur le
  seul dossier `k8s/`), au lieu d'un webhook local qui pousse avec les droits d'un étudiant.
- **PR plutôt que commit direct** pour la prod, avec protection de branche (checks obligatoires, revue).
- **Environnements séparés** : clusters (ou au moins nœuds) distincts pour staging et prod, pas deux
  namespaces sur un même kind local.
- **Analyse du canary réelle** : latence p95, taux d'erreur, distribution des scores, et surtout métriques
  métier (taux d'acceptation, impayés), sur une durée suffisante, avec Prometheus et Argo Rollouts/Flagger.
- **Données réellement récentes et étiquetées** : ici la dérive est simulée (variables × 1,5 ou × 2) ; en
  production, il faut attendre les vraies étiquettes (défauts de paiement), ce qui peut prendre des mois.
- **Audit et traçabilité** : journal des décisions de la gate, signature des images (cosign), SBOM.
- **Résilience** : haute disponibilité du plan de contrôle et sauvegarde d'etcd et de MLflow (DR).
  L'incident de ce lab (perte de routes après redémarrage, etcd saturé) montre qu'un cluster local
  mono-machine n'est pas une cible de prod.

## 6. Captures d'écran

Captures à montrer lors de la présentation :
- Argo CD : Applications `scoring-staging` et `scoring-prod` Synced/Healthy ;
- run CT `ct-pipeline-95ghr` réussi dans KFP, avec le rapport de la gate ;
- onglet Actions : runs « CI scoring » verts (dont #13 après la mission) ;
- `kubectl get isvc -n scoring` pendant le canary (PREV 90 / LATEST 10).
