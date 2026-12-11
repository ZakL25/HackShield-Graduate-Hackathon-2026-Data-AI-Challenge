"""A deterministic explanation uses precisely the verified findings."""

from .schemas import (
    DecisionCore,
    EvidenceStore,
    ExplanationAssertion,
    VerifiedExplanation,
)
from .validation import validate_citations


def explain(store: EvidenceStore, decision: DecisionCore) -> VerifiedExplanation:
    result = VerifiedExplanation(
        method="deterministic_template",
        verified=True,
        assertions=[
            ExplanationAssertion(
                finding_id=item.finding_id,
                text=item.message,
                evidence_ids=item.evidence_ids,
                clause_ids=item.clause_ids,
            )
            for item in decision.findings
        ],
        rejected_count=0,
    )
    validate_citations(store, decision, result)
    return result
