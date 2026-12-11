"""Counterfactual calculations in an isolated evidence snapshot."""

from datetime import date
from hashlib import sha256
from typing import get_args

from pydantic import TypeAdapter

from .config import RuleSet
from .decision import DecisionEngine
from .explain import explain
from .next_evidence import next_evidence
from .schemas import (
    ConsistencySummary,
    DecisionCore,
    DecisionSignature,
    DecisionVersion,
    DisableEvidence,
    EvidenceStore,
    FraudSummary,
    Money,
    ReplaceValue,
    WhatIfRequest,
    WhatIfResult,
    Zone,
)

EDITABLE = {
    "incident_date": "date",
    "quote_date": "date",
    "declared_amount": "amount_eur",
    "quote_amount": "amount_eur",
    "declared_zone": "zone",
    "quote_zone": "zone",
}


def signature(decision: DecisionCore) -> DecisionSignature:
    return DecisionSignature(
        coverage_decision=decision.coverage_decision,
        route=decision.route,
        fraud_risk=decision.fraud_risk,
        eligible_amount_eur=decision.eligible_amount_eur,
        observed_risk=decision.risk.score,
    )


def clean_store(
    store: EvidenceStore,
    *,
    remove: set[str] | None = None,
    replacements: dict | None = None,
) -> EvidenceStore:
    discarded = set(remove or ())
    replacements = replacements or {}
    superseded = {
        key for key, value in replacements.items() if key != value.evidence_id
    }
    while True:
        dependent = {
            item.evidence_id
            for item in store.evidences
            if set(item.attributes.get("derived_from", [])) & (discarded | superseded)
        }
        if dependent <= discarded:
            break
        discarded.update(dependent)
    entries = [
        replacements.get(item.evidence_id, item)
        for item in store.evidences
        if item.evidence_id not in discarded
    ]
    return EvidenceStore(
        claim_id=store.claim_id,
        evidences=entries,
        fraud=FraudSummary(score=0, signals=[]),
        consistency=ConsistencySummary(status="ambiguous", issues=[]),
    )


def _normalized(edit: ReplaceValue):
    if edit.field == "date":
        if not isinstance(edit.value, str) or len(edit.value) != 10:
            raise ValueError("La date doit utiliser le format AAAA-MM-JJ.")
        return date.fromisoformat(edit.value).isoformat()
    if edit.field == "zone":
        if edit.value not in get_args(Zone):
            raise ValueError("La zone est invalide.")
        return edit.value
    return TypeAdapter(Money).validate_python(edit.value)


def simulate(version: DecisionVersion, scenario: WhatIfRequest) -> WhatIfResult:
    if scenario.base_version != version.version:
        raise ValueError("La version de simulation est incohérente.")
    original = {item.evidence_id: item for item in version.evidence_snapshot.evidences}
    discarded = set()
    changed = {}
    seen = set()
    for operation in scenario.operations:
        key = operation.evidence_id
        evidence = original.get(key)
        if not evidence or evidence.source_type == "contract" or key in seen:
            raise ValueError(
                "La preuve est absente, protégée ou modifiée plusieurs fois."
            )
        seen.add(key)
        if isinstance(operation, DisableEvidence):
            discarded.add(key)
            continue
        if EDITABLE.get(evidence.attributes.get("kind")) != operation.field:
            raise ValueError("Ce champ ne correspond pas à la preuve.")
        observed = _normalized(operation)
        digest = sha256(f"{key}:{operation.field}:{observed}".encode()).hexdigest()[:24]
        changed[key] = evidence.model_copy(
            update={
                "evidence_id": f"ev-whatif-{digest}",
                "claim": f"Hypothèse ({operation.field}) : {observed}.",
                "attributes": {
                    **evidence.attributes,
                    "value": observed,
                    "what_if": True,
                    "supersedes": key,
                },
            }
        )
    revised = clean_store(
        version.evidence_snapshot, remove=discarded, replacements=changed
    )
    retained = {item.evidence_id for item in revised.evidences}
    if any(item.evidence_id not in retained for item in changed.values()):
        raise ValueError(
            "Une modification dépend d’une preuve désactivée ou remplacée."
        )
    outcome = DecisionEngine(RuleSet.model_validate(version.ruleset)).evaluate(revised)
    return WhatIfResult(
        base_version=version.version,
        before=signature(version.decision),
        after=outcome.decision,
        evidence=outcome.store,
        evidence_requests=next_evidence(outcome.decision.blockers),
        explanation=explain(outcome.store, outcome.decision),
    )
