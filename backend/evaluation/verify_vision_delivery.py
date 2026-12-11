"""Check an actual photo through FastAPI while preserving its local provenance."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter, sleep

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.openapi import SNAPSHOT, serialized_openapi
from backend.claimlens.config import Settings, load_config
from backend.claimlens.ingest import Catalog
from backend.claimlens.schemas import EvidenceStore
from backend.claimlens.validation import validate_store
from backend.evaluation.publish_holdout import json_file
from backend.evaluation.train_vehide import approved_weights


def verify(
    photo, weights, digest, device, specialized, *, image_size=640, confidence=0.25
):
    from ultralytics import settings

    weights = approved_weights(weights, digest)
    settings.update({"weights_dir": str(weights.parent), "sync": False})
    with TemporaryDirectory(prefix="claimlens-vision-api-") as temp:
        app = create_app(
            Settings(
                Path(temp),
                (),
                "vision-verification",
                device=device,
                yolo11_weights=str(weights) if specialized else None,
                yolo11_sha256=digest if specialized else None,
                yolo11_image_size=image_size,
                yolo11_confidence=confidence,
                yolo_weights=None if specialized else str(weights),
            )
        )
        bundle = Catalog(load_config()).official("CLM-SYN-001")
        identifier = "vehide-api-verification"
        claim = bundle.claim.model_copy(update={"claim_id": identifier})
        quote = next(
            doc for doc in bundle.documents if doc.document.mime_type == "text/plain"
        )
        base = f"/api/claims/{identifier}"
        photo_bytes = photo.read_bytes()
        started = perf_counter()
        with TestClient(app) as client:
            response = client.post(
                "/api/claims",
                files=[
                    (
                        "declaration",
                        ("claim.json", claim.model_dump_json(), "application/json"),
                    ),
                    ("files", ("authorized.jpg", photo_bytes, "image/jpeg")),
                    ("files", ("quote.txt", quote.content, "text/plain")),
                ],
            )
            if response.status_code != 201:
                raise RuntimeError("Real photo import failed")
            response = client.post(base + "/process")
            response.raise_for_status()
            run_id = response.json()["run_id"]
            deadline = monotonic() + 90
            while monotonic() < deadline:
                run = client.get(f"{base}/runs/{run_id}").json()
                if run["status"] in {"completed", "failed"}:
                    break
                sleep(0.1)
            if run["status"] != "completed":
                raise RuntimeError("Real photo processing failed or timed out")
            elapsed = (perf_counter() - started) * 1000
            stream = client.get(base + "/events", params={"run_id": run_id})
            evidence = client.get(base + "/evidence").json()
            validate_store(EvidenceStore.model_validate(evidence))
            graph = client.get(base + "/graph").json()
            nodes = {entry["id"] for entry in graph["nodes"]}
            if any(
                link["source"] not in nodes or link["target"] not in nodes
                for link in graph["edges"]
            ):
                raise RuntimeError("Graph contains an unresolved link")
            decision = client.get(base + "/decision").json()
            references = {entry["evidence_id"] for entry in evidence["evidences"]}
            if (
                decision["route"] != "human_review"
                or decision["eligible_amount_eur"] is not None
            ):
                raise RuntimeError("Risk boundary failed on uncorroborated image")
            if not set(decision["citations"]) <= references:
                raise RuntimeError("Decision cites an unknown evidence item")
            extension = client.get(base + "/extensions").json()
            stage_name = "yolo11_seg" if specialized else "yolo_world"
            stage = next(
                item for item in extension["stages"] if item["name"] == stage_name
            )
            if stage["status"] != "completed" or "event: done" not in stream.text:
                raise RuntimeError(
                    "Actual model did not complete or SSE terminal event missing"
                )
            boxes = [
                item
                for item in extension["vision"]
                if item.get("bbox_xyxy_px") and not item.get("mask")
            ]
            masks = [item for item in extension["vision"] if item.get("mask")]
            for item in masks:
                mask = item["mask"]
                if sum(mask["counts"]) != mask["width"] * mask["height"]:
                    raise RuntimeError("Mask RLE is not aligned with the photo")
            if specialized and not (boxes and masks):
                raise RuntimeError(
                    "Select an authorized development example with real nonempty detections"
                )
    contract = serialized_openapi()
    if contract != SNAPSHOT.read_text(encoding="utf-8"):
        raise RuntimeError("API snapshot differs")
    return {
        "model": stage["model"],
        "mode": "real",
        "photo_scope": "authorized_development",
        "device": device,
        "inference_stage": stage_name,
        "stage_ms": stage["elapsed_ms"],
        "end_to_end_ms": elapsed,
        "boxes_served": len(boxes),
        "masks_served": len(masks),
        "decision_route": decision["route"],
        "evidence_schema_verified": True,
        "citations_and_graph_verified": True,
        "sse_done_verified": True,
        "openapi_canonical_sha256": sha256(contract.encode()).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photo", type=Path, required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--image-size", type=int, choices=(640, 960), default=640)
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--yolo11", action="store_true")
    args = parser.parse_args()
    summary = verify(
        args.photo,
        args.weights,
        args.digest,
        args.device,
        args.yolo11,
        image_size=args.image_size,
        confidence=args.confidence,
    )
    json_file(args.output, summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
