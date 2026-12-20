"""
importer_crampon.py — met les deutérocanoniques de la Bible Crampon 1923 dans
data/crampon1923/.

Source : Wikisource, « Bible Crampon 1923 », texte du domaine public. Segond
n'a pas ces sept livres. À relancer seulement pour refaire l'import :

    python -m lectionnaire.bible.importer_crampon      (ou : make crampon)

Un fichier par livre : {chapitre: {verset: texte}}. Sont laissés de côté les
sommaires de chapitre, intertitres et appels de note ; les mots en italique
(ajoutés par le traducteur pour le sens) restent dans le texte.
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request

from lectionnaire.bible.livres import DEUTEROS
from lectionnaire.chemins import DATA

API = "https://fr.wikisource.org/w/api.php?action=parse&format=json&prop=text&redirects=1&page="
PAGES = {
    "tobie": "Tobie", "judith": "Judith", "sagesse": "Sagesse", "siracide": "Ecclésiastique",
    "baruch": "Baruch", "maccabees1": "1 Machabées", "maccabees2": "2 Machabées",
}
CHAPITRES = {"tobie": 14, "judith": 16, "sagesse": 19, "siracide": 51, "baruch": 6,
             "maccabees1": 16, "maccabees2": 15}
SORTIE = DATA / "crampon1923"
CACHE = DATA.parent / ".cache" / "crampon"

_VERSET = re.compile(r'<span id="(\d+)-(\d+)[a-z]?">\s*<sup class="verset-num".*?</sup>\s*</span>', re.S)


def lire_page(source: str) -> dict[str, dict[str, str]]:
    source = re.sub(r"<(style|script)\b.*?</\1>", "", source, flags=re.S)
    source = re.sub(r'<sup[^>]*class="reference".*?</sup>', "", source, flags=re.S)
    source = re.split(r'<(?:ol|div)[^>]*class="[^"]*references', source)[0]
    source = re.sub(r"<(h[1-6])\b.*?</\1>", " ", source, flags=re.S)                     # intertitres
    source = re.sub(r'<p><i>(?:(?!</p>).)*class="sc"(?:(?!</p>).)*</p>', " ", source, flags=re.S)  # sommaires
    source = re.sub(r'<div class="alinea.*?</div>', " ", source, flags=re.S)                  # sommaires
    source = re.sub(r'<div[^>]*><a href="#Sommaire">\d+</a></div>', " ", source)             # n° de chapitre
    reperes = list(_VERSET.finditer(source))
    livre: dict[str, dict[str, str]] = {}
    for m, suivant in zip(reperes, [*reperes[1:], None]):
        bloc = source[m.end(): suivant.start() if suivant else len(source)]
        bloc = bloc.split('<span id="CH')[0]  # début du chapitre suivant
        bloc = re.sub(r"</?(?:i|span|a|b|sup)\b[^>]*>", "", bloc)
        texte = html.unescape(re.sub(r"<[^>]+>", " ", bloc))
        texte = re.sub(r"\s+([,.)\]])", r"\1", re.sub(r"\s+", " ", texte)).strip()
        texte = re.sub(r"\s*(?:[IVX]+\. — [^a-z\[]+)?\[[IVXL]+, ?[^\]]*\][^a-z]*$", "", texte)  # intertitre
        chapitre = livre.setdefault(m[1], {})
        chapitre[m[2]] = f"{chapitre.get(m[2], '')} {texte}".strip()
    return livre


def _page(fichier: str) -> str:
    cache = CACHE / f"{fichier}.html"
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        demande = urllib.request.Request(
            API + urllib.parse.quote(f"Bible Crampon 1923/{PAGES[fichier]}"),
            headers={"User-Agent": "lectionnaire-import/1.0"})
        reponse = json.loads(urllib.request.urlopen(demande, timeout=90).read())
        cache.write_text(reponse["parse"]["text"]["*"], encoding="utf-8")
    return cache.read_text(encoding="utf-8")


def importer() -> int:
    livres = {fichier: lire_page(_page(fichier)) for fichier, _ in DEUTEROS.values()}
    # L'AELF compte les versets 24 et 25 de Sagesse 2 pour un seul.
    sagesse = livres["sagesse"]["2"]
    sagesse["24"] += " " + sagesse.pop("25")
    for fichier, livre in livres.items():
        attendus = {str(c) for c in range(1, CHAPITRES[fichier] + 1)}
        vides = [(c, v) for c, d in livre.items() for v, t in d.items() if not t]
        if set(livre) != attendus or vides:  # un import tronqué ne remplace rien
            raise SystemExit(f"Import refusé : {fichier}, chapitres {sorted(livre, key=int)}, vides {vides[:5]}")
    SORTIE.mkdir(parents=True, exist_ok=True)
    for fichier, livre in livres.items():
        (SORTIE / f"{fichier}.json").write_text(
            json.dumps(livre, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    return sum(len(c) for livre in livres.values() for c in livre.values())


if __name__ == "__main__":
    print(f"✓ {importer()} versets, {len(DEUTEROS)} livres → {SORTIE}")
