"""FastAPI analysis from multipart input through persisted versions."""

import json
from threading import Event
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.claimlens.config import Settings


@pytest.fixture
def http(tmp_path):
    app = create_app(Settings(tmp_path, ("http://localhost:3000",), "reviewer-unit"))
    with TestClient(app) as client:
        yield client


def wait_run(client, claim_id: str, run_id: str):
    deadline = monotonic() + 8
    while monotonic() < deadline:
        response = client.get(f"/api/claims/{claim_id}/runs/{run_id}")
        assert response.status_code == 200, response.text
        record = response.json()
        if record["status"] in {"completed", "failed"}:
            return record
        sleep(0.02)
    raise AssertionError("L’analyse n’a pas atteint d’état terminal.")


def import_case(client, claim_id: str):
    created = client.post("/api/claims", files={"case_id": (None, claim_id)})
    assert created.status_code == 201, created.text
    run = client.post(f"/api/claims/{claim_id}/process")
    assert run.status_code == 202, run.text
    outcome = wait_run(client, claim_id, run.json()["run_id"])
    assert outcome["status"] == "completed", outcome
    return outcome


def test_api_all_four_cases_and_dashboard(http):
    cases = {
        "CLM-SYN-001": ("covered", "automatic", "low"),
        "CLM-SYN-002": ("undetermined", "human_review", "unknown"),
        "CLM-SYN-003": ("undetermined", "fraud_review", "high"),
        "CLM-SYN-004": ("not_covered", "automatic", "low"),
    }
    assert {
        item["case_id"] for item in http.get("/api/claims/official-cases").json()
    } == cases.keys()
    for identifier, expected in cases.items():
        run = import_case(http, identifier)
        answer = http.get(f"/api/claims/{identifier}/decision").json()
        assert (
            tuple(answer[key] for key in ("coverage_decision", "route", "fraud_risk"))
            == expected
        )
        assert run["version"] == answer["version"] == 1
        assert run["events"][-1]["step"] == "done"
    dashboard = http.get("/api/dashboard/summary").json()
    assert dashboard["processed"] == 4 and dashboard["review_rate"] == 0.5
    assert dashboard["mean_latency_ms"] > 0 and dashboard["mean_cost_eur"] is None
    assert http.get("/api/claims?route=fraud_review").json()["total"] == 1


def test_sse_resume_provenance_graph_and_draft_letter(http):
    claim_id = "CLM-SYN-001"
    run = import_case(http, claim_id)
    stream = http.get(
        f"/api/claims/{claim_id}/events",
        params={"run_id": run["run_id"]},
        headers={"Last-Event-ID": str(run["events"][-2]["sequence"])},
    )
    assert stream.headers["content-type"].startswith("text/event-stream")
    assert stream.text.count("event: ") == 1 and "event: done" in stream.text
    evidence = http.get(f"/api/claims/{claim_id}/evidence").json()
    reference = next(
        item
        for item in evidence["evidences"]
        if item["attributes"]["kind"] == "incident_date"
    )
    source = http.get(
        f"/api/claims/{claim_id}/evidence/{reference['evidence_id']}/source"
    )
    assert source.json()["text"] == "2026-11-17"
    assert (
        http.get(
            f"/api/claims/CLM-SYN-004/evidence/{reference['evidence_id']}/source"
        ).status_code
        == 404
    )
    graph = http.get(f"/api/claims/{claim_id}/graph").json()
    nodes = {item["id"] for item in graph["nodes"]}
    assert all(
        item["source"] in nodes and item["target"] in nodes for item in graph["edges"]
    )
    letter = http.get(f"/api/claims/{claim_id}/letter").json()
    assert letter["status"] == "draft" and letter["decision_version"] == 1
    assert "1 550,00 €" in letter["text"] and {"C-01", "C-05"} <= set(
        letter["clause_ids"]
    )


def test_replay_publishes_a_new_version_after_immutable_document_upload(http):
    claim_id = "CLM-SYN-002"
    import_case(http, claim_id)
    quote = (
        "Montant total TTC: 4200 EUR\nDate du devis: 2026-11-23\nZone: avant\n".encode()
    )
    addition = http.post(
        f"/api/claims/{claim_id}/documents",
        files={"file": ("nouveau-devis.txt", quote, "text/plain")},
    )
    assert addition.status_code == 202, addition.text
    new = wait_run(http, claim_id, addition.json()["run"]["run_id"])
    assert new["version"] == 2
    history = http.get(f"/api/claims/{claim_id}/versions").json()
    assert history["chain_valid"] and len(history["items"]) == 2
    assert history["items"][1]["trigger"].startswith("evidence_added:")
    diff = http.get(
        f"/api/claims/{claim_id}/versions/diff", params={"from": 1, "to": 2}
    ).json()
    assert diff["evidence_added"] and "R-QUOTE-01" in diff["rules_resolved"]
    current = http.get(f"/api/claims/{claim_id}/evidence", params={"version": 2}).json()
    entry = next(
        item
        for item in current["evidences"]
        if item["attributes"]["kind"] == "quote_amount"
    )
    assert (
        http.get(
            f"/api/claims/{claim_id}/evidence/{entry['evidence_id']}/source",
            params={"version": 1},
        ).status_code
        == 404
    )


def test_isolated_what_if_and_persistent_human_intervention(http):
    claim_id = "CLM-SYN-003"
    import_case(http, claim_id)
    evidence = http.get(f"/api/claims/{claim_id}/evidence").json()["evidences"]
    declared = next(
        item for item in evidence if item["attributes"]["kind"] == "declared_amount"
    )
    quote = next(
        item for item in evidence if item["attributes"]["kind"] == "quote_amount"
    )
    scenario = http.post(
        f"/api/claims/{claim_id}/whatif",
        json={
            "base_version": 1,
            "operations": [
                {
                    "operation": "replace",
                    "evidence_id": declared["evidence_id"],
                    "field": "amount_eur",
                    "value": 1850,
                },
            ],
        },
    )
    assert scenario.status_code == 200, scenario.text
    actual = scenario.json()
    assert (
        actual["what_if"]
        and actual["after"]["risk"]["score"] == 0.3
        and actual["after"]["route"] == "fraud_review"
    )
    assert len(http.get(f"/api/claims/{claim_id}/versions").json()["items"]) == 1
    assert http.get("/api/review/queue?route=fraud_review").json()["total"] == 1
    edits = {
        "expected_version": 1,
        "corrections": [
            {
                "evidence_id": declared["evidence_id"],
                "field": "amount_eur",
                "value": "1850",
                "statement": "Montant rectifié à 1850 EUR.",
                "reason": "Montant confirmé par le devis.",
                "supporting_ref": quote["source_ref"],
            }
        ],
    }
    result = http.post(f"/api/claims/{claim_id}/review/corrections", json=edits)
    assert result.status_code == 201, result.text
    version = result.json()
    assert (
        version["version"] == 2
        and version["intervention"]["actor_id"] == "reviewer-unit"
    )
    assert version["decision"]["risk"]["score"] == 0.3
    assert http.get(f"/api/claims/{claim_id}/versions").json()["chain_valid"]
    assert (
        http.post(f"/api/claims/{claim_id}/review/corrections", json=edits).status_code
        == 409
    )


def test_conflicting_run_and_failure_keep_previous_decision(http, monkeypatch):
    claim_id = "CLM-SYN-001"
    import_case(http, claim_id)
    entered, release = Event(), Event()

    def blocked(*_args, **_kwargs):
        entered.set()
        release.wait(5)
        raise ValueError("controlled processing failure")

    monkeypatch.setattr(http.app.state.service.pipeline, "analyze", blocked)
    try:
        launched = http.post(f"/api/claims/{claim_id}/process")
        assert launched.status_code == 202 and entered.wait(2)
        assert http.post(f"/api/claims/{claim_id}/process").status_code == 409
        assert (
            http.post(
                f"/api/claims/{claim_id}/documents",
                files={"file": ("new.txt", b"content", "text/plain")},
            ).status_code
            == 409
        )
    finally:
        release.set()
    terminal = wait_run(http, claim_id, launched.json()["run_id"])
    assert (
        terminal["status"] == "failed"
        and terminal["error"]["code"] == "analysis_failed"
    )
    assert terminal["events"][-1]["step"] == "failed"
    assert http.get(f"/api/claims/{claim_id}/decision").json()["version"] == 1
    assert len(http.get(f"/api/claims/{claim_id}").json()["documents"]) == 3


def test_redteam_reports_measured_robustness_checks(http):
    assert http.get("/api/redteam/results").json()["status"] == "not_run"
    response = http.post("/api/redteam/run")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "completed"
    assert len(result["cases"]) == 7 and all(
        case["status"] == "pass" for case in result["cases"]
    ), result
    assert http.get("/api/redteam/results").json() == result


def test_error_envelope_and_version_persist_after_restart(tmp_path):
    settings = Settings(tmp_path, (), "reviewer-test")
    with TestClient(create_app(settings)) as client:
        assert (
            client.post(
                "/api/claims",
                files={"declaration": ("bad.json", b"not-json", "application/json")},
            ).json()["error"]["code"]
            == "invalid_declaration"
        )
        import_case(client, "CLM-SYN-001")
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/claims/CLM-SYN-001/versions").json()["chain_valid"]
        assert client.get("/api/claims/CLM-SYN-001/decision").json()["version"] == 1


def test_audit_detects_tampering_and_rejects_the_altered_version(http):
    identifier = "CLM-SYN-001"
    import_case(http, identifier)
    with http.app.state.service.store.connect(write=True) as db:
        old = db.execute(
            "SELECT snapshot FROM versions WHERE claim_id=?", (identifier,)
        ).fetchone()
        payload = json.loads(old[0])
        payload["decision"]["eligible_amount_eur"] = 10
        db.execute(
            "UPDATE versions SET snapshot=? WHERE claim_id=?",
            (json.dumps(payload), identifier),
        )
    assert http.get(f"/api/claims/{identifier}/versions").json()["chain_valid"] is False
    response = http.get(f"/api/claims/{identifier}/decision")
    assert (
        response.status_code == 409
        and response.json()["error"]["code"] == "version_integrity_error"
    )
