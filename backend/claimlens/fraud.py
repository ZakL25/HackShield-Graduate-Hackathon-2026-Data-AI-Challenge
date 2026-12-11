"""Explainable risk contributions. Scores are heuristic points."""

from .config import RuleSet
from .schemas import RiskScore, RiskSignal


def assess_risk(
    signals: list[RiskSignal], rules: RuleSet, unavailable: list[str]
) -> RiskScore:
    missing = sorted(
        set(unavailable)
        | {signal.rule_id for signal in signals if signal.status == "unavailable"}
    )
    points = round(min(1.0, sum(signal.contribution for signal in signals)), 6)
    high = any(signal.material for signal in signals) or (
        points > 0 and points >= rules.risk_threshold
    )
    return RiskScore(
        score=points,
        level="high" if high else "unknown" if missing else "low",
        threshold=rules.risk_threshold,
        signals=signals,
        unavailable_checks=missing,
    )
