"""French parsing, decision citations and optional region corroboration regressions."""

from io import BytesIO

import pytest
from PIL import Image

from backend.claimlens.config import Settings
from backend.claimlens.extensions.audio import Segment, extract_facts
from backend.claimlens.extensions.evidence import Source
from backend.claimlens.extensions.vision import Context, Detection, Mask, fuse_vision
from backend.claimlens.pipeline import Pipeline
from backend.claimlens.validation import CitationError, validate_citations
from backend.claimlens.vision import VisualReading, _roi, _validate_damage_context


@pytest.mark.parametrize(
    ("spoken", "expected"),
    [
        (
            "J'évalue les réparations à deux mille soixante-quatorze euros et dix-sept centimes.",
            {"declared_amount_eur": "2074.17"},
        ),
        (
            "Le sinistre date du vingt-deux février deux mille vingt-quatre.",
            {"incident_date": "2024-02-22"},
        ),
        (
            "La tôle est cabossée sur l'aile arrière du côté gauche.",
            {"damage_zone": "arrière gauche"},
        ),
        ("J'estime exactement 1.275,60 euros.", {"declared_amount_eur": "1275.60"}),
        (
            "Le contrat date du 11/06/2024. Le devis est de 1 937 euros. Le choc à l'arrière est incertain.",
            {},
        ),
        (
            "Je néglige le document du 3 avril 2023. Collision le 2025-04-19.",
            {"incident_date": "2025-04-19"},
        ),
    ],
)
def test_french_context_and_normalization(spoken, expected):
    facts = extract_facts((Segment(0, 6, spoken),))
    assert {fact.field: fact.value for fact in facts} == expected
    assert all(fact.quote in spoken for fact in facts)


def test_audio_fact_spanning_timestamp_boundary():
    facts = extract_facts(
        (
            Segment(0, 1, "J'estime à mille"),
            Segment(1.2, 2.4, "deux cent trente euros."),
        )
    )
    (amount,) = facts
    assert (amount.value, amount.segment_index, amount.last_segment_index) == (
        "1230.00",
        0,
        1,
    )
    assert not extract_facts(
        (
            Segment(0, 1, "J'estime à mille"),
            Segment(4, 5, "deux cent trente euros."),
        )
    )


def test_citations_require_every_clause_and_explanation(tmp_path):
    pipeline = Pipeline(Settings(tmp_path, (), "test-citations"))
    prior = pipeline.analyze(pipeline.catalog.official("CLM-SYN-001"))
    store, publication = prior.assessment.store, prior.decision
    validate_citations(store, publication, publication.explanation)
    with pytest.raises(CitationError, match="citations"):
        validate_citations(
            store,
            publication.model_copy(update={"citations": publication.citations[:-1]}),
        )
    shortened = publication.explanation.model_copy(
        update={"assertions": publication.explanation.assertions[:-1]}
    )
    with pytest.raises(CitationError, match="explication"):
        validate_citations(store, publication, shortened)
    duplicate = store.model_copy(
        update={"evidences": [*store.evidences, store.evidences[0]]}
    )
    with pytest.raises(CitationError, match="ambigu"):
        validate_citations(duplicate, publication)


def test_vlm_region_corroboration_is_geometric_only():
    target = BytesIO()
    Image.new("RGB", (32, 20), "white").save(target, "PNG")
    image = target.getvalue()
    source = Source.from_bytes("image", image, "image/png")
    detection = Detection("scratch", 0.91, (1, 2, 20, 12))
    context = Context(
        "Rayure visible.",
        0.6,
        "controlled",
        category="paint_scratch",
        bbox=(1, 2, 20, 12),
    )
    result = fuse_vision(
        source, image, "photo", detector=lambda _: [detection], vlm=lambda _: [context]
    )
    candidate, supported_context = result.evidence
    assert supported_context["attributes"]["related_detection_ids"] == [
        candidate["evidence_id"]
    ]
    assert all(
        item["attributes"]["kind"] != "damage_observation" for item in result.evidence
    )


def test_context_guard_rejects_inverted_box():
    reading = VisualReading(
        text="Rayure visible.",
        observed_damage="visible",
        zone=None,
        confidence=0.7,
        severity="minor",
        limits=[],
        damage_category="paint_scratch",
        region_normalized=(0.8, 0.2, 0.1, 0.4),
    )
    with pytest.raises(ValueError, match="Région"):
        _validate_damage_context(reading)


@pytest.mark.parametrize(
    ("category", "bbox", "accepted"),
    [
        ("dent", (0, 0, 20, 10), True),
        ("hole", (0, 0, 20, 10), False),
        ("dent", (25, 10, 30, 18), False),
    ],
)
def test_guided_context_requires_spatial_and_category_agreement(
    category, bbox, accepted
):
    target = BytesIO()
    Image.new("RGB", (32, 20), "white").save(target, "PNG")
    raster = target.getvalue()
    source = Source.from_bytes("image", raster, "image/png")
    detection = Detection("dent", 0.9, (0, 0, 20, 10), Mask(32, 20, (69, 4, 567)))

    def guided(image, detections):
        assert detections == (detection,)
        coordinates, roi = _roi(image, detection)
        assert coordinates == (4 / 32, 1 / 20, 10 / 32, 4 / 20)
        with Image.open(BytesIO(roi)) as crop:
            assert crop.size == (6, 3)
        return [
            Context(
                "Bosse sur une aile.",
                0.7,
                "controlled",
                category=category,
                bbox=bbox,
                vehicle_part="aile",
            )
        ]

    result = fuse_vision(
        source, raster, "photo", detector=lambda _: [detection], guided_vlm=guided
    )
    assert [e["attributes"]["kind"] for e in result.evidence] == (
        ["damage_candidate", "damage_mask", "visual_context"]
        if accepted
        else ["damage_candidate", "damage_mask"]
    )
    assert result.stages[-1].status == ("completed" if accepted else "failed")
    if accepted:
        assert result.evidence[-1]["attributes"]["vehicle_part"] == "aile"
        assert result.evidence[-1]["attributes"]["related_detection_ids"] == [
            result.evidence[0]["evidence_id"]
        ]
