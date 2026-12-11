"""Validate claim forms and confine official and uploaded documents."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from pydantic import ValidationError

from .config import ROOT, PipelineConfig
from .raster import decode_raster
from .schemas import ClaimInput, Document, OfficialCase, Policy

UPLOAD_TYPES = {
    ".json": "application/json",
    ".txt": "text/plain",
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
    ".webm": "audio/webm",
    ".m4a": "audio/mp4",
}
_SVG_FORBIDDEN = re.compile(
    rb"<!\s*(DOCTYPE|ENTITY)|<\s*(script|foreignObject|style)\b|\bhref\s*=|\bon[a-z]+\s*=|url\s*\(",
    re.I,
)


class ClaimError(ValueError):
    def __init__(
        self, code: str, message: str, status: int = 422, details: dict | None = None
    ):
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details or {}


@dataclass(frozen=True)
class StoredInput:
    document: Document
    content: bytes


@dataclass(frozen=True)
class ClaimBundle:
    claim: ClaimInput
    policy: Policy
    documents: tuple[StoredInput, ...]
    case_id: str | None = None


def _valid_audio(mime_type: str, data: bytes) -> bool:
    return {
        "audio/wav": data[:4] == b"RIFF" and data[8:12] == b"WAVE",
        "audio/mpeg": data.startswith(b"ID3")
        or (len(data) >= 2 and data[0] == 255 and data[1] & 224 == 224),
        "audio/flac": data.startswith(b"fLaC"),
        "audio/ogg": data.startswith(b"OggS"),
        "audio/webm": data.startswith(b"\x1a\x45\xdf\xa3"),
        "audio/mp4": data[4:8] == b"ftyp",
    }[mime_type]


def build_document(
    name: str,
    data: bytes,
    config: PipelineConfig,
    *,
    official: bool = False,
    declaration: bool = False,
    declared_mime: str = "",
) -> StoredInput:
    if not 0 < len(data) <= config.maximum_upload_bytes:
        raise ClaimError(
            "invalid_document_size",
            "La pièce est vide ou dépasse la limite.",
            413 if data else 422,
        )
    if (
        not 1 <= len(name) <= 180
        or name in {".", ".."}
        or any(ord(char) < 32 or char in "/\\:" for char in name)
    ):
        raise ClaimError("invalid_filename", "Le nom de la pièce est invalide.")
    extension = Path(name).suffix.casefold()
    mime = (
        "image/svg+xml"
        if official and extension == ".svg"
        else UPLOAD_TYPES.get(extension)
    )
    if not mime or declaration != (mime == "application/json"):
        raise ClaimError(
            "unsupported_document",
            "Le format de la pièce ne correspond pas à cet import.",
        )
    sent_type = declared_mime.split(";", 1)[0].lower().strip()
    aliases = {
        "audio/x-wav": "audio/wav",
        "audio/x-m4a": "audio/mp4",
        "application/ogg": "audio/ogg",
        "audio/x-flac": "audio/flac",
        "video/webm": "audio/webm",
    }
    if aliases.get(sent_type, sent_type) not in {"", "application/octet-stream", mime}:
        raise ClaimError(
            "mime_mismatch", "Le type déclaré ne correspond pas au format de la pièce."
        )
    if mime == "image/svg+xml" and _SVG_FORBIDDEN.search(data):
        raise ClaimError(
            "unsafe_svg", "L’illustration SVG contient une construction non autorisée."
        )
    if mime in {"image/png", "image/jpeg"}:
        try:
            decode_raster(data, mime)
        except ValueError as error:
            raise ClaimError(
                "unreadable_image",
                "L’image est illisible, animée ou dépasse les dimensions autorisées.",
            ) from error
    if mime.startswith("audio/") and not _valid_audio(mime, data):
        raise ClaimError(
            "unreadable_audio", "La signature du fichier audio est invalide."
        )
    digest = sha256(data).hexdigest()
    return StoredInput(
        Document(
            document_id="doc-" + digest,
            name=name,
            mime_type=mime,
            sha256=digest,
            size_bytes=len(data),
            origin="official" if official else "uploaded",
        ),
        data,
    )


def parse_declaration(content: bytes) -> ClaimInput:
    try:
        return ClaimInput.model_validate_json(content)
    except ValidationError as error:
        fields = [
            {"path": list(item["loc"]), "type": item["type"]}
            for item in error.errors(include_input=False)
        ]
        raise ClaimError(
            "invalid_declaration",
            "La déclaration JSON est invalide.",
            details={"fields": fields},
        ) from error


def validate_bundle(bundle: ClaimBundle, config: PipelineConfig) -> ClaimBundle:
    documents = bundle.documents
    if (
        len(documents) > config.maximum_documents
        or sum(doc.document.size_bytes for doc in documents)
        > config.maximum_claim_bytes
    ):
        raise ClaimError(
            "claim_too_large",
            "Le dossier dépasse les limites de pièces ou de taille.",
            413,
        )
    if len({doc.document.document_id for doc in documents}) != len(documents):
        raise ClaimError(
            "duplicate_document", "Le dossier contient deux pièces identiques.", 409
        )
    if sum(doc.document.mime_type == "application/json" for doc in documents) != 1:
        raise ClaimError(
            "invalid_declaration_count", "Une déclaration JSON est requise."
        )
    return bundle


class Catalog:
    def __init__(self, config: PipelineConfig, data_root: Path = ROOT / "data"):
        self.config = config
        self.data_root = data_root.resolve()
        self.synthetic_root = self.data_root / "synthetic-dataset"
        self._claims = self._indexed("claims.json", "claim_id")
        self._policies = {
            key: Policy.model_validate(value)
            for key, value in self._indexed("policies.json", "policy_id").items()
        }

    def _indexed(self, name, key):
        rows = json.loads((self.synthetic_root / name).read_text(encoding="utf-8"))
        result = {item[key]: item for item in rows}
        if len(result) != len(rows):
            raise ValueError(f"Duplicate catalog entries in {name}")
        return result

    def policy(self, policy_id: str) -> Policy:
        if policy_id not in self._policies:
            raise ClaimError(
                "unknown_policy",
                "La police ne figure pas dans le catalogue synthétique.",
            )
        return self._policies[policy_id]

    def cases(self) -> list[OfficialCase]:
        return [
            OfficialCase(
                case_id=identifier,
                incident_type=value["incident"]["type"],
                document_count=1 + len(value["attachments"]),
            )
            for identifier, value in sorted(self._claims.items())
        ]

    def official(self, case_id: str) -> ClaimBundle:
        row = self._claims.get(case_id)
        if row is None:
            raise ClaimError(
                "unknown_official_case", "Ce cas officiel est introuvable.", 404
            )
        payload = {key: value for key, value in row.items() if key != "attachments"}
        claim = ClaimInput.model_validate(payload)
        declaration = build_document(
            "claim.json",
            json.dumps(payload, ensure_ascii=False).encode(),
            self.config,
            declaration=True,
            official=True,
        )
        documents = [declaration]
        for relative in row["attachments"]:
            path = (self.synthetic_root / relative).resolve()
            if not path.is_relative_to(self.data_root) or not path.is_file():
                raise ClaimError(
                    "official_document_missing", "Une pièce officielle est introuvable."
                )
            with path.open("rb") as content:
                data = content.read(self.config.maximum_upload_bytes + 1)
            documents.append(
                build_document(path.name, data, self.config, official=True)
            )
        return validate_bundle(
            ClaimBundle(claim, self.policy(claim.policy_id), tuple(documents), case_id),
            self.config,
        )

    def contract_text(self) -> str:
        return (self.synthetic_root / "contracts/auto-policy-synthetic.md").read_text(
            encoding="utf-8"
        )
