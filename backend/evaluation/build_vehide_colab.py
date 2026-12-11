"""Generate Colab from the reviewed Kaggle notebook and frozen data audit."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.evaluation.build_vehide_notebook import ROOT, build, cell


def build_colab(path):
    with TemporaryDirectory() as directory:
        source = Path(directory) / "kaggle.ipynb"
        build(source)
        notebook = json.loads(source.read_text(encoding="utf-8"))
    audit = json.loads(
        (ROOT / "results/vehide-seg-data-audit.json").read_text(encoding="utf-8")
    )
    splits = {
        key: (row["selected"], row["selection_sha256"])
        for key, row in audit["splits"].items()
    }
    cells = notebook["cells"]
    cells[0] = cell(
        "markdown",
        """# ClaimLens — pilote VehiDE sur GPU Colab

Dans Colab, choisir Exécution → Modifier le type d’exécution → GPU T4, puis Tout exécuter. VehiDE v1 est téléchargé depuis Kaggle sans jeton. Le pilote reprend les partitions Kaggle vérifiées, avec 384 images d’entraînement, 128 de réglage et deux epochs. Les 470 photos du test sont exclues de la vue d’entraînement. La dernière cellule télécharge les checkpoints et les mesures.
""",
        "intro",
    )
    for entry in cells:
        if entry["id"] == "gpu-and-deps":
            source = "".join(entry["source"])
            source = source.replace(
                "Settings → Accelerator → GPU",
                "Exécution → Modifier le type d’exécution → GPU T4",
            )
            source = source.replace(
                '"ultralytics==8.4.233"', '"ultralytics==8.4.233", "Pillow==13.0.0"'
            )
            entry["source"] = source.splitlines(keepends=True)
        if entry["id"] == "dataset-config":
            source = "".join(entry["source"])
            source = source.replace(
                'RUN_NAME = "pilot-s640"', 'RUN_NAME = "pilot-colab-s640"'
            )
            begin = source.index('mount = Path("/kaggle/input")')
            end = source.index("output.mkdir", begin)
            source = (
                source[:begin]
                + f"""root = Path("/content/claimlens-vehide")
view = root / "prepared" / RUN_NAME
output = root / "output"
manifest = prepare(archive, view, train_limit=TRAIN_LIMIT, tune_limit=TUNE_LIMIT, include_test=False)
locked = {splits!r}
for split, (count, digest) in locked.items():
    info = manifest["splits"][split]
    configured = {{"train": TRAIN_LIMIT, "val": TUNE_LIMIT, "test": count}}[split]
    if configured == count and (info["selected"] != count or info["selection_sha256"] != digest):
        raise RuntimeError(f"La partition {{split}} diffère du manifeste du pilote Kaggle.")
assert not manifest["materialized_test"] and not (view / "images" / "test").exists()
"""
                + source[end:]
            )
            entry["source"] = source.splitlines(keepends=True)
    cells.insert(
        2,
        cell(
            "code",
            f"""from hashlib import sha256
from zipfile import ZipFile, is_zipfile

data_url = "https://www.kaggle.com/api/v1/datasets/download/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection?datasetVersionNumber=1"
root = Path("/content/claimlens-vehide")
root.mkdir(parents=True, exist_ok=True)
archive = root / "vehide-v1.zip"
if not is_zipfile(archive):
    partial = archive.with_suffix(".part")
    subprocess.run(["curl", "--fail", "--location", "--show-error", "--retry", "3",
                    "--retry-all-errors", "--max-time", "1500",
                    "--output", str(partial), data_url], check=True)
    if not is_zipfile(partial):
        raise RuntimeError("La réponse publique de Kaggle n'est pas une archive VehiDE.")
    partial.replace(archive)
expected = {audit["source_annotation_sha256"]!r}
with ZipFile(archive) as dataset:
    for split, name in (("train", "0Train_via_annos.json"), ("val", "0Val_via_annos.json")):
        if sha256(dataset.read(name)).hexdigest() != expected[split]:
            raise RuntimeError(f"Empreinte des annotations VehiDE v1 invalide pour {{name}}.")
print("VehiDE v1 vérifié.")
""",
            "download-vehide",
        ),
    )
    cells.append(
        cell(
            "code",
            """import json
import shutil

from google.colab import files
from train_vehide import sha

weights = output / "runs" / RUN_NAME / "weights"
shutil.copy2(weights / "last.pt", export / "last.pt")
receipt_file = export / "training-run.json"
receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
receipt["last_sha256"] = sha(export / "last.pt")
periodic = sorted(weights.glob("epoch*.pt"), key=lambda path: int(path.stem.removeprefix("epoch")))
if periodic:
    resume_file = periodic[-1]
    shutil.copy2(resume_file, export / resume_file.name)
    receipt.update(resume_checkpoint=resume_file.name, resume_sha256=sha(resume_file))
progress = weights.parent / "claimlens-progress.json"
if progress.is_file():
    shutil.copy2(progress, export / progress.name)
receipt_file.write_text(json.dumps(receipt, indent=2) + "\\n", encoding="utf-8")
shutil.copy2(output / f"{RUN_NAME}-manifest.json", export / "manifest.json")
for name in ("best.pt", "last.pt", "training-run.json", "train-tune.csv"):
    if not (export / name).is_file():
        raise RuntimeError(f"Livrable absent : {name}")
bundle = shutil.make_archive(str(output / f"claimlens-{RUN_NAME}"), "zip", root_dir=export)
print("Archive prête :", bundle)
files.download(bundle)
""",
            "download-artifacts",
        )
    )
    cells.append(
        cell(
            "markdown",
            """## Reprendre ou étendre

**Prolonger un pilote terminé.** Téléverser best.pt et training-run.json dans le panneau Fichiers, choisir un nouveau RUN_NAME et configurer PREVIOUS_BEST, PILOT_RECEIPT et TRUSTED_SHA256 avec le best_sha256 du reçu. Choisir EPOCHS et TRAIN_LIMIT en fonction du débit mesuré.

**Reprendre un entraînement interrompu.** Avant de quitter la session, télécharger un epoch<N>.pt et claimlens-progress.json depuis le dossier output/runs du run. Dans la nouvelle session, téléverser ces fichiers et renseigner RESUME, PILOT_RECEIPT et TRUSTED_SHA256. Conserver la même vue, la même résolution et le même batch. Le checkpoint d’époque conserve l’état de l’optimiseur.
""",
            "resume",
        )
    )
    notebook["metadata"]["colab"] = {"name": path.name, "provenance": []}
    path.write_text(
        json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    build_colab(ROOT / "notebooks/claimlens_vehide_colab.ipynb")
