"""Evidence construction at the extension boundary.

Only observations and their provenance pass through this module. Model status and
operational errors belong in execution metadata, outside the EvidenceStore.
"""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from typing import Literal, TypedDict

EvidenceSource = Literal["image", "pdf", "audio", "contract"]
StageStatus = Literal["completed", "partial", "failed", "unavailable", "skipped"]
_DOCUMENT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
_LOCATOR = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.=,:;-]{0,199}")


class Evidence(TypedDict):
    evidence_id: str
    source_type: EvidenceSource
    source_ref: str
    claim: str
    confidence: float
    attributes: dict[str, object]


class DependencyUnavailable(RuntimeError):
    """An optional executable, model, package or device could not be loaded."""


@dataclass(frozen=True)
class Stage:
    name: str
    status: StageStatus
    elapsed_ms: float
    reason: str | None = None
    model: str | None = None


@dataclass(frozen=True)
class Source:
    document_id: str
    digest: str
    mime_type: str

    def __post_init__(self) -> None:
        if not _DOCUMENT_ID.fullmatch(self.document_id):
            raise ValueError("The source must use a logical document identifier")
        if not re.fullmatch(r"[a-f0-9]{64}", self.digest):
            raise ValueError("The source must have a lowercase SHA-256 digest")

    @classmethod
    def from_bytes(cls, document_id: str, content: bytes, mime_type: str) -> "Source":
        return cls(document_id, sha256(content).hexdigest(), mime_type)

    def reference(self, locator: str) -> str:
        if not _LOCATOR.fullmatch(locator):
            raise ValueError("Invalid logical source locator")
        return f"document:{self.document_id}#{locator}"

    def verify(self, content: bytes) -> None:
        if sha256(content).hexdigest() != self.digest:
            raise ValueError("Source digest does not match the document")


def observation(
    source: Source,
    family: EvidenceSource,
    locator: str,
    text: str,
    confidence: float,
    *,
    extractor: str,
    attributes: dict[str, object],
) -> Evidence:
    if not text.strip() or not isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError("An observation needs text and confidence within [0, 1]")
    metadata = {
        **attributes,
        "extractor": extractor,
        "document_hash": source.digest,
        "mime_type": source.mime_type,
    }
    reference = source.reference(locator)
    identity = json.dumps(
        [reference, family, text, confidence, metadata],
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )
    return {
        "evidence_id": "ev-" + sha256(identity.encode()).hexdigest()[:32],
        "source_type": family,
        "source_ref": reference,
        "claim": text,
        "confidence": confidence,
        "attributes": metadata,
    }
