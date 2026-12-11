"""Canonical replay snapshots and SHA-256 chain verification."""

import json
from hashlib import sha256

from .schemas import DecisionVersion, VersionDiff, VersionHistory, VersionSummary
from .whatif import signature


def digest_json(payload) -> str:
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return sha256(canonical.encode("utf-8")).hexdigest()


def snapshot_hash(version: DecisionVersion) -> str:
    return digest_json(version.model_dump(mode="json", exclude={"hash"}))


def seal(**fields) -> DecisionVersion:
    version = DecisionVersion(hash="0" * 64, **fields)
    return version.model_copy(update={"hash": snapshot_hash(version)})


def verify_chain(versions: list[DecisionVersion]) -> bool:
    previous = None
    for index, version in enumerate(versions, start=1):
        if (
            version.version != index
            or version.decision.version != index
            or version.prev_hash != previous
            or snapshot_hash(version) != version.hash
            or version.ruleset_hash != digest_json(version.ruleset)
            or version.decision.claim_id != version.evidence_snapshot.claim_id
        ):
            return False
        previous = version.hash
    return True


def history(versions: list[DecisionVersion]) -> VersionHistory:
    return VersionHistory(
        items=[
            VersionSummary(
                version=item.version,
                timestamp=item.timestamp,
                trigger=item.trigger,
                decision=signature(item.decision),
                intervention=item.intervention,
                hash=item.hash,
            )
            for item in versions
        ],
        chain_valid=verify_chain(versions),
        head_hash=versions[-1].hash if versions else None,
    )


def compare(before: DecisionVersion, after: DecisionVersion) -> VersionDiff:
    left = {item.evidence_id for item in before.evidence_snapshot.evidences}
    right = {item.evidence_id for item in after.evidence_snapshot.evidences}
    previous_rules = {item.rule_id for item in before.decision.findings}
    current_rules = {item.rule_id for item in after.decision.findings}
    revised = [
        (older, item.evidence_id)
        for item in after.evidence_snapshot.evidences
        if isinstance(older := item.attributes.get("supersedes"), str)
        and older in left - right
        and item.evidence_id in right - left
    ]
    return VersionDiff(
        from_version=before.version,
        to_version=after.version,
        evidence_added=sorted(right - left),
        evidence_removed=sorted(left - right),
        evidence_revised=sorted(revised),
        rules_added=sorted(current_rules - previous_rules),
        rules_resolved=sorted(previous_rules - current_rules),
        before=signature(before.decision),
        after=signature(after.decision),
    )
