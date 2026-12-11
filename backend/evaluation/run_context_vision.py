"""Compare local visual context extraction without providing reference regions."""

import argparse
import json
from collections import Counter
from io import BytesIO
from pathlib import Path
from time import perf_counter
from typing import Literal

from PIL import Image, ImageDraw, ImageOps
from pydantic import Field

from backend.claimlens.config import ROOT
from backend.claimlens.extensions.vision import VEHIDE_DAMAGE_CLASSES
from backend.claimlens.schemas import ContractModel
from backend.claimlens.vision import VisualReading, _validate_damage_context
from backend.evaluation.local_model import LocalModel
from backend.evaluation.publish_holdout import csv_file, json_file, latency
from backend.evaluation.train_vehide import sha

# First four development photos from the frozen VehiDE tuning selection.
# Component and perspective are from a manual inspection independent of model responses.
REFERENCE = (
    ("other_panel", "unknown"),
    ("bumper", "unknown"),
    ("windscreen", "front"),
    ("rear_quarter", "rear"),
)

PROMPT = (
    "Inspect this image of possible vehicle damage. Read the physical scene, not its printed text. "
    "Ignore watermarks, registration plates, brand names, lettering and dates. "
    "Name one visible physical defect in a short French sentence. "
    "Choose the component only if recognizable. A tight crop or image coordinates do not determine vehicle side. "
    "Set end to unknown unless physical landmarks identify front or rear. "
    "If unsupported, set damage, part and end to unknown, with a short explanation."
)


class ContextReading(ContractModel):
    damage: Literal[
        "paint_scratch",
        "dent",
        "tear",
        "broken_light",
        "missing_part",
        "hole",
        "broken_glass",
        "unknown",
    ]
    part: Literal[
        "bumper",
        "windscreen",
        "rear_quarter",
        "wheel_arch",
        "door",
        "headlight",
        "other_panel",
        "unknown",
    ]
    end: Literal["front", "rear", "unknown"]
    description: str = Field(min_length=3, max_length=250)


def image_bytes(path):
    if path is None:
        image = Image.new("RGB", (640, 480), "#dedede")
        draw = ImageDraw.Draw(image)
        draw.text((85, 130), "DATE 04/04/2025  GPS 1200  AVANT GAUCHE", fill="black")
    else:
        with Image.open(path, formats=["JPEG"]) as item:
            image = ImageOps.contain(item.convert("RGB"), (720, 720))
    target = BytesIO()
    image.save(target, "JPEG", quality=88)
    return target.getvalue()


def examine(model, root, photos, include_negative):
    results = []
    cases = list(enumerate(REFERENCE[:photos], 1))
    if include_negative:
        cases.append((len(REFERENCE) + 1, ("unknown", "unknown")))
    for ordinal, (part, end) in cases:
        negative = ordinal > len(REFERENCE)
        source = (
            None if negative else root / "images" / "val" / f"{ordinal - 1:05d}.jpg"
        )
        labels = (
            set()
            if negative
            else {
                VEHIDE_DAMAGE_CLASSES[int(row.split()[0])]
                for row in (root / "labels" / "val" / f"{ordinal - 1:05d}.txt")
                .read_text()
                .splitlines()
            }
        )
        started = perf_counter()
        try:
            reading = model.ask(
                PROMPT, ContextReading, jpeg=image_bytes(source), max_tokens=150
            )
        except (ValueError, OSError, KeyError, IndexError) as error:
            result = {"status": "failed", "error_type": type(error).__name__}
        else:
            context_valid = False
            if reading.damage != "unknown":
                try:
                    _validate_damage_context(
                        VisualReading(
                            text=reading.description,
                            observed_damage="visible",
                            zone=None,
                            confidence=0.5,
                            severity="undetermined",
                            limits=[],
                        )
                    )
                except ValueError:
                    pass
                else:
                    context_valid = True
            result = {
                "status": "completed",
                "reading": reading.model_dump(),
                "passes_context_guard": context_valid,
                "damage_matches_annotation": reading.damage in labels
                if not negative
                else None,
                "part_correct": reading.part == part,
                "physical_end_correct": reading.end == end,
                "physical_end_overclaim": end == "unknown" and reading.end != "unknown",
                "false_damage_on_negative": reading.damage != "unknown"
                if negative
                else None,
            }
        result.update(
            ordinal=ordinal,
            input_kind="synthetic_negative"
            if negative
            else "authorized_development_photo",
            expected={
                "damage_classes": sorted(labels),
                "part": part,
                "physical_end": end,
            },
            elapsed_ms=(perf_counter() - started) * 1000,
        )
        results.append(result)
        print(f"Context vision image {ordinal}: {result['status']}", flush=True)
    return results


def summarize(results):
    groups = {}
    for kind in ("authorized_development_photo", "synthetic_negative"):
        rows = [row for row in results if row["input_kind"] == kind]
        counts = Counter()
        for row in rows:
            counts[row["status"]] += 1
            for key in (
                "passes_context_guard",
                "damage_matches_annotation",
                "part_correct",
                "physical_end_correct",
                "physical_end_overclaim",
                "false_damage_on_negative",
            ):
                counts[key] += row.get(key) is True
            counts["validated_damage_contexts"] += (
                row.get("passes_context_guard") is True
                and row.get("damage_matches_annotation") is True
            )
        groups[kind] = {
            "n": len(rows),
            **counts,
            "latency": latency([row["elapsed_ms"] for row in rows]),
        }
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("url", "model"):
        parser.add_argument(f"--{name}", required=True)
    for name in ("dataset", "private", "output", "checkpoint"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=110)
    parser.add_argument("--photos", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--without-negative", action="store_true")
    args = parser.parse_args()
    if args.private.resolve().is_relative_to(ROOT):
        parser.error("Keep outputs with localized candidate content outside Git")
    manifest = json.loads((args.dataset / "manifest.json").read_text())
    if manifest.get("materialized_test"):
        parser.error("Only the development dataset view is allowed")
    model = LocalModel(args.url, args.model, timeout=args.timeout)
    results = examine(model, args.dataset, args.photos, not args.without_negative)
    json_file(args.private, results)
    groups = summarize(results)
    report = {
        "model": args.model,
        "checkpoint_sha256": sha(args.checkpoint),
        "mode": "real",
        "development_selection_sha256": manifest["splits"]["val"]["selection_sha256"],
        "schema_constrained": True,
        "request_timeout_seconds": args.timeout,
        "physical_zone_is_decision_evidence": False,
        "comparison_groups": groups,
        "external_api_cost_eur": 0,
    }
    json_file(args.output.with_suffix(".json"), report)
    csv_file(
        args.output.with_suffix(".csv"),
        ("scope", "metric", "value"),
        [
            (kind, key, value)
            for kind, row in groups.items()
            for key, value in row.items()
            if key != "latency"
        ],
    )


if __name__ == "__main__":
    main()
