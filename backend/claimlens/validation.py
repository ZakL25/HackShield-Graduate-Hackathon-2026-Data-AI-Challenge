"""Schema and citation validation before a decision is published."""

import json
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from .schemas import DecisionCore, EvidenceStore, VerifiedExplanation

RULE_CLAUSES = {
    "R-COVER-01": {"C-01"},
    "R-EXCL-01": {"C-02"},
    "R-EVIDENCE-01": {"C-03"},
    "R-DATE-01": {"C-01", "C-03"},
    "R-DATE-02": {"C-04"},
    "R-AMT-01": {"C-04"},
    "R-LOC-01": {"C-03", "C-04"},
    "R-FRAUD-01": {"C-04"},
    "R-DED-01": {"C-01", "C-05"},
    "R-QUOTE-01": {"C-03"},
}
RULE_KINDS = {
    "R-COVER-01": {"incident_type", "incident_date", "policy", "damage_observation"},
    "R-EXCL-01": {"incident_type", "incident_description", "policy"},
    "R-EVIDENCE-01": {
        "incident_type",
        "inventory",
        "damage_observation",
        "incident_description",
        "policy",
    },
    "R-DATE-01": {"incident_date", "policy"},
    "R-DATE-02": {"incident_date", "quote_date"},
    "R-AMT-01": {"declared_amount", "quote_amount"},
    "R-LOC-01": {"declared_zone", "damage_observation", "quote_zone", "incident_type"},
    "R-FRAUD-01": {
        "incident_date",
        "quote_date",
        "declared_amount",
        "quote_amount",
        "damage_observation",
        "declared_zone",
        "incident_description",
        "incident_type",
    },
    "R-DED-01": {"quote_amount", "policy"},
    "R-QUOTE-01": {"inventory", "quote_date", "quote_amount", "incident_type"},
}


class CitationError(ValueError):
    pass


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    path = Path(__file__).resolve().parents[2] / "contracts/evidence-store.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def validate_store(store: EvidenceStore) -> None:
    _validator().validate(store.model_dump(mode="json"))


def validate_citations(
    store: EvidenceStore,
    decision: DecisionCore,
    explanation: VerifiedExplanation | None = None,
) -> None:
    entries = {item.evidence_id: item for item in store.evidences}
    clause_items = [
        item
        for item in store.evidences
        if item.source_type == "contract" and item.attributes.get("kind") == "clause"
    ]
    if any(
        not isinstance(item.attributes.get("clause_id"), str)
        or not isinstance(item.attributes.get("clause_text"), str)
        or not item.attributes["clause_text"].strip()
        for item in clause_items
    ):
        raise CitationError(
            "Le dossier contient une clause sans référence ou sans texte."
        )
    clauses = {
        item.attributes.get("clause_id"): item.evidence_id for item in clause_items
    }
    if len(entries) != len(store.evidences) or len(clauses) != len(clause_items):
        raise CitationError("Les références du dossier sont ambiguës ou incomplètes.")
    if (
        decision.claim_id != store.claim_id
        or not decision.citations
        or not set(decision.citations) <= entries.keys()
    ):
        raise CitationError("La décision contient une référence absente du dossier.")
    if not set(decision.clause_ids) <= clauses.keys():
        raise CitationError("La décision cite une clause absente.")
    findings = {}
    factual = set()
    supported_clauses = set()
    for finding in decision.findings:
        known = RULE_KINDS.get(finding.rule_id)
        ids = set(finding.evidence_ids)
        if (
            not known
            or not ids
            or not ids <= entries.keys()
            or finding.finding_id in findings
            or any(entries[eid].attributes.get("kind") not in known for eid in ids)
        ):
            raise CitationError("Les références ne soutiennent pas la règle annoncée.")
        if not set(finding.clause_ids) <= (
            clauses.keys() & RULE_CLAUSES[finding.rule_id]
        ):
            raise CitationError("La clause ne correspond pas à la règle annoncée.")
        findings[finding.finding_id] = finding
        factual.update(ids)
        supported_clauses.update(finding.clause_ids)
    if set(decision.clause_ids) != supported_clauses or len(decision.clause_ids) != len(
        supported_clauses
    ):
        raise CitationError(
            "Les clauses publiées ne correspondent pas exactement aux conclusions."
        )
    allowed = factual | {clauses[identifier] for identifier in decision.clause_ids}
    if set(decision.citations) != allowed or len(decision.citations) != len(allowed):
        raise CitationError(
            "Les citations de la décision ne correspondent pas aux conclusions."
        )
    for item in [*decision.blockers, *decision.risk.signals]:
        if not set(item.evidence_ids) <= entries.keys():
            raise CitationError("Un contrôle cite une preuve absente.")
    if any(
        not set(blocker.clause_ids) <= clauses.keys() for blocker in decision.blockers
    ):
        raise CitationError("Un blocage cite une clause absente.")
    if explanation is not None:
        if not explanation.verified or [
            item.finding_id for item in explanation.assertions
        ] != list(findings):
            raise CitationError(
                "L’explication doit reprendre chaque conclusion validée une fois."
            )
        for assertion in explanation.assertions:
            finding = findings.get(assertion.finding_id)
            if (
                not finding
                or assertion.text != finding.message
                or assertion.evidence_ids != finding.evidence_ids
                or assertion.clause_ids != finding.clause_ids
            ):
                raise CitationError("Une phrase diffère de la conclusion validée.")
