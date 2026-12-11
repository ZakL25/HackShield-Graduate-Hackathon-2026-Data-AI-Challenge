"""Startup configuration, with no model imports or network calls."""

import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import gettempdir

import yaml
from pydantic import Field

from .schemas import ContractModel, UnitScore

ROOT = Path(__file__).resolve().parents[2]


class RuleSet(ContractModel):
    version: str = "2026-12-11.1"
    risk_threshold: UnitScore = 0.4
    chronology_weight: UnitScore = 0.3
    amount_weight: UnitScore = 0.3
    zone_weight: UnitScore = 0.2
    amount_absolute_eur: float = Field(default=500, ge=0)
    amount_relative: UnitScore = 0.25
    critical_evidence_limit: int = Field(default=32, ge=1, le=200)


class PipelineConfig(ContractModel):
    rules: RuleSet
    maximum_upload_bytes: int = Field(ge=1)
    maximum_claim_bytes: int = Field(ge=1)
    maximum_documents: int = Field(ge=1)
    sse_buffer_per_run: int = Field(ge=32)
    vision_timeout_seconds: float = Field(gt=0)
    vision_prompt_version: str
    allow_official_svg_annotations: bool


def load_config(path: Path = ROOT / "backend/config.yaml") -> PipelineConfig:
    with path.open(encoding="utf-8") as source:
        return PipelineConfig.model_validate(yaml.safe_load(source))


@dataclass(frozen=True)
class Settings:
    state_dir: Path
    allowed_origins: tuple[str, ...]
    review_actor: str
    vision_url: str | None = None
    vision_key: str | None = None
    vision_model: str | None = None
    yolo_weights: str | None = None
    sam_weights: str | None = None
    whisper_model: str | None = None
    tesseract_dir: str | None = None
    bge_encoder: str | None = None
    bge_reranker: str | None = None
    device: str = "cpu"
    yolo11_weights: str | None = None
    yolo11_sha256: str | None = None
    yolo11_image_size: int = 640
    yolo11_confidence: float = 0.25
    vision_regions: bool = False
    whisper_language: str | None = None
    vision_guided: bool = False

    @classmethod
    def from_env(cls):
        origins = os.getenv(
            "CLAIMLENS_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        )
        return cls(
            state_dir=Path(
                os.getenv("CLAIMLENS_STATE_DIR")
                or Path(gettempdir()) / "claimlens-state"
            ),
            allowed_origins=tuple(
                origin.strip() for origin in origins.split(",") if origin.strip()
            ),
            review_actor=os.getenv("CLAIMLENS_REVIEW_ACTOR", "local-reviewer"),
            vision_url=os.getenv("CLAIMLENS_VISION_URL"),
            vision_key=os.getenv("CLAIMLENS_VISION_KEY"),
            vision_model=os.getenv("CLAIMLENS_VISION_MODEL"),
            yolo_weights=os.getenv("CLAIMLENS_YOLO_WEIGHTS"),
            sam_weights=os.getenv("CLAIMLENS_SAM_WEIGHTS"),
            whisper_model=os.getenv("CLAIMLENS_WHISPER_MODEL"),
            whisper_language="fr"
            if os.getenv("CLAIMLENS_WHISPER_LANGUAGE", "").lower() == "fr"
            else None,
            tesseract_dir=os.getenv("CLAIMLENS_TESSDATA"),
            bge_encoder=os.getenv("CLAIMLENS_BGE_ENCODER"),
            bge_reranker=os.getenv("CLAIMLENS_BGE_RERANKER"),
            device=os.getenv("CLAIMLENS_ML_DEVICE", "cpu"),
            yolo11_weights=os.getenv("CLAIMLENS_YOLO11_WEIGHTS"),
            yolo11_sha256=os.getenv("CLAIMLENS_YOLO11_SHA256"),
            yolo11_image_size=int(os.getenv("CLAIMLENS_YOLO11_IMAGE_SIZE") or 640),
            yolo11_confidence=float(os.getenv("CLAIMLENS_YOLO11_CONFIDENCE") or 0.25),
            vision_regions=os.getenv("CLAIMLENS_VISION_REGIONS", "").lower()
            in {"true", "1"},
            vision_guided=os.getenv("CLAIMLENS_VISION_GUIDED", "").lower()
            in {"true", "1"},
        )

    def capabilities(self):
        return {
            name: "configured" if enabled else "disabled"
            for name, enabled in {
                "vlm": self.vision_url and self.vision_model,
                "yolo_world": self.yolo_weights,
                **({"yolo11_seg": self.yolo11_sha256} if self.yolo11_weights else {}),
                "sam": self.sam_weights,
                "whisper": self.whisper_model,
                "ocr": self.tesseract_dir,
                "bge_encoder": self.bge_encoder,
                "bge_reranker": self.bge_reranker,
            }.items()
        }
