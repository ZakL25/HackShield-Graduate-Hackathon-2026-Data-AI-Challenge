"""Render a draft from a published, validated decision version."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from .contract_rag import Citation, Clause, validate_citations

_COVERAGE = {
    "covered": "Le sinistre est couvert.",
    "not_covered": "Le sinistre n’est pas couvert par la garantie examinée.",
    "undetermined": "La couverture reste à déterminer.",
}
_ROUTE = {
    "automatic": "La décision a été calculée à partir des pièces validées.",
    "human_review": "Votre dossier est transmis pour examen.",
    "fraud_review": "Votre dossier nécessite des vérifications complémentaires.",
}


@dataclass(frozen=True)
class Reason:
    finding_id: str
    text: str
    evidence_ids: tuple[str, ...]
    citations: tuple[Citation, ...]


@dataclass(frozen=True)
class LetterInput:
    claim_id: str
    version: int
    coverage: Literal["covered", "not_covered", "undetermined"]
    route: Literal["automatic", "human_review", "fraud_review"]
    reasons: tuple[Reason, ...]
    eligible_amount: Decimal | None
    deductible: Decimal | None
    evidence_requests: tuple[str, ...]


@dataclass(frozen=True)
class LetterDraft:
    claim_id: str
    decision_version: int
    subject: str
    text: str
    evidence_ids: tuple[str, ...]
    clause_ids: tuple[str, ...]
    status: Literal["draft"] = "draft"


def _eur(value: Decimal) -> str:
    if not value.is_finite() or value < 0 or value % Decimal("0.01") != 0:
        raise ValueError("Published EUR amounts must be exact nonnegative cents")
    return f"{value:,.2f}".replace(",", " ").replace(".", ",") + " €"


def draft_letter(
    data: LetterInput,
    *,
    evidence_ids: frozenset[str],
    clauses: tuple[Clause, ...],
    approved_spans: dict[tuple[str, str], frozenset[str]],
) -> LetterDraft:
    if data.version < 1 or not data.reasons or not data.claim_id.strip():
        raise ValueError("A published, supported decision version is required")
    if data.coverage not in _COVERAGE or data.route not in _ROUTE:
        raise ValueError("Unknown coverage decision or route")
    cited_evidence, cited_clauses = set(), set()
    subject = f"Projet de lettre de décision — dossier {data.claim_id}"
    lines = ["Bonjour,", "", _COVERAGE[data.coverage], _ROUTE[data.route], "", "Motifs"]
    for reason in data.reasons:
        if (
            not reason.text.strip()
            or not reason.evidence_ids
            or not set(reason.evidence_ids) <= evidence_ids
        ):
            raise ValueError(
                f"Missing or unknown supporting evidence for {reason.finding_id}"
            )
        if any(item.finding_id != reason.finding_id for item in reason.citations):
            raise ValueError(
                f"Citation belongs to another finding: {reason.finding_id}"
            )
        citations = validate_citations(reason.citations, clauses, approved_spans)
        cited_evidence.update(reason.evidence_ids)
        cited_clauses.update(item.clause_id for item in citations)
        lines.append(f"- {reason.text.strip()}")
        lines.extend(f"  {item.clause_id} — « {item.quote} »" for item in citations)
    if data.eligible_amount is not None:
        lines.extend(("", f"Montant éligible calculé : {_eur(data.eligible_amount)}."))
    if data.deductible is not None:
        lines.append(f"Franchise appliquée : {_eur(data.deductible)}.")
    if data.evidence_requests:
        lines.extend(("", "Pièces demandées"))
        lines.extend(
            f"- {request.strip()}"
            for request in data.evidence_requests
            if request.strip()
        )
    lines.extend(
        (
            "",
            "Cordialement,",
            "Service des sinistres",
            "",
            "Projet à valider avant envoi.",
        )
    )
    return LetterDraft(
        data.claim_id,
        data.version,
        subject,
        "\n".join(lines),
        tuple(sorted(cited_evidence)),
        tuple(sorted(cited_clauses)),
    )
