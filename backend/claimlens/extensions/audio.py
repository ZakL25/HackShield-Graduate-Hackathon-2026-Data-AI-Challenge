"""Optional French claim audio extraction and corroboration."""

from dataclasses import dataclass
from functools import cached_property
from io import BytesIO
from math import isfinite
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Callable

from .audio_french import candidates
from .evidence import DependencyUnavailable, Evidence, Source, Stage, observation

AUDIO_MIME = {
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "audio/mp4",
    "audio/flac",
    "audio/ogg",
    "audio/webm",
}
MAX_DURATION_SECONDS = 300
MAX_AUDIO_BYTES = 20_000_000


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class AudioFact:
    field: str
    value: str
    segment_index: int
    quote: str
    last_segment_index: int | None = None


@dataclass(frozen=True)
class Comparison:
    field: str
    status: str
    audio_values: tuple[str, ...]
    compared_values: tuple[str, ...]


@dataclass(frozen=True)
class Transcription:
    model: str
    language: str
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class AudioResult:
    stage: Stage
    transcript: Transcription | None
    facts: tuple[AudioFact, ...] = ()
    comparisons: tuple[Comparison, ...] = ()
    evidence: tuple[Evidence, ...] = ()


Transcriber = Callable[[bytes], Transcription]


def _speech_windows(segments):
    chunks = []
    previous_end = None
    for index, segment in enumerate(segments):
        # A short pause between ASR segments can split a single spoken fact.
        if chunks and (segment.start - previous_end > 0.9 or len(chunks) == 8):
            yield chunks
            chunks = []
        chunks.append((index, segment.text))
        previous_end = segment.end
    if chunks:
        yield chunks


def extract_facts(segments: tuple[Segment, ...]) -> tuple[AudioFact, ...]:
    facts = []
    seen = set()
    for chunks in _speech_windows(segments):
        offsets = []
        cursor = 0
        for index, piece in chunks:
            offsets.append((cursor, cursor + len(piece), index))
            cursor += len(piece) + 1
        text = " ".join(piece for _, piece in chunks)
        for field, value, left, right in candidates(text):
            supporting = [
                index for start, end, index in offsets if start < right and end > left
            ]
            first, last = supporting[0], supporting[-1]
            key = (field, value, first, last)
            if key in seen:
                continue
            seen.add(key)
            facts.append(
                AudioFact(
                    field,
                    value,
                    first,
                    text[left:right],
                    last if last != first else None,
                )
            )
    return tuple(facts)


def compare_facts(
    facts: tuple[AudioFact, ...], references: dict[str, tuple[str, ...]]
) -> tuple[Comparison, ...]:
    comparisons = []
    for field in sorted({fact.field for fact in facts}):
        audio = tuple(sorted({fact.value for fact in facts if fact.field == field}))
        other = tuple(sorted(set(references.get(field, ()))))
        if not other:
            status = "not_comparable"
        elif len(audio) != 1 or len(other) != 1:
            status = "ambiguous"
        else:
            status = "agreement" if audio == other else "discrepancy_to_review"
        comparisons.append(Comparison(field, status, audio, other))
    return tuple(comparisons)


def analyze_audio(
    source: Source | None,
    content: bytes | None,
    transcribe: Transcriber | None,
    references: dict[str, tuple[str, ...]],
) -> AudioResult:
    if source is None and content is None:
        return AudioResult(
            Stage("whisper", "skipped", 0, "Aucune pièce audio facultative"), None
        )
    started = perf_counter()
    try:
        if (
            source is None
            or content is None
            or not 0 < len(content) <= MAX_AUDIO_BYTES
            or source.mime_type not in AUDIO_MIME
        ):
            raise ValueError("Pièce audio invalide")
        source.verify(content)
        if transcribe is None:
            raise DependencyUnavailable("Whisper non configuré")
        result = transcribe(content)
        if not result.segments:
            raise ValueError("Aucune parole exploitable")
        for item in result.segments:
            if (
                not item.text.strip()
                or not all(map(isfinite, (item.start, item.end)))
                or not 0 <= item.start < item.end <= MAX_DURATION_SECONDS
            ):
                raise ValueError("Segment de transcription invalide")
        facts = extract_facts(result.segments) if result.language == "fr" else ()
        evidence = []
        for index, fact in enumerate(facts):
            item = result.segments[fact.segment_index]
            last_index = (
                fact.last_segment_index
                if fact.last_segment_index is not None
                else fact.segment_index
            )
            # Conservative placeholder required by the EvidenceStore. It is not a model score.
            evidence.append(
                observation(
                    source,
                    "audio",
                    f"segment={fact.segment_index},fact={index}",
                    f"Déclaration audio à vérifier : {fact.quote}",
                    0,
                    extractor="whisper",
                    attributes={
                        "kind": "audio_fact_unverified",
                        "field": fact.field,
                        "value_candidate": fact.value,
                        "start_seconds": item.start,
                        "end_seconds": result.segments[last_index].end,
                        "model_id": result.model,
                        "excerpt": " ".join(
                            segment.text
                            for segment in result.segments[
                                fact.segment_index : last_index + 1
                            ]
                        ),
                        "confidence_status": "unavailable",
                    },
                )
            )
    except DependencyUnavailable as error:
        return AudioResult(
            Stage(
                "whisper", "unavailable", (perf_counter() - started) * 1000, str(error)
            ),
            None,
        )
    except Exception as error:
        return AudioResult(
            Stage(
                "whisper",
                "failed",
                (perf_counter() - started) * 1000,
                type(error).__name__,
            ),
            None,
        )
    limits = (
        None
        if result.language == "fr"
        else "Extraction de faits structurés disponible en français"
    )
    status = "completed" if limits is None else "partial"
    return AudioResult(
        Stage(
            "whisper", status, (perf_counter() - started) * 1000, limits, result.model
        ),
        result,
        facts,
        compare_facts(facts, references),
        tuple(evidence),
    )


class LocalWhisper:
    def __init__(
        self,
        model: str,
        device: str = "cpu",
        compute_type: str = "int8",
        *,
        model_id: str | None = None,
        language: str | None = None,
        cpu_threads: int = 0,
    ):
        self.model = model
        self.model_id = model_id or Path(model).name
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self.cpu_threads = cpu_threads
        self._lock = Lock()

    @cached_property
    def _model(self):
        try:
            from faster_whisper import WhisperModel

            return WhisperModel(
                self.model,
                device=self.device,
                compute_type=self.compute_type,
                cpu_threads=self.cpu_threads,
                local_files_only=True,
            )
        except Exception as error:
            raise DependencyUnavailable(
                "Poids ou environnement Whisper indisponibles"
            ) from error

    def __call__(self, content: bytes) -> Transcription:
        import array
        import sys

        with self._lock:
            model = self._model
            import av
            import numpy as np

            # Decode bounded PCM before calling Whisper. File size alone does not bound duration.
            samples = array.array("h")
            with av.open(BytesIO(content), mode="r") as container:
                if not container.streams.audio:
                    raise ValueError("Fichier sans piste audio")
                resampler = av.AudioResampler(format="s16", layout="mono", rate=16_000)
                for frame in container.decode(audio=0):
                    for converted in resampler.resample(frame):
                        samples.frombytes(converted.to_ndarray().tobytes())
                        if len(samples) > MAX_DURATION_SECONDS * 16_000:
                            raise ValueError("Durée audio maximale dépassée")
                for converted in resampler.resample(None):
                    samples.frombytes(converted.to_ndarray().tobytes())
            if not samples or len(samples) > MAX_DURATION_SECONDS * 16_000:
                raise ValueError("Durée audio invalide")
            if sys.byteorder != "little":
                raise ValueError("Architecture PCM non prise en charge")
            waveform = np.asarray(samples, dtype=np.float32) / 32768
            segments, info = model.transcribe(
                waveform,
                language=self.language,
                vad_filter=True,
                condition_on_previous_text=False,
            )
            materialized = tuple(
                Segment(item.start, item.end, item.text.strip())
                for item in segments
                if item.text.strip()
            )
        return Transcription(self.model_id, info.language, materialized)
