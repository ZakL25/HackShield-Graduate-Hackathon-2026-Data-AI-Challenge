"""Leave-one-out critical evidence on the same ruleset."""

from .decision import Assessment, DecisionEngine
from .schemas import CriticalEvidence
from .whatif import clean_store, signature


def critical_evidence(
    engine: DecisionEngine, baseline: Assessment
) -> tuple[list[CriticalEvidence], bool]:
    before = signature(baseline.decision)
    selected = sorted(
        baseline.store.evidences,
        key=lambda item: (
            item.evidence_id not in baseline.decision.citations,
            item.evidence_id,
        ),
    )
    limit = engine.rules.critical_evidence_limit
    truncated = len(selected) > limit
    results = []
    for item in selected[:limit]:
        try:
            altered = clean_store(baseline.store, remove={item.evidence_id})
            after = signature(engine.decide(altered))
        except ValueError:
            truncated = True
            continue
        if after != before:
            results.append(
                CriticalEvidence(
                    evidence_id=item.evidence_id, before=before, after=after
                )
            )
    return results, truncated
