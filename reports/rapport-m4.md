# Rapport — Lab 4 : packaging du modèle

Binôme : Khaoula & Hamza · Dataset : german-credit · Modèle : `scoring-model` v11
(régression logistique, seuil de décision 0,318) · Machine : VM Vagrant, 4 vCPU, 12 Go

## 1. Comparatif des tailles

Taille mesurée par `docker image inspect` (mesure de `make check-m4`) ; entre parenthèses,
la taille affichée par `docker images` (contenu compressé + décompressé).

| Image | Taille | CVE HIGH + CRITICAL |
|---|---|---|
| `scoring-api:naive` | 601 Mo (2,24 Go) | 441 (436 HIGH, 5 CRITICAL) |
| `scoring-api:optimized` | 125 Mo (536 Mo) | 54 (54 HIGH, 0 CRITICAL) |
| `scoring-api:bentoml` | 359 Mo (1,42 Go) | 147 (146 HIGH, 1 CRITICAL) |

## 2. Comparatif des latences

1 000 appels par backend après 10 appels de chauffe, sur 200 lignes de test
(`reports/benchmark.md`), dans la VM du cours.

| Backend | P50 (ms) | P95 (ms) | P99 (ms) |
|---|---|---|---|
| sklearn_pipeline | 35.603 | 58.810 | 86.128 |
| onnx_python | 0.551 | 4.042 | 7.453 |
| onnx_batch_100 | 2.734 | 8.602 | 12.493 |

ONNX est 64,6 fois plus rapide que scikit-learn en P50 sur une ligne. Test de charge Locust
(100 utilisateurs, 30 s, image optimisée) : 1 440 requêtes, 0 % d'échec, environ 57 req/s.

## 3. Interprétation

- **Taille** : l'image optimisée part de `python:3.12-slim` au lieu de `python:3.12` complet,
  utilise un build multi-stage (seules les dépendances installées dans `/deps` sont copiées),
  n'embarque que le runtime ONNX (ni MLflow, ni scikit-learn) et une liste blanche
  `.dockerignore` : ni `.venv`, ni `.git`, ni `data/`, ni le `.env`. L'image naïve copie tout
  le repo, y compris les secrets, et tourne en root ; l'optimisée tourne en `uid=10001`.
- **Latence** : pour une seule ligne, le pipeline scikit-learn paie un surcoût fixe en Python
  (validation du DataFrame, sélection des colonnes, un appel par transformateur). ONNX Runtime
  exécute le même graphe (prétraitement compris) en code natif, sans ce surcoût. Les
  prédictions restent identiques (écart max 8,7e-08, 100 % de décisions identiques).
- **Scans** : Trivy montre que la surface d'attaque suit la taille de l'image : 441 CVE pour
  la naïve, 54 pour l'optimisée, aucune critique. ModelScan ne trouve rien dans le modèle ONNX
  (format déclaratif, sans code), mais détecte en CRITICAL le pickle piégé (`os.system`) :
  charger un pickle revient à exécuter du code.

## 4. Choix recommandé

L'image `scoring-api:optimized` (FastAPI + ONNX) : la plus petite, la plus rapide, la moins
vulnérable, non-root, avec healthcheck et labels MLflow pour la traçabilité. BentoML est plus
rapide à mettre en place, mais son image est près de 3 fois plus lourde, repose sur un modèle
pickle et renvoie 400 au lieu de 422 sur une requête invalide.

## 5. Pistes d'amélioration

- Quantization INT8 du modèle ONNX (gain surtout utile pour des modèles plus gros).
- Image distroless ou chainguard pour réduire encore les CVE de la base Debian.
- Plusieurs workers uvicorn, ou l'autoscaling du Lab 5, pour absorber la charge.
- Scan Trivy dans la CI (Lab 6), avec échec du build sur une CVE CRITICAL.

> **Note sur `make check-m4` (15/16)** : le contrôle « Conteneur healthy » attend 20 s. Dans
> notre VM, uvicorn démarre en un peu plus de 10 s (fin du `--start-period`) : le
> HEALTHCHECK passe alors à l'intervalle de 30 s et le conteneur devient `healthy` vers 40 s.
> `docker inspect --format '{{.State.Health.Status}}'` renvoie bien `healthy` après 60 s.
