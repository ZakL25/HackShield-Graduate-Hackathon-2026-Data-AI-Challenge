"""Compare the real VLM with and without YOLO11 guidance on unused development photos."""

import argparse
import json
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from backend.claimlens.config import Settings, load_config
from backend.claimlens.extensions.vision import VEHIDE_DAMAGE_CLASSES, _iou
from backend.claimlens.ingest import build_document
from backend.claimlens.raster import decode_raster
from backend.claimlens.vision import Vision, _NoRedirect
from backend.evaluation.publish_holdout import json_file, latency
from backend.evaluation.train_vehide import approved_weights, sha


def corroborated(context, labels, image_size):
    bbox = context.get("bbox_xyxy_px")
    category = context.get("category")
    if not bbox or category not in VEHIDE_DAMAGE_CLASSES:
        return False
    for line in labels.splitlines():
        kind, *values = line.split()
        if VEHIDE_DAMAGE_CLASSES[int(kind)] != category:
            continue
        xs = [float(x) * image_size[0] for x in values[::2]]
        ys = [float(y) * image_size[1] for y in values[1::2]]
        if _iou(bbox, (min(xs), min(ys), max(xs), max(ys))) >= 0.5:
            return True
    return False


def compare(args):
    import torch

    torch.set_num_threads(4)
    approved_weights(args.weights, args.digest)
    manifest = json.loads((args.dataset / "manifest.json").read_text())
    if manifest["materialized_test"] or manifest["splits"]["val"]["selected"] != 160:
        raise ValueError("Use the 160-photo development view without the reserved test")
    paths = sorted((args.dataset / "images/val").glob("*.jpg"))
    hashes = [sha(path) for path in paths]

    def selection(items):
        return sha256("\n".join(items).encode()).hexdigest()

    if (
        selection(hashes) != manifest["splits"]["val"]["selection_sha256"]
        or selection(hashes[:128])
        != "4168a5a2e080bac1efef51d8e69563b001c4d1c8e6cd89c3b6c5c514e9601c4d"
    ):
        raise ValueError("Development partitions differ from the frozen order")
    settings = Settings(
        args.dataset,
        (),
        "offline-vision-evaluation",
        vision_url=f"http://127.0.0.1:{args.port}/v1/chat/completions",
        vision_model=args.model,
        vision_regions=True,
        yolo11_weights=str(args.weights),
        yolo11_sha256=args.digest,
        yolo11_confidence=args.confidence,
    )
    config = load_config().model_copy(update={"vision_timeout_seconds": args.timeout})
    plain = Vision(settings, config)
    guided = Vision(replace(settings, vision_guided=True), config)
    guided.detector = plain.detector
    transport = build_opener(ProxyHandler({}), _NoRedirect()).open
    plain.vlm._transport = guided.vlm._transport = transport
    scanned = selected = 0
    modes = {"vlm_only": plain, "yolo_guided": guided}
    counts = {mode: Counter() for mode in modes}
    times = {mode: [] for mode in modes}
    detector = plain.detector
    plain.detector = None
    for path in paths[128:]:
        scanned += 1
        raw = path.read_bytes()
        image = decode_raster(raw, "image/jpeg")
        detections = detector(image)
        if not any(item.mask for item in detections[:2]):
            continue
        selected += 1
        labels = (args.dataset / "labels/val" / f"{path.stem}.txt").read_text()
        doc = build_document("development.jpg", raw, config)
        order = tuple(modes) if selected % 2 else tuple(reversed(modes))
        for mode in order:
            result = modes[mode].inspect(doc, bypass_cache=True)
            stage = next(item for item in result.stages if item.name == "vlm_context")
            times[mode].append(stage.elapsed_ms)
            counts[mode][stage.status] += 1
            for item in result.evidence:
                context = item.attributes
                if context.get("kind") != "visual_context":
                    continue
                counts[mode]["with_context"] += 1
                counts[mode]["reference_category_and_iou50"] += corroborated(
                    context, labels, image.size
                )
            print(f"Paire {selected} {mode} {stage.status}", flush=True)
        if selected == 2:
            break
    return {
        "mode": "real",
        "scope": "development_photos_outside_training_and_pilot_tuning",
        "selection": "first_two_with_predicted_masks_after_tune_prefix",
        "candidate_confidence": args.confidence,
        "timeout_seconds": args.timeout,
        "checkpoint_sha256": args.digest,
        "vlm_model": args.model,
        "photos_screened": scanned,
        "paired_photos": selected,
        "physical_zone_accuracy_measured": False,
        "external_api_cost_eur": 0,
        "arms": {
            mode: {
                **dict.fromkeys(
                    (
                        "completed",
                        "unavailable",
                        "failed",
                        "with_context",
                        "reference_category_and_iou50",
                    ),
                    0,
                ),
                **counts[mode],
                "latency": latency(times[mode]),
            }
            for mode in modes
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dataset", "weights", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--timeout", type=int, default=110)
    parser.add_argument("--confidence", type=float, default=0.1)
    args = parser.parse_args()
    json_file(args.output, compare(args))


if __name__ == "__main__":
    main()
