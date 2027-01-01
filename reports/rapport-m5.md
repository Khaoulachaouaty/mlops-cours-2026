# Rapport — Lab 5 : serving avec KServe

Binôme : Khaoula & Hamza · Dataset : german-credit · Modèle : `scoring-model` v11 ·
Seuil de décision servi : 0.3182 (= `decision_threshold` du run MLflow du champion)

Environnement : VM Vagrant 4 vCPU / 12 Go, cluster kind `mlops-lab` (3 nœuds), Locust sur la
même VM. Les chiffres sont donc bien plus bas que ceux de l'énoncé (laptop 8 cœurs).

## 1. Résumé

L'image FastAPI + ONNX Runtime du Lab 4 est servie par KServe 0.21 en mode Knative :
InferenceService `scoring/scoring-model`, derrière la passerelle Kourier (NodePort 30080, routage
par en-tête `Host`). L'autoscaler Knative (KPA) règle le nombre de pods sur le débit (`rps`),
de 0 (scale-to-zero) à 5 pods. Une v2.0.0 (route `/version`, même modèle v11) a été déployée en
canary 90/10 puis promue : c'est elle qui sert 100 % du trafic à la fin du lab.

Incidents d'installation : `make kserve` bloquait sur le webhook de cert-manager (routes
`kindnet` du nœud de contrôle périmées après un redémarrage des nœuds : corrigé par
`kubectl -n kube-system rollout restart daemonset/kindnet`), puis sur une
`LLMInferenceServiceConfig` refusée par le webhook de KServe 0.21 (ressource LLM non utilisée
dans le cours) ; la fin du script (metrics-server) a été appliquée à la main.

## 2. Benchmark de latence

Sortie de `uv run python serving/locust_report.py` (requêtes `/predict` seulement,
`scaleTarget: 200`, `minReplicas: 0`, image 1.0.0) :

| Run | Requêtes | RPS | P50 (ms) | P95 (ms) | P99 (ms) | Erreurs (%) |
|---|---|---|---|---|---|---|
| run_100 | 2136 | 18.6 | 4900 | 9000 | 20000 | 0.00 |
| run_500 | 1496 | 8.5 | 41000 | 84000 | 96000 | 1.20 |
| run_1000 | 10863 | 62.2 | 3000 | 98000 | 148000 | 0.00 |

Point de saturation : dès 100 utilisateurs, le service sature (P50 de 4,9 s pour ~19
requêtes/s). À 500 utilisateurs, la latence explose (P50 41 s) et des 502 apparaissent.
À 1 000 utilisateurs, le débit atteint ~60 requêtes/s (pods déjà démarrés par le run
précédent) mais le P99 décroche à 148 s : c'est notre RPS max dans cette VM, environ 60
requêtes/s.

## 3. Scale-up observé

| Run | Pods (max observé) | CPU moyen par pod | Temps pour atteindre ce nombre de pods |
|---|---|---|---|
| run_100 | 1 (non relevé précisément) | non mesuré | non mesuré |
| run_500 | 1 (non relevé précisément) | non mesuré | non mesuré |
| run_1000 | 1 (non relevé précisément) | non mesuré | non mesuré |

Le nombre de pods n'a pas été noté pendant les runs de l'étape 6. L'essai 0 de la mission, qui
rejoue le run 1000 avec la même cible (`scaleTarget: 200`), montre que **l'autoscaler ne
dépasse pas 1 pod** : dans cette VM, un pod sature à quelques dizaines de requêtes/s, bien
avant les ~140 requêtes/s (70 % de la cible) qui déclenchent le scale-up. Avec
`scaleTarget: 20` (mission), l'autoscaler monte bien à 5 pods (`maxReplicas`).

Scale-to-zero : 0 pod environ 2 min après la dernière requête (fenêtre 60 s + délai de
réduction 30 s + délai de grâce), comme prévu · démarrage à froid (`curl -w`) : **49,2 s**,
puis 0,21 s pour l'appel suivant.

## 4. Analyse canary

- Répartition observée sur 200 requêtes : **183 × 1.0.0 / 17 × 2.0.0**.
- Le split est cohérent avec 90/10 : 8,5 % pour la v2, dans la fourchette normale (12 à 28
  requêtes sur 200) ; l'écart à 20 vient de la variance d'un tirage aléatoire sur 200 requêtes.
  Les adresses dédiées répondent correctement (`latest-…` : `{"version":"2.0.0",
  "model_version":"11"}` ; `prev-…` : `"api_version":"1.0.0"`).
- Décision : **promotion à 100 %** (`canaryTrafficPercent: 100`). La v2 sert le même modèle
  (v11, même seuil 0.3182) et n'ajoute qu'une route de diagnostic ; aucune erreur observée
  sur le trafic canary.

## 5. Points d'amélioration

- **Adapter la cible de l'autoscaler à la machine** : `scaleTarget: 200` ne déclenche jamais de
  scale-up ici ; `scaleTarget: 20` fait passer le taux d'erreur de 12,6 % à 0,3 % à 1 000
  utilisateurs (voir `reports/mission-m5.md`).
- Garder des pods chauds aux heures ouvrées (`minReplicas` > 0) : le démarrage à froid coûte
  ~49 s dans cette VM.
- Tester la métrique `concurrency` plutôt que `rps`, plus proche du goulot (un seul worker
  uvicorn par pod).
- Plusieurs workers uvicorn par pod, ou du batching (jusqu'à 1 000 demandes par requête).
- Lancer Locust hors de la VM du cluster pour ne pas fausser les mesures.
- Automatiser le canary (surveillance des erreurs et de la latence, rollback automatique) au
  lieu d'un `kubectl patch` manuel.

## 6. (Optionnel) Comparatif des serveurs et bonus batch

Non réalisé (étape 8 optionnelle, non faite faute de temps et de ressources dans la VM).
