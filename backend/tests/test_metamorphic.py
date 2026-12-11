"""Properties from the ClaimLens development protocol."""

from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from backend.claimlens.config import Settings
from backend.claimlens.decision import DecisionEngine
from backend.claimlens.pipeline import Pipeline
from backend.claimlens.whatif import clean_store

ENGINE = DecisionEngine()
CHECK = settings(max_examples=40, derandomize=True, deadline=None, database=None)


@lru_cache(maxsize=2)
def base(case: str = "CLM-SYN-001"):
    pipeline = Pipeline(Settings(Path("."), (), "property-test"))
    return pipeline.analyze(pipeline.catalog.official(case)).assessment.store


def updated(store, kind, new):
    evidence = next(
        item for item in store.evidences if item.attributes.get("kind") == kind
    )
    changed = evidence.model_copy(
        update={"attributes": {**evidence.attributes, "value": new}}
    )
    return clean_store(store, replacements={evidence.evidence_id: changed})


@CHECK
@given(
    delta=st.integers(min_value=0, max_value=16000),
    growth=st.integers(min_value=0, max_value=8000),
)
def test_m1_growing_amount_gap_does_not_reduce_contribution(delta, growth):
    earlier = ENGINE.decide(updated(base(), "declared_amount", 1850 + delta))
    later = ENGINE.decide(updated(base(), "declared_amount", 1850 + delta + growth))
    first = {signal.rule_id: signal.contribution for signal in earlier.risk.signals}
    second = {signal.rule_id: signal.contribution for signal in later.risk.signals}
    assert first["R-AMT-01"] <= second["R-AMT-01"]
    assert earlier.risk.score <= later.risk.score


@CHECK
@given(days=st.integers(min_value=1, max_value=45))
def test_m2_coherent_quote_cannot_produce_a_decline(days):
    initial = base()
    revised = []
    for item in initial.evidences:
        kind = item.attributes.get("kind", "")
        if not kind.startswith("quote_"):
            continue
        attributes = {**item.attributes, "quote_id": "another-synthetic-quote"}
        if kind == "quote_date":
            attributes["value"] = (
                date(2026, 11, 18) + timedelta(days=days)
            ).isoformat()
        revised.append(
            item.model_copy(
                update={
                    "evidence_id": f"ev-m2-{kind.replace('_', '-')}",
                    "attributes": attributes,
                }
            )
        )
    candidate = initial.model_copy(update={"evidences": [*initial.evidences, *revised]})
    assert ENGINE.decide(initial).coverage_decision == "covered"
    assert ENGINE.decide(candidate).coverage_decision != "not_covered"


@CHECK
@given(
    kind=st.sampled_from(["damage_observation", "quote_amount", "quote_date", "policy"])
)
def test_m3_removing_a_required_fact_prevents_automatic_acceptance(kind):
    initial = base()
    discard = {
        item.evidence_id
        for item in initial.evidences
        if item.attributes.get("kind") == kind
    }
    assert (
        ENGINE.decide(clean_store(initial, remove=discard)).coverage_decision
        != "covered"
    )


@CHECK
@given(data=st.data())
def test_m4_permutations_preserve_arbitration(data):
    initial = base()
    shuffled = initial.model_copy(
        update={"evidences": data.draw(st.permutations(initial.evidences))}
    )
    assert ENGINE.decide(initial) == ENGINE.decide(shuffled)


@CHECK
@given(amount=st.integers(min_value=0, max_value=20000))
def test_m5_recalculation_is_deterministic(amount):
    scenario = updated(base(), "declared_amount", amount)
    one = ENGINE.evaluate(scenario)
    two = ENGINE.evaluate(scenario)
    assert one == two


@CHECK
@given(days=st.integers(min_value=1, max_value=1000), before=st.booleans())
def test_m6_dates_outside_cover_are_never_accepted(days, before):
    day = (
        date(2026, 1, 1) - timedelta(days=days)
        if before
        else date(2026, 12, 31) + timedelta(days=days)
    )
    assert (
        ENGINE.decide(
            updated(base(), "incident_date", day.isoformat())
        ).coverage_decision
        != "covered"
    )


@CHECK
@given(case=st.sampled_from(["CLM-SYN-001", "CLM-SYN-003"]), data=st.data())
def test_m7_removal_does_not_invent_a_fraud_signal(case, data):
    initial = base(case)
    removed = data.draw(st.sampled_from(initial.evidences))
    changed = ENGINE.evaluate(clean_store(initial, remove={removed.evidence_id}))
    assert set(changed.store.fraud.signals) <= set(initial.fraud.signals)
