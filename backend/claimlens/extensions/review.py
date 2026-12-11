"""Versioned evidence correction and queue selection for a human reviewer."""

import json
import re
from collections.abc import Callable, Iterable
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Protocol

_REVIEW_ROUTES = {"human_review", "fraud_review"}
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_AMOUNT = re.compile(r"\d{1,9}(?:\.\d{1,2})?")
_ZONES = {
    "avant",
    "arrière",
    "gauche",
    "droite",
    "avant gauche",
    "avant droit",
    "arrière gauche",
    "arrière droit",
}


class ReviewConflict(RuntimeError):
    """The dossier version has already changed."""


@dataclass(frozen=True)
class Snapshot:
    claim_id: str
    version: int
    route: str
    published_at: datetime
    evidence_store: dict


@dataclass(frozen=True)
class Correction:
    evidence_id: str
    field: str
    value: str
    statement: str
    reason: str
    supporting_ref: str


@dataclass(frozen=True)
class Intervention:
    actor_id: str
    timestamp: str
    from_version: int
    replacements: tuple[tuple[str, str], ...]
    corrections: tuple[Correction, ...]


@dataclass(frozen=True)
class Recalculated:
    evidence_store: dict
    decision: dict


class ReviewRepository(Protocol):
    def current(self, claim_id: str) -> Snapshot: ...
    def compare_and_publish_review(
        self,
        claim_id: str,
        expected_version: int,
        result: Recalculated,
        intervention: Intervention,
    ) -> Snapshot:
        """Atomically publish one official immutable version or raise ReviewConflict."""
        ...


def review_queue(
    snapshots: Iterable[Snapshot], route: str | None = None
) -> tuple[Snapshot, ...]:
    if route is not None and route not in _REVIEW_ROUTES:
        raise ValueError("Invalid review route")
    return tuple(
        sorted(
            (
                item
                for item in snapshots
                if item.route in _REVIEW_ROUTES
                and (route is None or item.route == route)
            ),
            key=lambda item: (
                item.route != "fraud_review",
                item.published_at,
                item.claim_id,
            ),
        )
    )


def _normalized(field: str, value: str) -> str | int | float:
    if field == "date" and _DATE.fullmatch(value):
        return date.fromisoformat(value).isoformat()
    if field == "amount_eur" and _AMOUNT.fullmatch(value):
        try:
            amount = Decimal(value)
            return int(amount) if amount == int(amount) else float(amount)
        except InvalidOperation as error:
            raise ValueError("Invalid decimal amount") from error
    if field == "zone" and value.casefold() in _ZONES:
        return value.casefold()
    raise ValueError("Unsupported or invalid correction")


class ReviewService:
    def __init__(
        self,
        repository: ReviewRepository,
        recompute: Callable[[dict], Recalculated],
        authorize_source: Callable[[str, str], bool],
        editable: dict[tuple[str, str], tuple[str, str]],
    ):
        """Map (evidence kind, correction field) to (attribute name, normalized field)."""
        self.repository = repository
        self.recompute = recompute
        self.authorize_source = authorize_source
        self.editable = editable.copy()

    def apply(
        self,
        claim_id: str,
        expected_version: int,
        actor_id: str,
        corrections: tuple[Correction, ...],
    ) -> Snapshot:
        current = self.repository.current(claim_id)
        if current.version != expected_version:
            raise ReviewConflict("La version du dossier a changé")
        if current.route not in _REVIEW_ROUTES:
            raise ReviewConflict("Le dossier ne figure plus dans une file de revue")
        if not actor_id.strip() or not 1 <= len(corrections) <= 10:
            raise ValueError("A reviewer and 1 to 10 corrections are required")
        if len({edit.evidence_id for edit in corrections}) != len(corrections):
            raise ValueError(
                "Only one revision per evidence is supported per intervention"
            )

        store = deepcopy(current.evidence_store)
        by_id = {entry["evidence_id"]: entry for entry in store["evidences"]}
        if store["claim_id"] != claim_id or len(by_id) != len(store["evidences"]):
            raise ValueError("Invalid current EvidenceStore snapshot")
        replacements = []
        for edit in corrections:
            if not (
                1 <= len(edit.statement.strip()) <= 2_000
                and 1 <= len(edit.reason.strip()) <= 2_000
            ):
                raise ValueError(
                    "A documented reason and corrected statement are required"
                )
            old = by_id.get(edit.evidence_id)
            if old is None or old["source_type"] == "contract":
                raise ValueError("Evidence is missing or not reviewable")
            if not self.authorize_source(claim_id, edit.supporting_ref):
                raise ValueError("Supporting source does not belong to this dossier")
            attributes = old.get("attributes", {})
            permission = self.editable.get((attributes.get("kind"), edit.field))
            if permission is None or permission[0] not in attributes:
                raise ValueError("This field is not editable for the selected evidence")
            attribute, normalized_field = permission
            normalized = _normalized(normalized_field, edit.value)
            if normalized == attributes[attribute]:
                raise ValueError("Correction does not change the normalized value")
            identity = json.dumps(
                [claim_id, current.version, actor_id, asdict(edit)],
                sort_keys=True,
                ensure_ascii=False,
            )
            revised_id = "ev-review-" + sha256(identity.encode()).hexdigest()[:24]
            by_id[edit.evidence_id] = {
                **old,
                "evidence_id": revised_id,
                "claim": edit.statement.strip(),
                "source_ref": edit.supporting_ref,
                "confidence": 1.0,
                "attributes": {
                    "kind": attributes["kind"],
                    attribute: normalized,
                    **{
                        key: attributes[key]
                        for key in ("unit",)
                        if key in attributes and key != attribute
                    },
                    "extractor": "human_review",
                    "supersedes": edit.evidence_id,
                    "confidence_status": "exact_reviewer_entry",
                },
            }
            replacements.append((edit.evidence_id, revised_id))

        obsolete = {old for old, _ in replacements}
        evidence = list(by_id.values())
        while True:
            dependent_ids = {
                entry["evidence_id"]
                for entry in evidence
                if set(entry.get("attributes", {}).get("derived_from", ())) & obsolete
            } - obsolete
            if not dependent_ids:
                break
            obsolete.update(dependent_ids)
        store["evidences"] = [
            entry for entry in evidence if entry["evidence_id"] not in obsolete
        ]
        store["fraud"] = {"score": 0, "signals": []}
        store["consistency"] = {"status": "ambiguous", "issues": []}
        result = self.recompute(store)
        fresh_evidence = result.evidence_store["evidences"]
        live_ids = {entry["evidence_id"] for entry in fresh_evidence}
        revised_ids = {new for _, new in replacements}
        decision_citations = set(result.decision.get("citations", ()))
        if (
            result.evidence_store["claim_id"] != claim_id
            or len(live_ids) != len(fresh_evidence)
            or revised_ids - live_ids
            or live_ids & obsolete
            or decision_citations - live_ids
            or result.decision.get("route") not in _REVIEW_ROUTES | {"automatic"}
        ):
            raise ValueError("Recalculation returned an invalid evidence revision")
        event = Intervention(
            actor_id,
            datetime.now(timezone.utc).isoformat(),
            current.version,
            tuple(replacements),
            corrections,
        )
        return self.repository.compare_and_publish_review(
            claim_id, expected_version, result, event
        )
