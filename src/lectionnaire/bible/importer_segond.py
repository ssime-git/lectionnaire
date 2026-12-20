"""
importer_segond.py — met la Bible Segond 1910 complète dans data/segond1910/.

Source : eBible.org, « Louis Segond 1910 » (fraLSG), domaine public, fichiers
USFM. À relancer seulement pour refaire l'import :

    python -m lectionnaire.bible.importer_segond      (ou : make segond)

Un fichier par livre : {chapitre: {verset: texte}}. Sont laissés de côté les
intertitres, renvois et numéros Strong, ajoutés par les éditeurs, et le signe
« Pause » des psaumes, qui n'est pas fait pour être lu.
"""

from __future__ import annotations

import io
import json
import re
import urllib.request
import zipfile

from lectionnaire.bible.livres import LIVRES
from lectionnaire.chemins import DATA

URL = "https://ebible.org/Scriptures/fraLSG_usfm.zip"
PAGE = "https://ebible.org/fraLSG/"
SORTIE = DATA / "segond1910"
CACHE = DATA.parent / ".cache" / "segond" / "ebible.zip"
NB_VERSETS = 31170  # garde-fou : un import tronqué ne remplace rien


def lire_usfm(texte: str) -> dict[str, dict[str, str]]:
    texte = re.sub(r"\\(x|f) .*?\\\1\*", "", texte, flags=re.S)          # renvois, notes
    texte = re.sub(r"\\\+?w ([^|\\]*)\|[^\\]*\\\+?w\*", r"\1", texte)    # numéros Strong
    texte = re.sub(r"[—–-]?\s*\\qs .*?\\qs\*", "", texte, flags=re.S)    # « Pause »
    texte = re.sub(r"\\(s\d?|r|mr|ms\d?|d|b|rem)\b[^\n]*", "", texte)    # intertitres
    livre: dict[str, dict[str, str]] = {}
    for bloc in re.split(r"\\c ", texte)[1:]:
        chapitre = livre.setdefault(re.match(r"\d+", bloc)[0], {})  # type: ignore[index]
        for v in re.split(r"\\v ", bloc)[1:]:
            m = re.match(r"(\d+)\s*(.*)", v, re.S)
            propre = re.sub(r"\\\+?[a-z]+\d*\*?", " ", m[2])  # type: ignore[index]
            propre = re.sub(r"\s+([,.])", r"\1", re.sub(r"\s+", " ", propre))
            chapitre[m[1]] = propre.strip()  # type: ignore[index]
    return livre


def importer() -> int:
    if not CACHE.exists():
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        demande = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        CACHE.write_bytes(urllib.request.urlopen(demande, timeout=60).read())
    archive = zipfile.ZipFile(io.BytesIO(CACHE.read_bytes()))
    livres = {}
    for fichier, code, _ in LIVRES.values():
        nom = next(n for n in archive.namelist() if n.endswith(f"-{code}fraLSG.usfm"))
        livres[fichier] = lire_usfm(archive.read(nom).decode("utf-8"))
    total = sum(len(c) for l in livres.values() for c in l.values())
    vides = [(l, c, v) for l, d in livres.items() for c, x in d.items() for v, t in x.items() if not t]
    if total != NB_VERSETS or vides:
        raise SystemExit(f"Import refusé : {total} versets ({NB_VERSETS} attendus), vides : {vides[:5]}")
    SORTIE.mkdir(parents=True, exist_ok=True)
    for fichier, contenu in livres.items():
        (SORTIE / f"{fichier}.json").write_text(
            json.dumps(contenu, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    return total


if __name__ == "__main__":
    print(f"✓ {importer()} versets, {len(LIVRES)} livres → {SORTIE}")
