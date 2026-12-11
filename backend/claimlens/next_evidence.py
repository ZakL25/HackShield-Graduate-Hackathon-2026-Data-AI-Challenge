"""Evidence requests tied to the blocking controls."""

from .schemas import Blocker, EvidenceRequest

_REQUESTS = {
    "QUOTE_MISSING": (
        "Ajouter un devis de réparation daté et lisible.",
        "Le montant, la date d’émission et la zone des réparations.",
        ["TXT", "PDF"],
    ),
    "QUOTE_CONFLICT": (
        "Fournir le devis à retenir et clarifier les autres estimations.",
        "La date et le montant effectivement applicables.",
        ["TXT", "PDF"],
    ),
    "PHOTO_UNUSABLE": (
        "Ajouter une photo nette de la zone déclarée.",
        "La localisation et la nature du dommage.",
        ["JPEG", "PNG"],
    ),
    "ZONE_AMBIGUOUS": (
        "Fournir un autre angle et indiquer la zone concernée.",
        "La concordance de la zone avec le devis et le récit.",
        ["JPEG", "PNG", "TXT"],
    ),
    "POLICY_UNCONFIRMED": (
        "Clarifier la date ou joindre un justificatif de garantie.",
        "La période et la garantie applicables au sinistre.",
        ["PDF", "TXT"],
    ),
    "EVENT_UNCONFIRMED": (
        "Joindre une description documentée de l’événement.",
        "Le type de sinistre et les conditions pertinentes.",
        ["PDF", "TXT"],
    ),
    "CLAUSE_UNAVAILABLE": (
        "Fournir la référence du contrat applicable.",
        "La version des clauses servant de fondement.",
        ["PDF", "TXT"],
    ),
    "QUOTE_BEFORE_ACCIDENT": (
        "Fournir un devis émis après le sinistre ou expliquer son antériorité.",
        "La cohérence chronologique du devis.",
        ["PDF", "TXT"],
    ),
    "AMOUNT_MISMATCH": (
        "Justifier l’écart entre le montant déclaré et le devis.",
        "Le montant réel des réparations pertinentes.",
        ["PDF", "TXT"],
    ),
    "DATE_MISMATCH": (
        "Joindre un justificatif du type et de la date du sinistre.",
        "La nature de l’événement rapporté.",
        ["PDF", "TXT"],
    ),
}


def next_evidence(blockers: list[Blocker]) -> list[EvidenceRequest]:
    requests = []
    seen = set()
    for blocker in blockers:
        if blocker.code in seen or blocker.code not in _REQUESTS:
            continue
        request, verifies, formats = _REQUESTS[blocker.code]
        requests.append(
            EvidenceRequest(
                blocker_code=blocker.code,
                request_text=request,
                verifies=verifies,
                clause_ids=blocker.clause_ids,
                accepted_formats=formats,
            )
        )
        seen.add(blocker.code)
    return requests
