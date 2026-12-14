"""
calvin.py — Jean Calvin, Commentaires sur le Nouveau Testament.

Source : l'édition Meyrueis (Paris, 1854-1855), reprise de l'édition française
de 1561, numérisée par l'Université de Genève en 4 tomes PDF. Domaine public.

Les PDF (130 à 180 Mo) sont téléchargés une fois dans .cache/calvin/ et jamais
commités. On découpe par chapitre biblique ; chaque passage renvoie à la page
exacte du PDF (#page=N), pour que le lecteur vérifie d'un clic.

    python src/calvin.py          # importe les 4 tomes dans data/tradition/textes/calvin
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CACHE = RACINE / ".cache" / "calvin"
URL_TOME = "https://www.unige.ch/theologie/numerisation/Calvin_NT/volume{n}.pdf"
TOMES = (1, 2, 3, 4)
MAX_TEXTE = 6000  # le modèle n'en lit que le début ; inutile d'alourdir le dépôt

# Ordre des livres dans chaque tome, avec le motif de leur titre courant
# (« SUR L'EPISTRE AUX ROMAINS. »). Relevé sur les PDF le 2026-12-14.
LIVRES: dict[int, list[tuple[str, str]]] = {
    2: [("Jn", r"JEHAN"), ("Ac", r"ACTES")],
    3: [("Rm", r"ROMAINS"), ("1Co", r"CORINTH"), ("2Co", r"CORINTH"), ("Ga", r"GALAT"),
        ("Ep", r"PH[ÉE]SIENS")],
    4: [("Ph", r"PHILIPP"), ("Col", r"COLOSS"), ("1Th", r"THESSAL"), ("2Th", r"THESSAL"),
        ("1Tm", r"TIMOTH"), ("2Tm", r"TIMOTH"), ("Tt", r"\bTITE\b"), ("Phm", r"PHIL[ÉE]MON"),
        ("He", r"H[ÉE][BR]RIEUX"), ("1P", r"PIERRE"), ("1Jn", r"JEHAN"), ("Jc", r"JAQUES"),
        ("2P", r"PIERRE"), ("Jude", r"\bJUDE\b")],
}

NOMS = {
    "Mt": "Matthieu", "Mc": "Marc", "Lc": "Luc", "Jn": "Jean", "Ac": "les Actes",
    "Rm": "Romains", "1Co": "1 Corinthiens", "2Co": "2 Corinthiens", "Ga": "Galates",
    "Ep": "Éphésiens", "Ph": "Philippiens", "Col": "Colossiens", "1Th": "1 Thessaloniciens",
    "2Th": "2 Thessaloniciens", "1Tm": "1 Timothée", "2Tm": "2 Timothée", "Tt": "Tite",
    "Phm": "Philémon", "He": "Hébreux", "1P": "1 Pierre", "2P": "2 Pierre", "1Jn": "1 Jean",
    "Jc": "Jacques", "Jude": "Jude",
}
NB_CHAPITRES = {
    "Mt": 28, "Mc": 16, "Lc": 24, "Jn": 21, "Ac": 28, "Rm": 16, "1Co": 16, "2Co": 13,
    "Ga": 6, "Ep": 6, "Ph": 4, "Col": 4, "1Th": 5, "2Th": 3, "1Tm": 6, "2Tm": 4, "Tt": 3,
    "Phm": 1, "He": 13, "1P": 5, "2P": 3, "1Jn": 5, "Jc": 5, "Jude": 1,
}

# En-têtes de colonnes de l'Harmonie évangélique (tome 1), variantes d'OCR comprises.
_EVANGILES = [
    ("Mt", r"MAT[TI]?[HI]{0,2}"),
    ("Mc", r"MARC|MABC|JIARC|J1AHC|M\.VKC"),
    ("Lc", r"LUC|LCC|LIC|LVC|L [IlI] C|IA.C"),
]
_ENTETE_HARMONIE = re.compile(
    r"^\s*(" + "|".join(m for _, m in _EVANGILES) + r")\.?\s+([IVXLC][IVXLCil1 ]*?)\s*[.,]?\s*$")
_CHAPITRE = re.compile(r"^\s*C[HI]{1,2}APITRE\s+(\S+)", re.M)
_CHAP_COURANT = re.compile(r"^\s*C[HI]{1,2}AP\s*\.?\s*(\S{1,8})\s*$")
_ROMAIN_VALIDE = re.compile(r"^(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")


def romain(s: str, maximum: int | None = None) -> int | None:
    """Numéro de chapitre lu par l'OCR : « IL » vaut II, « XL » vaut XI quand
    le livre n'a pas quarante chapitres. None si illisible."""
    s = s.strip().rstrip(".,").upper()
    if s.startswith("PREMIER"):
        return 1
    s = s.replace(" ", "").replace("1", "I")
    if len(s) > 1 and s.endswith("L") and s[-2] == "I":
        s = s[:-1] + "I"

    def valeur(x: str) -> int | None:
        if not x or not _ROMAIN_VALIDE.match(x):
            return None
        v = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
        return sum(-v[c] if i + 1 < len(x) and v[x[i + 1]] > v[c] else v[c]
                   for i, c in enumerate(x)) or None

    n = valeur(s)
    if maximum is not None and (n is None or n > maximum) and "L" in s:
        n = valeur(s.replace("L", "I"))
    if n is None or (maximum is not None and n > maximum):
        return None
    return n


def _haut(page: str, n: int = 4) -> list[str]:
    return [l.strip() for l in page.split("\n") if l.strip()][:n]


def _unite(sigle: str, chapitre: int, page: int, tome: int, texte: str, harmonie: bool = False) -> dict:
    titre = f"Commentaire sur {NOMS[sigle]} {chapitre}" + (" (Harmonie évangélique)" if harmonie else "")
    return {
        "id": f"calvin-{sigle}-{chapitre}", "auteur": "calvin", "livre": sigle,
        "debut": [chapitre, 1], "fin": [chapitre, 999], "chapitre_herite": False,
        "lemme": "", "analyse": "", "titre": titre, "page_pdf": page,
        "source_url": URL_TOME.format(n=tome) + f"#page={page}",
        "texte": re.sub(r"\s+", " ", texte).strip()[:MAX_TEXTE],
    }


def _harmonie(pages: list[str], tome: int) -> list[dict]:
    unites: dict[str, dict] = {}
    for i, page in enumerate(pages, start=1):
        for ligne in page.split("\n"):
            m = _ENTETE_HARMONIE.match(ligne)
            if not m:
                continue
            sigle = next(s for s, motif in _EVANGILES if re.fullmatch(motif, m[1]))
            chapitre = romain(m[2], NB_CHAPITRES[sigle])
            if chapitre and f"calvin-{sigle}-{chapitre}" not in unites:
                texte = page + (pages[i] if i < len(pages) else "")
                u = _unite(sigle, chapitre, i, tome, texte, harmonie=True)
                unites[u["id"]] = u
    return list(unites.values())


def decouper(pages: list[str], tome: int, livres: list[tuple[str, str]] | None = None) -> list[dict]:
    """Pages d'un tome (index 0 = page PDF 1) → un passage par chapitre biblique."""
    if tome == 1:
        return _harmonie(pages, tome)
    livres = LIVRES[tome] if livres is None else livres
    courant, chapitre = -1, 0
    lignes_vues = False  # le livre courant a-t-il déjà eu sa ligne CHAPITRE ?
    debuts: list[tuple[int, int, int]] = []  # (index livre, chapitre, page)

    def ouvrir(page: int) -> None:
        debuts.append((courant, chapitre, page))

    for i, page in enumerate(pages, start=1):
        haut = _haut(page)
        if any(l.startswith("TABLE") for l in haut):
            break
        saute = False
        titre = next((l for l in haut if l.startswith("SUR ")), None)
        if titre and not (courant >= 0 and re.search(livres[courant][1], titre)):
            suivant = next((k for k in range(courant + 1, len(livres))
                            if re.search(livres[k][1], titre)), None)
            if suivant is not None:
                courant, chapitre, saute, lignes_vues = suivant, 1, True, False
                ouvrir(i)
        m = _CHAPITRE.search(page)
        if m:
            maximum = NB_CHAPITRES[livres[courant][0]] if courant >= 0 else None
            n = romain(m[1], maximum)
            # CHAPITRE PREMIER ouvre le livre suivant, sauf si le titre courant
            # (« Argument sur… ») vient d'ouvrir ce livre-ci.
            unique = courant >= 0 and NB_CHAPITRES[livres[courant][0]] == 1
            if n == 1 and courant >= 0 and not lignes_vues and not unique:
                lignes_vues = True
            elif n == 1 and not saute and courant + 1 < len(livres):
                courant, chapitre, lignes_vues = courant + 1, 1, True
                ouvrir(i)
            elif courant >= 0 and n in (chapitre + 1, chapitre + 2):
                chapitre, lignes_vues = n, True
                ouvrir(i)
            continue
        if courant >= 0:
            for l in haut:
                c = _CHAP_COURANT.match(l)
                if c and romain(c[1], NB_CHAPITRES[livres[courant][0]]) == chapitre + 1:
                    chapitre += 1
                    ouvrir(i)
                    break

    unites = []
    for k, (livre, chap, page) in enumerate(debuts):
        fin = debuts[k + 1][2] if k + 1 < len(debuts) else len(pages) + 1
        sigle = livres[livre][0]
        texte = "\n".join(pages[page - 1: max(fin - 1, page)])
        unites.append(_unite(sigle, chap, page, tome, texte))
    # Un chapitre ne compte qu'une fois (le premier début l'emporte).
    vus: set[str] = set()
    return [u for u in unites if not (u["id"] in vus or vus.add(u["id"]))]


def telecharger(n: int, cache: Path = CACHE) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    cible = cache / f"volume{n}.pdf"
    if not cible.exists():
        print(f"↓ tome {n}…")
        with urllib.request.urlopen(URL_TOME.format(n=n)) as r, open(cible.with_suffix(".part"), "wb") as f:
            shutil.copyfileobj(r, f)
        cible.with_suffix(".part").rename(cible)
    return cible


def pages(pdf: Path) -> list[str]:
    """Texte de chaque page (pdftotext, sans -layout : l'ordre des colonnes
    est meilleur). Index 0 = page PDF 1."""
    texte = subprocess.run(["pdftotext", str(pdf), "-"], check=True, capture_output=True).stdout
    return texte.decode("utf-8", errors="replace").split("\f")


def importer(cache: Path = CACHE, racine: Path | None = None) -> int:
    from corpus import TEXTES, _enregistrer
    racine = TEXTES if racine is None else racine
    dossier = racine / "calvin" / "passages"
    if dossier.exists():
        for f in dossier.glob("*.json"):
            f.unlink()
    total = 0
    for n in TOMES:
        unites = decouper(pages(telecharger(n, cache)), n)
        for u in unites:
            _enregistrer(u, racine)
        print(f"✓ tome {n} : {len(unites)} chapitres")
        total += len(unites)
    return total


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    print(f"{importer()} passages Calvin enregistrés.")
