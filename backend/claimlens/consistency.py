"""Deterministic comparisons of facts from a validated EvidenceStore."""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .config import RuleSet
from .facts import normalized_text, related_zones
from .schemas import Evidence, EvidenceStore, Policy, RiskSignal


@dataclass(frozen=True)
class Facts:
    incident_type: Evidence | None
    incident_date: Evidence | None
    description: Evidence | None
    declared_amount: Evidence | None
    declared_zone: Evidence | None
    policy_evidence: Evidence | None
    policy: Policy | None
    inventory: Evidence | None
    quote_date: Evidence | None
    quote_amount: Evidence | None
    quote_zone: Evidence | None
    damage: Evidence | None
    image_matches: bool
    mechanically_contradicted: bool
    quote_issue: str | None

    @property
    def type(self) -> str | None:
        return value(self.incident_type)

    @property
    def date(self) -> date | None:
        return (
            date.fromisoformat(value(self.incident_date))
            if self.incident_date
            else None
        )

    @property
    def policy_active(self) -> bool:
        return bool(
            self.policy
            and self.date
            and self.policy.effective_from <= self.date <= self.policy.effective_to
        )

    @property
    def collision_covered(self) -> bool:
        return (
            self.type == "collision"
            and self.policy_active
            and "collision_damage" in self.policy.coverage
        )


def value(entry: Evidence | None):
    return entry.attributes.get("value") if entry else None


def ids(*facts: Evidence | None) -> list[str]:
    return list(dict.fromkeys(item.evidence_id for item in facts if item is not None))


def _first_consistent(entries: list[Evidence]) -> Evidence | None:
    if not entries or any(value(item) != value(entries[0]) for item in entries[1:]):
        return None
    return entries[0]


def _quote(
    entries: dict[str, list[Evidence]],
) -> tuple[Evidence | None, Evidence | None, Evidence | None, str | None]:
    documents = defaultdict(dict)
    for kind in ("quote_date", "quote_amount", "quote_zone"):
        for entry in entries[kind]:
            document = entry.attributes.get("quote_id")
            if isinstance(document, str):
                documents[document].setdefault(kind, []).append(entry)
    usable = []
    observed = False
    for document, contents in documents.items():
        day = _first_consistent(contents.get("quote_date", []))
        amount = _first_consistent(contents.get("quote_amount", []))
        zone = _first_consistent(contents.get("quote_zone", []))
        if not day or not amount:
            continue
        observed = True
        if any(
            item.attributes.get("status") == "unverified_ocr" and item.confidence < 0.8
            for item in (day, amount)
        ):
            continue
        usable.append((value(day), document, day, amount, zone))
    if not usable:
        return None, None, None, "ocr_unconfirmed" if observed else "missing"
    last = max(item[0] for item in usable)
    eligible = [item for item in usable if item[0] == last]
    zones = {value(item[4]) for item in eligible if item[4] is not None}
    if len({value(item[3]) for item in eligible}) != 1 or len(zones) > 1:
        return None, None, None, "conflicting"
    _, _, day, amount, zone = min(eligible, key=lambda item: (item[4] is None, item[1]))
    return day, amount, zone, None


def _positive_collision(description: str) -> bool:
    # Only explicit positive accounts contradict a mechanical-failure declaration.
    normalized = normalized_text(description)
    positive = re.search(
        r"\b(?:frappe|heurte|a percute|collided with|hit another|vehicle collision occurred)\b",
        normalized,
    )
    negative = re.search(r"\b(?:sans|aucun|without|no|pas de)\b", normalized)
    return bool(positive and not negative)


def collect(store: EvidenceStore) -> Facts:
    entries: dict[str, list[Evidence]] = defaultdict(list)
    for entry in sorted(store.evidences, key=lambda item: item.evidence_id):
        kind = entry.attributes.get("kind")
        if isinstance(kind, str):
            entries[kind].append(entry)

    def form(kind: str):
        return _first_consistent(
            [item for item in entries[kind] if item.source_type == "form"]
        )

    incident_type = form("incident_type")
    incident_date = form("incident_date")
    description = form("incident_description")
    declared_amount = form("declared_amount")
    declared_zone = form("declared_zone")
    inventory = form("inventory")
    policy_evidence = next(
        (item for item in entries["policy"] if item.source_type == "contract"), None
    )
    policy = (
        Policy.model_validate(policy_evidence.attributes.get("policy"))
        if policy_evidence
        else None
    )
    quote_date, quote_amount, quote_zone, issue = _quote(entries)
    damage_items = [
        item
        for item in entries["damage_observation"]
        if item.source_type == "image"
        and item.attributes.get("visible") is True
        and item.attributes.get("comparable") is True
        and value(item)
    ]
    expected_zone = value(quote_zone or declared_zone)
    matching = [
        item
        for item in damage_items
        if expected_zone and related_zones(value(item), expected_zone)
    ]
    damage = next(iter(matching or damage_items), None)
    return Facts(
        incident_type,
        incident_date,
        description,
        declared_amount,
        declared_zone,
        policy_evidence,
        policy,
        inventory,
        quote_date,
        quote_amount,
        quote_zone,
        damage,
        bool(matching),
        value(incident_type) == "mechanical_failure"
        and bool(description and _positive_collision(value(description))),
        issue,
    )


def controls(facts: Facts, rules: RuleSet) -> list[RiskSignal]:
    collision = facts.type == "collision"
    date_ids = ids(facts.incident_date, facts.quote_date)
    amount_ids = ids(facts.declared_amount, facts.quote_amount)
    zone_ids = ids(facts.declared_zone, facts.damage, facts.quote_zone)
    chronology = bool(
        facts.date
        and facts.quote_date
        and date.fromisoformat(value(facts.quote_date)) < facts.date
    )
    amount_diff = False
    if facts.declared_amount and facts.quote_amount:
        claimed, quote = (
            Decimal(str(value(facts.declared_amount))),
            Decimal(str(value(facts.quote_amount))),
        )
        delta = abs(claimed - quote)
        amount_diff = delta >= Decimal(str(rules.amount_absolute_eur)) and delta / max(
            claimed, Decimal(1)
        ) >= Decimal(str(rules.amount_relative))
    zone_diff = bool(
        facts.declared_zone
        and facts.damage
        and facts.quote_zone
        and related_zones(value(facts.damage), value(facts.quote_zone))
        and not related_zones(value(facts.declared_zone), value(facts.damage))
    )

    def make(rule_id, label, applicable, available, present, weight, evidence_ids):
        status = (
            "not_applicable"
            if not applicable
            else "unavailable"
            if not available
            else "present"
            if present
            else "absent"
        )
        material = status == "present"
        return RiskSignal(
            rule_id=rule_id,
            label=label,
            status=status,
            contribution=weight if material else 0,
            evidence_ids=evidence_ids if applicable else [],
            material=material,
        )

    return [
        make(
            "R-DATE-02",
            "Cohérence chronologique du devis",
            collision,
            len(date_ids) == 2,
            chronology,
            rules.chronology_weight,
            date_ids,
        ),
        make(
            "R-AMT-01",
            "Cohérence du montant avec le devis",
            collision,
            len(amount_ids) == 2,
            amount_diff,
            rules.amount_weight,
            amount_ids,
        ),
        make(
            "R-LOC-01",
            "Cohérence de la zone documentée",
            collision and facts.declared_zone is not None,
            len(zone_ids) >= 3,
            zone_diff,
            rules.zone_weight,
            zone_ids,
        ),
        make(
            "R-FRAUD-01",
            "Récit et type d’événement",
            facts.type == "mechanical_failure",
            facts.description is not None,
            facts.mechanically_contradicted,
            rules.chronology_weight,
            ids(facts.incident_type, facts.description),
        ),
    ]
