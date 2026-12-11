"""Evaluate real detections on locked VehiDE splits using COCO IoU and AP."""

import argparse
import csv
import json
from ast import literal_eval
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from functools import cached_property
from hashlib import sha256
from io import StringIO
from pathlib import Path
from statistics import fmean
from time import perf_counter

import numpy as np
from PIL import ImageDraw
from pycocotools import mask as coco_mask
from pycocotools.coco import COCO
from pycocotools.cocoeval import COCOeval

from backend.claimlens.config import ROOT
from backend.claimlens.extensions.vision import (
    VEHIDE_DAMAGE_CLASSES,
    UltralyticsDetector,
    UltralyticsSam,
    UltralyticsYolo11Seg,
)
from backend.claimlens.raster import decode_raster
from backend.evaluation.publish_holdout import json_file, latency
from backend.evaluation.train_vehide import approved_weights, sha

CLASSES = dict(enumerate(VEHIDE_DAMAGE_CLASSES, start=1))
WORLD_MAP = {
    "scratch": "paint_scratch",
    "dent": "dent",
    "broken car glass": "broken_glass",
}
COLCAR_MAP = {
    "scratch": "paint_scratch",
    "dent": "dent",
    "glass_shatter": "broken_glass",
    "lamp_broken": "broken_light",
}
CLASS_MAPS = {"world": WORLD_MAP, "colcar": COLCAR_MAP}
COLCAR_SHA256 = "8cd9bd96c22491ce5f09b7f5124259e11dd53cf52f8e8665f50d53584578042a"
VEHIDE_TEST_SHA256 = "8b9fef1b096ea5dc56768f8fa5b7de78a7db22a7f62ce124a0ff2c21056245e2"
VEHIDE_TUNE_SHA256 = "4168a5a2e080bac1efef51d8e69563b001c4d1c8e6cd89c3b6c5c514e9601c4d"


class ColCarOnnx(UltralyticsYolo11Seg):
    """Experiment-only adapter for the pinned third-party graph on CPU."""

    classes = ("crack", "dent", "glass_shatter", "lamp_broken", "scratch", "tire_flat")

    @cached_property
    def _model(self):
        import onnx
        from ultralytics import YOLO

        if self.weights.suffix != ".onnx" or self.expected_sha256 != COLCAR_SHA256:
            raise ValueError("Select the pinned ColCar ONNX release")
        approved_weights(self.weights, COLCAR_SHA256)
        model = onnx.load(self.weights, load_external_data=False)
        metadata = {item.key: item.value for item in model.metadata_props}
        names = literal_eval(metadata["names"])
        if (
            metadata.get("task") != "segment"
            or tuple(names.values()) != self.classes
            or any(item.domain not in {"", "ai.onnx"} for item in model.opset_import)
            or any(
                item.data_location == onnx.TensorProto.EXTERNAL
                for item in model.graph.initializer
            )
        ):
            raise ValueError("Unexpected ColCar graph, taxonomy, or external data")
        return YOLO(str(self.weights), task="segment")


def normalize_mask(mask):
    # ClaimLens emits row-major runs. COCO expects column-major bitmaps.
    pixels = np.repeat(np.arange(len(mask.counts), dtype=np.uint8) % 2, mask.counts)
    return coco_mask.encode(np.asfortranarray(pixels.reshape(mask.height, mask.width)))


def reference_regions(labels, width, height):
    for line in labels.read_text(encoding="utf-8").splitlines():
        class_index, *vertices = line.split()
        x, y = (
            [float(value) * width for value in vertices[::2]],
            [float(value) * height for value in vertices[1::2]],
        )
        poly = [coordinate for pair in zip(x, y, strict=True) for coordinate in pair]
        encoded = coco_mask.merge(coco_mask.frPyObjects([poly], height, width))
        if coco_mask.area(encoded) <= 0:
            raise ValueError("Empty rasterized reference polygon")
        box = coco_mask.toBbox(encoded).tolist()
        yield (
            {
                "category_id": int(class_index) + 1,
                "segmentation": encoded,
                "bbox": box,
                "area": int(coco_mask.area(encoded)),
                "iscrowd": 0,
            },
            poly,
        )


def detection_row(item, mode, mask):
    category = (
        CLASS_MAPS[mode].get(item.category) if mode in CLASS_MAPS else item.category
    )
    category_id = next(
        (index for index, label in CLASSES.items() if label == category), None
    )
    x1, y1, x2, y2 = item.bbox
    row = {
        "category_id": category_id,
        "score": item.score,
        "bbox": [x1, y1, x2 - x1, y2 - y1],
    }
    if mask:
        row["segmentation"] = normalize_mask(mask)
    return row


def make_coco(images, references, categories):
    coco = COCO()
    coco.dataset = {
        "info": {},
        "images": images,
        "annotations": references,
        "categories": [
            {"id": index, "name": name} for index, name in categories.items()
        ],
    }
    coco.createIndex()
    return coco


def mean_observed(values):
    return float(values[values >= 0].mean()) if np.any(values >= 0) else None


def evaluate_coco(
    images, references, predictions, categories, geometry, threshold, scope
):
    references = [
        {**row, "category_id": 1 if scope == "class_agnostic" else row["category_id"]}
        for row in references
        if scope == "class_agnostic" or row["category_id"] in categories
    ]
    predictions = [
        {**row, "category_id": 1 if scope == "class_agnostic" else row["category_id"]}
        for row in predictions
        if (scope == "class_agnostic" or row["category_id"] in categories)
        and (geometry == "bbox" or "segmentation" in row)
    ]
    if geometry == "segm":
        predictions = [
            {key: value for key, value in row.items() if key != "bbox"}
            for row in predictions
        ]
    with redirect_stdout(StringIO()):
        truth = make_coco(images, references, categories)
        result = (
            truth.loadRes(predictions)
            if predictions
            else make_coco(images, [], categories)
        )
        evaluator = COCOeval(truth, result, geometry)
        evaluator.evaluate()
        evaluator.accumulate()
    values = evaluator.eval["precision"]
    marked = defaultdict(Counter)
    overlaps = defaultdict(list)
    for row in evaluator.evalImgs:
        if row is None or row["aRng"] != evaluator.params.areaRng[0]:
            continue
        category = row["category_id"]
        marked[category]["reference"] += int(
            np.sum(~np.asarray(row["gtIgnore"], dtype=bool))
        )
        valid = (np.asarray(row["dtScores"]) >= threshold) & ~np.asarray(
            row["dtIgnore"][0], dtype=bool
        )
        match = row["dtMatches"][0]
        marked[category]["tp"] += int(np.sum(valid & (match > 0)))
        marked[category]["fp"] += int(np.sum(valid & (match == 0)))
        gt_positions = {
            item["id"]: index
            for index, item in enumerate(evaluator._gts[(row["image_id"], category)])
        }
        iou = evaluator.ious[(row["image_id"], category)]
        for index in np.flatnonzero(valid & (match > 0)):
            overlaps[category].append(float(iou[index, gt_positions[match[index]]]))

    def operating(counts, matched):
        tp, fp, reference = counts["tp"], counts["fp"], counts["reference"]
        fn = reference - tp
        return {
            "references": reference,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / reference if reference else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
            "mean_matched_iou": fmean(matched) if matched else None,
        }

    per_class, curves = {}, []
    overall = Counter()
    for position, (category, label) in enumerate(categories.items()):
        precision = values[:, :, position, 0, -1]
        overall.update(marked[category])
        per_class[label] = {
            **operating(marked[category], overlaps[category]),
            "ap50": mean_observed(precision[0]),
            "ap50_95": mean_observed(precision),
        }
        curves.extend(
            (scope, geometry, label, float(recall), None if prec < 0 else float(prec))
            for recall, prec in zip(evaluator.params.recThrs, precision[0], strict=True)
        )
    return {
        **operating(overall, [value for row in overlaps.values() for value in row]),
        "map50": mean_observed(values[0, :, :, 0, -1]),
        "map50_95": mean_observed(values[:, :, :, 0, -1]),
        "classes": per_class,
    }, curves


def evaluate(args):
    import torch
    from ultralytics import settings

    torch.set_num_threads(4)
    settings.update({"weights_dir": str(args.weights.parent.resolve()), "sync": False})
    if args.device != "cpu" and not torch.cuda.is_available():
        raise RuntimeError("CUDA evaluation requested but unavailable")
    if args.private.resolve().is_relative_to(ROOT):
        raise ValueError("Visual examples must remain outside the repository")
    weights = approved_weights(args.weights, args.sha256)
    if args.model == "world" and args.image_size != 640:
        raise ValueError("Use 640 px for the stable YOLO-World baseline")
    if args.model == "world":
        detector = UltralyticsDetector(weights, args.device, threshold=0.001)
    else:
        detector_type = ColCarOnnx if args.model == "colcar" else UltralyticsYolo11Seg
        detector = detector_type(
            weights,
            args.sha256,
            args.device,
            threshold=0.001,
            image_size=args.image_size,
        )
    sam = None
    if args.sam:
        if args.model == "colcar":
            raise ValueError(
                "Evaluate the native ColCar mask with the fixed ONNX export"
            )
        sam = UltralyticsSam(approved_weights(args.sam, args.sam_sha256), args.device)
    manifest = json.loads((args.dataset / "manifest.json").read_text(encoding="utf-8"))
    images_path = args.dataset / "images" / args.split
    paths = sorted(images_path.glob("*.jpg"))[: args.limit or None]
    if not paths or len(paths) != (
        args.limit or manifest["splits"][args.split]["selected"]
    ):
        raise ValueError("Missing converted split or inconsistent sample count")
    selection = sha256("\n".join(sha(path) for path in paths).encode()).hexdigest()
    if (
        not args.limit
        and selection != manifest["splits"][args.split]["selection_sha256"]
    ):
        raise ValueError("Converted images differ from the recorded split")
    protocol = {
        "weights_sha256": sha(weights),
        "operating_confidence": args.operating_confidence,
        "image_size": args.image_size,
        "model": args.model,
        "sam_sha256": sha(args.sam) if args.sam else None,
        "test_selection_sha256": manifest["splits"]["test"]["selection_sha256"],
    }
    if args.split == "test":
        if (
            args.limit
            or not args.frozen_setup
            or len(paths) != 470
            or selection != VEHIDE_TEST_SHA256
        ):
            raise ValueError(
                "Independent test requires a frozen setup and its full split"
            )
        locked = json.loads(args.frozen_setup.read_text(encoding="utf-8"))
        if (
            locked["split"] != "val"
            or locked["photos"] != 128
            or locked["split_selection_sha256"] != VEHIDE_TUNE_SHA256
            or locked["execution_errors"]
            or locked["protocol"] != protocol
        ):
            raise ValueError(
                "Test settings must match a successful run on all 128 tuning photos"
            )
    args.private.mkdir(parents=True, exist_ok=False)
    images, references, predictions, times = [], [], [], []
    examples = []
    errors = Counter()
    unmapped = Counter()
    for identifier, path in enumerate(paths, start=1):
        raster = decode_raster(path.read_bytes(), "image/jpeg")
        width, height = raster.size
        annotation_path = args.dataset / "labels" / args.split / f"{path.stem}.txt"
        shapes = list(reference_regions(annotation_path, width, height))
        images.append({"id": identifier, "width": width, "height": height})
        for row, _ in shapes:
            references.append(
                {**row, "image_id": identifier, "id": len(references) + 1}
            )
        started = perf_counter()
        try:
            items = detector(raster)
            rendered = [
                (item, sam(raster, item.bbox) if sam else item.mask) for item in items
            ]
        except Exception as error:  # noqa: BLE001 - preserve failures as unknown test outcomes
            errors[type(error).__name__] += 1
            continue
        times.append((perf_counter() - started) * 1000)
        for item, mask in rendered:
            if args.model in CLASS_MAPS and item.category not in CLASS_MAPS[args.model]:
                unmapped[item.category] += 1
            predictions.append(
                {**detection_row(item, args.model, mask), "image_id": identifier}
            )
        if identifier <= 6:
            draw = ImageDraw.Draw(raster)
            for row, poly in shapes:
                draw.polygon(
                    list(zip(poly[::2], poly[1::2], strict=True)),
                    outline="#22c55e",
                    width=4,
                )
            high_confidence = [
                item for item in items if item.score >= args.operating_confidence
            ]
            for item in high_confidence:
                draw.rectangle(item.bbox, outline="#f43f5e", width=4)
            raster.thumbnail((1200, 1200))
            raster.save(args.private / f"example-{identifier:02d}.jpg", quality=90)
            examples.append(
                {
                    "ordinal": identifier,
                    "reference_regions": len(shapes),
                    "boxes_over_threshold": len(high_confidence),
                }
            )
        if identifier % 16 == 0 or identifier == len(paths):
            print(
                f"{identifier}/{len(paths)} photos, {len(times)} inferred", flush=True
            )
    if not times:
        raise RuntimeError(f"No real inference completed: {dict(errors)}")
    with (args.private / "predictions-private.json").open(
        "x", encoding="utf-8"
    ) as stream:
        json.dump(
            {"images": images, "references": references, "predictions": predictions},
            stream,
            default=lambda value: value.decode("ascii"),
            allow_nan=False,
        )
    aggregates, curves = {}, []
    categories = (
        {
            key: value
            for key, value in CLASSES.items()
            if value in CLASS_MAPS[args.model].values()
        }
        if args.model in CLASS_MAPS
        else CLASSES
    )
    for geometry in ("bbox", "segm"):
        if geometry == "segm" and args.model == "world" and not sam:
            continue
        for scope, taxonomy in (
            ("class_agnostic", {1: "damage"}),
            ("class_aware", categories),
        ):
            score, pr = evaluate_coco(
                images,
                references,
                predictions,
                taxonomy,
                geometry,
                args.operating_confidence,
                scope,
            )
            aggregates[f"{geometry}_{scope}"] = score
            curves.extend(pr)
    report = {
        "mode": "real",
        "split": args.split,
        "input_kind": "authorized_photo",
        **(
            {"training_overlap": "unknown", "comparison_only": True}
            if args.model == "colcar" and args.split == "test"
            else {}
        ),
        "protocol": protocol,
        "split_selection_sha256": selection,
        "device": args.device,
        "photos": len(paths),
        "completed": len(times),
        "execution_errors": dict(errors),
        "reference_regions": len(references),
        "unmapped_model_categories": dict(unmapped),
        "negative_photos": 0,
        "class_aware_scope": list(categories.values()),
        "metrics": aggregates,
        "latency": {**latency(times), "first_ms": times[0], "warm": latency(times[1:])},
        "examples": examples,
        "operating_confidence": args.operating_confidence,
        "ap_proposal_confidence": 0.001,
        "max_predictions_per_photo": 30,
    }
    json_file(args.output.with_suffix(".json"), report)
    with args.output.with_suffix(".csv").open(
        "x", encoding="utf-8", newline=""
    ) as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ("scope", "geometry", "class", "recall_grid", "precision_at_iou_50")
        )
        writer.writerows(curves)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dataset", "weights", "private", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--model", choices=("world", "colcar", "yolo11"), required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--split", choices=("val", "test"), default="val")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--image-size", type=int, choices=(640, 960), default=640)
    parser.add_argument("--operating-confidence", type=float, default=0.25)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--sam", type=Path)
    parser.add_argument("--sam-sha256")
    parser.add_argument("--frozen-setup", type=Path)
    parser.add_argument("--allow-unknown-training-overlap", action="store_true")
    args = parser.parse_args()
    if args.limit < 0 or not 0.001 <= args.operating_confidence <= 1:
        parser.error("Invalid sample size or operating confidence")
    if args.model == "colcar" and (args.image_size != 640 or args.device != "cpu"):
        parser.error("ColCar uses the fixed 640 px CPU export")
    if (
        args.model == "colcar"
        and args.split == "test"
        and not args.allow_unknown_training_overlap
    ):
        parser.error(
            "ColCar training overlap is unverified. Use the explicit comparison-only override."
        )
    evaluate(args)


if __name__ == "__main__":
    main()
