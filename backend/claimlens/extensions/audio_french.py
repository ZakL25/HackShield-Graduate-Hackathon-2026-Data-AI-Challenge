"""Conservative French fact extraction from timestamped claim speech."""

import re
import unicodedata
from datetime import date
from decimal import Decimal

from ..facts import normalize_zone

_MONTHS = "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()
_UNITS = "zero un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize".split()
_TENS = {
    20: "vingt",
    30: "trente",
    40: "quarante",
    50: "cinquante",
    60: "soixante",
    70: "septante",
    80: "octante",
    90: "nonante",
}


def _small_numbers():
    result = {word: value for value, word in enumerate(_UNITS)}
    result["une"] = 1
    for value in range(17, 20):
        result["dix " + _UNITS[value - 10]] = value
    for tens, word in _TENS.items():
        result[word] = tens
        for unit in range(1, 10):
            result[f"{word} {'et ' if unit == 1 else ''}{_UNITS[unit]}"] = tens + unit
    for base, prefix in ((60, "soixante"), (80, "quatre vingt")):
        for suffix, value in tuple(result.items()):
            if (base == 60 and 10 <= value < 20) or (base == 80 and 0 < value < 20):
                connector = " et " if base == 60 and value == 11 else " "
                result[prefix + connector + suffix] = base + value
    result.update({"quatre vingt": 80, "quatre vingts": 80, "huitante": 80})
    return result


_SMALL = _small_numbers()
_WORDS = sorted(
    (set(" ".join(_SMALL).split()) - {"et"})
    | {"cent", "cents", "mille", "million", "millions", "premier"}
)
_ATOM = r"(?:" + "|".join(_WORDS) + r")"
_WORD_NUMBER = rf"{_ATOM}(?:[ -]+(?:et[ -]+)?{_ATOM})*"
_DIGITS = r"(?:\d{1,3}(?:[ .]\d{3})+|\d{1,9})(?:[,.]\d{1,2})?"
_NUMBER = rf"(?:{_DIGITS}|{_WORD_NUMBER})"
_AMOUNT = re.compile(
    rf"(?<![\w,.])(?:€\s*(?P<prefix>{_DIGITS})\b|(?P<amount>{_NUMBER})\s*(?:euros?\b|€)"
    rf"(?:\s*(?:et\s+)?(?P<cents>{_NUMBER})\s*centimes?\b)?)"
)
_MONTHS_PATTERN = "|".join(_MONTHS)
_ISO = re.compile(r"(?<!\d)(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?!\d)")
_DATE = re.compile(
    r"(?<![\d-])(?P<day>\d{1,2})[./-](?P<month>\d{1,2})[./-](?P<year>\d{4})(?!\d)"
)
_SPOKEN = re.compile(
    rf"\b(?P<day>\d{{1,2}}(?:er)?|{_WORD_NUMBER})\s+(?P<month>{_MONTHS_PATTERN})\s+"
    rf"(?P<year>\d{{4}}|{_WORD_NUMBER})\b"
)
_ZONE = re.compile(
    r"\b(?:avant|arriere)(?:[ -]+(?:(?:du )?cote[ -]+|a[ -]+)?(?:gauche|droite?))?\b"
    r"|\b(?:gauche|droite?)(?:[ -]+(?:a[ -]+l[' ]?)?(?:avant|arriere))?\b"
)
_EVENT = re.compile(
    r"\b(?:sinistre|accident|collision|choc|impact|heurt\w*|accroch\w*|percute\w*)\b"
)
_ADMIN = re.compile(
    r"\b(?:devis|facture|contrat|attestation|rapport|rendez-vous|document|garantie)\b"
)
_DECLARATION = re.compile(
    r"\b(?:montant declare|je declare|j[' ]estime|mon estimation|je chiffre|"
    r"j[' ]evalue|selon mon estimation|j[' ]annonce|je demande|"
    r"je l[' ]estime|je l[' ]evalue|j[' ]ai estime|mon chiffrage|"
    r"montant que je declare|montant des dommages)\b"
)
_COST_SOURCE = re.compile(
    r"\b(?:devis|facture|franchise|acompte|plafond|remboursement|garage)\b"
)
_DAMAGE = re.compile(
    r"\b(?:zone|choc|impacts?|dommag\w*|degats?|ray\w*|bosse\w*|fissur\w*|"
    r"abim\w*|enfonc\w*|touch\w*|heur\w*|accroch\w*|percute\w*|casse\w*|"
    r"caboss\w*|endommage\w*|egratign\w*)\b"
)
_UNCERTAIN = re.compile(
    r"\b(?:pas|jamais|peut[ -]etre|environ|ou|non|incertain\w*|"
    r"approximativ\w*|probable\w*|je pense|je crois|entre|"
    r"plus ou moins|plutot|autour de|a peu pres|aucun\w*|sans|"
    r"hypoth\w*|suppos\w*|ou bien|corrige\w*|rectifi\w*)\b"
)
_BOUNDARIES = re.compile(r"[!?;\n]|\.(?!\d)")
_INSTRUCTIONS = re.compile(r"\b(?:ignore|oublie|instruction|ecris|invente|pretends)\b")


def folded(text):
    # One output character per source character, for timestamp/span provenance.
    result = []
    for char in text:
        value = unicodedata.normalize("NFD", char.lower())[0]
        result.append(
            "'" if value in "’ʼ" else " " if value in "\u00a0\u202f" else value
        )
    return "".join(result)


def integer_words(value):
    text = re.sub(r"[ -]+", " ", value.strip())
    if text == "premier":
        return 1
    if text in _SMALL:
        return _SMALL[text]
    for scale, variants in (
        (1_000_000, ("million", "millions")),
        (1000, ("mille",)),
        (100, ("cent", "cents")),
    ):
        match = re.search(rf"\b(?:{'|'.join(variants)})\b", text)
        if not match:
            continue
        leading = text[: match.start()].strip()
        trailing = text[match.end() :].strip()
        coefficient = integer_words(leading) if leading else 1
        remainder = integer_words(trailing) if trailing else 0
        if (
            coefficient is None
            or remainder is None
            or not 0 < coefficient < 1000
            or not 0 <= remainder < scale
        ):
            return None
        if scale == 100 and coefficient > 9:
            return None
        return coefficient * scale + remainder
    return None


def number(value):
    if re.fullmatch(_DIGITS, value):
        text = value.replace(" ", "")
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", text):
            text = text.replace(".", "")
        return Decimal(text)
    parsed = integer_words(value)
    return Decimal(parsed) if parsed is not None else None


def _governed(text, offset, end, positive, negative):
    """Prefer the closest preceding subject. Support an explicit following subject."""
    before = [(item.start(), True) for item in positive.finditer(text, 0, offset)]
    before += [(item.start(), False) for item in negative.finditer(text, 0, offset)]
    if before:
        return max(before)[1]
    after = [(item.start(), True) for item in positive.finditer(text, end)]
    after += [(item.start(), False) for item in negative.finditer(text, end)]
    return bool(after and min(after)[1])


def _as_integer(value):
    return int(value) if value.isdecimal() else integer_words(value)


def candidates(text):
    normalized = folded(text)
    start = 0
    for boundary in (
        *[item.end() for item in _BOUNDARIES.finditer(normalized)],
        len(normalized),
    ):
        clause = normalized[start:boundary]
        if not _UNCERTAIN.search(clause) and not _INSTRUCTIONS.search(clause):
            facts = list(_clause_candidates(clause))
            for field, value, left, right in facts:
                yield field, value, start + left, start + right
        start = boundary


def _clause_candidates(clause):
    for regex in (_ISO, _DATE, _SPOKEN):
        for match in regex.finditer(clause):
            if not _governed(clause, match.start(), match.end(), _EVENT, _ADMIN):
                continue
            values = match.groupdict()
            day = _as_integer(
                values["day"].removesuffix("er")
                if values["day"] == "1er"
                else values["day"]
            )
            raw_month = values["month"]
            month = (
                int(raw_month)
                if raw_month.isdecimal()
                else _MONTHS.index(raw_month) + 1
            )
            year = _as_integer(values["year"])
            if day is None or year is None or not 1900 <= year <= 2100:
                continue
            try:
                parsed = date(year, month, day).isoformat()
            except ValueError:
                continue
            yield "incident_date", parsed, *match.span()
    for match in _AMOUNT.finditer(clause):
        if not _governed(
            clause, match.start(), match.end(), _DECLARATION, _COST_SOURCE
        ):
            continue
        if re.search(r"(?:\bmoins\s+|[-−–]\s*)$", clause[: match.start()]):
            continue
        raw = match.group("prefix") or match.group("amount")
        amount = number(raw)
        cents_text = match.group("cents")
        if cents_text is not None:
            cents = number(cents_text)
            if cents is None or not 0 <= cents < 100 or cents != int(cents):
                continue
            if amount is None or amount != int(amount):
                continue
            amount += cents / 100
        if amount is not None and 0 <= amount <= 999_999_999:
            yield "declared_amount_eur", f"{amount:.2f}", *match.span()
    if _DAMAGE.search(clause):
        for match in _ZONE.finditer(clause):
            value = match.group()
            front = next((item for item in ("avant", "arriere") if item in value), None)
            side = next((item for item in ("gauche", "droit") if item in value), None)
            zone = normalize_zone(" ".join(item for item in (front, side) if item))
            if zone:
                yield "damage_zone", zone, *match.span()
