"""Deterministic sources and quote extraction. Unstructured text remains data."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from math import isfinite

from .extensions.evidence import Source, observation
from .facts import normalize_zone
from .ingest import StoredInput
from .schemas import ClaimInput, Evidence

_AMOUNT = re.compile(
    r"^\s*(?:montant\s+)?total(?:\s+(?:ttc|amount))?\s*:\s*([0-9]+(?:[ .\u00a0\u202f][0-9]{3})*(?:[.,][0-9]{1,2})?)\s*(?:eur|€)\s*$",
    re.I,
)
_ISSUE_DATE = re.compile(
    r"^\s*(?:date\s+(?:du\s+devis|d['’]émission)|date|quote\s+date|issue\s+date)\s*:\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\s*$",
    re.I,
)
_ZONE_LINE = re.compile(
    r"^\s*(?:zone|damage\s+zone)\s*:\s*(.{1,200})\s*$", re.IGNORECASE
)


@dataclass(frozen=True)
class TextPage:
    text: str
    number: int | None = None
    extractor: str = "txt_parser"
    confidence: float = 1
    evidence_id: str | None = None


def source_for(doc: StoredInput) -> Source:
    return Source(doc.document.document_id, doc.document.sha256, doc.document.mime_type)


def form_evidence(claim: ClaimInput, form: StoredInput) -> list[Evidence]:
    evidence = []
    fields = [
        (
            "incident_date",
            "incident.date",
            claim.incident.date.isoformat(),
            "Date déclarée",
        ),
        (
            "incident_type",
            "incident.type",
            claim.incident.type,
            "Type d’événement déclaré",
        ),
        (
            "incident_description",
            "incident.description",
            claim.incident.description,
            "Récit déclaré",
        ),
        (
            "declared_amount",
            "estimated_amount_eur",
            claim.estimated_amount_eur,
            "Montant déclaré (EUR)",
        ),
        (
            "declared_zone",
            "incident.damage_zone",
            claim.incident.damage_zone,
            "Zone déclarée",
        ),
    ]
    for kind, location, value, label in fields:
        if value is None:
            continue
        evidence.append(
            Evidence.model_validate(
                observation(
                    source_for(form),
                    "form",
                    location,
                    f"{label} : {value}.",
                    1,
                    extractor="json_parser",
                    attributes={
                        "kind": kind,
                        "value": value,
                        "source_text": str(value),
                    },
                )
            )
        )
    return evidence


def inventory_evidence(form: StoredInput, docs: tuple[StoredInput, ...]) -> Evidence:
    types = [item.document.mime_type for item in docs]
    return Evidence.model_validate(
        observation(
            source_for(form),
            "form",
            "inventory",
            f"Inventaire validé : {len(docs)} pièce(s) au dossier.",
            1,
            extractor="ingest",
            attributes={"kind": "inventory", "document_types": types},
        )
    )


def _parse_amount(value: str) -> float:
    value = re.sub(r"[ \u00a0\u202f]", "", value)
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", value):
        value = value.replace(".", "")
    return float(Decimal(value.replace(",", ".")))


def _parse_date(value: str) -> str:
    if "/" in value:
        day, month, year = value.split("/")
        return date(int(year), int(month), int(day)).isoformat()
    return date.fromisoformat(value).isoformat()


def quote_evidence(
    document: StoredInput, pages: list[TextPage]
) -> tuple[list[Evidence], str | None]:
    matches = {"quote_amount": [], "quote_date": [], "quote_zone": []}
    patterns = [
        ("quote_amount", _AMOUNT, _parse_amount),
        ("quote_date", _ISSUE_DATE, _parse_date),
        ("quote_zone", _ZONE_LINE, normalize_zone),
    ]
    for page in pages:
        for number, line in enumerate(page.text.splitlines(), start=1):
            for kind, pattern, normalize in patterns:
                match = pattern.fullmatch(line)
                if match is None:
                    continue
                try:
                    value = normalize(match.group(1))
                except (ValueError, InvalidOperation, OverflowError):
                    continue
                if value is None or (
                    isinstance(value, float)
                    and (not isfinite(value) or value > 1_000_000_000)
                ):
                    continue
                matches[kind].append((value, page, number, line.strip()))
    results = []
    for kind, candidates in matches.items():
        if not candidates or len({item[0] for item in candidates}) != 1:
            continue
        value, page, number, line = candidates[0]
        locator = (
            f"page={page.number},line={number}"
            if page.number is not None
            else f"line={number}"
        )
        results.append(
            Evidence.model_validate(
                observation(
                    source_for(document),
                    "pdf",
                    locator,
                    line,
                    page.confidence,
                    extractor=page.extractor,
                    attributes={
                        "kind": kind,
                        "value": value,
                        "quote_id": document.document.document_id,
                        "page": page.number,
                        "line": number,
                        "source_text": line,
                        "derived_from": [page.evidence_id] if page.evidence_id else [],
                        "status": "unverified_ocr"
                        if page.extractor == "tesseract"
                        else "observed",
                    },
                )
            )
        )
    present = {item.attributes["kind"] for item in results}
    reason = (
        None
        if {"quote_amount", "quote_date"} <= present
        else "Montant ou date de devis illisible, absent ou ambigu."
    )
    return results, reason
