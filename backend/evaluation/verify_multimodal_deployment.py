"""Exercise the running local API with actual multimodal inference."""

import argparse
import json
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from time import monotonic, perf_counter, sleep
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from PIL import Image, ImageDraw, ImageFont

from backend.claimlens.config import ROOT, load_config
from backend.claimlens.ingest import Catalog
from backend.claimlens.schemas import Decision, EvidenceStore, ExtensionReport, RunEvent
from backend.claimlens.validation import validate_citations, validate_store


def scanned_quote(claim):
    page = Image.new("RGB", (1000, 500), "white")
    date = claim.incident.date + timedelta(days=1)
    zone = claim.incident.damage_zone.upper()
    ImageDraw.Draw(page).multiline_text(
        (65, 55),
        f"DEVIS SYNTHETIQUE\nDate : {date}\nZone : {zone}\nTotal TTC : {claim.estimated_amount_eur:.2f} EUR",
        fill="black",
        font=ImageFont.load_default(size=38),
        spacing=24,
    )
    result = BytesIO()
    page.save(
        result,
        format="PDF",
        resolution=150,
        save_all=True,
        append_images=[Image.new("RGB", page.size, "white")],
    )
    return result.getvalue()


def request(client, method, path, **options):
    response = client.request(method, path, **options)
    response.raise_for_status()
    return response


def events_from(text):
    events = []
    for message in text.split("\n\n"):
        lines = dict(
            line.split(": ", 1) for line in message.splitlines() if ": " in line
        )
        if "data" in lines:
            payload = RunEvent.model_validate_json(lines["data"])
            assert int(lines["id"]) == payload.sequence
            events.append((lines["event"], payload))
    assert events and events[-1][0] == "done", "SSE terminal event missing"
    sequences = [event.sequence for _, event in events]
    assert sequences == sorted(set(sequences))
    return events


def process(client, identifier):
    base = f"/api/claims/{identifier}"
    started = perf_counter()
    run = request(client, "POST", base + "/process").json()["run_id"]
    deadline = monotonic() + 240
    while monotonic() < deadline:
        details = request(client, "GET", f"{base}/runs/{run}").json()
        if details["status"] in {"completed", "failed"}:
            break
        sleep(0.4)
    assert details["status"] == "completed", details.get("error") or "Run timed out"
    elapsed = (perf_counter() - started) * 1000
    stream = request(client, "GET", base + "/events", params={"run_id": run})
    assert stream.headers["content-type"].startswith("text/event-stream")
    events = events_from(stream.text)
    assert events[-1][1].version == details["version"]
    version = {"version": details["version"]}
    store = EvidenceStore.model_validate(
        request(client, "GET", base + "/evidence", params=version).json()
    )
    decision = Decision.model_validate(
        request(client, "GET", base + "/decision", params=version).json()
    )
    validate_store(store)
    validate_citations(store, decision, decision.explanation)
    report = ExtensionReport.model_validate(
        request(client, "GET", base + "/extensions", params=version).json()
    )
    return decision, store, report, events, elapsed


def verify(client, photo, audio, label, *, backend=None):
    direct = backend or client
    response = direct.options(
        "/api/claims",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        },
    )
    response.raise_for_status()
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    remote_schema = request(direct, "GET", "/openapi.json").json()
    snapshot = json.loads(
        (ROOT / "contracts/claimlens-openapi.json").read_text(encoding="utf-8")
    )
    assert remote_schema == snapshot, "Running OpenAPI does not match the snapshot"
    if backend:
        assert "ClaimLens" in request(client, "GET", "/").text
    bad = client.post(
        "/api/claims", files={"declaration": ("bad.json", b"{}", "application/json")}
    )
    assert bad.status_code == 422 and bad.json()["error"]["code"]

    catalog_claim = Catalog(load_config()).official("CLM-SYN-001").claim
    claim = catalog_claim.model_copy(
        update={
            "claim_id": f"CLM-MULTIMODAL-{uuid4().hex[:12]}",
            "incident": catalog_claim.incident.model_copy(
                update={"damage_zone": "avant"}
            ),
            "estimated_amount_eur": 1740,
        }
    )
    pdf = scanned_quote(claim)
    request(
        client,
        "POST",
        "/api/claims",
        files=[
            (
                "declaration",
                ("claim.json", claim.model_dump_json(), "application/json"),
            ),
            ("files", ("development.jpg", photo, "image/jpeg")),
            ("files", ("declaration.wav", audio, "audio/wav")),
            ("files", ("quote.pdf", pdf, "application/pdf")),
        ],
    )
    decision, store, report, events, elapsed = process(client, claim.claim_id)
    entries = {item.evidence_id: item for item in store.evidences}
    boxes = [
        item
        for item in report.vision
        if item.extractor == "yolo11-seg" and item.bbox_xyxy_px and not item.mask
    ]
    masks = [
        item for item in report.vision if item.extractor == "yolo11-seg" and item.mask
    ]
    assert boxes and masks, "YOLO11 did not publish both geometry types"
    for found in (*boxes, *masks):
        assert (
            entries[found.evidence_id].attributes["document_hash"]
            == sha256(photo).hexdigest()
        )
        assert found.model_id and found.input_kind != "svg_illustration"
    for found in masks:
        assert set(found.related_evidence_ids) & {item.evidence_id for item in boxes}
        assert sum(found.mask.counts) == found.mask.width * found.mask.height
    assert len(report.audio) == 1 and report.audio[0].language == "fr"
    transcript = report.audio[0]
    assert "sinistre" in " ".join(s.text for s in transcript.segments).casefold()
    assert transcript.evidence_ids
    for identifier in transcript.evidence_ids:
        assert (
            entries[identifier].attributes["document_hash"] == sha256(audio).hexdigest()
        )
    scanned, blank = report.ocr
    assert (
        scanned.page == 1
        and scanned.status == "completed"
        and scanned.extractor == "tesseract"
    )
    assert (
        entries[scanned.evidence_id].attributes["document_hash"]
        == sha256(pdf).hexdigest()
    )
    assert blank.page == 2 and blank.status == "failed" and blank.reason
    rag = report.contract_retrieval
    assert rag.mode == "hybrid_reranked" and len(rag.hits) > 1
    assert all(
        hit.score_type == "reranker" and hit.score is not None for hit in rag.hits
    )
    assert any(item.step == "pdf" and item.status == "partial" for _, item in events)
    assert decision.route == "human_review" and decision.eligible_amount_eur is None
    official = []
    expectations = json.loads(
        (ROOT / "data/synthetic-dataset/expected-results.json").read_text(
            encoding="utf-8"
        )
    )
    for target in expectations:
        case_id = target["claim_id"]
        created = client.post("/api/claims", data={"case_id": case_id})
        if created.status_code != 409:
            created.raise_for_status()
        outcome, _, extension, _, _ = process(client, case_id)
        for field in ("coverage_decision", "route", "fraud_risk"):
            assert getattr(outcome, field) == target[field], (case_id, field)
        assert set(target["required_citations"]) <= set(outcome.clause_ids)
        assert extension.contract_retrieval.mode == "hybrid_reranked"
        official.append({"case_id": case_id, "route": outcome.route, "sse_done": True})
    return {
        "mode": "real",
        "deployment": label,
        "multimodal_elapsed_ms": elapsed,
        "yolo11": {
            "boxes": len(boxes),
            "masks": len(masks),
            "model": boxes[0].model_id,
        },
        "whisper": {
            "model": transcript.model_id,
            "language": transcript.language,
            "segments": len(transcript.segments),
            "keyword_verified": "sinistre",
        },
        "ocr": {
            "engine": scanned.extractor,
            "readable_page": scanned.status,
            "blank_page": blank.status,
        },
        "rag": {"mode": rag.mode, "scored_clauses": len(rag.hits)},
        "decision": {"route": decision.route, "citations": len(decision.citations)},
        "checks": {
            "openapi": True,
            "cors": True,
            "nextjs_relay": backend is not None,
            "citation_validation": True,
            "source_digests": True,
            "sse_done": True,
            "sse_partial_ocr": True,
            "invalid_request_http": bad.status_code,
        },
        "official_cases": official,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument(
        "--relay", help="Optional Next.js loopback URL for all claim and SSE requests"
    )
    parser.add_argument("--photo", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--deployment", choices=("docker_cpu", "windows_local"), required=True
    )
    args = parser.parse_args()
    for address in (args.url, args.relay or args.url):
        url = urlsplit(address)
        if (
            url.scheme != "http"
            or url.hostname not in {"127.0.0.1", "::1"}
            or url.username
            or url.password
            or url.path not in {"", "/"}
            or url.query
            or url.fragment
        ):
            parser.error("Use loopback URLs without credentials")
    with httpx.Client(base_url=args.url, trust_env=False, timeout=15) as client:
        if args.relay:
            with httpx.Client(
                base_url=args.relay, trust_env=False, timeout=20
            ) as relay:
                report = verify(
                    relay,
                    args.photo.read_bytes(),
                    args.audio.read_bytes(),
                    args.deployment,
                    backend=client,
                )
        else:
            report = verify(
                client,
                args.photo.read_bytes(),
                args.audio.read_bytes(),
                args.deployment,
            )
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
