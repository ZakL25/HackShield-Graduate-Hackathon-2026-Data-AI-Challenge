"""Evaluate YOLO-World, SAM and optional VLM on VehiDE validation photos."""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw

from backend.claimlens.config import ROOT, Settings, load_config
from backend.claimlens.extensions.evidence import Source
from backend.claimlens.extensions.vision import (
    UltralyticsDetector,
    UltralyticsSam,
    _encode_mask,
    _iou,
    fuse_vision,
)
from backend.claimlens.ingest import build_document
from backend.claimlens.vision import VlmProvider
from backend.evaluation.publish_holdout import csv_file, json_file, latency
from backend.evaluation.run_frozen_holdout import file_hash
from backend.evaluation.vericlaim_metrics import _mask_iou

SEED = "claimlens-vehide-v1"


def references(regions, size):
    result = []
    for region in regions:
        polygon = list(zip(region["all_x"], region["all_y"], strict=True))
        if len(polygon) < 3:
            raise ValueError("Invalid VehiDE polygon")
        raster = Image.new("L", size)
        ImageDraw.Draw(raster).polygon(polygon, fill=1)
        bbox = raster.getbbox()
        if bbox is None:
            raise ValueError("Polygon outside photo")
        result.append(
            {
                "category": region["class"],
                "bbox": bbox,
                "mask": _encode_mask(np.asarray(raster), size).payload(),
            }
        )
    return result


def score_regions(detections, truth, geometry):
    remaining = set(range(len(truth)))
    matches = []
    for confidence, region in sorted(detections, key=lambda item: -item[0]):
        overlaps = [
            (
                index,
                (
                    _iou(region, truth[index]["bbox"])
                    if geometry == "box"
                    else _mask_iou(truth[index]["mask"], region)
                )
                or 0,
            )
            for index in sorted(remaining)
        ]
        index, overlap = max(overlaps, default=(-1, 0), key=lambda item: item[1])
        hit = overlap >= 0.5
        if hit:
            remaining.remove(index)
        matches.append((confidence, hit))
    return matches, len(remaining)


def metrics(rows, missing):
    tp = sum(hit for _, hit in rows)
    n = tp + missing
    ranked = sorted(rows, key=lambda item: -item[0])
    running = 0
    ap_sum = 0.0
    for rank, (_, hit) in enumerate(ranked, 1):
        if hit:
            running += 1
            ap_sum += running / rank
    return {
        "tp": tp,
        "fp": len(rows) - tp,
        "fn": missing,
        "precision": tp / len(rows) if rows else None,
        "recall": tp / n if n else None,
        "ap50_at_operating_threshold": ap_sum / n if n else None,
    }


def vlm_read(vlm, config, data):
    document = build_document("validation.jpg", data, config)
    started = perf_counter()
    try:
        reading, cached = vlm.observe(document, data, "image/jpeg", bypass=True)
    except (ValueError, RuntimeError) as error:
        result = {"status": "failed", "error_type": type(error).__name__}
    else:
        result = {
            "status": "completed",
            "cached": cached,
            "observation": reading.model_dump(mode="json"),
        }
    return {**result, "elapsed_ms": (perf_counter() - started) * 1000}


def timed(values):
    return {
        **latency(values),
        "first_ms": values[0] if values else None,
        "after_first": latency(values[1:]),
    }


def evaluate(args):
    import torch
    from ultralytics import settings

    torch.set_num_threads(4)
    settings.update({"weights_dir": str(args.weights.resolve()), "sync": False})
    if args.private.resolve().is_relative_to(ROOT):
        raise ValueError("Photo-level results must be outside Git")
    args.private.mkdir(parents=True, exist_ok=True)
    detector = UltralyticsDetector(args.weights / "yolov8s-worldv2.pt")
    segmenter = UltralyticsSam(args.weights / "sam_b.pt")
    config = load_config().model_copy(update={"vision_timeout_seconds": 90})
    vlm = (
        VlmProvider(
            Settings(
                args.private,
                (),
                "offline-evaluation",
                vision_url=args.vlm_url,
                vision_model=args.vlm_model,
            ),
            config,
        )
        if args.vlm_url
        else None
    )
    stages, missing = Counter(), Counter()
    times, hits = defaultdict(list), defaultdict(list)
    samples, private_rows = [], []
    with ZipFile(args.archive) as archive:
        annotations = json.loads(archive.read("0Val_via_annos.json"))
        files = {
            Path(path).name: path
            for path in archive.namelist()
            if path.startswith("validation/")
            and path.lower().endswith((".jpg", ".jpeg"))
        }
        selected = sorted(
            annotations, key=lambda name: sha256(f"{SEED}:{name}".encode()).hexdigest()
        )[: args.count]
        for index, name in enumerate(selected, 1):
            data = archive.read(files[name])
            source = Source.from_bytes(f"vehide-{index}", data, "image/jpeg")
            with Image.open(archive.open(files[name])) as image:
                truth = references(annotations[name]["regions"], image.size)
            result = fuse_vision(
                source, data, "photo", detector=detector, segmenter=segmenter
            )
            by_geometry = defaultdict(list)
            for evidence in result.evidence:
                attrs, confidence = evidence["attributes"], evidence["confidence"]
                if attrs["kind"] == "damage_candidate":
                    by_geometry["box"].append((confidence, attrs["bbox_xyxy_px"]))
                elif attrs["kind"] == "damage_mask":
                    by_geometry["mask"].append((confidence, attrs["mask"]))
            sample = {"ordinal": index, "reference_regions": len(truth)}
            for geometry in ("box", "mask"):
                matches, absent = score_regions(by_geometry[geometry], truth, geometry)
                hits[geometry].extend(matches)
                missing[geometry] += absent
                sample[geometry] = metrics(matches, absent)
            for stage in result.stages:
                if stage.name != "vlm_context":
                    stages[f"{stage.name}:{stage.status}"] += 1
                    if stage.elapsed_ms > 0:
                        times[stage.name].append(stage.elapsed_ms)
            private_rows.append(
                {
                    "file": name,
                    "sha256": source.digest,
                    "references": truth,
                    "evidence": result.evidence,
                    "stages": [asdict(item) for item in result.stages],
                }
            )
            samples.append(sample)
            print(
                f"VehiDE {index}/{len(selected)}: {len(by_geometry['box'])} boxes, {len(by_geometry['mask'])} masks",
                flush=True,
            )
        json_file(args.private / "vision-observations.json", private_rows)
        if vlm:
            for index, name in enumerate(selected[: args.vlm_count], 1):
                reading = vlm_read(vlm, config, archive.read(files[name]))
                times["vlm_context"].append(reading["elapsed_ms"])
                stages[f"vlm_context:{reading['status']}"] += 1
                json_file(args.private / f"vlm-{index}.json", reading)
                observation = reading.get("observation", {})
                samples[index - 1]["vlm"] = {
                    "status": reading["status"],
                    "elapsed_ms": reading["elapsed_ms"],
                    "observed_damage": observation.get("observed_damage"),
                    "severity": observation.get("severity"),
                    "error_type": reading.get("error_type"),
                }
                print(f"VLM {index}: {reading['status']}", flush=True)
    report = {
        "dataset": "hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection",
        "version": 1,
        "license_metadata": "Apache 2.0",
        "split": "validation",
        "input_kind": "authorized_photo",
        "mode": "real",
        "cached": False,
        "sample_size": len(samples),
        "split_size": len(annotations),
        "sampling_seed": SEED,
        "models": {
            "yolo_world": detector.model_id,
            "sam": segmenter.model_id,
            "vlm": args.vlm_model if vlm else None,
        },
        "device": "cpu",
        "torch": version("torch"),
        "ultralytics": version("ultralytics"),
        "weights_sha256": {
            name: file_hash(args.weights / name)
            for name in (detector.model_id, segmenter.model_id, "clip/ViT-B-32.pt")
        },
        "box_confidence_threshold": detector.threshold,
        "iou_threshold": 0.5,
        "max_regions_per_photo": 8,
        "class_agnostic": True,
        "yolo_world": metrics(hits["box"], missing["box"]),
        "yolo_world_plus_sam": metrics(hits["mask"], missing["mask"]),
        "execution_stages": dict(stages),
        "latency": {key: timed(values) for key, values in times.items()},
        "external_api_cost_eur": 0.0,
        "local_compute_cost_eur": None,
        "examples": samples,
    }
    json_file(args.output / "vehide-validation.json", report)
    csv_file(
        args.output / "vehide-validation.csv",
        ("variant", "metric", "value"),
        [
            (variant, key, value)
            for variant in ("yolo_world", "yolo_world_plus_sam")
            for key, value in report[variant].items()
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "weights", "private", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--count", type=int, default=16)
    parser.add_argument("--vlm-url")
    parser.add_argument("--vlm-model")
    parser.add_argument("--vlm-count", type=int, default=3)
    args = parser.parse_args()
    if min(args.count, args.vlm_count) < 1 or bool(args.vlm_url) != bool(
        args.vlm_model
    ):
        parser.error("Provide positive counts and both VLM options when enabled")
    evaluate(args)


if __name__ == "__main__":
    main()
