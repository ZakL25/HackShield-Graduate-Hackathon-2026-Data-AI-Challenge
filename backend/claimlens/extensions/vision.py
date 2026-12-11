"""YOLO-World, SAM and contextual VLM observations with independent provenance."""

from dataclasses import dataclass
from functools import cached_property
from hashlib import file_digest
from importlib.util import find_spec
from math import isfinite
from pathlib import Path
from re import fullmatch
from threading import Lock
from time import perf_counter
from typing import Callable, Literal

from ..raster import MAX_PIXELS, decode_raster
from .evidence import DependencyUnavailable, Evidence, Source, Stage, observation

Box = tuple[float, float, float, float]
InputKind = Literal["svg_illustration", "photo", "other_raster"]
DAMAGE_CLASSES = (
    "scratch",
    "dent",
    "crack",
    "damaged car bumper",
    "broken car glass",
    "deformed car body panel",
)
VEHIDE_DAMAGE_CLASSES = (
    "paint_scratch",
    "dent",
    "tear",
    "broken_light",
    "missing_part",
    "hole",
    "broken_glass",
)
_CLIP_SHA256 = "40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af"
_VISUAL_EQUIVALENTS = {"scratch": "paint_scratch", "broken car glass": "broken_glass"}


@dataclass(frozen=True)
class Detection:
    category: str
    score: float
    bbox: Box
    mask: "Mask | None" = None


@dataclass(frozen=True)
class Mask:
    width: int
    height: int
    counts: tuple[int, ...]  # Alternating background / foreground, row-major.

    def __post_init__(self) -> None:
        if (
            min(self.width, self.height) < 1
            or self.width * self.height > MAX_PIXELS
            or not self.counts
            or len(self.counts) > 200_000
            or any(type(count) is not int or count <= 0 for count in self.counts[1:])
            or type(self.counts[0]) is not int
            or self.counts[0] < 0
            or sum(self.counts) != self.width * self.height
            or not sum(self.counts[1::2])
        ):
            raise ValueError("Invalid or unsupported segmentation mask")

    def payload(self) -> dict[str, object]:
        return {
            "encoding": "rle-row-major",
            "width": self.width,
            "height": self.height,
            "counts": list(self.counts),
        }


@dataclass(frozen=True)
class Context:
    text: str
    confidence: float
    model: str
    severity: str | None = None
    limits: tuple[str, ...] = ()
    category: str | None = None
    bbox: Box | None = None
    cached: bool = False
    vehicle_part: str | None = None
    vehicle_zone: str | None = None


@dataclass(frozen=True)
class VisionResult:
    evidence: tuple[Evidence, ...]
    stages: tuple[Stage, ...]
    input_kind: InputKind


Detector = Callable[[object], list[Detection]]
Segmenter = Callable[[object, Box], Mask | None]
VLM = Callable[[object], list[Context]]
GuidedVLM = Callable[[object, tuple[Detection, ...]], list[Context]]


def _valid_box(box: Box, width: int, height: int) -> bool:
    if len(box) != 4 or not all(isfinite(value) for value in box):
        return False
    x1, y1, x2, y2 = box
    return 0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height


def _iou(left: Box, right: Box) -> float:
    lx1, ly1, lx2, ly2 = left
    rx1, ry1, rx2, ry2 = right
    intersection = max(0, min(lx2, rx2) - max(lx1, rx1)) * max(
        0, min(ly2, ry2) - max(ly1, ry1)
    )
    union = (lx2 - lx1) * (ly2 - ly1) + (rx2 - rx1) * (ry2 - ry1) - intersection
    return intersection / union


def _decode(raster: bytes, mime_type: str):
    if not raster or len(raster) > 20_000_000:
        raise ValueError("Taille de photo invalide")
    try:
        return decode_raster(
            raster, "image/png" if mime_type == "image/svg+xml" else mime_type
        )
    except ImportError as error:
        raise DependencyUnavailable("Pillow indisponible") from error


def fuse_vision(
    source: Source,
    raster: bytes,
    input_kind: InputKind,
    *,
    detector: Detector | None = None,
    segmenter: Segmenter | None = None,
    vlm: VLM | None = None,
    guided_vlm: GuidedVLM | None = None,
    verified_svg_digest: str | None = None,
    max_regions: int = 8,
) -> VisionResult:
    """For SVGs accept rasterized bytes only from the upstream trusted converter."""
    if not 1 <= max_regions <= 30:
        raise ValueError("max_regions must be in [1, 30]")
    started = perf_counter()
    try:
        if input_kind == "svg_illustration":
            if (
                source.mime_type != "image/svg+xml"
                or verified_svg_digest != source.digest
            ):
                raise ValueError("Conversion SVG non vérifiée")
        else:
            if source.mime_type not in {"image/png", "image/jpeg"}:
                raise ValueError("Type d’image incompatible")
            source.verify(raster)
        image = _decode(raster, source.mime_type)
    except DependencyUnavailable as error:
        return VisionResult(
            (),
            (
                Stage(
                    "image_decode",
                    "unavailable",
                    (perf_counter() - started) * 1000,
                    str(error),
                ),
            ),
            input_kind,
        )
    except (ValueError, OSError) as error:
        return VisionResult(
            (),
            (
                Stage(
                    "image_decode",
                    "failed",
                    (perf_counter() - started) * 1000,
                    type(error).__name__,
                ),
            ),
            input_kind,
        )

    stages: list[Stage] = [
        Stage("image_decode", "completed", (perf_counter() - started) * 1000)
    ]
    evidence: list[Evidence] = []
    detections: list[tuple[Detection, Evidence]] = []
    detector_stage = getattr(detector, "stage_name", "yolo_world")
    detector_name = getattr(detector, "extractor", "yolo-world")
    detector_classes = getattr(detector, "classes", DAMAGE_CLASSES)

    if detector is None:
        stages.append(
            Stage(detector_stage, "unavailable", 0, "Détecteur non configuré")
        )
    else:
        started = perf_counter()
        try:
            candidates = detector(image)
            for index, item in enumerate(candidates[:max_regions]):
                if item.category not in detector_classes or not _valid_box(
                    item.bbox, *image.size
                ):
                    raise ValueError("Détection hors catégorie ou géométrie invalide")
                entry = observation(
                    source,
                    "image",
                    f"detection={index}",
                    f"Dommage potentiel détecté : {item.category}.",
                    item.score,
                    extractor=detector_name,
                    attributes={
                        "kind": "damage_candidate",
                        "category": item.category,
                        "bbox_xyxy_px": list(item.bbox),
                        "image_size_px": list(image.size),
                        "input_kind": input_kind,
                        "score_type": "detector_uncalibrated",
                        "model_id": getattr(detector, "model_id", None),
                        "limits": [
                            "Détection ouverte à confirmer par les autres pièces."
                        ],
                    },
                )
                detections.append((item, entry))
        except DependencyUnavailable as error:
            stages.append(
                Stage(
                    detector_stage,
                    "unavailable",
                    (perf_counter() - started) * 1000,
                    str(error),
                )
            )
        except Exception as error:
            stages.append(
                Stage(
                    detector_stage,
                    "failed",
                    (perf_counter() - started) * 1000,
                    type(error).__name__,
                )
            )
        else:
            limit = (
                f"Régions examinées : {max_regions} sur {len(candidates)}"
                if len(candidates) > max_regions
                else None
            )
            stages.append(
                Stage(
                    detector_stage,
                    "completed",
                    (perf_counter() - started) * 1000,
                    limit,
                    getattr(detector, "model_id", None),
                )
            )
            evidence.extend(entry for _, entry in detections)
            for index, (item, entry) in enumerate(detections):
                if (
                    item.mask is not None
                    and (item.mask.width, item.mask.height) == image.size
                ):
                    evidence.append(
                        observation(
                            source,
                            "image",
                            f"native-mask={index}",
                            "Masque prédit par le modèle de détection.",
                            item.score,
                            extractor=detector_name,
                            attributes={
                                "kind": "damage_mask",
                                "mask": item.mask.payload(),
                                "input_kind": input_kind,
                                "category": item.category,
                                "bbox_xyxy_px": list(item.bbox),
                                "model_id": getattr(detector, "model_id", None),
                                "detection_evidence_id": entry["evidence_id"],
                                "score_type": "inherited_detector_uncalibrated",
                                "limits": [
                                    "La zone physique du véhicule reste à corroborer."
                                ],
                            },
                        )
                    )
        if stages[-1].status != "completed":
            detections.clear()

    if not detections:
        stages.append(Stage("sam", "skipped", 0, "Aucune région détectée à segmenter"))
    elif segmenter is None:
        stages.append(Stage("sam", "unavailable", 0, "Segmenteur non configuré"))
    else:
        started = perf_counter()
        masks: list[Evidence] = []
        errors = 0
        unavailable = None
        for index, (item, detection) in enumerate(detections):
            try:
                mask = segmenter(image, item.bbox)
                if mask is None or (mask.width, mask.height) != image.size:
                    raise ValueError("Masque absent ou de dimensions invalides")
                masks.append(
                    observation(
                        source,
                        "image",
                        f"mask={index}",
                        "Région segmentée pour cette détection.",
                        item.score,
                        extractor="sam",
                        attributes={
                            "kind": "damage_mask",
                            "mask": mask.payload(),
                            "input_kind": input_kind,
                            "category": item.category,
                            "bbox_xyxy_px": list(item.bbox),
                            "model_id": getattr(segmenter, "model_id", None),
                            "detection_evidence_id": detection["evidence_id"],
                            "score_type": "inherited_detector_uncalibrated",
                            "limits": [
                                "Le masque délimite une région. Sa catégorie vient du détecteur."
                            ],
                        },
                    )
                )
            except DependencyUnavailable as error:
                unavailable = str(error)
                break
            except Exception:
                errors += 1
        status = "unavailable" if unavailable else "completed"
        if errors or unavailable:
            status = (
                "partial" if masks else ("unavailable" if unavailable else "failed")
            )
        stages.append(
            Stage(
                "sam",
                status,
                (perf_counter() - started) * 1000,
                unavailable or (f"Masques invalides : {errors}" if errors else None),
                getattr(segmenter, "model_id", None),
            )
        )
        evidence.extend(masks)

    guided = detections[:2] if guided_vlm else []
    if vlm is None and not guided:
        stages.append(
            Stage(
                "vlm_context", "unavailable", 0, "Fournisseur contextuel non configuré"
            )
        )
    else:
        started = perf_counter()
        contexts: list[Evidence] = []
        try:
            readings = (
                guided_vlm(image, tuple(item for item, _ in guided))
                if guided
                else vlm(image)
            )
            for index, item in enumerate(readings[:30]):
                matches = []
                if item.bbox is not None:
                    if not _valid_box(item.bbox, *image.size):
                        raise ValueError("Localisation VLM invalide")
                    matches = [
                        entry["evidence_id"]
                        for detection, entry in guided or detections
                        if _VISUAL_EQUIVALENTS.get(item.category, item.category)
                        == _VISUAL_EQUIVALENTS.get(
                            detection.category, detection.category
                        )
                        and _iou(item.bbox, detection.bbox) >= 0.5
                    ]
                if guided and not matches:
                    raise ValueError("Le contexte ne confirme aucune région proposée")
                contexts.append(
                    observation(
                        source,
                        "image",
                        f"context={index}",
                        item.text,
                        item.confidence,
                        extractor="vlm",
                        attributes={
                            "kind": "visual_context",
                            "severity": item.severity,
                            "category": item.category,
                            "bbox_xyxy_px": list(item.bbox) if item.bbox else None,
                            "model_id": item.model,
                            "limits": list(item.limits),
                            "input_kind": input_kind,
                            "cached": item.cached,
                            "related_detection_ids": matches,
                            **(
                                {
                                    "vehicle_part": item.vehicle_part,
                                    "unverified_vehicle_zone": item.vehicle_zone,
                                }
                                if guided
                                else {}
                            ),
                            "score_type": "vlm_uncalibrated",
                        },
                    )
                )
        except DependencyUnavailable as error:
            stages.append(
                Stage(
                    "vlm_context",
                    "unavailable",
                    (perf_counter() - started) * 1000,
                    str(error),
                )
            )
        except Exception as error:
            stages.append(
                Stage(
                    "vlm_context",
                    "failed",
                    (perf_counter() - started) * 1000,
                    type(error).__name__,
                )
            )
        else:
            stages.append(
                Stage("vlm_context", "completed", (perf_counter() - started) * 1000)
            )
            evidence.extend(contexts)
    return VisionResult(tuple(evidence), tuple(stages), input_kind)


class UltralyticsDetector:
    """Uses pre-provisioned, trusted local YOLO-World weights."""

    def __init__(self, weights: Path, device: str = "cpu", threshold: float = 0.25):
        if not 0 < threshold <= 1:
            raise ValueError("Threshold must be within (0, 1]")
        self.weights = weights
        self.device = device
        self.threshold = threshold
        self.model_id = weights.name
        self._lock = Lock()

    @cached_property
    def _model(self):
        if not self.weights.is_file():
            raise DependencyUnavailable("Poids YOLO-World locaux indisponibles")
        try:
            from ultralytics import YOLOWorld, settings

            clip_weights = Path(settings["weights_dir"]) / "clip" / "ViT-B-32.pt"
            if find_spec("clip") is None or not clip_weights.is_file():
                raise DependencyUnavailable("Encodeur OpenAI CLIP local indisponible")
            with clip_weights.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != _CLIP_SHA256:
                    raise DependencyUnavailable("Empreinte des poids CLIP invalide")
            model = YOLOWorld(str(self.weights.resolve()))
            model.set_classes(list(DAMAGE_CLASSES))
        except DependencyUnavailable:
            raise
        except Exception as error:
            raise DependencyUnavailable(
                "YOLO-World ou son encodeur de texte indisponible"
            ) from error
        return model

    def __call__(self, image) -> list[Detection]:
        with self._lock:
            (result,) = self._model.predict(
                image,
                device=self.device,
                conf=self.threshold,
                max_det=30,
                verbose=False,
            )
            return [
                Detection(
                    result.names[int(label)], float(score), tuple(map(float, box))
                )
                for box, score, label in zip(
                    result.boxes.xyxy.cpu().tolist(),
                    result.boxes.conf.cpu().tolist(),
                    result.boxes.cls.cpu().tolist(),
                    strict=True,
                )
            ]


class UltralyticsYolo11Seg:
    """Run a locally provisioned, digest-pinned VehiDE segmentation model."""

    stage_name = "yolo11_seg"
    extractor = "yolo11-seg"
    classes = VEHIDE_DAMAGE_CLASSES

    def __init__(
        self,
        weights: Path,
        expected_sha256: str | None,
        device: str = "cpu",
        threshold: float = 0.25,
        image_size: int = 640,
    ):
        if not 0 < threshold <= 1 or image_size not in {640, 960}:
            raise ValueError("Invalid YOLO11 confidence or image size")
        self.weights = weights
        self.expected_sha256 = (
            expected_sha256.strip().lower() if expected_sha256 else None
        )
        self.device = device
        self.threshold = threshold
        self.image_size = image_size
        self.model_id = (
            f"yolo11-seg:{self.expected_sha256[:16]}"
            if self.expected_sha256
            else "yolo11-seg"
        )
        self._lock = Lock()

    @cached_property
    def _model(self):
        if not self.weights.is_file() or self.weights.suffix.casefold() != ".pt":
            raise DependencyUnavailable("Poids YOLO11-seg locaux indisponibles.")
        if not self.expected_sha256 or not fullmatch(
            "[a-f0-9]{64}", self.expected_sha256
        ):
            raise DependencyUnavailable("Empreinte YOLO11-seg obligatoire.")
        try:
            with self.weights.open("rb") as stream:
                actual = file_digest(stream, "sha256").hexdigest()
            if actual != self.expected_sha256:
                raise DependencyUnavailable("Empreinte YOLO11-seg invalide.")
            from ultralytics import YOLO

            model = YOLO(str(self.weights.resolve()), task="segment")
            names = tuple(model.names[index] for index in range(len(model.names)))
            if model.task != "segment" or names != self.classes:
                raise DependencyUnavailable(
                    "Taxonomie VehiDE ou tâche de segmentation incompatible."
                )
        except DependencyUnavailable:
            raise
        except Exception as error:
            raise DependencyUnavailable("YOLO11-seg indisponible.") from error
        return model

    def __call__(self, image) -> list[Detection]:
        with self._lock:
            (result,) = self._model.predict(
                image,
                device=self.device,
                conf=self.threshold,
                imgsz=self.image_size,
                retina_masks=True,
                max_det=30,
                verbose=False,
            )
            boxes = result.boxes
            if not len(boxes):
                return []
            if (
                tuple(result.orig_shape) != image.size[::-1]
                or result.masks is None
                or len(result.masks.data) != len(boxes)
            ):
                raise ValueError(
                    "Nombre ou dimensions des masques YOLO11-seg invalides."
                )
            return [
                Detection(
                    self.classes[int(label)],
                    float(score),
                    tuple(map(float, box)),
                    _encode_mask(mask, image.size),
                )
                for label, score, box, mask in zip(
                    boxes.cls.cpu().tolist(),
                    boxes.conf.cpu().tolist(),
                    boxes.xyxy.cpu().tolist(),
                    result.masks.data.cpu().numpy(),
                    strict=True,
                )
            ]


class UltralyticsSam:
    """Uses trusted local SAM weights. Each invocation has one box prompt."""

    def __init__(self, weights: Path, device: str = "cpu"):
        self.weights = weights
        self.device = device
        self.model_id = weights.name
        self._lock = Lock()

    @cached_property
    def _model(self):
        if not self.weights.is_file():
            raise DependencyUnavailable("Poids SAM locaux indisponibles")
        try:
            from ultralytics import SAM

            return SAM(str(self.weights.resolve()))
        except Exception as error:
            raise DependencyUnavailable("SAM indisponible") from error

    def __call__(self, image, bbox: Box) -> Mask | None:
        with self._lock:
            (result,) = self._model.predict(
                image, bboxes=[list(bbox)], device=self.device, verbose=False
            )
            if result.masks is None or len(result.masks.data) != 1:
                return None
            return _encode_mask(result.masks.data[0].cpu().numpy(), image.size)


def _encode_mask(mask, size: tuple[int, int]) -> Mask:
    import numpy as np

    width, height = size
    if mask.shape != (height, width):
        raise ValueError("Le masque SAM doit être aligné sur les pixels source")
    flat = np.asarray(mask > 0, dtype=np.bool_).ravel(order="C")
    boundaries = np.flatnonzero(flat[1:] != flat[:-1]) + 1
    counts = np.diff(np.concatenate(([0], boundaries, [flat.size]))).tolist()
    if flat[0]:
        counts.insert(0, 0)
    return Mask(width, height, tuple(counts))
