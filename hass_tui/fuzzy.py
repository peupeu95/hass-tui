"""Recherche floue (fuzzy matching) tolérante aux accents.

Utilisée pour filtrer la liste des entités et pour l'autocomplétion.
"""
from __future__ import annotations

import unicodedata

SEPARATORS = " _./-:@"


def fold(text: str) -> str:
    """Minuscules + suppression des accents (é -> e)."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").casefold()


def fuzzy_score(query: str, text: str) -> float | None:
    """Score de correspondance entre `query` et `text`.

    Retourne ``None`` si `query` n'est pas une sous-séquence de `text`
    (après normalisation), sinon un score d'autant plus élevé que la
    correspondance est bonne (sous-chaîne compacte, en début de mot...).
    """
    q = fold(query).strip()
    t = fold(text)
    if not q:
        return 0.0
    if not t:
        return None
    if q in t:
        idx = t.index(q)
        score = 100.0 - idx + len(q) * 2.0
        if idx == 0 or t[idx - 1] in SEPARATORS:
            score += 10.0
        return score
    score = 0.0
    qi = 0
    streak = 0
    prev = -2
    for i, ch in enumerate(t):
        if qi < len(q) and ch == q[qi]:
            streak = streak + 1 if i == prev + 1 else 0
            matched = 1.0 + streak * 2.0
            if i == 0 or t[i - 1] in SEPARATORS:
                matched += 5.0
            score += matched
            prev = i
            qi += 1
    if qi < len(q):
        return None
    score -= len(t) * 0.05
    return score


def fuzzy_match(query: str, candidates: list[str]) -> list[str]:
    """Trie `candidates` par pertinence décroissante pour `query`."""
    scored: list[tuple[float, str]] = []
    for candidate in candidates:
        score = fuzzy_score(query, candidate)
        if score is not None:
            scored.append((-score, candidate))
    scored.sort()
    return [candidate for _, candidate in scored]


def fuzzy_match_fields(query: str, items: list, fields: list) -> list:
    """Trie `items` (objets quelconques) selon le meilleur score sur `fields`.

    `fields` est une liste de fonctions item -> str.
    """
    scored: list[tuple[float, int, object]] = []
    for index, item in enumerate(items):
        best: float | None = None
        for field in fields:
            score = fuzzy_score(query, field(item))
            if score is not None and (best is None or score > best):
                best = score
        if best is not None:
            scored.append((-best, index, item))
    scored.sort(key=lambda entry: (entry[0], entry[1]))
    return [item for _, _, item in scored]
