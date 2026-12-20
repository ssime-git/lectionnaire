"""Les mots hébreux et grecs d'une lecture, avec leur définition au lexique."""

from __future__ import annotations

import json
from functools import lru_cache

from lectionnaire.bible.ecriture import analyser
from lectionnaire.bible.livres import LIVRES
from lectionnaire.chemins import DATA

MOTS = DATA / "mots"
CREDIT = "STEPBible (Tyndale House, Cambridge), CC BY 4.0"


@lru_cache(maxsize=None)
def _lire(nom: str) -> dict:
    chemin = MOTS / f"{nom}.json"
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}


def mots_de(reference: str) -> list[dict]:
    """Les mots d'une référence AELF, dans l'ordre du texte. Vide pour les
    deutérocanoniques : le dépôt n'a pas leur texte grec."""
    lue = analyser(reference)
    if not lue or lue[0] not in LIVRES:
        return []
    livre = _lire(LIVRES[lue[0]][0])
    return [{"verset": v, "mot": mot, "translitteration": t, "sens": sens, "strong": strong}
            for c, v in lue[1] for mot, t, sens, strong in livre.get(str(c), {}).get(str(v), [])]


def fiche(strong: str) -> dict | None:
    entree = _lire("lexique").get(strong)
    if not entree:
        return None
    return {"strong": strong, **dict(zip(("mot", "translitteration", "sens", "definition"), entree, strict=True))}
