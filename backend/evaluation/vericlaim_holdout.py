"""Create a blind synthetic evaluation split outside any Git checkout.

Labels are authored by scenario here. The inference runner receives inputs only,
and the independent scorer reads labels after inference.
"""

import argparse
import json
import os
import secrets
import subprocess
from collections.abc import Callable
from datetime import date, timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

HOLDOUT_SIZE = 200
Speech = Callable[[str], bytes]
_MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
SCENARIOS = (
    ("collision_coherent", "covered", "automatic", "low", ("C-01", "C-05")),
    ("unavailable_quote", "undetermined", "human_review", "unknown", ("C-03",)),
    ("material_conflicts", "undetermined", "fraud_review", "high", ("C-01", "C-04")),
    ("mechanical_exclusion", "not_covered", "automatic", "low", ("C-02",)),
)


def _scan_pdf(text: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1000, 480), "white")
    font = ImageFont.load_default(size=38)
    ImageDraw.Draw(image).multiline_text(
        (65, 45), text, fill="black", font=font, spacing=24
    )
    with BytesIO() as result:
        image.save(result, format="PDF", resolution=150)
        return result.getvalue()


def _illustration_mask(x: int) -> dict:
    width, height, row_width, row_count = 280, 140, 42, 22
    counts = [56 * width + x, row_width]
    for _ in range(row_count - 1):
        counts.extend((width - row_width, row_width))
    counts.append(width * height - sum(counts))
    return {
        "encoding": "rle-row-major",
        "width": width,
        "height": height,
        "counts": counts,
    }


def _case(
    ordinal: int, rng: Random, case_id: str, speech: Speech | None
) -> tuple[dict, dict, dict[str, bytes]]:
    name, coverage, route, risk, clauses = SCENARIOS[ordinal % len(SCENARIOS)]
    collision = name != "mechanical_exclusion"
    incident = date(2026, 10, 1) + timedelta(days=rng.randrange(58))
    amount = rng.randrange(140, 290) * 10
    zone, x = rng.choice((("avant", 48), ("arrière", 190)))
    deductible = rng.choice((250, 300, 500))
    description = (
        f"Collision de stationnement. Impact {zone}."
        if collision
        else "Panne moteur sans collision."
    )
    policy_id = "POL-HOLDOUT-" + case_id[-14:]
    payload = {
        "case_id": case_id,
        "incident": {
            "date": incident.isoformat(),
            "kind": "collision" if collision else "mechanical_breakdown",
            "declared_amount_eur": amount,
            "damage_zone": zone if collision else None,
            "description": description,
        },
        "policy": {
            "id": policy_id,
            "effective_date": "2026-01-01",
            "expiration_date": "2026-12-31",
            "coverage": "collision_damage" if collision else "third_party_liability",
            "deductible_eur": deductible,
        },
        "documents": [],
    }
    expectations = {
        "form": {"incident_date": incident.isoformat(), "declared_amount_eur": amount},
        "contract": {"clause_ids": list(clauses)},
    }
    assets = {}
    if collision:
        assets["damage.svg"] = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="280" height="140" viewBox="0 0 280 140">'
            '<rect x="28" y="48" width="224" height="44" rx="13" fill="#d9e2e9" stroke="#263643"/>'
            f'<rect x="{x}" y="56" width="42" height="22" fill="#b42828" /></svg>'
        ).encode()
        payload["documents"].append(
            {"name": "damage.svg", "modality": "svg_illustration"}
        )
        expectations["svg_illustration"] = {
            "damage_zone": zone,
            "reference_region_xyxy": [x, 56, x + 42, 78],
            "reference_mask_rle": _illustration_mask(x),
        }
    if name != "unavailable_quote" and collision:
        quote_date = incident + timedelta(
            days=(-7 if name == "material_conflicts" else rng.randrange(1, 6))
        )
        quoted = (
            amount + rng.randrange(400, 560) * 10
            if name == "material_conflicts"
            else amount
        )
        quote_format = "scanned_pdf" if ordinal % 8 >= 4 else "text_quote"
        quote_name = "quote.pdf" if quote_format == "scanned_pdf" else "quote.txt"
        text = f"DEVIS SYNTHETIQUE\nDate : {quote_date.isoformat()}\nZone : {zone.upper()}\nTotal TTC : {quoted:.2f} EUR\n"
        assets[quote_name] = (
            _scan_pdf(text) if quote_format == "scanned_pdf" else text.encode()
        )
        payload["documents"].append({"name": quote_name, "modality": quote_format})
        expectations[quote_format] = {
            "quote_date": quote_date.isoformat(),
            "quote_amount_eur": quoted,
        }
    if speech is not None and ordinal % 8 < 4:
        phrase = f"Le sinistre a eu lieu le {incident.day} {_MONTHS[incident.month - 1]} {incident.year}. Mon estimation est de {amount} euros."
        audio_fields = {
            "incident_date": incident.isoformat(),
            "declared_amount_eur": f"{amount:.2f}",
        }
        if collision:
            phrase += f" Impact {zone}."
            audio_fields["damage_zone"] = zone
        wav = speech(phrase)
        if len(wav) <= 44 or wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
            raise ValueError("The offline synthesizer did not return WAV audio")
        assets["declaration.wav"] = wav
        payload["documents"].append(
            {"name": "declaration.wav", "modality": "synthetic_audio"}
        )
        expectations["synthetic_audio"] = {**audio_fields, "transcript": phrase}
    labels = {
        "case_id": case_id,
        "scenario": name,
        "decision": {
            "coverage_decision": coverage,
            "route": route,
            "fraud_risk": risk,
            "suspect": route == "fraud_review",
            "required_clauses": list(clauses),
            "eligible_amount_eur": amount - deductible
            if name == "collision_coherent"
            else None,
        },
        "modalities": expectations,
    }
    return payload, labels, assets


def _protected_path(path: Path) -> Path:
    path = path.resolve()
    if any((parent / ".git").exists() for parent in (path, *path.parents)):
        raise ValueError("Le jeu réservé doit rester en dehors d’un dépôt Git")
    return path


def create_holdout(
    output: Path, seed: bytes, *, size: int = HOLDOUT_SIZE, speech: Speech | None = None
) -> dict:
    if len(seed) < 32 or size <= 0 or size % len(SCENARIOS):
        raise ValueError("A 256-bit secret and a balanced sample size are required")
    output = _protected_path(output)
    if output.exists():
        raise FileExistsError("La destination du jeu réservé existe déjà")
    from PIL import ImageFont

    ImageFont.load_default(
        size=38
    )  # Validate the optional PDF dependency before writing.
    output.parent.mkdir(parents=True, exist_ok=True)
    rng = Random(int.from_bytes(seed, "big"))
    order = list(range(size))
    rng.shuffle(order)
    with TemporaryDirectory(dir=output.parent, prefix=".claimlens-holdout-") as staging:
        batch = Path(staging) / "batch"
        inputs = batch / "inputs"
        labels = batch / "labels"
        batch.mkdir(mode=0o700)
        inputs.mkdir(mode=0o700)
        labels.mkdir(mode=0o700)
        with (
            (inputs / "cases.jsonl").open("x", encoding="utf-8") as cases,
            (labels / "labels.jsonl").open("x", encoding="utf-8") as annotations,
        ):
            for ordinal in order:
                case_id = f"CLM-HO-{rng.getrandbits(96):024x}"
                dossier = inputs / case_id
                dossier.mkdir(mode=0o700)
                payload, annotation, assets = _case(ordinal, rng, case_id, speech)
                cases.write(json.dumps(payload, ensure_ascii=False) + "\n")
                annotations.write(json.dumps(annotation, ensure_ascii=False) + "\n")
                for name, content in assets.items():
                    (dossier / name).write_bytes(content)
        if output.exists():
            raise FileExistsError("La destination du jeu réservé existe déjà")
        batch.rename(output)
    return {
        "cases": size,
        "scenario_counts": {item[0]: size // len(SCENARIOS) for item in SCENARIOS},
        "seed_commitment_sha256": sha256(seed).hexdigest(),
        "available_modalities": [
            "form",
            "contract",
            "svg_illustration",
            "text_quote",
            "scanned_pdf",
        ]
        + (["synthetic_audio"] if speech is not None else []),
    }


def _espeak(executable: Path) -> Speech:
    executable = executable.resolve()
    if not executable.is_file():
        raise ValueError("Le binaire eSpeak NG doit être local")

    def render(text: str) -> bytes:
        result = subprocess.run(
            [str(executable), "--stdin", "--stdout", "-b", "1", "-v", "fr"],
            input=text.encode("utf-8"),
            capture_output=True,
            check=True,
            timeout=15,
        )
        return result.stdout

    return render


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--custodian-seed-file",
        type=Path,
        required=True,
        help="Nouveau fichier dans un dossier privé distinct, hors dépôt",
    )
    parser.add_argument(
        "--espeak-ng",
        type=Path,
        help="Binaire local facultatif pour produire les déclarations audio synthétiques",
    )
    args = parser.parse_args()
    output = _protected_path(args.output)
    seed_file = _protected_path(args.custodian_seed_file)
    if output in seed_file.parents or output.exists():
        parser.error(
            "La destination doit être nouvelle et la graine doit rester hors de cette destination"
        )
    speech = _espeak(args.espeak_ng) if args.espeak_ng else None
    seed = secrets.token_bytes(32)
    fd = os.open(seed_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as secret:
            secret.write(seed)
        manifest = create_holdout(output, seed, speech=speech)
    except BaseException:
        seed_file.unlink()
        raise
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()
