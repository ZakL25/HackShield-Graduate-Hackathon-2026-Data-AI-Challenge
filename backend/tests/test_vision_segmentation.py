"""Protect the visual evidence boundary with known, explicitly controlled inputs."""

import json
from hashlib import sha256
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageFilter

from backend.app.main import create_app
from backend.claimlens.config import Settings, load_config
from backend.claimlens.extensions.evidence import Source
from backend.claimlens.extensions.vision import (
    VEHIDE_DAMAGE_CLASSES,
    Detection,
    Mask,
    UltralyticsYolo11Seg,
    fuse_vision,
)
from backend.claimlens.ingest import Catalog, build_document
from backend.claimlens.raster import decode_raster
from backend.claimlens.vision import VlmProvider
from backend.evaluation.prepare_vehide import CLASSES, DuplicateIndex, Photo, label
from backend.tests.test_api import wait_run


def jpeg(*, orientation=1, blurred=False):
    image = Image.new("RGB", (32, 24), "#bbbbbb")
    if blurred:
        image = image.filter(ImageFilter.GaussianBlur(8))
    exif = image.getexif()
    exif[274] = orientation
    target = BytesIO()
    image.save(target, format="JPEG", exif=exif)
    return target.getvalue()


def test_exif_grid_matches_display_orientation():
    image = decode_raster(jpeg(orientation=6), "image/jpeg")
    assert image.size == (24, 32)
    assert image.getexif().get(274) is None


@pytest.mark.parametrize(
    "message",
    [
        "AVR",
        "GSP: 43028",
        "ABC-123 XY",
        "horodatage de la photo",
        "EXAMPLE.COM, numéro de série du véhicule",
    ],
)
def test_vlm_rejects_overlay_text_without_caching(tmp_path, message):
    settings = Settings(
        tmp_path,
        (),
        "test",
        vision_url="http://127.0.0.1:8080/v1/chat/completions",
        vision_model="controlled-vision-test",
    )
    reading = {
        "text": message,
        "observed_damage": "visible",
        "zone": "avant gauche",
        "confidence": 0.99,
        "severity": "severe",
        "limits": [],
    }
    payload = {"choices": [{"message": {"content": json.dumps(reading)}}]}
    attempts = []

    def transport(*_args, **_kwargs):
        attempts.append(True)
        return BytesIO(json.dumps(payload).encode())

    config = load_config()
    image = jpeg()
    document = build_document("controlled-photo.jpg", image, config)
    provider = VlmProvider(settings, config, transport=transport)
    for _ in range(2):
        with pytest.raises(ValueError, match="périmètre"):
            provider.observe(document, image, "image/jpeg", bypass=False)
    assert len(attempts) == 2


def test_yolo11_rejects_unapproved_or_invalid_weight_file(tmp_path):
    image = jpeg()
    source = Source.from_bytes("image-test", image, "image/jpeg")
    path = tmp_path / "fake.pt"
    path.write_bytes(b"fixture that is not a model")
    detector = UltralyticsYolo11Seg(path, sha256(b"other").hexdigest())
    fusion = fuse_vision(source, image, "photo", detector=detector)
    stage = next(item for item in fusion.stages if item.name == "yolo11_seg")
    assert stage.status == "unavailable"
    assert "Empreinte" in stage.reason
    assert not fusion.evidence


class ControlledYolo11:
    model_id = "controlled-segmentation-test"
    stage_name = "yolo11_seg"
    extractor = "yolo11-seg"
    classes = VEHIDE_DAMAGE_CLASSES

    def __call__(self, raster):
        width, height = raster.size
        return [
            Detection(
                "dent",
                0.99,
                (2, 1, 8, 5),
                Mask(width, height, (width + 2, 5, width * height - width - 7)),
            )
        ]


def post_photo(client, content, claim_id):
    bundle = Catalog(load_config()).official("CLM-SYN-001")
    claim = bundle.claim.model_copy(update={"claim_id": claim_id})
    quote = next(
        doc for doc in bundle.documents if doc.document.mime_type == "text/plain"
    )
    response = client.post(
        "/api/claims",
        files=[
            (
                "declaration",
                ("claim.json", claim.model_dump_json(), "application/json"),
            ),
            ("files", ("controlled.jpg", content, "image/jpeg")),
            ("files", ("quote.txt", quote.content, "text/plain")),
        ],
    )
    assert response.status_code == 201, response.text
    response = client.post(f"/api/claims/{claim_id}/process")
    assert response.status_code == 202, response.text
    return wait_run(client, claim_id, response.json()["run_id"])


def test_segmentation_api_geometry_provenance_and_review(tmp_path):
    app = create_app(Settings(tmp_path, (), "test"))
    with TestClient(app) as client:
        app.state.service.pipeline.vision.detector = ControlledYolo11()
        identifier = "segmentation-controlled"
        run = post_photo(client, jpeg(orientation=6), identifier)
        base = f"/api/claims/{identifier}"
        result = client.get(base + "/decision").json()
        assert result["route"] == "human_review"
        assert result["eligible_amount_eur"] is None
        provenance = client.get(base + "/extensions").json()["vision"]
        candidate, native_mask = provenance
        assert candidate["extractor"] == native_mask["extractor"] == "yolo11-seg"
        assert candidate["bbox_xyxy_px"] == [2, 1, 8, 5]
        assert native_mask["related_evidence_ids"] == [candidate["evidence_id"]]
        assert (native_mask["mask"]["width"], native_mask["mask"]["height"]) == (24, 32)
        assert sum(native_mask["mask"]["counts"]) == 24 * 32
        evidence = client.get(base + "/evidence").json()["evidences"]
        assert all(
            item["attributes"]["kind"] != "damage_observation" for item in evidence
        )
        assert set(result["citations"]) <= {item["evidence_id"] for item in evidence}
        assert client.get(base + "/graph").status_code == 200
        stream = client.get(base + "/events", params={"run_id": run["run_id"]})
        assert "event: done" in stream.text
        assert "yolo11_seg" in stream.text


def test_high_confidence_vlm_and_uploaded_quote_remain_unverified(tmp_path):
    settings = Settings(
        tmp_path,
        (),
        "test",
        vision_url="http://127.0.0.1:8080/v1/chat/completions",
        vision_model="controlled-vision-test",
    )
    app = create_app(settings)
    reading = {
        "text": "Rayure sur la partie avant gauche.",
        "observed_damage": "visible",
        "zone": "avant gauche",
        "confidence": 0.99,
        "severity": "severe",
        "limits": [],
    }
    payload = json.dumps(
        {"choices": [{"message": {"content": json.dumps(reading)}}]}
    ).encode()
    with TestClient(app) as client:
        vision = app.state.service.pipeline.vision
        vision.vlm._transport = lambda *_args, **_kwargs: BytesIO(payload)
        vision.detector = lambda __: []  # Controlled abstention on a blurred visual.
        identifier = "vlm-controlled"
        post_photo(client, jpeg(blurred=True), identifier)
        base = f"/api/claims/{identifier}"
        assert client.get(base + "/decision").json()["route"] == "human_review"
        entries = client.get(base + "/evidence").json()["evidences"]
        (observation,) = [
            item["attributes"]
            for item in entries
            if item["attributes"]["kind"] == "damage_observation"
        ]
        assert observation["comparable"] is False


def test_converter_normalizes_regions_and_keeps_duplicate_guard():
    assert tuple(CLASSES.values()) == VEHIDE_DAMAGE_CLASSES
    polygon = {"class": "mop_lom", "all_x": [0, 100, 100], "all_y": [0, 5, 25]}
    converted = label(polygon, (100, 50)).split()
    assert converted == [
        "1",
        "0.00000000",
        "0.00000000",
        "1.00000000",
        "0.10000000",
        "1.00000000",
        "0.50000000",
    ]
    with pytest.raises(ValueError, match="outside_image"):
        label({**polygon, "all_x": [0, 101, 100]}, (100, 50))
    index = DuplicateIndex()
    index.add(Photo("first.jpg", "", "digest-a", 0, [], "train"))
    assert (
        index.reason(
            Photo("near.jpg", "", "digest-b", 2**63 + 1024 + 16 + 4, [], "val")
        )
        == "near_duplicate"
    )
    assert (
        index.reason(Photo("same.jpg", "", "digest-a", 2**64 - 1, [], "val"))
        == "exact_duplicate"
    )
