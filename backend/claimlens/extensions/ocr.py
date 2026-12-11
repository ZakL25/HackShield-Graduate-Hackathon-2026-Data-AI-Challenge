"""Page-preserving OCR fallback for scanned PDFs."""

from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from math import isfinite
from pathlib import Path
from threading import Lock
from time import perf_counter

from .evidence import DependencyUnavailable, Evidence, Source, Stage, observation

MAX_PDF_BYTES = 25_000_000
MAX_PAGES = 30
_PDFIUM_LOCK = Lock()
Recognize = Callable[[object], tuple[str, float]]


@dataclass(frozen=True)
class PageText:
    number: int
    stage: Stage
    evidence: Evidence | None = None


@dataclass(frozen=True)
class PdfText:
    stage: Stage
    pages: tuple[PageText, ...] = ()


def _rasterize(content: bytes, page_number: int):
    try:
        import PIL  # noqa: F401 -- render backend
        import pypdfium2 as pdfium
    except ImportError as error:
        raise DependencyUnavailable("PDFium ou Pillow indisponible") from error

    with _PDFIUM_LOCK, pdfium.PdfDocument(content) as document:
        page = document[page_number - 1]
        try:
            width, height = page.get_size()
            if min(width, height) <= 0 or max(width, height) > 2_500:
                raise ValueError("Dimensions PDF hors limites")
            scale = min(250 / 72, 2600 / max(width, height))
            bitmap = page.render(scale=scale)
            try:
                return bitmap.to_pil().copy()
            finally:
                bitmap.close()
        finally:
            page.close()


def extract_pdf(
    source: Source,
    content: bytes,
    recognize: Recognize | None = None,
    *,
    minimum_confidence: float = 0.55,
) -> PdfText:
    if not isfinite(minimum_confidence) or not 0 <= minimum_confidence <= 1:
        raise ValueError("Invalid OCR confidence threshold")
    started = perf_counter()
    try:
        from pypdf import PdfReader
    except ImportError:
        return PdfText(
            Stage(
                "pdf",
                "unavailable",
                (perf_counter() - started) * 1000,
                "pypdf indisponible",
            )
        )

    try:
        if (
            source.mime_type != "application/pdf"
            or not 0 < len(content) <= MAX_PDF_BYTES
        ):
            raise ValueError("Type ou taille PDF invalide")
        source.verify(content)
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted or not 0 < len(reader.pages) <= MAX_PAGES:
            raise ValueError("PDF chiffré ou nombre de pages hors limites")
    except Exception as error:
        return PdfText(
            Stage(
                "pdf", "failed", (perf_counter() - started) * 1000, type(error).__name__
            )
        )

    pages = []
    for index in range(len(reader.pages)):
        page_number = index + 1
        page_started = perf_counter()
        try:
            native = reader.pages[index].extract_text().strip()
        except Exception:
            native = ""
        if native:
            if len(native) > 100_000:
                pages.append(
                    PageText(
                        page_number,
                        Stage(
                            "pdf_text",
                            "failed",
                            (perf_counter() - page_started) * 1000,
                            "Texte natif hors limites",
                        ),
                    )
                )
                continue
            pages.append(
                _page_text(source, page_number, native, 1, "pypdf", page_started)
            )
            continue
        try:
            if recognize is None:
                raise DependencyUnavailable("OCR non configuré pour cette page")
            text, confidence = recognize(_rasterize(content, page_number))
            text = text.strip()
            if not isfinite(confidence) or not 0 <= confidence <= 1:
                raise ValueError("Indice OCR invalide")
            if not text or len(text) > 100_000 or confidence < minimum_confidence:
                reason = (
                    "Aucun texte lisible"
                    if not text
                    else "Qualité OCR insuffisante ou texte hors limites"
                )
                pages.append(
                    PageText(
                        page_number,
                        Stage(
                            "tesseract",
                            "failed",
                            (perf_counter() - page_started) * 1000,
                            reason,
                        ),
                    )
                )
                continue
            pages.append(
                _page_text(
                    source, page_number, text, confidence, "tesseract", page_started
                )
            )
        except DependencyUnavailable as error:
            pages.append(
                PageText(
                    page_number,
                    Stage(
                        "tesseract",
                        "unavailable",
                        (perf_counter() - page_started) * 1000,
                        str(error),
                    ),
                )
            )
        except Exception as error:
            pages.append(
                PageText(
                    page_number,
                    Stage(
                        "tesseract",
                        "failed",
                        (perf_counter() - page_started) * 1000,
                        type(error).__name__,
                    ),
                )
            )

    succeeded = sum(page.evidence is not None for page in pages)
    status = (
        "completed"
        if succeeded == len(pages)
        else "partial"
        if succeeded
        else (
            "unavailable"
            if all(page.stage.status == "unavailable" for page in pages)
            else "failed"
        )
    )
    return PdfText(
        Stage("pdf", status, (perf_counter() - started) * 1000), tuple(pages)
    )


def _page_text(
    source: Source,
    number: int,
    text: str,
    confidence: float,
    engine: str,
    started: float,
) -> PageText:
    ocr = engine == "tesseract"
    evidence = observation(
        source,
        "pdf",
        f"page={number}",
        f"Texte {'OCR' if ocr else 'natif'} de la page {number}.",
        confidence,
        extractor=engine,
        attributes={
            "kind": "pdf_page_text",
            "page": number,
            "text": text,
            "score_type": "ocr_uncalibrated" if ocr else "source_text_read",
            "limits": ["Transcription OCR à vérifier sur la page originale."]
            if ocr
            else [],
        },
    )
    return PageText(
        number, Stage(engine, "completed", (perf_counter() - started) * 1000), evidence
    )


class Tesseract:
    def __init__(self, tessdata: Path, languages: str = "fra+eng"):
        self.tessdata = tessdata
        self.languages = languages

    def __call__(self, image) -> tuple[str, float]:
        try:
            from tesserocr import PSM, PyTessBaseAPI

            api = PyTessBaseAPI(
                path=str(self.tessdata), lang=self.languages, psm=PSM.AUTO
            )
        except (ImportError, RuntimeError, OSError) as error:
            raise DependencyUnavailable(
                "Tesseract ou données de langue indisponibles"
            ) from error
        with api:
            api.SetImage(image)
            if not api.Recognize(timeout=15_000):
                raise RuntimeError(
                    "La reconnaissance OCR a échoué ou a dépassé le délai"
                )
            text = api.GetUTF8Text()
            return text, api.MeanTextConf() / 100
