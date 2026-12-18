# Rapport comparatif — Kubeflow Pipelines vs Airflow (Lab 2)

**Machine :** VM VirtualBox (Ubuntu 24.04, 8 vCPU, 12 Go RAM) sur un PC Windows 11 de 16 Go ·
**Dataset :** german-credit

## 1. Contexte

Le pipeline de credit scoring du Lab 1 (ingest → validate → prepare → train → evaluate →
register, 6 steps) a été migré vers Kubeflow Pipelines puis vers Airflow, sur le dataset German
Credit (1 000 demandes, 20 variables). Dans les deux cas, chaque step tourne dans son propre pod
du cluster kind `mlops-lab`, à partir de la même image `scoring-pipeline:1.0.0`, qui contient le
code du Lab 1 (`src/`), le contrat `dataset.yaml` et `pipelines/stage.py`. Le code métier est
donc identique : seul le transport des données change. KFP passe des artefacts typés (Dataset,
Model, Metrics) par son stockage interne ; Airflow, avec le KubernetesPodOperator, ne transporte
aucun fichier : chaque task recopie son dossier de travail depuis et vers S3, et seules de
petites valeurs passent par XCom. DVC, KFP et Airflow produisent exactement le même modèle
(ROC AUC 0,8094, coût métier 108).

## 2. Résultats quantitatifs

| Mesure | KFP | Airflow |
|---|---|---|
| Installation de zéro (min) | ≈ 25 (`make kfp`, 14 pods) | ≈ 21 (`make airflow`, API relancée une fois) |
| Temps jusqu'au premier run réussi (min) | ≈ 90 (composants, image, pipeline, tests) | ≈ 40 (DAG court, image déjà prête) |
| Durée d'un run complet (min) | 3 à 5 | 3,7 |
| Relance avec les mêmes paramètres (min) | ≈ 2 (3 steps sur 6 servis par le cache) | ≈ 3,7 (aucun cache) |
| Hot-reload : modifier un step et voir le résultat (min) | ≈ 4 (recompiler, nouvelle version, run) | ≈ 4 (DAG relu en 30 s, puis run) |
| Lignes de code propres à l'orchestrateur | 285 | 70 |
| Mémoire consommée par l'outil (Go, `docker stats`) | ≈ 4,5 (nœuds kind, avec MLflow et S3) | ≈ 2,1 (7 conteneurs) |

Durées mesurées une seule fois ; les durées de KFP sont lues dans l'UI et arrondies.

## 3. Analyse qualitative

### Developer experience

KFP demande plus de travail au départ : écrire les composants, construire et versionner l'image,
compiler le pipeline. En échange, les entrées et sorties sont typées et `kfp.local` permet de
tester tout le pipeline en deux minutes, sans cluster. Airflow est plus rapide à écrire (un DAG
de 70 lignes), mais tout le transport des fichiers est à notre charge : sans `stage.py`, S3 et
XCom, les tasks ne pourraient pas se passer leurs résultats.

### Scaling

Les deux outils lancent un pod par step : la capacité dépend surtout du cluster Kubernetes. KFP
déclare ressources, retries et timeouts par step dans le code, et son cache évite de relancer
les étapes de données (la moitié du pipeline ici). Airflow permet aussi de fixer les ressources
par task, mais recalcule tout à chaque run. Son coût fixe est plus faible (≈ 2,1 Go), alors que
KFP ajoute 14 pods permanents au cluster.

### Debugging

L'UI de KFP est la plus utile pour comprendre un run : le graphe montre chaque artefact, ses
métadonnées (md5 des données, métriques, matrice de confusion) et le lien vers le run MLflow
(`kfp_run_id`). Dans Airflow, on dispose des logs et des XCom de chaque task, mais le contenu
des fichiers n'est visible que dans S3. Les incidents rencontrés étaient surtout liés à
l'environnement : erreur 504 de l'API KFP pendant un run, DAG absent du dossier `dags/`, API
Airflow trop lente au premier démarrage.

## 4. Recommandation

Pour un pipeline de machine learning, nous choisirions KFP : artefacts typés, cache, lineage
jusqu'à MLflow et exécution native dans Kubernetes, à condition de disposer d'un cluster assez
puissant et de versionner rigoureusement l'image (nouveau tag à chaque changement de code).
Airflow reste préférable pour orchestrer des pipelines de données variés et planifiés (ETL,
connecteurs vers de nombreux systèmes), ou quand l'équipe l'utilise déjà. Pour notre mini-projet,
nous retenons KFP, outil utilisé par la suite du cours.

## 5. Limites de la comparaison

Cette comparaison porte sur un petit pipeline (1 000 lignes, 6 steps séquentiels) et un cluster
kind dans une VM de 12 Go. Nous n'avons testé ni KFP sur un cluster managé (GKE, EKS), ni Airflow
installé dans Kubernetes avec le KubernetesExecutor : notre Airflow tournait en Docker Compose.
Le parallélisme, la planification récurrente, le multi-utilisateur et la gestion des secrets
n'ont pas été mesurés, et chaque durée n'a été mesurée qu'une fois sur une machine où le premier
téléchargement des images pèse beaucoup.
