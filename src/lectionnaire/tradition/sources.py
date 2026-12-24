"""
sources.py — le registre des sources citables.

Un identifiant (passage du corpus ou éclairage) se résout en auteur, titre et
lien d'origine. C'est la seule porte d'entrée des URL affichées : le modèle
donne un id, jamais une adresse.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from pathlib import Path

from lectionnaire.bible.refs import parser_versets
from lectionnaire.chemins import RACINE
from lectionnaire.tradition.corpus import AUTEURS, TEXTES

ECLAIRAGES = RACINE / "data" / "eclairages.json"

# Les pages produites par la génération sourcée portent cette marque : une
# racine ou une source du carnet qui nomme un auteur y renvoie à une source
# enregistrée, avec son lien. Les pages plus anciennes n'ont pas la marque.
CITATIONS_SOURCEES = "sourcees"


def est_sourcee(d: dict) -> bool:
    return d.get("citations") == CITATIONS_SOURCEES

# Les pages dont chaque bloc a été écrit depuis un dossier de preuves, puis
# vérifié (voir redaction/verification.py), portent en plus celle-ci.
PREUVES_STRICTES = "strictes"


def est_stricte(d: dict) -> bool:
    return d.get("preuves") == PREUVES_STRICTES


# Attributions permises sans source : une note historique ou une référence
# biblique (« Rm 8, 22 », « 1 Co 13 »).
ATTRIBUTION_LIBRE = re.compile(
    r"^(Note historique|[1-3]?\s?[A-ZÉ][a-zéèêû]{0,3}\.?\s+\d+(\s*,\s*[\d\-–a-z.; ]+)?)$")

DOMAINE_PUBLIC, SOUS_DROITS = "domaine_public", "sous_droits"

# Les lectures du jour arrivent parfois avec le nom du livre en toutes lettres.
SIGLES = {
    "Matthieu": "Mt", "Marc": "Mc", "Luc": "Lc", "Jean": "Jn", "Romains": "Rm",
    "Galates": "Ga", "Éphésiens": "Ep", "Ép": "Ep", "Philippiens": "Ph",
    "Psaume": "Ps", "Psaumes": "Ps", "Ézéchiel": "Ez", "Daniel": "Dn", "Siracide": "Si",
    "Deutéronome": "Dt", "Michée": "Mi", "Genèse": "Gn", "Isaïe": "Is", "Jérémie": "Jr",
    "Apocalypse": "Ap", "Exode": "Ex", "Job": "Jb", "Proverbes": "Pr", "Qohèleth": "Qo",
}
MAX_ECLAIRAGES = 2


def _eclairages(chemin: Path = ECLAIRAGES) -> list[dict]:
    return json.loads(chemin.read_text(encoding="utf-8"))


def _passage_du_corpus(ident: str, racine: Path) -> dict | None:
    if not re.fullmatch(r"[a-z]+-[\w\-]+", ident):
        return None
    f = racine / ident.split("-", 1)[0] / "passages" / f"{ident}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def fiche_eclairage(ident: str, chemin: Path = ECLAIRAGES) -> dict | None:
    return next((e for e in _eclairages(chemin) if e["id"] == ident), None)


def resoudre(ident: str | None, racine: Path = TEXTES,
             eclairages: Path = ECLAIRAGES) -> dict | None:
    """id → {id, auteur, titre, url, credit, regime}, ou None si inconnu."""
    if not ident or not isinstance(ident, str):
        return None
    u = _passage_du_corpus(ident, racine)
    if u and u.get("source_url") and u.get("auteur") in AUTEURS:
        a = AUTEURS[u["auteur"]]
        return {"id": ident, "auteur": a.nom, "titre": u["titre"], "url": u["source_url"],
                "credit": a.credit, "regime": DOMAINE_PUBLIC}
    for e in _eclairages(eclairages):
        if e["id"] == ident and e.get("url"):
            return {"id": ident, "auteur": e["auteur"], "titre": f"{e['oeuvre']}, {e['repere']}",
                    "url": e["url"], "credit": "Reformulation éditoriale", "regime": SOUS_DROITS}
    return None


def _passage(reference: str) -> tuple[str | None, int | None, list[int]]:
    """« Ps 22 (23), 1-6 » → ("Ps", 23, [1..6]) : pour les psaumes, la
    numérotation hébraïque (entre parenthèses, celle de Segond) fait foi."""
    if re.match(r"\s*\d+\s*\(\d+[AB]?\)", reference):  # « 88 (89), 2-3 » sans sigle
        reference = "Ps " + reference.strip()
    m = re.match(r"\s*(\S+)\s+(\d+)\s*\((\d+)[AB]?\)\s*,\s*(.+)", reference)
    if m:
        reference = f"{m.group(1)} {m.group(3)}, {m.group(4)}"
    tete = re.match(r"\s*\S+\s+(\d+)\s*,(.*)", reference)
    if not tete:
        return None, None, []
    chapitre_lu, suite = int(tete.group(1)), tete.group(2)
    # « Mt 21, 33-22, 14 » change de chapitre : pas pris en charge. Mais
    # « Ps 33 (34), 2-3, 4-5 » n'est qu'une suite de versets du même psaume.
    for a, b in re.findall(r"(\d+)[a-z]*\s*-\s*(\d+)\s*,", suite):
        if int(b) == chapitre_lu + 1 and int(b) < int(a):
            return None, None, []
    reference = reference[:tete.start(2)] + suite.replace(",", ".")
    livre, chapitre, versets = parser_versets(reference)
    return SIGLES.get(livre, livre), chapitre, versets


def _ancre(a: list) -> tuple[str, int, set[int]]:
    """[livre, chapitre, verset] ou [livre, chapitre, début, fin]."""
    fin = a[3] if len(a) > 3 else a[2]
    return a[0], a[1], set(range(a[2], fin + 1))


def eclairages_pour(lectures: list[dict], maximum: int | None = MAX_ECLAIRAGES,
                    sauf: Collection[str] = ()) -> list[dict]:
    """Corpus relu, apparié à un verset effectivement présent dans les lectures.

    Aucun appel au modèle : on ne lui demande pas d'inventer une attribution.
    L'évangile passe en premier ; deux auteurs différents au plus.
    `sauf` : ids à laisser de côté (déjà montrés la veille).
    """
    corpus = _eclairages() if lectures else []
    resultat, auteurs = [], set()
    for lecture in reversed(lectures):
        reference = lecture.get("reference", "")
        livre, chapitre, versets = _passage(reference)
        if not livre:
            continue
        for e in corpus:
            if e["id"] in sauf or e["auteur"] in auteurs or any(r["id"] == e["id"] for r in resultat):
                continue
            if any(l == livre and c == chapitre and v & set(versets)
                   for l, c, v in map(_ancre, e["ancrages"])):
                resultat.append({**e, "lecture": reference})
                auteurs.add(e["auteur"])
    return resultat if maximum is None else resultat[:maximum]


def citables(lectures: list[dict], passages: list[dict]) -> list[dict]:
    """Ce que le modèle peut citer aujourd'hui : les passages candidats du
    corpus et les éclairages ancrés sur les lectures."""
    sortie = [{"id": u["id"], "auteur": AUTEURS[u["auteur"]].nom, "titre": u["titre"],
               "resume": u.get("analyse", ""), "regime": DOMAINE_PUBLIC}
              for u in passages if u.get("auteur") in AUTEURS]
    sortie += [{"id": e["id"], "auteur": e["auteur"], "titre": f"{e['oeuvre']}, {e['repere']}",
                "resume": e.get("analyse", ""), "regime": SOUS_DROITS}
               for e in eclairages_pour(lectures, maximum=None)]
    return sortie
