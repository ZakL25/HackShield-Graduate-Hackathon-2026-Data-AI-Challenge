"""Evaluate local VLM observations and production fusion on VehiDE photos."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit
from urllib.request import Request
from zipfile import ZipFile

from backend.claimlens.config import ROOT, Settings, load_config
from backend.claimlens.ingest import build_document
from backend.claimlens.vision import Vision, VisualReading
from backend.evaluation.publish_holdout import csv_file, json_file
from backend.evaluation.run_frozen_holdout import file_hash
from backend.evaluation.run_vehide import timed


def constrained_response(transport):
    """Request the provider's native JSON schema mode, without changing the prompt."""

    def connect(request, timeout):
        payload = json.loads(request.data)
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "VisualReading",
                "strict": True,
                "schema": VisualReading.model_json_schema(),
            },
        }
        return transport(
            Request(
                request.full_url,
                data=json.dumps(payload).encode(),
                headers=dict(request.header_items()),
            ),
            timeout=timeout,
        )

    return connect


def evaluate(args):
    import torch
    from ultralytics import settings as ultralytics

    private = args.private.resolve(strict=True)
    if private.is_relative_to(ROOT):
        raise ValueError("Photo-level results must be outside Git")
    torch.set_num_threads(4)
    ultralytics.update({"weights_dir": str(args.weights.resolve()), "sync": False})
    config = load_config().model_copy(update={"vision_timeout_seconds": 90})
    vision = Vision(
        Settings(
            private,
            (),
            "offline-evaluation",
            vision_url=args.url,
            vision_model=args.model,
            yolo_weights=str(args.weights / "yolov8s-worldv2.pt"),
            sam_weights=str(args.weights / "sam_b.pt"),
        ),
        config,
    )
    if args.schema_response:
        vision.vlm._transport = constrained_response(vision.vlm._transport)
    source_results = json.loads((private / "vision-observations.json").read_bytes())
    observations, samples, times = [], [], []
    stages = Counter()
    with ZipFile(args.archive) as archive:
        for index, row in enumerate(source_results[: args.count], 1):
            data = archive.read(f"validation/validation/{row['file']}")
            doc = build_document("validation.jpg", data, config)
            if doc.document.sha256 != row["sha256"]:
                raise ValueError("Vision and VLM photo sets differ")
            started = perf_counter()
            result = vision.inspect(doc, bypass_cache=True)
            elapsed = (perf_counter() - started) * 1000
            photo_stages = [item.model_dump(mode="json") for item in result.stages]
            evidence = [item.model_dump(mode="json") for item in result.evidence]
            types = Counter(item["attributes"]["kind"] for item in evidence)
            view = next(item for item in photo_stages if item["name"] == "vlm_context")
            times.append(view["elapsed_ms"])
            for item in photo_stages:
                stages[f"{item['name']}:{item['status']}"] += 1
            contexts = [
                item["attributes"]
                for item in evidence
                if item["attributes"]["kind"] == "visual_context"
            ]
            samples.append(
                {
                    "ordinal": index,
                    "reference_regions": len(row["references"]),
                    "yolo_boxes": types["damage_candidate"],
                    "sam_masks": types["damage_mask"],
                    "vlm_stage_status": view["status"],
                    "vlm_stage_reason": view.get("message") or view.get("reason"),
                    "vlm_contexts": len(contexts),
                    "visible_readings": sum(
                        item["category"] == "visible" for item in contexts
                    ),
                    "vlm_severity": [item["severity"] for item in contexts],
                    "region_link_count": sum(
                        len(item["related_detection_ids"]) for item in contexts
                    ),
                    "vlm_elapsed_ms": view["elapsed_ms"],
                    "fusion_elapsed_ms": elapsed,
                }
            )
            observations.append(
                {
                    "source_sha256": row["sha256"],
                    "stages": photo_stages,
                    "evidence": evidence,
                }
            )
            print(
                f"VLM and fusion {index}: {view['status']}, {len(contexts)} observations",
                flush=True,
            )
    json_file(private / f"{args.name}-observations.json", observations)
    report = {
        "mode": "real",
        "cached": False,
        "input_kind": "authorized_photo",
        "dataset_version": 1,
        "split": "validation",
        "sample_size": len(samples),
        "model": args.model,
        "runtime": args.runtime,
        "weights_sha256": {path.name: file_hash(path) for path in args.model_files},
        "chat_template_sha256": file_hash(args.template) if args.template else None,
        "prompt_version": config.vision_prompt_version,
        "cold_server_ready_ms": args.cold_ready_ms,
        "schema_response_requested": args.schema_response,
        "execution_stages": dict(stages),
        "vlm_latency": timed(times),
        "fusion_latency": timed([row["fusion_elapsed_ms"] for row in samples]),
        "external_api_cost_eur": 0.0,
        "local_compute_cost_eur": None,
        "samples": samples,
    }
    json_file(args.output / f"{args.name}.json", report)
    csv_file(
        args.output / f"{args.name}.csv",
        (
            "ordinal",
            "reference_regions",
            "yolo_boxes",
            "sam_masks",
            "vlm_stage_status",
            "vlm_contexts",
            "visible_readings",
            "region_link_count",
            "vlm_elapsed_ms",
            "fusion_elapsed_ms",
        ),
        [
            (
                row["ordinal"],
                row["reference_regions"],
                row["yolo_boxes"],
                row["sam_masks"],
                row["vlm_stage_status"],
                row["vlm_contexts"],
                row["visible_readings"],
                row["region_link_count"],
                row["vlm_elapsed_ms"],
                row["fusion_elapsed_ms"],
            )
            for row in samples
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "private", "output", "weights"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("url", "model", "runtime"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--model-files", nargs=2, type=Path, required=True)
    parser.add_argument("--template", type=Path)
    parser.add_argument("--name", default="vlm-fusion")
    parser.add_argument("--cold-ready-ms", type=int, required=True)
    parser.add_argument("--count", type=int, default=3)
    parser.add_argument("--schema-response", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9-]+", args.name):
        parser.error("Use a lowercase output name without path separators")
    if args.count < 1 or urlsplit(args.url).hostname not in {
        "127.0.0.1",
        "localhost",
        "::1",
    }:
        parser.error("Provide a positive count and a loopback VLM URL")
    evaluate(args)


if __name__ == "__main__":
    main()
