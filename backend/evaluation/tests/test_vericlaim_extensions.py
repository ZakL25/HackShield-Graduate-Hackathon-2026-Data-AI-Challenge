import json
import os
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest

from backend.claimlens.extensions.audio import (
    LocalWhisper,
    Segment,
    Transcription,
    analyze_audio,
    extract_facts,
)
from backend.claimlens.extensions.contract_rag import (
    Citation,
    ContractIndex,
    LocalBge,
    split_clauses,
    validate_citations,
)
from backend.claimlens.extensions.decision_letter import (
    LetterInput,
    Reason,
    draft_letter,
)
from backend.claimlens.extensions.evidence import Source
from backend.claimlens.extensions.ocr import Tesseract, extract_pdf
from backend.claimlens.extensions.review import (
    Correction,
    Recalculated,
    ReviewConflict,
    ReviewService,
    Snapshot,
    review_queue,
)
from backend.claimlens.extensions.vision import (
    Context,
    Detection,
    Mask,
    UltralyticsDetector,
    UltralyticsSam,
    fuse_vision,
)
from backend.evaluation.vericlaim_holdout import HOLDOUT_SIZE, _scan_pdf, create_holdout
from backend.evaluation.vericlaim_metrics import (
    _mask_iou,
    _read_jsonl,
    _word_errors,
    score,
)

ROOT = Path(__file__).resolve().parents[3]
CONTRACT = ROOT / "data/synthetic-dataset/contracts/auto-policy-synthetic.md"


def _clauses():
    return split_clauses(CONTRACT.read_text(encoding="utf-8"))


def _png():
    image = pytest.importorskip("PIL.Image")
    with BytesIO() as buffer:
        image.new("RGB", (12, 8), "white").save(buffer, "PNG")
        return buffer.getvalue()


def _pdf_source(payload):
    return Source.from_bytes("doc-quote", payload, "application/pdf")


def test_exhaustive_contract_fallback_and_approved_citations():
    clauses = _clauses()
    result = ContractIndex(clauses).search("mechanical failure", top_k=1)
    assert result.mode == "exhaustive_bm25"
    assert len(result.clauses) == 5
    assert result.clauses[0].clause_id == "C-02"
    excerpt = clauses[1].text
    approval = {("finding-2", "C-02"): frozenset({excerpt})}
    assert validate_citations(
        [Citation("finding-2", "C-02", excerpt)], clauses, approval
    )
    for wrong in (
        Citation("wrong-finding", "C-02", excerpt),
        Citation("finding-2", "C-02", "made-up quote"),
        Citation("finding-2", "C-99", excerpt),
    ):
        with pytest.raises(ValueError):
            validate_citations([wrong], clauses, approval)


def test_hybrid_ranking_runs_encoder_reranker_and_reports_failed_reranker():
    clauses = _clauses()
    encode_calls = []

    def encode(texts, query):
        encode_calls.append(query)
        return [[1, float(text.startswith("Clause C-03"))] for text in texts]

    def rank(query, passages):
        assert query == "a short query"
        return [float(passage.startswith("Clause C-03")) for passage in passages]

    index = ContractIndex(clauses, embed=encode, rerank=rank)
    assert index.search("a short query", top_k=1).clauses[0].clause_id == "C-03"
    assert index.search("a short query").mode == "hybrid_reranked"
    assert encode_calls == [True, False, True]
    failed = ContractIndex(
        clauses, embed=encode, rerank=lambda *_: [float("nan")]
    ).search("collision")
    assert failed.mode == "hybrid_rrf" and failed.limits


def test_vision_fusion_preserves_provenance_and_schema():
    jsonschema = pytest.importorskip("jsonschema")
    raster = _png()
    source = Source.from_bytes("front-image", raster, "image/png")
    candidate = Detection("dent", 0.72, (1, 1, 5, 4))
    contextual = Context(
        "Zone avant partiellement visible.",
        0.57,
        "controlled-test",
        "indéterminée",
        ("Angle partiel",),
        "dent",
        (1, 1, 5, 4),
        True,
    )
    result = fuse_vision(
        source,
        raster,
        "photo",
        detector=lambda _: [candidate],
        segmenter=lambda *_: Mask(12, 8, (13, 3, 80)),
        vlm=lambda _: [contextual],
    )
    assert all(stage.status == "completed" for stage in result.stages)
    primary, mask, context = result.evidence
    assert mask["attributes"]["detection_evidence_id"] == primary["evidence_id"]
    assert context["attributes"]["related_detection_ids"] == [primary["evidence_id"]]
    assert context["attributes"]["cached"] is True
    schema = json.loads((ROOT / "contracts/evidence-store.schema.json").read_text())
    jsonschema.validate(
        {
            "claim_id": "test-synthetic",
            "domain": "auto",
            "evidences": list(result.evidence),
            "fraud": {"score": 0, "signals": []},
            "consistency": {"status": "ambiguous", "issues": []},
        },
        schema,
    )
    assert len({item["evidence_id"] for item in result.evidence}) == 3


def test_vision_fallback_keeps_only_actual_context(tmp_path):
    raster = _png()
    source = Source.from_bytes("doc", raster, "image/png")
    result = fuse_vision(
        source,
        raster,
        "other_raster",
        detector=UltralyticsDetector(tmp_path / "missing.pt"),
        vlm=lambda _: [Context("Vue partielle confirmée.", 0.6, "controlled-test")],
    )
    assert [(stage.name, stage.status) for stage in result.stages] == [
        ("image_decode", "completed"),
        ("yolo_world", "unavailable"),
        ("sam", "skipped"),
        ("vlm_context", "completed"),
    ]
    assert len(result.evidence) == 1
    assert not result.evidence[0]["attributes"]["related_detection_ids"]
    invalid = fuse_vision(source, raster, "svg_illustration")
    assert invalid.stages[0].status == "failed" and not invalid.evidence


def test_real_vision_on_svg_and_independent_sam_prompt():
    local_weights = os.getenv("CLAIMLENS_TEST_VISION_WEIGHTS")
    raster_path = os.getenv("CLAIMLENS_TEST_VISION_PNG")
    if not local_weights or not raster_path:
        pytest.skip("Local vision weights and trusted SVG raster not configured")
    ultralytics = pytest.importorskip("ultralytics")
    image_module = pytest.importorskip("PIL.Image")
    weights = Path(local_weights)
    ultralytics.settings.update({"weights_dir": str(weights), "sync": False})
    raster = Path(raster_path).read_bytes()
    svg = (ROOT / "data/sample-claim/damage-front-bumper.svg").read_bytes()
    source = Source.from_bytes("official-front", svg, "image/svg+xml")
    sam = UltralyticsSam(weights / "sam_b.pt")
    result = fuse_vision(
        source,
        raster,
        "svg_illustration",
        detector=UltralyticsDetector(weights / "yolov8s-worldv2.pt"),
        segmenter=sam,
        verified_svg_digest=source.digest,
    )
    assert result.stages[1].status == "completed", result.stages
    with image_module.open(BytesIO(raster)) as image:
        # A known box exercises SAM directly even when YOLO produces no candidates.
        width, height = image.size
        mask = sam(image, (width * 0.2, height * 0.22, width * 0.8, height * 0.8))
        assert mask is not None and (mask.width, mask.height) == image.size


def test_real_bge_hybrid_retrieval_on_synthetic_clause():
    directory = os.getenv("CLAIMLENS_TEST_BGE_DIR")
    if not directory:
        pytest.skip("Local BGE model snapshots not configured")
    pytest.importorskip("sentence_transformers")
    models = LocalBge(
        str(Path(directory) / "bge-large-en-v1.5"),
        str(Path(directory) / "bge-reranker-v2-m3"),
    )
    result = ContractIndex(
        _clauses(), embed=models.encode, rerank=models.rerank
    ).search(
        "Is mechanical failure without an insured collision excluded from collision damage coverage?",
        top_k=2,
    )
    assert result.mode == "hybrid_reranked", result.limits
    assert "C-02" in {clause.clause_id for clause in result.clauses}


def test_whisper_optional_and_conservative_structured_comparison():
    assert analyze_audio(None, None, None, {}).stage.status == "skipped"
    audio = b"test double input"
    source = Source.from_bytes("voice", audio, "audio/wav")
    segments = (
        Segment(0.02, 2.1, "Accident le 20 novembre 2026. Impact avant."),
        Segment(2.1, 4.8, "Mon estimation est de 4 200,50 euros."),
        Segment(4.8, 6.9, "Je ne pense pas que le choc arrière soit lié au sinistre."),
        Segment(6.9, 8.9, "Le devis date du 21/11/2026 et mentionne l’accident."),
    )
    result = analyze_audio(
        source,
        audio,
        lambda _: Transcription("controlled-test", "fr", segments),
        {
            "incident_date": ("2026-11-20",),
            "damage_zone": ("arrière",),
            "declared_amount_eur": ("4200.50",),
        },
    )
    assert {item.field: item.status for item in result.comparisons} == {
        "incident_date": "agreement",
        "damage_zone": "discrepancy_to_review",
        "declared_amount_eur": "agreement",
    }
    assert result.stage.status == "completed" and len(result.facts) == 3
    assert all(item["source_type"] == "audio" for item in result.evidence)
    assert analyze_audio(source, audio, None, {}).stage.status == "unavailable"
    assert not extract_facts((Segment(0, 1, "Montant déclaré : -1200 euros."),))


def test_ocr_degrades_per_page_and_preserves_source():
    pytest.importorskip("pypdf")
    pytest.importorskip("pypdfium2")
    pytest.importorskip("PIL")
    payload = _scan_pdf("DEVIS SYNTHETIQUE\nTotal : 4200 EUR")
    source = _pdf_source(payload)
    unavailable = extract_pdf(source, payload)
    assert unavailable.pages[0].stage.status == "unavailable"
    unreadable = extract_pdf(source, payload, lambda _: ("bruit", 0.1))
    assert (
        unreadable.pages[0].stage.status == "failed"
        and unreadable.pages[0].evidence is None
    )
    success = extract_pdf(source, payload, lambda _: ("DEVIS SYNTHETIQUE", 0.83))
    assert success.pages[0].evidence["source_ref"] == "document:doc-quote#page=1"
    corrupted = b"%PDF-1.5\n%%EOF"
    assert extract_pdf(_pdf_source(corrupted), corrupted).stage.status == "failed"


def test_real_ocr_synthetic_scan():
    tessdata = os.getenv("CLAIMLENS_TEST_TESSDATA")
    if not tessdata:
        pytest.skip("Local Tesseract language packs not configured")
    pytest.importorskip("tesserocr")
    payload = _scan_pdf("DEVIS SYNTHETIQUE\nDate : 2026-11-21\nTotal TTC : 4200 EUR")
    result = extract_pdf(_pdf_source(payload), payload, Tesseract(Path(tessdata)))
    assert result.stage.status == "completed", result
    evidence = result.pages[0].evidence
    assert evidence["attributes"]["extractor"] == "tesseract"
    assert "4200" in evidence["attributes"]["text"]
    assert evidence["attributes"]["page"] == 1


def test_real_whisper_synthetic_audio():
    model = os.getenv("CLAIMLENS_TEST_WHISPER_MODEL")
    audio = os.getenv("CLAIMLENS_TEST_WHISPER_WAV")
    if not model or not audio:
        pytest.skip("Local Whisper checkpoint and synthetic WAV not configured")
    pytest.importorskip("faster_whisper")
    payload = Path(audio).read_bytes()
    result = analyze_audio(
        Source.from_bytes("voice", payload, "audio/wav"),
        payload,
        LocalWhisper(model),
        {},
    )
    assert result.stage.status == "completed", result.stage
    assert result.transcript.language == "fr"
    assert any(
        "sinistre" in segment.text.lower() for segment in result.transcript.segments
    )


def test_decision_letter_quotes_a_validated_finding_and_distinguishes_zero():
    clauses = _clauses()
    approved = {("finding-1", "C-01"): frozenset({clauses[0].text})}
    reasons = (
        Reason(
            "finding-1",
            "Collision vérifiée.",
            ("ev-fact",),
            (Citation("finding-1", "C-01", clauses[0].text),),
        ),
    )
    result = draft_letter(
        LetterInput(
            "CLM-TEST", 2, "covered", "automatic", reasons, Decimal("0.00"), None, ()
        ),
        evidence_ids=frozenset({"ev-fact"}),
        clauses=clauses,
        approved_spans=approved,
    )
    assert result.decision_version == 2 and result.status == "draft"
    assert "0,00 €" in result.text and "Franchise appliquée" not in result.text
    with pytest.raises(ValueError, match="supporting evidence"):
        draft_letter(
            LetterInput("CLM-TEST", 2, "covered", "automatic", reasons, None, None, ()),
            evidence_ids=frozenset(),
            clauses=clauses,
            approved_spans=approved,
        )


class _ReviewRepo:
    def __init__(self, snapshot):
        self.snapshots = [snapshot]
        self.events = []
        self.race = False

    def current(self, claim_id):
        assert claim_id == self.snapshots[-1].claim_id
        return self.snapshots[-1]

    def compare_and_publish_review(
        self, claim_id, expected_version, result, intervention
    ):
        if self.race or self.current(claim_id).version != expected_version:
            raise ReviewConflict("stale")
        snapshot = Snapshot(
            claim_id,
            expected_version + 1,
            result.decision["route"],
            datetime.now(timezone.utc),
            result.evidence_store,
        )
        self.snapshots.append(snapshot)
        self.events.append(intervention)
        return snapshot


def test_review_keeps_source_version_and_recalculates_with_an_atomic_publish():
    original = {
        "claim_id": "test",
        "domain": "auto",
        "evidences": [
            {
                "source_type": "form",
                "evidence_id": "ev-form",
                "claim": "Date initiale.",
                "source_ref": "document:form#date",
                "confidence": 1,
                "attributes": {"kind": "date", "value": "2026-11-10"},
            },
            {
                "source_type": "form",
                "evidence_id": "ev-derived",
                "claim": "Contrôle dérivé.",
                "attributes": {"kind": "derived", "derived_from": ["ev-form"]},
            },
        ],
        "fraud": {"score": 0.3, "signals": ["contradiction"]},
        "consistency": {"status": "inconsistent", "issues": ["date"]},
    }
    published = datetime.now(timezone.utc)
    repo = _ReviewRepo(Snapshot("test", 1, "human_review", published, original))
    before = deepcopy(original)
    calls = []

    def recompute(store):
        calls.append(store)
        assert store["fraud"] == {"score": 0, "signals": []}
        assert len(store["evidences"]) == 1
        (corrected,) = store["evidences"]
        assert corrected["attributes"]["value"] == "2026-11-20"
        return Recalculated(
            store, {"route": "automatic", "citations": [corrected["evidence_id"]]}
        )

    service = ReviewService(
        repo,
        recompute,
        lambda claim, source: claim == "test" and source == "document:new#date",
        {("date", "date"): ("value", "date")},
    )
    revision = (
        Correction(
            "ev-form",
            "date",
            "2026-11-20",
            "Date corrigée.",
            "Date lue sur le justificatif.",
            "document:new#date",
        ),
    )
    assert [
        item.claim_id
        for item in review_queue(
            [repo.current("test"), Snapshot("a", 1, "fraud_review", published, {})]
        )
    ] == ["a", "test"]
    repo.race = True
    with pytest.raises(ReviewConflict):
        service.apply("test", 1, "reviewer-1", revision)
    assert not repo.events
    repo.race = False
    result = service.apply("test", 1, "reviewer-1", revision)
    assert result.version == 2 and not review_queue([result])
    assert original == before
    assert repo.events[0].replacements[0][0] == "ev-form"
    with pytest.raises(ReviewConflict):
        service.apply("test", 1, "reviewer-1", revision)
    assert len(calls) == 2


def test_holdout_separates_labels_and_inputs_and_metrics_report_scope(tmp_path):
    pytest.importorskip("PIL")
    # Structural dry run with a known disposable seed. Never used as benchmark data.
    report = create_holdout(tmp_path / "split", b"test-only" * 10)
    cases = _read_jsonl(tmp_path / "split/inputs/cases.jsonl")
    labels = _read_jsonl(tmp_path / "split/labels/labels.jsonl")
    assert report["cases"] == HOLDOUT_SIZE == len(cases) == len(labels) == 200
    assert cases.keys() == labels.keys()
    assert all(
        "decision" not in case and "scenario" not in case for case in cases.values()
    )
    assert sorted(report["scenario_counts"].values()) == [50] * 4
    assert any(label["modalities"].get("scanned_pdf") for label in labels.values())
    case_id, label = next(
        (key, label) for key, label in labels.items() if label["decision"]["suspect"]
    )
    observation = {
        "status": "completed",
        "mode": "controlled",
        "cached": False,
        "elapsed_ms": 13,
        "decision": {
            "coverage_decision": "covered",
            "fraud_risk": "low",
            "route": "automatic",
            "eligible_amount_eur": 0,
        },
    }
    metrics = score({case_id: label}, {case_id: observation})
    assert metrics["false_negatives"] == [
        {"case_id": case_id, "mode": "controlled", "cached": False}
    ]
    assert metrics["groups"][0]["latency"] == {"n": 1, "mean_ms": 13, "p95_ms": 13}
    assert metrics["groups"][0]["cost_eur"]["mean_known"] is None
    assert "authorized_photo" in metrics["untested_modalities"]
    assert _word_errors("Le devis est arrivé.", "Le devis est signé.") == (1, 4)
    with pytest.raises(ValueError, match="hors|dehors"):
        create_holdout(ROOT / "unpublished", b"test-only" * 10)


def test_holdout_does_not_publish_partial_files(tmp_path):
    pytest.importorskip("PIL")

    def invalid_speech(_):
        return b"incomplete audio"

    target = tmp_path / "split"
    with pytest.raises(ValueError, match="WAV"):
        create_holdout(target, b"test-only" * 10, size=4, speech=invalid_speech)
    assert not target.exists()


def test_mask_metric_measures_aligned_intersection():
    mask = {"width": 4, "height": 2, "encoding": "rle-row-major", "counts": [1, 2, 5]}
    shifted = {**mask, "counts": [2, 2, 4]}
    assert _mask_iou(mask, mask) == 1
    assert _mask_iou(mask, shifted) == pytest.approx(1 / 3)
    assert _mask_iou(mask, {**mask, "width": 8}) is None
