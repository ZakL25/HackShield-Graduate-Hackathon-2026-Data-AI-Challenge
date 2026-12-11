"""Clause retrieval with reciprocal-rank fusion and fail-closed citations."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from math import isfinite, log1p
from threading import Lock
from typing import Callable, Sequence

from .evidence import DependencyUnavailable

DENSE_MODEL = "BAAI/bge-large-en-v1.5"
RERANK_MODEL = "BAAI/bge-reranker-v2-m3"
_CLAUSE_HEADING = re.compile(
    r"^#{1,6}\s+(?:Clause\s+)?(C-\d+)\b[^\n]*$", re.MULTILINE | re.IGNORECASE
)
Embed = Callable[[Sequence[str], bool], Sequence[Sequence[float]]]
Rerank = Callable[[str, Sequence[str]], Sequence[float]]


@dataclass(frozen=True)
class Clause:
    clause_id: str
    heading: str
    text: str
    start_line: int

    @property
    def passage(self) -> str:
        return f"{self.heading}\n{self.text}"


@dataclass(frozen=True)
class Retrieval:
    clauses: tuple[Clause, ...]
    mode: str
    limits: tuple[str, ...] = ()
    scores: tuple[float, ...] = ()
    score_type: str | None = None


@dataclass(frozen=True)
class Citation:
    finding_id: str
    clause_id: str
    quote: str


def split_clauses(markdown: str) -> tuple[Clause, ...]:
    headings = list(_CLAUSE_HEADING.finditer(markdown))
    if not headings:
        raise ValueError("No identified clauses in the contract")
    clauses = []
    seen = set()
    for index, heading in enumerate(headings):
        clause_id = heading.group(1).upper()
        end = (
            headings[index + 1].start() if index + 1 < len(headings) else len(markdown)
        )
        text = markdown[heading.end() : end].strip()
        if clause_id in seen or not text:
            raise ValueError(f"Duplicated or empty contract clause: {clause_id}")
        seen.add(clause_id)
        clauses.append(
            Clause(
                clause_id,
                heading.group().lstrip("# ").strip(),
                text,
                markdown.count("\n", 0, heading.start()) + 1,
            )
        )
    return tuple(clauses)


def _tokens(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text.casefold())
    without_accents = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    return re.findall(r"[^\W_]+", without_accents)


class ContractIndex:
    def __init__(
        self,
        clauses: tuple[Clause, ...],
        *,
        embed: Embed | None = None,
        rerank: Rerank | None = None,
    ):
        if not clauses or len({clause.clause_id for clause in clauses}) != len(clauses):
            raise ValueError("A unique and nonempty clause catalog is required")
        self.clauses = clauses
        self.embed = embed
        self.rerank = rerank
        self._terms = tuple(Counter(_tokens(clause.passage)) for clause in clauses)
        lengths = tuple(sum(document.values()) for document in self._terms)
        average = sum(lengths) / len(clauses)
        if not average:
            raise ValueError("The contract needs searchable text")
        frequencies = Counter(term for document in self._terms for term in document)
        self._inverse_document_frequency = {
            term: log1p((len(clauses) - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in frequencies.items()
        }
        self._k1 = 1.5
        b = 0.75
        self._length_norms = tuple(
            self._k1 * (1 - b + b * length / average) for length in lengths
        )
        self._vector_lock = Lock()
        self._passage_vectors: Sequence[Sequence[float]] | None = None

    @property
    def _vectors(self) -> Sequence[Sequence[float]]:
        if self.embed is None:
            raise DependencyUnavailable("Encodeur BGE non configuré")
        with self._vector_lock:
            if self._passage_vectors is None:
                self._passage_vectors = self.embed(
                    [clause.passage for clause in self.clauses], False
                )
            return self._passage_vectors

    def _bm25(self, query: str) -> list[float]:
        query_terms = set(_tokens(query))
        scores = []
        for norm, terms in zip(self._length_norms, self._terms, strict=True):
            scores.append(
                sum(
                    self._inverse_document_frequency[term]
                    * frequency
                    * (self._k1 + 1)
                    / (frequency + norm)
                    for term in query_terms
                    if (frequency := terms[term])
                )
            )
        return scores

    def search(
        self, query: str, *, top_k: int = 5, exhaustive_limit: int = 12
    ) -> Retrieval:
        if not query.strip() or top_k < 1 or exhaustive_limit < 0:
            raise ValueError("Search requires text and valid limits")
        lexical_scores = self._bm25(query)
        lexical_order = sorted(
            range(len(self.clauses)), key=lambda index: (-lexical_scores[index], index)
        )
        try:
            if self.embed is None:
                raise DependencyUnavailable("Encodeur BGE non configuré")
            (query_vector,) = self.embed([query], True)
            vectors = self._vectors
            if len(vectors) != len(self.clauses) or not len(query_vector):
                raise ValueError("Invalid embedding dimensions")
            dot_products = [
                sum(a * b for a, b in zip(query_vector, vector, strict=True))
                for vector in vectors
            ]
            if not all(map(isfinite, dot_products)):
                raise ValueError("Non-finite dense scores")
        except Exception as error:
            reason = (
                str(error)
                if isinstance(error, DependencyUnavailable)
                else f"Encodage dense indisponible ({type(error).__name__})"
            )
            short = len(lexical_order) <= exhaustive_limit
            indices = lexical_order if short else lexical_order[:top_k]
            mode = "exhaustive_bm25" if short else "bm25"
            return Retrieval(
                tuple(self.clauses[i] for i in indices),
                mode,
                (reason,),
                tuple(lexical_scores[i] for i in indices),
                "bm25",
            )

        dense_order = sorted(
            range(len(self.clauses)), key=lambda index: (-dot_products[index], index)
        )
        rrf: Counter[int] = Counter()
        for ranking in (
            [i for i in lexical_order if lexical_scores[i] > 0],
            dense_order,
        ):
            for rank, index in enumerate(ranking, start=1):
                rrf[index] += 1 / (60 + rank)
        ordered = sorted(rrf, key=lambda index: (-rrf[index], index))
        pool = ordered[: max(20, top_k)]
        mode = "hybrid_rrf"
        scores_by_clause = rrf
        score_type = "rrf"
        limits: tuple[str, ...] = ()
        try:
            if self.rerank is None:
                raise DependencyUnavailable("Réordonnanceur BGE non configuré")
            scores = list(self.rerank(query, [self.clauses[i].passage for i in pool]))
            if len(scores) != len(pool) or not all(map(isfinite, scores)):
                raise ValueError("Invalid reranker scores")
            scores_by_clause = dict(zip(pool, scores, strict=True))
            pool = sorted(pool, key=lambda index: -scores_by_clause[index])
            mode = "hybrid_reranked"
            score_type = "reranker"
        except Exception as error:
            reason = (
                str(error)
                if isinstance(error, DependencyUnavailable)
                else f"Réordonnancement indisponible ({type(error).__name__})"
            )
            limits = (reason,)
            if len(self.clauses) <= exhaustive_limit:
                top_k = len(self.clauses)
        chosen = pool[:top_k]
        return Retrieval(
            tuple(self.clauses[i] for i in chosen),
            mode,
            limits,
            tuple(scores_by_clause[i] for i in chosen),
            score_type,
        )


def validate_citations(
    citations: Sequence[Citation],
    clauses: Sequence[Clause],
    approved_spans: dict[tuple[str, str], frozenset[str]],
) -> tuple[Citation, ...]:
    """Require an existing clause, verbatim content and a rule-approved span."""
    by_id = {clause.clause_id: clause for clause in clauses}
    for citation in citations:
        clause = by_id.get(citation.clause_id)
        if clause is None:
            raise ValueError(f"Unknown contract citation: {citation.clause_id}")
        if not citation.quote.strip() or citation.quote not in clause.text:
            raise ValueError(f"Cited span does not appear in {citation.clause_id}")
        if citation.quote not in approved_spans.get(
            (citation.finding_id, citation.clause_id), ()
        ):
            raise ValueError(
                f"Span is outside the approved findings for {citation.clause_id}"
            )
    return tuple(citations)


class LocalBge:
    """Load pinned local snapshots of the BAAI encoder and reranker on demand."""

    def __init__(self, encoder_dir: str, reranker_dir: str, device: str = "cpu"):
        self.encoder_dir = encoder_dir
        self.reranker_dir = reranker_dir
        self.device = device
        self._encoder_lock = Lock()
        self._reranker_lock = Lock()

    @cached_property
    def _encoder(self):
        try:
            from sentence_transformers import SentenceTransformer

            return SentenceTransformer(
                self.encoder_dir,
                device=self.device,
                local_files_only=True,
                trust_remote_code=False,
            )
        except Exception as error:
            raise DependencyUnavailable(
                f"{DENSE_MODEL} indisponible en local"
            ) from error

    @cached_property
    def _reranker(self):
        try:
            from sentence_transformers import CrossEncoder

            return CrossEncoder(
                self.reranker_dir,
                device=self.device,
                local_files_only=True,
                trust_remote_code=False,
            )
        except Exception as error:
            raise DependencyUnavailable(
                f"{RERANK_MODEL} indisponible en local"
            ) from error

    def encode(self, texts: Sequence[str], query: bool) -> Sequence[Sequence[float]]:
        prefix = (
            "Represent this sentence for searching relevant passages: " if query else ""
        )
        with self._encoder_lock:
            return self._encoder.encode(
                [prefix + text for text in texts], normalize_embeddings=True
            ).tolist()

    def rerank(self, query: str, passages: Sequence[str]) -> Sequence[float]:
        with self._reranker_lock:
            return self._reranker.predict(
                [(query, passage) for passage in passages]
            ).tolist()
