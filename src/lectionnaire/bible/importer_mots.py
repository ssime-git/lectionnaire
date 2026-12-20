"""
importer_mots.py — met les mots hébreux et grecs de la Bible dans data/mots/.

Source : STEPBible (Tyndale House, Cambridge), CC BY 4.0 : textes étiquetés
TAHOT (hébreu) et TAGNT (grec), lexiques TBESH et TBESG. À relancer seulement
pour refaire l'import :

    make mots

- `data/mots/<livre>.json` : {chapitre: {verset: [[mot, translittération, sens
  dans le verset, numéro Strong], …]}}, dans la numérotation hébraïque, celle de
  l'AELF. Articles, prépositions et conjonctions sont laissés de côté.
- `data/mots/lexique.json` : {Strong: [mot, translittération, sens, définition]}.
"""

from __future__ import annotations

import html
import json
import re
import unicodedata
import urllib.parse
import urllib.request

from lectionnaire.bible.livres import LIVRES
from lectionnaire.chemins import DATA, RACINE

BASE = "https://raw.githubusercontent.com/STEPBible/STEPBible-Data/master/"
TEXTES = "Translators Amalgamated OT+NT/"
HEBREU = [f"{TEXTES}TAHOT {p} - Translators Amalgamated Hebrew OT - STEPBible.org CC BY.txt"
          for p in ("Gen-Deu", "Jos-Est", "Job-Sng", "Isa-Mal")]
GREC = [f"{TEXTES}TAGNT {p} - Translators Amalgamated Greek NT - STEPBible.org CC-BY.txt"
        for p in ("Mat-Jhn", "Act-Rev")]
LEXIQUES = ["Lexicons/TBESH - Translators Brief lexicon of Extended Strongs for Hebrew - STEPBible.org CC BY.txt",
            "Lexicons/TBESG - Translators Brief lexicon of Extended Strongs for Greek - STEPBible.org CC BY.txt"]
SORTIE = DATA / "mots"
CACHE = RACINE / ".cache" / "step"
DEFINITION = 600
MINIMUM = 230_000  # garde-fou : un import tronqué ne remplace rien

_REF = re.compile(r"(\w{3})\.(\d+)\.(\d+)(?:\((\d+)\.(\d+)\))?[^#\t]*#\d+=(\S+)")
# Marque de l'objet, « que », « qui », « si », « à », « sur », « de ».
_VIDES_HEBREUX = {"H0853", "H3588", "H0834", "H0518", "H0413", "H5921", "H4480"}
_VIDES_GRECS = ("T-", "CONJ", "PREP", "PRT")


def _telecharger(chemin: str) -> str:
    nom = chemin.split("/")[-1].split(" - ")[0].replace(" ", "_") + ".txt"
    cache = CACHE / nom
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        demande = urllib.request.Request(BASE + urllib.parse.quote(chemin),
                                         headers={"User-Agent": "lectionnaire-import/1.0"})
        cache.write_bytes(urllib.request.urlopen(demande, timeout=180).read())
    return cache.read_text(encoding="utf-8")


def _sans_accents_hebreux(mot: str) -> str:
    """Retire la cantillation, garde les voyelles."""
    nu = "".join(c for c in unicodedata.normalize("NFD", mot) if not "\u0591" <= c <= "\u05af" and c != "\u05bd")
    return unicodedata.normalize("NFC", re.sub(r"[/׀׃־]|\\.*| [ספ]$", "", nu))


def _translitteration(t: str) -> str:
    return re.sub(r"[./\\]", "", t).strip(" -").lower()


def lire_hebreu(texte: str) -> list[tuple[str, int, int, list[str]]]:
    sortie = []
    for ligne in texte.splitlines():
        m = _REF.match(ligne)
        if not m:
            continue
        c = ligne.split("\t")
        strong = re.search(r"\{(H\d{4})[A-Za-z]?\}", c[4])
        if not strong or strong[1] in _VIDES_HEBREUX or strong[1].startswith("H9"):
            continue
        chapitre, verset = (m[4], m[5]) if m[4] else (m[2], m[3])
        sortie.append((m[1], int(chapitre), int(verset),
                       [_sans_accents_hebreux(c[1]), _translitteration(c[2]),
                        re.sub(r"\s+", " ", c[3].replace("/", " ")).strip(), strong[1]]))
    return sortie


def lire_grec(texte: str) -> list[tuple[str, int, int, list[str]]]:
    sortie = []
    for ligne in texte.splitlines():
        m = _REF.match(ligne)
        if not m or "N" not in m[6]:  # le texte de Nestle-Aland, celui de l'AELF
            continue
        c = ligne.split("\t")
        strong, _, forme = c[3].partition("=")
        mot = re.match(r"(\S+?)[,.;·]?\s*\(([^)]*)\)", c[1])
        if not mot or forme.startswith(_VIDES_GRECS) or not re.match(r"G\d{4}", strong):
            continue
        sortie.append((m[1], int(m[2]), int(m[3]), [mot[1], mot[2].lower(), c[2].strip(), strong[:5]]))
    return sortie


def lire_lexique(texte: str) -> dict[str, list[str]]:
    lexique: dict[str, list[str]] = {}
    for ligne in texte.splitlines():
        c = ligne.split("\t")
        if len(c) < 8 or not re.match(r"[HG]\d{4}", c[0]):
            continue
        definition = re.sub(r"<[^>]+>", " ", re.sub(r"<ref=.*?</ref>", "", c[7]))
        definition = re.sub(r"(?:\s*[,;])+(?=\s*[,;:.)\]])", "", re.sub(r"\s+", " ", html.unescape(definition)))
        definition = re.sub(r"\( ?,? ?(?:al\.)?\)| :(?=[;,.]|$)", "", definition).strip(" ,;")
        lexique.setdefault(c[0][:5], [c[3], _translitteration(c[4]), c[6], definition[:DEFINITION]])
    return lexique


def importer() -> int:
    fichiers = {usfm: fichier for fichier, usfm, _ in LIVRES.values()}
    livres: dict[str, dict] = {}
    for lire, chemins in ((lire_hebreu, HEBREU), (lire_grec, GREC)):
        for chemin in chemins:
            for code, chapitre, verset, mot in lire(_telecharger(chemin)):
                livre = livres.setdefault(fichiers[code.upper()], {})
                livre.setdefault(str(chapitre), {}).setdefault(str(verset), []).append(mot)
    complet = {k: v for chemin in LEXIQUES for k, v in lire_lexique(_telecharger(chemin)).items()}
    employes = {m[3] for l in livres.values() for c in l.values() for v in c.values() for m in v}
    total = sum(len(v) for l in livres.values() for c in l.values() for v in c.values())
    if len(livres) != len(fichiers) or total < MINIMUM:
        raise SystemExit(f"Import refusé : {total} mots, livres absents {set(fichiers.values()) - set(livres)}")
    SORTIE.mkdir(parents=True, exist_ok=True)
    livres["lexique"] = {k: complet[k] for k in sorted(employes) if k in complet}
    for nom, contenu in livres.items():
        lignes = ",\n".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False, separators=(',', ':'))}"
                            for k, v in contenu.items())
        (SORTIE / f"{nom}.json").write_text("{\n" + lignes + "\n}\n", encoding="utf-8")
    return total


if __name__ == "__main__":
    print(f"✓ {importer()} mots → {SORTIE}")
