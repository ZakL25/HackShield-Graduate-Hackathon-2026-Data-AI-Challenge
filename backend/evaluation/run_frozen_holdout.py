"""Run the pinned ClaimLens pipeline in a process that receives inputs only."""

import argparse
import json
import platform
import re
import subprocess
from collections import defaultdict
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from backend.claimlens.config import ROOT, Settings, load_config
from backend.claimlens.history import digest_json
from backend.claimlens.ingest import ClaimBundle, StoredInput, build_document
from backend.claimlens.pipeline import Pipeline
from backend.claimlens.schemas import ClaimInput, Policy

BASELINE = "87e8ab0fec063279cceecce4ef9ab613a3c9a7ad"
EXPECTED_ROWS = 200
_ENGINE_PATHS = (
    "backend/claimlens",
    "backend/config.yaml",
    "contracts",
    "data/synthetic-dataset",
)
_ASSET_NAMES = {
    "damage.svg": "svg_illustration",
    "quote.pdf": "scanned_pdf",
    "quote.txt": "text_quote",
    "declaration.wav": "synthetic_audio",
}


def file_hash(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_engine():
    subprocess.run(
        ["git", "diff", "--quiet", BASELINE, "--", *_ENGINE_PATHS], cwd=ROOT, check=True
    )
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "--", *_ENGINE_PATHS],
        cwd=ROOT,
    )
    if untracked:
        raise ValueError("Untracked engine files prevent verifying the baseline")


def bundle_from_input(row, root, config):
    identifier = row["case_id"]
    if not re.fullmatch(r"CLM-HO-[0-9a-f]{24}", identifier):
        raise ValueError("Unexpected holdout identifier")
    raw, event = row["policy"], row["incident"]
    claim = ClaimInput.model_validate(
        {
            "claim_id": identifier,
            "policy_id": raw["id"],
            "estimated_amount_eur": event["declared_amount_eur"],
            "incident": {
                "type": {
                    "collision": "collision",
                    "mechanical_breakdown": "mechanical_failure",
                }[event["kind"]],
                "date": event["date"],
                "description": event["description"],
                "damage_zone": event["damage_zone"],
            },
        }
    )
    policy = Policy.model_validate(
        {
            "policy_id": raw["id"],
            "product": "synthetic_holdout",
            "effective_from": raw["effective_date"],
            "effective_to": raw["expiration_date"],
            "coverage": [raw["coverage"]],
            "deductible_eur": raw["deductible_eur"],
        }
    )
    documents = [
        build_document(
            "claim.json", claim.model_dump_json().encode(), config, declaration=True
        )
    ]
    assets = {item["name"]: item["modality"] for item in row["documents"]}
    if len(assets) != len(row["documents"]):
        raise ValueError("Duplicate input attachment")
    for name, modality in assets.items():
        if _ASSET_NAMES.get(name) != modality:
            raise ValueError("Unexpected input attachment")
        source = (root / identifier / name).resolve(strict=True)
        if not source.is_relative_to(root) or not source.is_file():
            raise ValueError("Attachment outside the input directory")
        # The SVG allowlist is used for validation only. Its origin remains generated,
        # so the production engine never applies official-image annotations to it.
        item = build_document(
            name, source.read_bytes(), config, official=name.endswith(".svg")
        )
        documents.append(
            StoredInput(
                item.document.model_copy(update={"origin": "generated"}), item.content
            )
        )
    return ClaimBundle(claim, policy, tuple(documents)), assets


def measurements(analysis, assets):
    report = analysis.extensions
    observations = [item.attributes for item in analysis.assessment.store.evidences]
    durations = defaultdict(float)
    stages = {}
    for item in report.stages:
        durations[item.name] += item.elapsed_ms
        stages[item.name] = item.status
    facts = {item["kind"]: item.get("value") for item in observations if "kind" in item}
    views = {
        "form": {
            "status": "completed",
            "fields": {
                "incident_date": facts.get("incident_date"),
                "declared_amount_eur": facts.get("declared_amount"),
            },
        },
        "contract": {
            "status": "completed",
            "elapsed_ms": durations["contract_retrieval"],
            "fields": {"clause_ids": analysis.decision.clause_ids},
        },
    }
    for modality, stage in (("text_quote", "quote_text"), ("scanned_pdf", "pdf")):
        if modality in assets.values():
            views[modality] = {
                "status": stages.get(stage, "not_run"),
                "elapsed_ms": durations[stage],
                "fields": {
                    "quote_date": facts.get("quote_date"),
                    "quote_amount_eur": facts.get("quote_amount"),
                },
            }
    if "synthetic_audio" in assets.values():
        candidates = defaultdict(set)
        for item in observations:
            if item.get("kind") == "audio_fact_unverified":
                candidates[item["field"]].add(item["value_candidate"])
        fields = {
            key: next(iter(values))
            for key, values in candidates.items()
            if len(values) == 1
        }
        if report.audio:
            fields["transcript"] = " ".join(
                segment.text for segment in report.audio[0].segments
            )
        views["synthetic_audio"] = {
            "status": "completed" if report.audio else stages.get("whisper", "not_run"),
            "elapsed_ms": durations["whisper"],
            "fields": fields,
        }
    if "svg_illustration" in assets.values():
        views["svg_illustration"] = {"status": "not_run", "fields": {}}
    return views, durations


def execute(inputs, output, tessdata, whisper, expected_cases):
    verify_engine()
    inputs = inputs.resolve(strict=True)
    output = output.resolve()
    if output.is_relative_to(ROOT) or output.is_relative_to(inputs):
        raise ValueError(
            "Private predictions must stay outside the repository and the input directory"
        )
    manifest = inputs / "cases.jsonl"
    rows = [
        json.loads(line)
        for line in manifest.read_text(encoding="utf-8").splitlines()
        if line
    ]
    if (
        len(rows) != expected_cases
        or len({row["case_id"] for row in rows}) != expected_cases
    ):
        raise ValueError("Unexpected input manifest size or duplicate IDs")
    config = load_config()
    for language in ("eng", "fra"):
        if not (tessdata / f"{language}.traineddata").is_file():
            raise ValueError("Missing local Tesseract language data")
    for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
        if not (whisper / name).is_file():
            raise ValueError("Missing local Whisper checkpoint file")
    settings = Settings(
        state_dir=output,
        allowed_origins=(),
        review_actor="offline-evaluation",
        tesseract_dir=str(tessdata),
        whisper_model=str(whisper),
    )
    started = perf_counter()
    pipeline = Pipeline(settings, config=config)
    pipeline_init_ms = (perf_counter() - started) * 1000
    output.mkdir(parents=True, exist_ok=False)
    freeze = {
        "engine_commit": BASELINE,
        "config_sha256": file_hash(ROOT / "backend/config.yaml"),
        "rules_sha256": digest_json(config.rules.model_dump(mode="json")),
        "openapi_sha256": file_hash(ROOT / "contracts/claimlens-openapi.json"),
        "runner_sha256": file_hash(Path(__file__)),
        "input_index_sha256": file_hash(manifest),
        "cases_expected": expected_cases,
        "rules": config.rules.model_dump(mode="json"),
        "device": "cpu",
        "python": platform.python_version(),
        "pipeline_init_ms": pipeline_init_ms,
        "models": {
            "contract": "BM25 exhaustive",
            "whisper": "Systran/faster-whisper-tiny CPU int8",
            "ocr": "Tesseract fra+eng",
            "vision": "disabled, reserved SVG annotations not used",
        },
        "dependency_versions": {
            name: version(name)
            for name in (
                "pydantic",
                "faster-whisper",
                "ctranslate2",
                "tesserocr",
                "pypdf",
                "pypdfium2",
                "Pillow",
            )
        },
        "tesseract_language_sha256": {
            name: file_hash(tessdata / f"{name}.traineddata") for name in ("eng", "fra")
        },
        "whisper_files_sha256": {
            name: file_hash(whisper / name)
            for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")
        },
        "cost_eur": None,
    }
    (output / "freeze.json").write_text(
        json.dumps(freeze, indent=2) + "\n", encoding="utf-8"
    )
    completed = 0
    with (output / "predictions.jsonl").open("x", encoding="utf-8") as target:
        for number, row in enumerate(rows, 1):
            started = perf_counter()
            result = {
                "case_id": row["case_id"],
                "mode": "real",
                "cached": False,
                "cost_eur": None,
            }
            try:
                bundle, assets = bundle_from_input(row, inputs, config)
                analysis = pipeline.analyze(bundle)
                result["elapsed_ms"] = (perf_counter() - started) * 1000
                decision = analysis.decision.model_dump(mode="json")
                result.update(
                    status="completed",
                    decision={
                        key: decision[key]
                        for key in (
                            "coverage_decision",
                            "route",
                            "fraud_risk",
                            "eligible_amount_eur",
                            "clause_ids",
                        )
                    },
                )
                result["modalities"], result["stage_elapsed_ms"] = measurements(
                    analysis, assets
                )
                completed += 1
            except Exception as error:  # noqa: BLE001 - one failing case must not abort the corpus
                result.update(
                    status="failed",
                    error_type=type(error).__name__,
                    elapsed_ms=(perf_counter() - started) * 1000,
                )
            target.write(json.dumps(result, ensure_ascii=False, allow_nan=False) + "\n")
            target.flush()
            if number % 20 == 0 or number == expected_cases:
                print(
                    f"Holdout {number}/{expected_cases} processed, {completed} complete",
                    flush=True,
                )
    verify_engine()
    receipt = {
        "processed": len(rows),
        "completed": completed,
        "freeze_sha256": file_hash(output / "freeze.json"),
        "predictions_sha256": file_hash(output / "predictions.jsonl"),
    }
    (output / "receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tessdata", type=Path, required=True)
    parser.add_argument("--whisper", type=Path, required=True)
    parser.add_argument("--expected-cases", type=int, default=EXPECTED_ROWS)
    args = parser.parse_args()
    execute(args.inputs, args.output, args.tessdata, args.whisper, args.expected_cases)


if __name__ == "__main__":
    main()
