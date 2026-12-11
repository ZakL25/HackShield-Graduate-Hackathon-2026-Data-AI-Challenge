"""Shared location normalization without document access."""

import re
import unicodedata

_ZONES = (
    "avant gauche",
    "avant droit",
    "arrière gauche",
    "arrière droit",
    "avant",
    "arrière",
    "gauche",
    "droite",
)


def normalized_text(value: str) -> str:
    return "".join(
        char
        for char in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(char)
    )


def normalize_zone(value: str) -> str | None:
    text = re.sub(r"\bdroite?\b", "droit", normalized_text(value))
    for zone in _ZONES:
        pattern = normalized_text(zone).replace("droite", "droit")
        if re.search(rf"\b{pattern}\b", text):
            return zone
    return None


def related_zones(left: str, right: str) -> bool:
    lhs = set(left.replace("droite", "droit").split())
    rhs = set(right.replace("droite", "droit").split())
    return lhs <= rhs or rhs <= lhs
