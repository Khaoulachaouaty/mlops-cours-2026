"""Garde-fous du modèle versionné (mission du Lab 6).

Le test de l'énoncé accepte n'importe quel seuil entre 0 et 1 : un seuil de 0.9 passait la CI,
le test de fumée, et partait en staging. Ces tests bloquent le commit avant la publication.
"""

import hashlib
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "packaging" / "model"


def _meta() -> dict:
    return json.loads((MODEL / "metadata.json").read_text())


def test_seuil_coherent_avec_la_matrice_de_couts():
    """Si accorder à tort (FN) coûte plus cher que refuser à tort (FP), le seuil doit être < 0,5."""
    costs = yaml.safe_load((ROOT / "dataset.yaml").read_text())["metrics"]["cost_matrix"]
    fn, fp = costs["false_negative"], costs["false_positive"]
    seuil = _meta()["threshold"]
    seuil_max = 0.5 if fn > fp else 1.0
    assert seuil < seuil_max, (
        f"seuil {seuil} >= {seuil_max} : un faux négatif coûte {fn}, un faux positif {fp} ;"
        " le modèle accorderait des crédits à des mauvais payeurs"
    )


def test_modele_onnx_integre():
    """Le modèle ONNX versionné est bien celui décrit par metadata.json (empreinte SHA-256)."""
    sha = hashlib.sha256((MODEL / "model.onnx").read_bytes()).hexdigest()
    assert sha == _meta()["onnx_sha256"], "model.onnx ne correspond pas à metadata.json"
