"""Start a short CUDA-only YOLO11-seg transfer run and record measured capacity."""

import argparse
import json
import os
import re
from hashlib import file_digest
from pathlib import Path
from shutil import copy2
from statistics import median
from time import perf_counter
from urllib.request import urlopen

ASSETS = {
    "yolo11s-seg.pt": "1caa81c0195412efa411b632bcfb8c184939dddb6ae41f6a80c41b211ff257c3",
    "yolo11n-seg.pt": "55ed65c56c91713d23e8402371c6c49a6fd84f257f7dce452e8d70e41dcbe152",
}
ASSET_RELEASE = "https://github.com/ultralytics/assets/releases/download/v8.3.0"
TRAIN_SEED = 629081


def sha(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def approved_weights(path, expected_hash):
    path = Path(path)
    if (
        not re.fullmatch("[a-f0-9]{64}", expected_hash or "")
        or sha(path) != expected_hash
    ):
        raise ValueError(
            "Weight digest mismatch. Use the official starter or a trusted private run receipt."
        )
    return path.resolve()


def base_weights(name, directory):
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / name
    if not file.exists():
        partial = directory / (name + ".partial")
        with (
            urlopen(f"{ASSET_RELEASE}/{name}", timeout=90) as response,
            partial.open("wb") as target,
        ):
            while data := response.read(1024 * 1024):
                target.write(data)
                if target.tell() > 32 * 1024 * 1024:
                    raise ValueError("Unexpected weight archive size")
        approved_weights(partial, ASSETS[name])
        partial.replace(file)
    return approved_weights(file, ASSETS[name])


def train(
    data,
    output,
    *,
    starter="yolo11s-seg.pt",
    run_name="pilot-s640",
    image_size=640,
    batch=8,
    epochs=2,
    resume=None,
    previous_best=None,
    trusted_sha256=None,
    pilot_receipt=None,
    budget_minutes=90,
):
    os.environ["YOLO_AUTOINSTALL"] = "false"
    os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError(
            "CUDA obligatoire. Activer un GPU Kaggle. Aucun entraînement CPU."
        )
    from ultralytics import YOLO, settings
    from ultralytics import __version__ as ultralytics_version

    settings.update({"sync": False})
    data, output = Path(data).resolve(strict=True), Path(output).resolve()
    manifest = json.loads((data.parent / "manifest.json").read_text())
    if manifest["materialized_test"]:
        raise ValueError("Training requires a dataset view without test files")
    if (
        not re.fullmatch("[A-Za-z0-9-]+", run_name)
        or image_size not in {640, 960}
        or not 1 <= epochs <= 50
        or batch < 1
    ):
        raise ValueError("Invalid run name, image size, batch, or epoch budget")
    if resume and previous_best:
        raise ValueError("Select either exact resume or a new fine-tune")
    if (epochs > 2 or resume) and not pilot_receipt:
        raise ValueError("Measure one short GPU run before extending the budget")
    if pilot_receipt:
        pilot = json.loads(Path(pilot_receipt).read_text())
        if not pilot.get("measured_images_per_second"):
            raise ValueError("Pilot receipt has no successful throughput measurement")
        if resume and (
            pilot.get("annotated_view") != manifest["splits"]
            or pilot.get("image_size") != image_size
            or pilot.get("batch") != batch
        ):
            raise ValueError(
                "Exact resume requires the original split, image size and batch"
            )
    if resume or previous_best:
        weights = approved_weights(resume or previous_best, trusted_sha256)
    else:
        weights = base_weights(
            starter,
            Path(
                os.environ.get("CLAIMLENS_PRETRAINED_DIR", "/tmp/claimlens-pretrained")
            ),
        )
    output.mkdir(parents=True, exist_ok=True)
    project = output / "runs"
    if (project / run_name).exists():
        raise ValueError(
            "Choose a new run name or load the saved checkpoint as a trusted input"
        )
    model = YOLO(str(weights), task="segment")
    started = perf_counter()
    epoch_start = []
    timings = []

    def begin_epoch(_trainer):
        epoch_start[:] = [perf_counter()]

    def end_epoch(trainer):
        if epoch_start:
            elapsed = perf_counter() - epoch_start.pop()
            timings.append(
                {
                    "epoch": trainer.epoch + 1,
                    "seconds_with_validation": elapsed,
                    "training_images": len(trainer.train_loader.dataset),
                }
            )
            progress = {
                "annotated_view": manifest["splits"],
                "image_size": image_size,
                "batch": batch,
                "epochs_measured": timings,
                "measured_images_per_second": median(
                    row["training_images"] / row["seconds_with_validation"]
                    for row in timings
                ),
            }
            progress_path = Path(trainer.save_dir) / "claimlens-progress.json"
            partial = progress_path.with_suffix(".tmp")
            partial.write_text(json.dumps(progress, indent=2) + "\n", encoding="utf-8")
            partial.replace(progress_path)
            print(
                f"Measured epoch {trainer.epoch + 1}: {elapsed:.1f}s including validation",
                flush=True,
            )

    model.add_callback("on_train_epoch_start", begin_epoch)
    model.add_callback("on_fit_epoch_end", end_epoch)
    model.train(
        data=str(data),
        project=str(project),
        name=run_name,
        save_dir=str(project / run_name),
        device=0,
        imgsz=image_size,
        epochs=epochs,
        batch=batch,
        workers=2,
        seed=TRAIN_SEED,
        deterministic=True,
        save=True,
        save_period=1,
        patience=8,
        time=budget_minutes / 60 if epochs > 2 and not resume else None,
        pretrained=True,
        resume=bool(resume),
        plots=False,
        cache=False,
        amp=True,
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
    checkpoints = Path(model.trainer.save_dir) / "weights"
    best = checkpoints / "best.pt"
    if not best.is_file() or not timings:
        raise RuntimeError(
            "Training returned without measured epochs or a best checkpoint"
        )
    export = output / "exports" / run_name
    export.mkdir(parents=True, exist_ok=False)
    copy2(best, export / "best.pt")
    csv = checkpoints.parent / "results.csv"
    if csv.is_file():
        copy2(csv, export / "train-tune.csv")
    gpu = torch.cuda.get_device_properties(0)
    rate = median(
        row["training_images"] / row["seconds_with_validation"] for row in timings
    )
    receipt = {
        "experiment": run_name,
        "dataset_version": manifest["dataset"],
        "annotated_view": manifest["splits"],
        "seed": TRAIN_SEED,
        "image_size": image_size,
        "batch": batch,
        "requested_epochs": epochs,
        "trainer_epoch_budget": model.trainer.epochs,
        "epochs_measured": timings,
        "starter": weights.name,
        "starter_sha256": sha(weights),
        "best_sha256": sha(best),
        "gpu": gpu.name,
        "gpu_ram_bytes": gpu.total_memory,
        "peak_allocated_cuda_bytes": torch.cuda.max_memory_allocated(),
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
        "ultralytics": ultralytics_version,
        "measured_images_per_second": rate,
        "total_seconds": perf_counter() - started,
        "estimated_train_images_for_10_epochs_at_same_image_size": int(
            rate * budget_minutes * 60 * 0.7 / 10
        ),
        "independent_test_run": False,
    }
    (export / "training-run.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(receipt, indent=2))
    return export


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--starter", choices=ASSETS, default="yolo11s-seg.pt")
    parser.add_argument("--run-name", default="pilot-s640")
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--previous-best", type=Path)
    parser.add_argument("--trusted-sha256")
    parser.add_argument("--pilot-receipt", type=Path)
    parser.add_argument("--budget-minutes", type=int, default=90)
    train(**vars(parser.parse_args()))


if __name__ == "__main__":
    main()
