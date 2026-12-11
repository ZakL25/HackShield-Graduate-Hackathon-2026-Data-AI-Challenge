import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from backend.app.main import app
from backend.app.openapi import SNAPSHOT, serialized_openapi
from backend.claimlens.schemas import DecisionCore, EvidenceStore

ROOT = Path(__file__).resolve().parents[2]


def sample():
    return json.loads(
        (ROOT / "data/sample-claim/expected-evidence-store.json").read_text(
            encoding="utf-8"
        )
    )


def test_evidence_store_matches_official_contract():
    schema = json.loads(
        (ROOT / "contracts/evidence-store.schema.json").read_text(encoding="utf-8")
    )
    parsed = EvidenceStore.model_validate(sample())
    Draft202012Validator(schema).validate(parsed.model_dump(mode="json"))
    assert all(
        re.fullmatch(r"ev-[a-z0-9-]+", evidence.evidence_id)
        for evidence in parsed.evidences
    )


@pytest.mark.parametrize(
    "defect", ["duplicate", "uppercase", "confidence", "source_type"]
)
def test_store_rejects_invalid_evidence(defect):
    data = sample()
    evidence = data["evidences"][0]
    if defect == "duplicate":
        data["evidences"].append(dict(evidence))
    elif defect == "uppercase":
        evidence["evidence_id"] = "ev-UPPER"
    elif defect == "confidence":
        evidence["confidence"] = 1.2
    else:
        evidence["source_type"] = "TXT"
    with pytest.raises(ValidationError):
        EvidenceStore.model_validate(data)


def test_decision_invariants_are_separate():
    risk = {
        "score": 0,
        "level": "unknown",
        "threshold": 0.4,
        "signals": [],
        "unavailable_checks": [],
    }
    data = dict(
        claim_id="test",
        coverage_decision="undetermined",
        route="human_review",
        fraud_risk="unknown",
        risk=risk,
        eligible_amount_eur=None,
        deductible_applied_eur=None,
        confidence=0.5,
        needs_human_review=True,
        citations=[],
        clause_ids=[],
        findings=[],
        blockers=[],
    )
    assert DecisionCore.model_validate(data).risk.score == 0
    with pytest.raises(ValidationError):
        DecisionCore.model_validate({**data, "route": "automatic"})


def test_health_responds_and_invalid_request_is_structured():
    client = TestClient(app)
    response = client.get("/api/health")
    assert response.status_code == 200 and response.json()["status"] == "ok"
    invalid = client.get("/api/claims?limit=0")
    assert (
        invalid.status_code == 422
        and invalid.json()["error"]["code"] == "invalid_request"
    )


def test_openapi_snapshot_matches_routes():
    assert SNAPSHOT.read_text(encoding="utf-8") == serialized_openapi()
    spec = app.openapi()
    paths = spec["paths"]
    assert (
        "multipart/form-data" in paths["/api/claims"]["post"]["requestBody"]["content"]
    )
    assert (
        "text/event-stream"
        in paths["/api/claims/{id}/events"]["get"]["responses"]["200"]["content"]
    )
    for model in (
        "ClaimInput",
        "ImageFinding",
        "AudioTranscript",
        "OcrPage",
        "ContractRetrieval",
        "DraftLetter",
        "ReviewRequest",
    ):
        assert model in spec["components"]["schemas"]
