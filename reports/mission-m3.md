# Mission autonome — Lab 3 : un défaut que le contrat laissait passer

**Binôme :**  khaoula chaouati et hamza mami

## 1. Le problème

Un fournisseur qui envoie les montants de crédit **en milliers de DM** au lieu de DM
(`credit_amount` divisé par 1000 : 8 335 devient 8,335) passait la suite Great Expectations
sans aucune erreur. La règle des numériques fixait la borne basse à **0** pour toute colonne
positive : elle contrôlait le **signe** des montants, pas leur **ordre de grandeur**. Des
montants compris entre 0,25 et 18,4 sont positifs et inférieurs au maximum autorisé, donc
acceptés, alors qu'aucun crédit de 0,25 DM n'existe.

## 2. La démarche

- Nous avons cherché une erreur réaliste de fournisseur : un changement d'unité est un bug
  classique d'export (tableur, API) qui « ne crie pas ».
- Le changement ×100 était déjà détecté par `src/simulate.py corrupt` (borne haute dépassée).
  Nous avons donc essayé le sens inverse, une division : un montant plus petit reste positif.
- Nous avons fabriqué le fichier et l'avons validé : la suite l'acceptait (`success: true`).
- Nous avons lu les bornes de `credit_amount` dans `gx/expectations/scoring_contract.json`
  (`min_value = 0.0`), puis la règle qui les génère dans `src/validate_data.py`
  (`min_value=0.0 if lo >= 0 else lo - span`).
- Pistes envisagées : un contrôle de la moyenne (`ExpectColumnMeanToBeBetween`), plus fragile
  face au drift naturel, ou une borne basse fixée à la main pour cette seule colonne, contraire
  au principe « tout est généré depuis `dataset.yaml` et les données d'entraînement ». Nous avons
  retenu une règle générique : pour une colonne strictement positive, la borne basse devient
  **la moitié du minimum observé à l'entraînement** au lieu de 0.
- Nous avons régénéré la suite (`--build-suite`) et relu le `git diff gx/`.

## 3. La preuve

**Avant** le changement :

```text
$ python -m src.validate_data /tmp/dataset_milliers.csv
  "success": true,
  "n_failed": 0,
```

**Après** le changement (`src/validate_data.py`, ligne `min_value=lo / 2 if lo > 0 else …`,
puis `python -m src.validate_data --build-suite`) :

```text
== milliers (doit échouer)
  "success": false,
    "expect_column_values_to_be_between(credit_amount)"
== propre (doit passer)
  "success": true,
  "n_failed": 0,
== corrompu (doit échouer)
  "n_failed": 3,
```

Le fichier en milliers est refusé sur la bonne règle, les données propres passent toujours,
et les trois bugs de `src/simulate.py corrupt` sont toujours détectés. `make check-m3` reste vert.

## 4. Les limites

- La règle ne détecte que les changements d'unité **importants** : un facteur 1,5 ou 2 vers le
  bas, ou vers le haut sous le maximum autorisé, reste accepté. Ce cas relève de la détection
  de drift (gate 2), pas du contrat.
- La tolérance `mostly=0.99` laisse passer le défaut s'il touche moins de 1 % des lignes.
- La moitié du minimum est un choix arbitraire : une vraie valeur très petite mais légitime
  (un micro-crédit plus faible que tout ce qu'on a vu) serait refusée à tort.
- La règle s'applique à toutes les numériques positives : leurs bornes basses se resserrent
  aussi (durée, âge…), ce qui est voulu mais doit être relu à chaque régénération de la suite.
- Le pipeline du cluster utilise l'image `1.2.0`, construite avant ce changement : pour que le
  gate de Kubeflow applique le nouveau contrat, il faut reconstruire l'image avec un nouveau tag.
- Deux colonnes de même domaine inversées (par exemple `installment_commitment` et
  `residence_since`, toutes deux de 1 à 4) ne sont toujours pas détectées.
