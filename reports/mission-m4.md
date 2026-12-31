# Mission autonome — Lab 4 : une image encore plus légère

Binôme : Khaoula & Hamza · Image de départ : `scoring-api:optimized` (1.0.0) ·
Image réduite : `localhost:5001/scoring-api:1.1.0`

## 1. Le problème

L'image décompressée pèse environ 411 Mo, dont 276 Mo pour la couche `COPY /deps` (les
dépendances Python). Une grande partie ne sert pas à répondre aux requêtes : les dossiers
`tests/` des paquets (~54 Mo), les `__pycache__` précompilés (~59 Mo) et les extras de
`uvicorn[standard]` (uvloop, httptools, websockets : ~22 Mo).

## 2. La démarche

1. Mesure de départ : `docker images`, `docker image inspect`, `docker history` (poids par
   couche) et `du -sh /deps/*` dans le conteneur. Plus gros paquets : pandas 75 Mo,
   onnxruntime 67 Mo, numpy 70 Mo (avec `numpy.libs`), uvloop 17 Mo.
2. Leviers envisagés :
   - retirer pandas (~80 Mo) : écarté, `src/dataset_config.py` l'importe dès la première
     ligne ; il aurait fallu modifier le code partagé avec l'entraînement ;
   - `uvicorn` au lieu de `uvicorn[standard]` : retenu (réponses identiques) ;
   - supprimer `tests/` et `__pycache__` dans le stage builder : retenu ;
   - `strip` des bibliothèques `.so` : non essayé (gain incertain, outils en plus).
3. Modifications (2 lignes, aucun code de l'API touché) :
   - `packaging/requirements.txt` : `uvicorn[standard]==0.54.0` -> `uvicorn==0.54.0` ;
   - `packaging/Dockerfile`, stage builder, après le `pip install` :
     `&& find /deps -type d \( -name tests -o -name __pycache__ \) -prune -exec rm -rf {} +`
4. Nouveau contenu = nouveau tag : l'image réduite est publiée en `1.1.0`, la `1.0.0`
   reste inchangée dans le registry.

## 3. La preuve

| Mesure | Avant (1.0.0) | Après (1.1.0) | Gain |
|---|---|---|---|
| Couche `COPY /deps` (`docker history`) | 276 Mo | 171 Mo | -38 % |
| Image décompressée (`docker images` - taille compressée) | ~411 Mo | ~305 Mo | -26 % |
| Image compressée (`docker image inspect`, mesure de check-m4) | 125 Mo | 97 Mo | -22 % |
| Utilisateur (`docker run --rm <image> id`) | uid=10001(ml) | uid=10001(ml) | = |
| Démarrage jusqu'à `/health` | 13 s | 25 à 28 s | plus lent |

Prédictions sur `packaging/sample_request.py -n 3`, avant et après :

    {"model_version":"11","positive_class":"bad","threshold":0.3182,"predictions":[
     {"probability":0.5091253519058228,"prediction":1},
     {"probability":0.2659958302974701,"prediction":0},
     {"probability":0.7380586862564087,"prediction":1}]}

`diff predictions_avant.json predictions_apres.json` : aucune différence
(« PRÉDICTIONS IDENTIQUES »). `/health` répond `{"status":"ok","model_loaded":true}`.

`TAG=1.1.0 make check-m4` : **16/16 vérifications OK** (taille mesurée : 97 Mo).

## 4. Les limites

- **Démarrage environ 2 fois plus lent** (13 s -> 25-28 s dans notre VM) : sans les `.pyc`,
  Python recompile les modules à chaque démarrage. C'est juste sous le délai de 30 s de
  check-m4 ; sur Kubernetes, il faudra des sondes de démarrage assez tolérantes, et
  l'autoscaling (Lab 5) réagira moins vite.
- `uvicorn` sans uvloop ni httptools est un peu moins performant sous forte charge
  (non mesuré ici avec Locust).
- pandas (~80 Mo) reste dans l'image alors que l'API ne s'en sert pas directement : le
  retirer demanderait de modifier `src/dataset_config.py`.
- La base `python:3.12-slim` (~135 Mo) n'a pas été changée (distroless non testé).
