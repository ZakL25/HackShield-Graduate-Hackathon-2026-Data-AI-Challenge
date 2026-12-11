"""Blind arbitration driven only by the validated EvidenceStore."""

from dataclasses import dataclass
from decimal import Decimal

from .config import RuleSet
from .consistency import Facts, collect, controls, ids, value
from .facts import related_zones
from .fraud import assess_risk
from .schemas import (
    Blocker,
    ConsistencySummary,
    DecisionCore,
    EvidenceStore,
    Finding,
    FraudSummary,
)
from .validation import validate_citations


@dataclass(frozen=True)
class Assessment:
    store: EvidenceStore
    decision: DecisionCore


class DecisionEngine:
    def __init__(self, rules: RuleSet | None = None):
        self.rules = rules or RuleSet()

    def decide(self, store: EvidenceStore) -> DecisionCore:
        return self.evaluate(store).decision

    def evaluate(self, store: EvidenceStore) -> Assessment:
        facts = collect(store)
        clauses = {
            item.attributes["clause_id"]: item.evidence_id
            for item in store.evidences
            if item.source_type == "contract"
            and item.attributes.get("kind") == "clause"
            and item.attributes.get("clause_text")
        }
        findings: list[Finding] = []
        blockers: list[Blocker] = []
        missing = []

        def add(rule, kind, message, evidence_ids, *clause_ids, unknowns=()):
            if not evidence_ids:
                return
            findings.append(
                Finding(
                    finding_id=f"finding-{len(findings) + 1}",
                    type=kind,
                    rule_id=rule,
                    message=message,
                    evidence_ids=evidence_ids,
                    clause_ids=[entry for entry in clause_ids if entry in clauses],
                    unknowns=list(unknowns),
                )
            )

        def block(code, rule, message, evidence_ids, clause="C-03"):
            if not evidence_ids:
                return
            listed = [clause] if clause in clauses else []
            blockers.append(
                Blocker(
                    code=code,
                    message=message,
                    evidence_ids=evidence_ids,
                    clause_ids=listed,
                )
            )
            add(rule, "blocker", message, evidence_ids, *listed, unknowns=(code,))

        general_ids = ids(
            facts.incident_type,
            facts.description,
            facts.inventory,
            facts.policy_evidence,
        )
        policy_ids = ids(facts.incident_date, facts.policy_evidence)
        exclusion = (
            facts.type == "mechanical_failure"
            and facts.description is not None
            and facts.policy is not None
            and "C-02" in clauses
            and not facts.mechanically_contradicted
        )
        signals = controls(facts, self.rules)
        deductible = eligible = None

        if facts.collision_covered:
            add(
                "R-COVER-01",
                "coverage",
                "La garantie collision est active à la date déclarée.",
                ids(facts.incident_type, facts.incident_date, facts.policy_evidence),
                "C-01",
            )
        elif facts.type == "collision" and policy_ids:
            missing.append("active_collision_policy")
            block(
                "POLICY_UNCONFIRMED",
                "R-DATE-01",
                "La garantie collision à la date du sinistre reste à confirmer.",
                policy_ids,
            )

        if facts.type == "collision":
            self._collision_blockers(facts, block, missing, clauses, general_ids)
        elif not exclusion and not facts.mechanically_contradicted:
            missing.append("event_eligibility")
            block(
                "EVENT_UNCONFIRMED",
                "R-EVIDENCE-01",
                "Le type de sinistre ou ses conditions restent à confirmer.",
                general_ids,
            )

        messages = {
            "R-DATE-02": "Le devis est antérieur à la date déclarée du sinistre.",
            "R-AMT-01": "L’écart entre le montant déclaré et le devis pertinent dépasse les seuils configurés.",
            "R-LOC-01": "La zone déclarée diffère de la zone corroborée par l’image et le devis.",
            "R-FRAUD-01": "Le récit décrit un choc alors que le formulaire indique une panne mécanique.",
        }
        for signal in signals:
            if signal.status == "present":
                add(
                    signal.rule_id,
                    "contradiction",
                    messages[signal.rule_id],
                    signal.evidence_ids,
                    "C-04",
                )
                codes = {
                    "R-DATE-02": "QUOTE_BEFORE_ACCIDENT",
                    "R-AMT-01": "AMOUNT_MISMATCH",
                    "R-LOC-01": "ZONE_AMBIGUOUS",
                    "R-FRAUD-01": "DATE_MISMATCH",
                }
                blockers.append(
                    Blocker(
                        code=codes[signal.rule_id],
                        message=messages[signal.rule_id],
                        evidence_ids=signal.evidence_ids,
                        clause_ids=["C-04"] if "C-04" in clauses else [],
                    )
                )

        risk = assess_risk(signals, self.rules, missing)
        if risk.level == "high":
            coverage, route = "undetermined", "fraud_review"
        elif exclusion and risk.level == "low":
            coverage, route = "not_covered", "automatic"
            add(
                "R-EXCL-01",
                "coverage",
                "La panne mécanique sans collision déclarée relève de l’exclusion.",
                ids(facts.incident_type, facts.description, facts.policy_evidence),
                "C-02",
            )
        elif blockers or risk.level == "unknown" or not facts.collision_covered:
            coverage, route = "undetermined", "human_review"
        else:
            coverage, route = "covered", "automatic"
            deductible = Decimal(str(facts.policy.deductible_eur))
            eligible = max(
                Decimal(0), Decimal(str(value(facts.quote_amount))) - deductible
            ).quantize(Decimal("0.01"))
            add(
                "R-DED-01",
                "coverage",
                f"Le devis éligible, après franchise, donne {eligible:.2f} EUR.",
                ids(facts.quote_amount, facts.policy_evidence),
                "C-05",
            )

        if not findings:
            raise ValueError("Aucune conclusion ne peut être publiée sans référence.")
        cited_clauses = sorted(
            {clause for finding in findings for clause in finding.clause_ids}
        )
        citations = list(
            dict.fromkeys(
                [
                    *(entry for finding in findings for entry in finding.evidence_ids),
                    *(clauses[clause] for clause in cited_clauses),
                ]
            )
        )
        evidence_by_id = {item.evidence_id: item for item in store.evidences}
        result = DecisionCore(
            claim_id=store.claim_id,
            coverage_decision=coverage,
            route=route,
            fraud_risk=risk.level,
            risk=risk,
            eligible_amount_eur=float(eligible) if eligible is not None else None,
            deductible_applied_eur=float(deductible)
            if deductible is not None
            else None,
            confidence=min(evidence_by_id[eid].confidence for eid in citations),
            needs_human_review=route != "automatic",
            citations=citations,
            clause_ids=cited_clauses,
            findings=findings,
            blockers=blockers,
        )
        enriched = store.model_copy(
            update={
                "fraud": FraudSummary(
                    score=risk.score,
                    signals=[
                        item.rule_id
                        for item in risk.signals
                        if item.status == "present"
                    ],
                ),
                "consistency": ConsistencySummary(
                    status="inconsistent"
                    if risk.level == "high"
                    else "ambiguous"
                    if route != "automatic"
                    else "consistent",
                    issues=[
                        item.message
                        for item in findings
                        if item.type in {"contradiction", "ambiguity", "blocker"}
                    ],
                ),
            }
        )
        validate_citations(enriched, result)
        return Assessment(enriched, result)

    @staticmethod
    def _collision_blockers(
        facts: Facts, block, missing: list[str], clauses: dict, general_ids: list[str]
    ):
        if not facts.quote_amount or not facts.quote_date:
            missing.append("usable_quote")
            code = (
                "QUOTE_CONFLICT"
                if facts.quote_issue == "conflicting"
                else "QUOTE_MISSING"
            )
            block(
                code,
                "R-QUOTE-01",
                "Un devis daté, chiffré et exploitable reste à confirmer.",
                ids(facts.inventory) or ids(facts.incident_type),
            )
        if not facts.damage:
            missing.append("usable_damage_observation")
            block(
                "PHOTO_UNUSABLE",
                "R-EVIDENCE-01",
                "Une observation exploitable de la zone endommagée est nécessaire.",
                general_ids,
            )
        elif not facts.image_matches or (
            facts.declared_zone
            and not related_zones(value(facts.declared_zone), value(facts.damage))
        ):
            missing.append("corroborated_zone")
            block(
                "ZONE_AMBIGUOUS",
                "R-LOC-01",
                "La concordance entre les zones documentées reste à établir.",
                ids(facts.damage, facts.quote_zone, facts.declared_zone),
            )
        if not {"C-01", "C-05"} <= clauses.keys():
            missing.append("verified_contract_clause")
            block(
                "CLAUSE_UNAVAILABLE",
                "R-EVIDENCE-01",
                "Une clause nécessaire à la décision est indisponible.",
                general_ids,
            )


def decide(store: EvidenceStore) -> DecisionCore:
    return DecisionEngine().decide(store)
