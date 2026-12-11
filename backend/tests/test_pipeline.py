"""Official development cases and evidence verification across the pipeline."""

import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from PIL import Image

from backend.claimlens.config import ROOT, Settings
from backend.claimlens.decision import decide
from backend.claimlens.extensions.evidence import Source
from backend.claimlens.ingest import ClaimError, build_document
from backend.claimlens.pipeline import Pipeline
from backend.claimlens.schemas import EvidenceStore
from backend.claimlens.validation import CitationError, validate_citations

LABELS = json.loads(
    (ROOT / "data/synthetic-dataset/expected-results.json").read_text(encoding="utf-8")
)


@pytest.fixture
def pipeline(tmp_path):
    return Pipeline(Settings(tmp_path, (), "test-reviewer"))


@pytest.mark.parametrize("expected", LABELS, ids=[row["claim_id"] for row in LABELS])
def test_official_case(pipeline, expected):
    bundle = pipeline.catalog.official(expected["claim_id"])
    analysis = pipeline.analyze(bundle)
    result = analysis.decision
    for field in ("coverage_decision", "route", "fraud_risk"):
        assert getattr(result, field) == expected[field]
    assert set(expected["required_citations"]) <= set(result.clause_ids)
    if result.coverage_decision == "covered":
        assert result.eligible_amount_eur == 1550
        assert result.deductible_applied_eur == 300
    else:
        assert result.eligible_amount_eur is None
    schema = json.loads(
        (ROOT / "contracts/evidence-store.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator(schema).validate(
        analysis.assessment.store.model_dump(mode="json")
    )
    assert all(
        item.input_kind == "svg_illustration" for item in analysis.extensions.vision
    )
    validate_citations(analysis.assessment.store, result, result.explanation)


def test_arbitrator_requires_no_files_and_ignores_case_identity(pipeline, monkeypatch):
    actual = pipeline.analyze(pipeline.catalog.official("CLM-SYN-001"))
    contents = actual.assessment.store.model_dump()
    contents["claim_id"] = "a-different-id"
    store = EvidenceStore.model_validate(contents)

    def no_read(*_args, **_kwargs):
        raise AssertionError("L’arbitre n’a pas accès aux fichiers bruts")

    monkeypatch.setattr(Path, "open", no_read)
    monkeypatch.setattr("builtins.open", no_read)
    produced = decide(store)
    assert produced.model_dump(
        exclude={"claim_id"}
    ) == actual.assessment.decision.model_dump(exclude={"claim_id"})


def test_citations_fail_closed_on_wrong_rule_and_changed_explanation(pipeline):
    actual = pipeline.analyze(pipeline.catalog.official("CLM-SYN-001"))
    decision = actual.decision
    wrong = decision.findings[0].model_copy(update={"clause_ids": ["C-02"]})
    invalid = decision.model_copy(update={"findings": [wrong, *decision.findings[1:]]})
    with pytest.raises(CitationError):
        validate_citations(actual.assessment.store, invalid)
    original = decision.explanation.assertions
    false_statement = original[0].model_copy(update={"text": "Montant de 10 EUR."})
    with pytest.raises(CitationError):
        validate_citations(
            actual.assessment.store,
            decision,
            decision.explanation.model_copy(
                update={"assertions": [false_statement, *original[1:]]}
            ),
        )


def test_upload_confinement_and_mime_validation(pipeline):
    for name, content in [
        ("../quote.txt", b"test"),
        ("fake.png", b"not image"),
        ("asset.svg", b"<svg/>"),
    ]:
        with pytest.raises(ClaimError):
            build_document(name, content, pipeline.config)


def test_upload_decoder_is_independent_of_model_patches(pipeline, monkeypatch):
    picture = BytesIO()
    Image.new("RGB", (24, 24), "white").save(picture, "PNG")

    def altered_open(*_args, **_kwargs):
        raise AssertionError("A model replaced the global decoder")

    monkeypatch.setattr(Image, "open", altered_open)
    assert (
        build_document(
            "verified.png", picture.getvalue(), pipeline.config
        ).document.mime_type
        == "image/png"
    )
    with pytest.raises(ClaimError, match="illisible"):
        build_document("invalid.png", b"not an image", pipeline.config)


def test_zero_detections_does_not_establish_damage_absence(pipeline):
    picture = BytesIO()
    Image.new("RGB", (30, 30), "white").save(picture, "PNG")
    image = build_document("synthetic.png", picture.getvalue(), pipeline.config)
    pipeline.vision.detector = lambda _raster: []
    initial = pipeline.catalog.official("CLM-SYN-001")
    actual = pipeline.analyze(
        replace(
            initial,
            documents=tuple(
                doc
                for doc in initial.documents
                if doc.document.mime_type != "image/svg+xml"
            )
            + (image,),
        )
    )
    assert actual.decision.route == "human_review"
    assert actual.extensions.vision == []
    assert (
        Source.from_bytes(image.document.document_id, image.content, "image/png").digest
        == image.document.sha256
    )


def test_controlled_vlm_projection_cache_and_bypass(tmp_path):
    settings = Settings(
        tmp_path,
        (),
        "test-reviewer",
        vision_url="http://127.0.0.1:14001/v1/chat/completions",
        vision_model="controlled",
    )
    pipeline = Pipeline(settings)
    calls = []
    picture = BytesIO()
    Image.new("RGB", (30, 30), "white").save(picture, "PNG")
    image = build_document("synthetic.png", picture.getvalue(), pipeline.config)
    bundle = pipeline.catalog.official("CLM-SYN-001")
    bundle = replace(
        bundle,
        documents=tuple(
            doc for doc in bundle.documents if doc.document.mime_type != "image/svg+xml"
        )
        + (image,),
    )

    def transport(request, *, timeout):
        calls.append(json.loads(request.data))
        visual = {
            "text": "Pièce synthétique contrôlée : marque avant gauche.",
            "observed_damage": "visible",
            "zone": "avant gauche",
            "confidence": 0.9,
            "severity": "minor",
            "limits": [],
        }
        return BytesIO(
            json.dumps(
                {"choices": [{"message": {"content": json.dumps(visual)}}]}
            ).encode()
        )

    pipeline.vision.vlm._transport = transport
    first = pipeline.analyze(bundle)
    second = pipeline.analyze(bundle)
    third = pipeline.analyze(bundle, bypass_cache=True)
    assert all(
        result.decision.coverage_decision == "covered"
        for result in (first, second, third)
    )
    assert len(calls) == 2
    assert any(
        stage.name == "vlm_context" and stage.status == "cached"
        for stage in second.extensions.stages
    )
    assert any(
        stage.name == "vlm_context" and stage.status == "completed"
        for stage in third.extensions.stages
    )
