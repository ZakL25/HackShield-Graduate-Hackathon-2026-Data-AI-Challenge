"""Benchmark local models on independently annotated synthetic French speech."""

import argparse
import subprocess
import sys
import wave
from collections import Counter
from hashlib import file_digest
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from types import ModuleType

from backend.claimlens.config import ROOT
from backend.claimlens.extensions.audio import LocalWhisper, extract_facts
from backend.evaluation.publish_holdout import csv_file, json_file, latency
from backend.evaluation.vericlaim_metrics import _word_errors
from backend.evaluation.whisper_french_corpus import CASES

BASELINE = "cc5fd5b3aea9a0c287c39a7b1b44144e6ddf6e05"
FIELDS = ("incident_date", "declared_amount_eur", "damage_zone")


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def duration(path):
    with wave.open(str(path), "rb") as stream:
        return stream.getnframes() / stream.getframerate()


def load_baseline():
    path = "backend/claimlens/extensions/audio.py"
    source = subprocess.check_output(["git", "show", f"{BASELINE}:{path}"], cwd=ROOT)
    name = "backend.claimlens.extensions._benchmarked_audio_revision"
    module = ModuleType(name)
    module.__package__ = "backend.claimlens.extensions"
    sys.modules[name] = module
    exec(compile(source, path, "exec"), module.__dict__)
    return module.extract_facts


def prepare(executable, output):
    executable = executable.resolve(strict=True)
    command = [str(executable)]
    if (executable.parent / "espeak-ng-data").is_dir():
        command.append(f"--path={executable.parent}")
    for index, (text, *_) in enumerate(CASES, 1):
        voice = ("fr", "fr+f3", "fr+m3")[index % 3]
        speed = (145, 160, 178)[(index // 3) % 3]
        destination = output / f"sample-{index:02d}.wav"
        subprocess.run(
            [
                *command,
                "--stdin",
                "-b",
                "1",
                "-v",
                voice,
                "-s",
                str(speed),
                "-w",
                str(destination),
            ],
            input=text.encode("utf-8"),
            capture_output=True,
            check=True,
            timeout=20,
        )
    version = subprocess.run(
        [*command, "--version"], capture_output=True, text=True, timeout=5
    )
    lines = version.stdout.splitlines() if version.returncode == 0 else []
    return (
        lines[0].partition(" Data at:")[0]
        if lines
        else f"eSpeak NG executable SHA-256 {sha(executable)}"
    )


def prepare_piper(models, output):
    from piper_tts import PiperVoice, SynthesisConfig

    voices = [PiperVoice.load(path, use_cuda=False) for path in models]
    for index, (text, *_) in enumerate(CASES, 1):
        voice = voices[(index - 1) % len(voices)]
        settings = SynthesisConfig(
            length_scale=(0.95, 1.0, 1.08)[(index - 1) // len(voices) % 3],
            noise_scale=0.0,
            noise_w_scale=0.0,
        )
        with wave.open(str(output / f"sample-{index:02d}.wav"), "wb") as stream:
            voice.synthesize_wav(text, stream, syn_config=settings)
    return f"Piper {version('piper-tts')} · " + ", ".join(
        f"{model.name} ({sha(model)})" for model in models
    )


def tally(output, reference, totals):
    expected = dict(zip(FIELDS, reference, strict=True))
    for field, value in expected.items():
        options = {fact.value for fact in output if fact.field == field}
        bucket = totals[field]
        bucket["expected_present"] += value is not None
        bucket["expected_absent"] += value is None
        bucket["correct_present"] += value is not None and options == {value}
        bucket["false_alert"] += value is None and bool(options)
        bucket["wrong_present"] += (
            value is not None and bool(options) and options != {value}
        )
        bucket["missed_present"] += value is not None and not options


def summarise(totals):
    fields = {field: dict(row) for field, row in totals.items()}
    cases = Counter()
    for row in totals.values():
        cases.update(row)
    n_expected, n_correct = cases["expected_present"], cases["correct_present"]
    return {
        "exact_expected_fact_accuracy": n_correct / n_expected if n_expected else None,
        "expected_facts": n_expected,
        "correct_facts": n_correct,
        "wrong_facts": cases["wrong_present"],
        "missing_facts": cases["missed_present"],
        "absent_field_false_alerts": cases["false_alert"],
        "absent_fields": cases["expected_absent"],
        "per_field": fields,
    }


def run_model(name, weights, audio_dir, baseline, language):
    adapter = LocalWhisper(
        str(weights), model_id=name, language=language, cpu_threads=4
    )
    totals = {
        "baseline": {field: Counter() for field in FIELDS},
        "improved": {field: Counter() for field in FIELDS},
    }
    samples, milliseconds = [], []
    errors = words = 0
    for index, (text, *reference) in enumerate(CASES, 1):
        audio = (audio_dir / f"sample-{index:02d}.wav").read_bytes()
        started = perf_counter()
        transcription = adapter(audio)
        elapsed = (perf_counter() - started) * 1000
        milliseconds.append(elapsed)
        transcript = " ".join(segment.text for segment in transcription.segments)
        edits, count = _word_errors(text, transcript)
        errors += edits
        words += count
        observed = {}
        for variant, extractor in (("baseline", baseline), ("improved", extract_facts)):
            findings = (
                extractor(transcription.segments)
                if transcription.language == "fr"
                else ()
            )
            tally(findings, reference, totals[variant])
            observed[variant] = [
                list((finding.field, finding.value)) for finding in findings
            ]
        samples.append(
            {
                "ordinal": index,
                "observed": observed,
                "transcript": transcript,
                "elapsed_ms": elapsed,
                "language": transcription.language,
            }
        )
        if index % 8 == 0 or index == len(CASES):
            print(f"{name} {index}/{len(CASES)}", flush=True)
    revision_path = weights / "claimlens-revision.txt"
    return {
        "clip_count": len(samples),
        "word_error_rate": errors / words,
        "word_errors": errors,
        "reference_words": words,
        "latency": {
            **latency(milliseconds),
            "first_ms": milliseconds[0],
            "warm": latency(milliseconds[1:]),
        },
        "checkpoint_revision": revision_path.read_text().strip()
        if revision_path.is_file()
        else None,
        "checkpoint_sha256": sha(weights / "model.bin"),
        "language_hint": language,
        "extractors": {variant: summarise(rows) for variant, rows in totals.items()},
    }, samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    tts = parser.add_mutually_exclusive_group(required=True)
    tts.add_argument("--espeak", type=Path)
    tts.add_argument("--piper", type=Path, nargs="+")
    parser.add_argument("--private", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--models", nargs="+", required=True, metavar="NAME=PATH")
    parser.add_argument("--language", choices=("fr", "auto"), default="fr")
    args = parser.parse_args()
    if args.private.resolve().is_relative_to(ROOT):
        parser.error("Audio clips and raw predictions must be outside Git")
    args.private.mkdir(parents=True, exist_ok=True)
    audio_dir = args.private / "audio"
    if not audio_dir.exists():
        audio_dir.mkdir()
        generator = (
            prepare_piper(args.piper, audio_dir)
            if args.piper
            else prepare(args.espeak, audio_dir)
        )
        (audio_dir / "generator.txt").write_text(generator, encoding="utf-8")
    baseline = load_baseline()
    result = {
        "mode": "real",
        "input_kind": "synthetic_french_audio",
        "baseline_commit": BASELINE,
        "separate_from_reserved_200": True,
        "clip_count": len(CASES),
        "device": "cpu",
        "compute_type": "int8",
        "threads": 4,
        "tts": (audio_dir / "generator.txt").read_text(encoding="utf-8"),
        "corpus_source_sha256": sha(
            Path(__file__).with_name("whisper_french_corpus.py")
        ),
        "corpus_seconds": sum(duration(path) for path in audio_dir.glob("*.wav")),
        "versions": {
            name: version(name) for name in ("faster-whisper", "ctranslate2", "av")
        },
        "models": {},
    }
    for spec in args.models:
        name, separator, path = spec.partition("=")
        if not name.isalnum() or not separator:
            parser.error("Specify NAME=PATH per local checkpoint")
        metrics, samples = run_model(
            name,
            Path(path),
            audio_dir,
            baseline,
            None if args.language == "auto" else "fr",
        )
        json_file(args.private / f"{name}-predictions.json", samples)
        json_file(args.private / f"{name}-summary.json", metrics)
        result["models"][name] = metrics
    json_file(args.output.with_suffix(".json"), result)
    csv_file(
        args.output.with_suffix(".csv"),
        (
            "model",
            "extractor",
            "wer",
            "fact_accuracy",
            "correct_facts",
            "expected_facts",
            "false_alert_absent",
            "median_ms",
            "p95_ms",
            "warm_mean_ms",
        ),
        [
            (
                name,
                variant,
                row["word_error_rate"],
                facts["exact_expected_fact_accuracy"],
                facts["correct_facts"],
                facts["expected_facts"],
                facts["absent_field_false_alerts"],
                row["latency"]["median_ms"],
                row["latency"]["p95_ms"],
                row["latency"]["warm"]["mean_ms"],
            )
            for name, row in result["models"].items()
            for variant, facts in row["extractors"].items()
        ],
    )


if __name__ == "__main__":
    main()
