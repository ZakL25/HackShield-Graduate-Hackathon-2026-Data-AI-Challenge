"""Build the self-contained Kaggle notebook from the reviewed Python modules."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def cell(kind, source, id_):
    item = {
        "cell_type": kind,
        "metadata": {},
        "source": source.splitlines(keepends=True),
        "id": id_,
    }
    if kind == "code":
        item.update(execution_count=None, outputs=[])
    return item


def build(path):
    cells = [
        cell(
            "markdown",
            "# ClaimLens — pilote VehiDE sur GPU\n\n"
            "Exécuter en privé sur Kaggle avec un GPU et Internet. Ajouter VehiDE v1 par Add Input. "
            "Le pilote lance deux epochs sur 384 images avec 128 images de réglage. "
            "Le test indépendant reste hors de la vue utilisée pour l’entraînement. "
            "Sauvegarder la version avec Run All pour conserver les checkpoints et le débit mesuré.\n",
            "intro",
        ),
        cell(
            "code",
            """import subprocess
import sys
from pathlib import Path

import torch
if not torch.cuda.is_available():
    raise RuntimeError("Activer Settings → Accelerator → GPU avant de continuer.")
print(torch.cuda.get_device_name(0), torch.version.cuda)
subprocess.run([sys.executable, "-m", "pip", "install", "ultralytics==8.4.233"], check=True)
""",
            "gpu-and-deps",
        ),
    ]
    for module in ("prepare_vehide.py", "train_vehide.py"):
        content = (HERE / module).read_text(encoding="utf-8")
        cells.append(
            cell(
                "code",
                f"Path('/tmp/{module}').write_text({content!r}, encoding='utf-8')\n",
                module.replace(".py", ""),
            )
        )
    cells += [
        cell(
            "code",
            """import os
sys.path.insert(0, "/tmp")
from prepare_vehide import prepare
from train_vehide import train

TRAIN_LIMIT = 384
TUNE_LIMIT = 128
IMG_SIZE = 640
BATCH = 8
EPOCHS = 2
STARTER = "yolo11s-seg.pt"
RUN_NAME = "pilot-s640"
PILOT_RECEIPT = None  # Reçu privé ou claimlens-progress.json du run à reprendre.
PREVIOUS_BEST = None  # Facultatif. Best du pilote, nouveau calendrier.
RESUME = None         # Facultatif. Un epoch<N>.pt avec état d'optimiseur.
TRUSTED_SHA256 = None # Empreinte attendue des poids précédents.
BUDGET_MINUTES = 90

mount = Path("/kaggle/input")
annotations = list(mount.rglob("0Val_via_annos.json"))
if len(annotations) != 1:
    raise RuntimeError("Ajouter exactement une copie de VehiDE v1 comme Kaggle Input.")
source = annotations[0].parent
view = Path("/tmp/claimlens-vehide") / RUN_NAME
output = Path("/kaggle/working/claimlens-output")
manifest = prepare(source, view, train_limit=TRAIN_LIMIT, tune_limit=TUNE_LIMIT)
output.mkdir(parents=True, exist_ok=True)
(output / f"{RUN_NAME}-manifest.json").write_bytes((view / "manifest.json").read_bytes())
print(manifest["splits"])
""",
            "dataset-config",
        ),
        cell(
            "code",
            """export = train(
    view / "data.yaml", output, starter=STARTER, run_name=RUN_NAME,
    image_size=IMG_SIZE, batch=BATCH, epochs=EPOCHS, resume=RESUME,
    previous_best=PREVIOUS_BEST, trusted_sha256=TRUSTED_SHA256,
    pilot_receipt=PILOT_RECEIPT, budget_minutes=BUDGET_MINUTES,
)
print("Checkpoint et reçu mesuré :", export)
""",
            "pilot-training",
        ),
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "cells": cells,
                "metadata": {
                    "kernelspec": {
                        "display_name": "Python 3",
                        "language": "python",
                        "name": "python3",
                    },
                    "language_info": {"name": "python"},
                    "accelerator": "GPU",
                },
                "nbformat": 4,
                "nbformat_minor": 5,
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    build(ROOT / "notebooks/claimlens_vehide_training.ipynb")
