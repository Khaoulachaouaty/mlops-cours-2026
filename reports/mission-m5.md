# Mission autonome — Lab 5 : tenir la charge mieux, sans changer de machine

Binôme : Khaoula & Hamza · InferenceService `scoring/scoring-model` (image 2.0.0 promue) ·
Charge de référence : run Locust le plus chargé de l'étape 6 (1 000 utilisateurs,
spawn-rate 100, 3 min), rejoué à l'identique pour chaque essai.

## 1. Le problème

Avec la configuration de l'énoncé (`scaleTarget: 200` requêtes/s par pod), l'autoscaler ne
crée jamais de deuxième pod dans notre VM (4 vCPU) : un pod y sature vers quelques dizaines
de requêtes/s, bien avant les ~140 requêtes/s (70 % de la cible) qui déclenchent le scale-up.
Le pod unique est débordé : 12,6 % d'erreurs (504 Gateway Timeout) et une P95 de 18 s.

## 2. La démarche

- **Hypothèse de départ** : les démarrages à froid (~49 s mesurés à l'étape 5.3) pendant le
  scale-up expliquent la latence et les erreurs 502 du run 500. Levier envisagé :
  `minReplicas`.
- **Essai 0 (référence)**, remesuré dans l'état actuel (v2.0.0 promue, `minReplicas: 1`,
  `scaleTarget: 200`) : un seul pod pendant tout le run. L'hypothèse est corrigée : le vrai
  frein est la **cible de l'autoscaler, calibrée pour une machine bien plus puissante**.
- **Essai 1** : un seul paramètre changé, `scaleTarget` 200 -> 20 (ordre de grandeur du débit
  qu'un pod tient réellement ici). L'autoscaler monte à 5 pods (`maxReplicas`).
- **Essai 2** : un seul paramètre changé par rapport à l'essai 1, `minReplicas` 1 -> 5, pour
  que les 5 pods soient déjà démarrés avant la charge (pas de démarrage à froid pendant le run).
- **Ce qui n'a pas marché** : notre compteur de pods (boucle `kubectl get pods` toutes les 2 s)
  affichait surtout 0 ou 1 pendant les runs : sous charge, l'API Kubernetes ne répondait plus
  à temps et l'erreur était masquée. Le nombre réel de pods a été relevé après coup avec
  `kubectl get kpa` et `kubectl get pods` (5 pods `2/2`, `DESIREDSCALE 5`).

## 3. La preuve

Commandes (une par essai, la même charge à chaque fois) :

    kubectl patch isvc scoring-model -n scoring --type merge \
        -p '{"spec":{"predictor":{"scaleTarget":20}}}'      # essai 1
    kubectl patch isvc scoring-model -n scoring --type merge \
        -p '{"spec":{"predictor":{"minReplicas":5}}}'       # essai 2
    uv run locust -f serving/locustfile.py --host http://localhost:30080 \
        --users 1000 --spawn-rate 100 --run-time 3m --headless \
        --csv=reports/m5/mission/<essai>
    uv run python serving/locust_report.py "reports/m5/mission/essai*"

| Essai | Changement | Requêtes | P50 (ms) | P95 (ms) | P99 (ms) | Erreurs (%) |
|---|---|---|---|---|---|---|
| essai0_ref | aucun (`scaleTarget` 200, `minReplicas` 1) | 9611 | 8000 | 18000 | 21000 | 12.61 |
| essai1_target20 | `scaleTarget` 200 -> 20 | 16601 | 8200 | 30000 | 45000 | 0.27 |
| essai2_min5 | + `minReplicas` 1 -> 5 | 18609 | 8000 | 20000 | 24000 | 0.31 |

- **Taux d'erreur : 12,61 % -> 0,27 % (essai 1) et 0,31 % (essai 2), soit -98 %**, au-delà
  des 25 % demandés, à charge égale.
- Requêtes servies en 3 min : +73 % (essai 1), +94 % (essai 2).
- P95 : dégradée à l'essai 1 (30 s : scale-up pendant le run, pods qui démarrent sous charge,
  sondes de disponibilité en échec `503` / `deadline exceeded` dans les événements), revenue à
  20 s à l'essai 2 avec les pods déjà chauds, proche de la référence (18 s).
- Manifests de chaque essai : `reports/m5/mission/essai1_isvc.yaml`, `essai2_isvc.yaml` ;
  CSV Locust : `reports/m5/mission/essai*_stats.csv`.

## 4. Les limites

- **La P95 ne s'améliore pas** : 5 pods, Locust et tout le cluster partagent les mêmes 4 CPU.
  Ajouter des pods répartit la charge (d'où la chute des erreurs) mais n'ajoute pas de
  puissance de calcul. Le gain viendrait d'une machine plus grosse, de plusieurs workers
  uvicorn ou du batching.
- **Coût de l'essai 2** : 5 pods en permanence (5 × 200m CPU et 5 × 256 Mi demandés), plus de
  scale-to-zero. Compromis raisonnable aux heures ouvrées, pas la nuit (`minReplicas` 1 ou 0).
- **Coût de l'essai 1** : avec une cible basse, le scale-up déclenche des démarrages à froid
  (~49 s) en pleine charge.
- Mesures dans une VM partagée : un seul run par essai, pas de répétition ; les chiffres
  varient d'un run à l'autre.
- Locust tourne sur la même VM que le service : il consomme une partie du CPU mesuré.
