"""Score separate inference outputs without providing their runner any labels."""

import argparse
import json
import re
from collections import Counter, defaultdict
from math import ceil, isfinite
from pathlib import Path
from statistics import fmean


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _number(value) -> bool:
    return type(value) in {int, float} and isfinite(value) and value >= 0


def _latency(values: list[float]) -> dict:
    values = sorted(values)
    return {
        "n": len(values),
        "mean_ms": fmean(values) if values else None,
        "p95_ms": values[ceil(0.95 * len(values)) - 1] if values else None,
    }


def _read_jsonl(path: Path) -> dict[str, dict]:
    rows = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            if row["case_id"] in rows:
                raise ValueError(f"Duplicated case ID in {path.name}")
            rows[row["case_id"]] = row
    return rows


def _box_iou(expected, observed) -> float | None:
    if (
        not isinstance(observed, (tuple, list))
        or len(observed) != 4
        or not all(_number(value) for value in observed)
    ):
        return None
    ax, ay, bx, by = expected
    cx, cy, dx, dy = observed
    if cx >= dx or cy >= dy:
        return None
    intersection = max(0, min(bx, dx) - max(ax, cx)) * max(0, min(by, dy) - max(ay, cy))
    union = (bx - ax) * (by - ay) + (dx - cx) * (dy - cy) - intersection
    return intersection / union


def _segments(mask: dict) -> list[tuple[int, int]]:
    counts = mask.get("counts")
    width, height = mask.get("width"), mask.get("height")
    if (
        mask.get("encoding") != "rle-row-major"
        or type(width) is not int
        or type(height) is not int
        or min(width, height) <= 0
        or width * height > 12_000_000
        or not isinstance(counts, list)
        or not 2 <= len(counts) <= 200_000
        or any(
            type(item) is not int or item < 0 or (index > 0 and item == 0)
            for index, item in enumerate(counts)
        )
        or sum(counts) != width * height
    ):
        return []
    offsets = []
    position = 0
    for index, count in enumerate(counts):
        if index % 2:
            offsets.append((position, position + count))
        position += count
    return offsets


def _mask_iou(expected: dict, actual) -> float | None:
    if not isinstance(actual, dict) or any(
        expected.get(key) != actual.get(key) for key in ("width", "height")
    ):
        return None
    left, right = _segments(expected), _segments(actual)
    if not left or not right:
        return None
    total = sum(end - start for start, end in left + right)
    i = j = intersection = 0
    while i < len(left) and j < len(right):
        a, b = left[i], right[j]
        intersection += max(0, min(a[1], b[1]) - max(a[0], b[0]))
        if a[1] <= b[1]:
            i += 1
        else:
            j += 1
    return intersection / (total - intersection)


def _match(field: str, expected, actual) -> bool:
    if field == "clause_ids":
        return (
            isinstance(actual, list)
            and all(isinstance(value, str) for value in actual)
            and set(expected) <= set(actual)
        )
    return actual == expected


def _word_errors(reference: str, observed: str) -> tuple[int, int]:
    left = re.findall(r"[^\W_]+", reference.casefold())
    right = re.findall(r"[^\W_]+", observed.casefold())
    previous = list(range(len(right) + 1))
    for index, word in enumerate(left, start=1):
        current = [index]
        for column, candidate in enumerate(right, start=1):
            current.append(
                min(
                    previous[column] + 1,
                    current[-1] + 1,
                    previous[column - 1] + (word != candidate),
                )
            )
        previous = current
    return previous[-1], len(left)


def score(labels: dict[str, dict], predictions: dict[str, dict]) -> dict:
    if predictions.keys() - labels.keys():
        raise ValueError("Predictions include unknown cases")
    unexpected = []
    false_positives, false_negatives = [], []
    missing_results, extraction_errors = [], []
    branch_metrics, modality_metrics = defaultdict(Counter), defaultdict(Counter)
    per_group = defaultdict(
        lambda: {
            "elapsed": [],
            "cost": [],
            "coverage_decision": defaultdict(Counter),
            "route": defaultdict(Counter),
        }
    )
    per_modality = defaultdict(
        lambda: {"elapsed": [], "cost": [], "box_iou": [], "mask_iou": []}
    )
    for case_id, label in labels.items():
        expected = label["decision"]
        prediction = predictions.get(case_id, {})
        result = prediction.get("decision")
        valid_result = (
            isinstance(result, dict) and prediction.get("status") == "completed"
        )
        if not valid_result:
            missing_results.append(
                {"case_id": case_id, "status": prediction.get("status", "not_run")}
            )
        observed = result if valid_result else {}
        mode = prediction.get("mode", "not_run")
        if mode not in {"real", "controlled", "not_run"} or (
            valid_result and mode == "not_run"
        ):
            raise ValueError(f"Missing or invalid inference provenance for {case_id}")
        cache = prediction.get("cached")
        if type(cache) is not bool:
            cache = None
        stats = per_group[(mode, cache)]
        if _number(prediction.get("elapsed_ms")):
            stats["elapsed"].append(prediction["elapsed_ms"])
        if _number(prediction.get("cost_eur")):
            stats["cost"].append(prediction["cost_eur"])
        bucket = branch_metrics[(mode, cache)]
        bucket["n"] += 1
        bucket["decisions_returned"] += valid_result
        for field in ("coverage_decision", "route"):
            value = observed.get(field) or "unavailable"
            stats[field][expected[field]][value] += 1
            bucket[field + "_correct"] += value == expected[field]
        actual_clauses = observed.get("clause_ids")
        clauses_ok = _match("clause_ids", expected["required_clauses"], actual_clauses)
        bucket["minimum_clauses_correct"] += clauses_ok
        if valid_result:
            bucket["human_review"] += observed.get("route") == "human_review"
            bucket["fraud_review"] += observed.get("route") == "fraud_review"
            mismatch = [
                field
                for field in (
                    "coverage_decision",
                    "route",
                    "fraud_risk",
                    "eligible_amount_eur",
                )
                if field in expected
                and observed.get(field, object()) != expected[field]
            ]
            if not clauses_ok:
                mismatch.append("required_clauses")
            if mismatch:
                unexpected.append(
                    {"case_id": case_id, "mode": mode, "fields": mismatch}
                )
            bucket["decisions_exact"] += not mismatch
            actual_suspect = observed.get("fraud_risk") == "high"
            if actual_suspect and not expected["suspect"]:
                false_positives.append(
                    {"case_id": case_id, "mode": mode, "cached": cache}
                )
                bucket["fp"] += 1
            elif expected["suspect"] and not actual_suspect:
                false_negatives.append(
                    {"case_id": case_id, "mode": mode, "cached": cache}
                )
                bucket["fn"] += 1
            elif actual_suspect:
                bucket["tp"] += 1
            else:
                bucket["tn"] += 1
        else:
            bucket["unresolved_suspect"] += expected["suspect"]

        for modality, annotations in label.get("modalities", {}).items():
            view = prediction.get("modalities", {}).get(modality, {})
            key = (modality, mode, cache)
            summary = modality_metrics[key]
            summary["cases"] += 1
            summary["evaluated"] += view.get("status") == "completed"
            if _number(view.get("elapsed_ms")):
                per_modality[key]["elapsed"].append(view["elapsed_ms"])
            if _number(view.get("cost_eur")):
                per_modality[key]["cost"].append(view["cost_eur"])
            for field, reference in annotations.items():
                value = view.get("fields", {}).get(field)
                if field == "transcript":
                    if view.get("status") == "completed" and isinstance(value, str):
                        edits, words = _word_errors(reference, value)
                        summary["transcripts_evaluated"] += 1
                        summary["word_errors"] += edits
                        summary["reference_words"] += words
                    else:
                        extraction_errors.append(
                            {
                                "case_id": case_id,
                                "modality": modality,
                                "field": field,
                                "mode": mode,
                                "cached": cache,
                                "status": view.get("status", "not_run"),
                            }
                        )
                    continue
                summary["fields_expected"] += 1
                passed = False
                if view.get("status") == "completed":
                    if field == "reference_region_xyxy":
                        iou = _box_iou(reference, value)
                        if iou is not None:
                            per_modality[key]["box_iou"].append(iou)
                            passed = iou >= 0.5
                    elif field == "reference_mask_rle":
                        iou = _mask_iou(reference, value)
                        if iou is not None:
                            per_modality[key]["mask_iou"].append(iou)
                            passed = iou >= 0.5
                    else:
                        passed = _match(field, reference, value)
                summary["fields_correct"] += passed
                if not passed:
                    extraction_errors.append(
                        {
                            "case_id": case_id,
                            "modality": modality,
                            "field": field,
                            "mode": mode,
                            "cached": cache,
                            "status": view.get("status", "not_run"),
                        }
                    )

    groups = []
    for (mode, cached), bucket in branch_metrics.items():
        measurements = per_group[(mode, cached)]
        costs = measurements["cost"]
        n = bucket["n"]
        tp, fp, fn = bucket["tp"], bucket["fp"], bucket["fn"]
        groups.append(
            {
                "mode": mode,
                "cached": cached,
                "n": n,
                "decisions_returned": bucket["decisions_returned"],
                "coverage_accuracy": _ratio(bucket["coverage_decision_correct"], n),
                "route_accuracy": _ratio(bucket["route_correct"], n),
                "coverage_confusion_matrix": dict(measurements["coverage_decision"]),
                "route_confusion_matrix": dict(measurements["route"]),
                "minimum_clause_recall": _ratio(bucket["minimum_clauses_correct"], n),
                "decisions_exact": bucket["decisions_exact"],
                "human_review_rate": _ratio(
                    bucket["human_review"], bucket["decisions_returned"]
                ),
                "fraud_review_rate": _ratio(
                    bucket["fraud_review"], bucket["decisions_returned"]
                ),
                "suspect_precision": _ratio(tp, tp + fp),
                "suspect_recall": _ratio(tp, tp + fn),
                "suspect_f1": _ratio(2 * tp, 2 * tp + fp + fn),
                "suspect_tp": tp,
                "suspect_tn": bucket["tn"],
                "suspect_fp": fp,
                "suspect_fn": fn,
                "unresolved_suspect": bucket["unresolved_suspect"],
                "latency": _latency(measurements["elapsed"]),
                "cost_eur": {
                    "n_known": len(costs),
                    "n_unknown": n - len(costs),
                    "mean_known": fmean(costs) if costs else None,
                },
            }
        )

    modalities = []
    for (modality, mode, cached), stats in modality_metrics.items():
        measurements = per_modality[(modality, mode, cached)]
        costs = measurements["cost"]
        row = {
            "modality": modality,
            "mode": mode,
            "cached": cached,
            **stats,
            "field_accuracy": _ratio(stats["fields_correct"], stats["fields_expected"]),
            "word_error_rate": _ratio(stats["word_errors"], stats["reference_words"]),
            "latency": _latency(measurements["elapsed"]),
            "cost_eur": {
                "n_known": len(costs),
                "mean_known": fmean(costs) if costs else None,
            },
        }
        for metric in ("box_iou", "mask_iou"):
            values = measurements[metric]
            if values:
                row[metric] = {"n": len(values), "mean": fmean(values)}
        modalities.append(row)
    return {
        "schema_version": "vericlaim-holdout-1",
        "evaluation_cases": len(labels),
        "groups": groups,
        "modalities": modalities,
        "untested_modalities": sorted(
            {"authorized_photo", "synthetic_audio"}
            - {
                modality
                for (modality, mode, _), stats in modality_metrics.items()
                if mode == "real" and stats["evaluated"]
            }
        ),
        "unavailable_cases": missing_results,
        "decision_mismatches": unexpected,
        "extraction_errors": extraction_errors,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    label_inputs = parser.add_mutually_exclusive_group(required=True)
    label_inputs.add_argument("--labels", type=Path)
    label_inputs.add_argument(
        "--official-labels",
        type=Path,
        help="Reference labels for the four starter cases",
    )
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.official_labels:
        with args.official_labels.open(encoding="utf-8") as stream:
            official = json.load(stream)
        labels = {
            row["claim_id"]: {
                "decision": {
                    **row,
                    "required_clauses": row["required_citations"],
                    "suspect": row["route"] == "fraud_review",
                }
            }
            for row in official
        }
        if len(labels) != 4:
            parser.error("Quatre labels officiels distincts sont requis")
    else:
        labels = _read_jsonl(args.labels)
    predictions = _read_jsonl(args.predictions)
    if not any(
        row.get("status") in {"completed", "failed", "partial"}
        and row.get("mode") in {"real", "controlled"}
        for row in predictions.values()
    ):
        parser.error("Aucune exécution à publier")
    result = score(labels, predictions)
    with args.output.open("x", encoding="utf-8") as target:
        json.dump(result, target, ensure_ascii=False, indent=2, allow_nan=False)
        target.write("\n")


if __name__ == "__main__":
    main()
