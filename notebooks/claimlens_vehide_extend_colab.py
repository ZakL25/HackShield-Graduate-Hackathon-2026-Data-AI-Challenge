"""Coller cette cellule à la fin du notebook Colab, dans la session du pilote."""

import csv
import json
import shutil
import sys
from pathlib import Path

import torch
import ultralytics
from google.colab import files

sys.path.insert(0, "/tmp")
from prepare_vehide import prepare  # noqa: E402 - écrit par le notebook Colab
from train_vehide import sha  # noqa: E402

if not torch.cuda.is_available():
    raise RuntimeError("Sélectionner le GPU T4 dans Colab.")

root = Path("/content/claimlens-vehide")
output = root / "output"
pilot = output / "exports/pilot-colab-s640"
run = "extend-colab-s640-3000-e20"
view = root / "prepared" / run
best_hash = "b9c5d1bf7cd60c59a699f37d79a4d3b8c1e429bb6a8166f6b7bdf90a52ac98f2"
if (output / "runs" / run).exists():
    raise RuntimeError(
        "Ce run existe déjà. Garder ses checkpoints et choisir un nouveau nom."
    )
if sha(pilot / "best.pt") != best_hash:
    raise RuntimeError("Empreinte du meilleur poids du pilote incorrecte.")

prior = json.loads((pilot / "training-run.json").read_text())
if view.exists():
    manifest = json.loads((view / "manifest.json").read_text())
else:
    manifest = prepare(
        root / "vehide-v1.zip",
        view,
        train_limit=3000,
        tune_limit=128,
        include_test=False,
    )
if (
    manifest["splits"]["train"]["selected"] != 3000
    or any(manifest["splits"][k] != prior["annotated_view"][k] for k in ("val", "test"))
    or manifest["materialized_test"]
    or (view / "images/test").exists()
):
    raise RuntimeError("La vue d’entraînement ne respecte pas les partitions prévues.")

ultralytics.settings.update({"sync": False})
model = ultralytics.YOLO(str(pilot / "best.pt"), task="segment")
model.train(
    data=str(view / "data.yaml"),
    project=str(output / "runs"),
    name=run,
    device=0,
    imgsz=640,
    batch=8,
    workers=2,
    epochs=20,
    patience=0,
    resume=False,
    save=True,
    save_period=1,
    seed=629081,
    deterministic=True,
    amp=True,
    plots=False,
    degrees=3,
    translate=0.05,
    scale=0.25,
    fliplr=0.5,
    flipud=0.0,
    mosaic=0.25,
    close_mosaic=1,
    mixup=0.0,
    copy_paste=0.0,
    perspective=0.0,
    erasing=0.0,
)

saved = Path(model.trainer.save_dir)
export = output / "exports" / run
export.mkdir(parents=True)
for name in ("best.pt", "last.pt"):
    shutil.copy2(saved / "weights" / name, export / name)
shutil.copy2(saved / "results.csv", export / "train-tune.csv")
shutil.copy2(view / "manifest.json", export / "manifest.json")
with (export / "train-tune.csv").open(newline="") as metrics:
    measured_epochs = sum(1 for _ in csv.DictReader(metrics))
receipt = {
    "experiment": run,
    "dataset_version": manifest["dataset"],
    "annotated_view": manifest["splits"],
    "starter_sha256": best_hash,
    "best_sha256": sha(export / "best.pt"),
    "last_sha256": sha(export / "last.pt"),
    "image_size": 640,
    "batch": 8,
    "seed": 629081,
    "requested_epochs": 20,
    "measured_epochs": measured_epochs,
    "gpu": torch.cuda.get_device_name(0),
    "torch": torch.__version__,
    "ultralytics": ultralytics.__version__,
    "independent_test_run": False,
}
(export / "training-run.json").write_text(json.dumps(receipt, indent=2) + "\n")
print(
    f"{measured_epochs}/20 epochs enregistrées, checkpoints périodiques dans {saved / 'weights'}."
)
files.download(shutil.make_archive(str(output / f"claimlens-{run}"), "zip", export))
