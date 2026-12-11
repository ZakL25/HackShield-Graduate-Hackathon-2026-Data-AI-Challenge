"""Score sealed predictions and publish aggregates without case identifiers."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from backend.claimlens.schemas import BenchmarkResults
from backend.evaluation.run_frozen_holdout import BASELINE, EXPECTED_ROWS, file_hash
from backend.evaluation.vericlaim_metrics import _latency, _read_jsonl, score


def latency(values):
    return {**_latency(values), "median_ms": median(values) if values else None}


def counts(rows, *fields):
    categories = Counter(tuple(row[key] for key in fields) for row in rows)
    return [
        {**dict(zip(fields, category, strict=True)), "count": count}
        for category, count in sorted(categories.items(), key=lambda pair: str(pair[0]))
    ]


def group_details(group, labels, predictions):
    rows = [
        row
        for row in predictions.values()
        if (row["mode"], row["cached"]) == (group["mode"], group["cached"])
    ]
    times = [row["elapsed_ms"] for row in rows]
    risk = defaultdict(Counter)
    stage_times = defaultdict(list)
    critical = Counter()
    for case_id, label in labels.items():
        row = predictions.get(case_id, {"mode": "not_run", "cached": None})
        if (row["mode"], row["cached"]) != (group["mode"], group["cached"]):
            continue
        expected, actual = label["decision"], row.get("decision", {})
        if "fraud_risk" in expected:
            risk[expected["fraud_risk"]][actual.get("fraud_risk", "unavailable")] += 1
        for name, duration in row.get("stage_elapsed_ms", {}).items():
            if duration > 0:
                stage_times[name].append(duration)
        if not actual:
            continue
        if actual["route"] == "automatic" and expected["route"] != "automatic":
            critical["automatic_when_review_required"] += 1
        if (
            actual["coverage_decision"] == "covered"
            and expected["coverage_decision"] == "not_covered"
        ):
            critical["coverage_granted_on_excluded_claim"] += 1
        if (
            actual["coverage_decision"] == "not_covered"
            and expected["coverage_decision"] == "covered"
        ):
            critical["coverage_denied_on_covered_claim"] += 1
        if actual["route"] == "automatic" and expected["suspect"]:
            critical["suspect_routed_automatically"] += 1
    risk_n = sum(sum(row.values()) for row in risk.values())
    reviewed = ("human_review_rate", "fraud_review_rate")
    return {
        "latency": latency(times),
        "first_case_ms": times[0] if times else None,
        "after_first_case_latency": latency(times[1:]),
        "stage_latency": {
            key: {
                **latency(values),
                "first_ms": values[0],
                "after_first": latency(values[1:]),
            }
            for key, values in stage_times.items()
        },
        "fraud_risk_confusion_matrix": dict(risk),
        "fraud_risk_n": risk_n,
        "fraud_risk_accuracy": sum(row[expected] for expected, row in risk.items())
        / risk_n
        if risk_n
        else None,
        "decision_accuracy": group["decisions_exact"] / group["n"],
        "review_rate": sum(group[key] for key in reviewed)
        if group["decisions_returned"]
        else None,
        "critical_errors": dict(critical),
        "suspect_confusion_matrix": {
            "suspect": {
                "suspect": group["suspect_tp"],
                "other": group["suspect_fn"],
                "unavailable": group["unresolved_suspect"],
            },
            "other": {
                "suspect": group["suspect_fp"],
                "other": group["suspect_tn"],
                "unavailable": group["n"]
                - group["decisions_returned"]
                - group["unresolved_suspect"],
            },
        },
        "failure_types": counts(
            [row for row in rows if "error_type" in row], "error_type"
        ),
    }


def summarize(labels, predictions):
    report = score(labels, predictions)
    for group in report["groups"]:
        group.update(group_details(group, labels, predictions))
    report["decision_mismatches"] = counts(
        [
            {"mode": row["mode"], "field": field}
            for row in report["decision_mismatches"]
            for field in row["fields"]
        ],
        "mode",
        "field",
    )
    report["extraction_errors"] = counts(
        report["extraction_errors"], "modality", "field", "mode", "cached", "status"
    )
    report["unavailable_cases"] = counts(report["unavailable_cases"], "status")
    for key in ("false_positives", "false_negatives"):
        report[key] = counts(report[key], "mode", "cached")
    report["untested_modalities"] = sorted(
        set(report["untested_modalities"])
        | {row["modality"] for row in report["modalities"] if not row["evaluated"]}
    )
    return BenchmarkResults.model_validate(report).model_dump(mode="json")


def json_file(path, payload):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def csv_file(path, fields, rows):
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields)
        writer.writerows(rows)


def publish(run, labels_path, output):
    freeze_path, predictions_path = run / "freeze.json", run / "predictions.jsonl"
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    receipt = json.loads((run / "receipt.json").read_text(encoding="utf-8"))
    if (
        receipt["freeze_sha256"] != file_hash(freeze_path)
        or receipt["predictions_sha256"] != file_hash(predictions_path)
        or freeze["engine_commit"] != BASELINE
        or freeze["cases_expected"] != EXPECTED_ROWS
    ):
        raise ValueError("Prediction receipt or frozen baseline invalid")
    predictions = _read_jsonl(predictions_path)
    completed = sum(row["status"] == "completed" for row in predictions.values())
    if (
        not completed
        or len(predictions) != receipt["processed"]
        or completed != receipt["completed"]
    ):
        raise ValueError("Invalid or empty inference run")
    labels = _read_jsonl(labels_path)
    if len(labels) != EXPECTED_ROWS:
        raise ValueError("Unexpected reserved corpus size")
    report = summarize(labels, predictions)
    json_file(output / "metrics.json", report)
    json_file(
        output / "holdout-protocol.json",
        {
            **freeze,
            "cases_processed": len(predictions),
            "cases_completed": completed,
            "freeze_receipt": receipt,
        },
    )
    metric_rows, confusion_rows = [], []
    for group in report["groups"]:
        for name, value in group.items():
            if name.endswith("_confusion_matrix"):
                confusion_rows.extend(
                    (group["mode"], name, a, b, n)
                    for a, row in value.items()
                    for b, n in row.items()
                )
            elif type(value) in {int, float} or value is None:
                metric_rows.append(("decision", group["mode"], name, value))
        metric_rows.extend(
            ("end_to_end", group["mode"], key, value)
            for key, value in group["latency"].items()
        )
    for row in report["modalities"]:
        metric_rows.extend(
            (row["modality"], row["mode"], key, value)
            for key, value in row.items()
            if type(value) in {int, float} or value is None
        )
    csv_file(
        output / "holdout-metrics.csv",
        ("scope", "mode", "metric", "value"),
        metric_rows,
    )
    csv_file(
        output / "holdout-confusion.csv",
        ("mode", "matrix", "reference", "observed", "count"),
        confusion_rows,
    )
    print(f"Published aggregates for {completed}/{len(labels)} completed cases")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "labels", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    publish(args.run, args.labels, args.output)


if __name__ == "__main__":
    main()
