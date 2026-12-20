"""
calvin.py — Jean Calvin, Commentaires sur le Nouveau Testament.

Source : l'édition Meyrueis (Paris, 1854-1855), reprise de l'édition française
de 1561, numérisée par l'Université de Genève en 4 tomes PDF. Domaine public.

Les PDF (130 à 180 Mo) sont téléchargés une fois dans .cache/calvin/ et jamais
commités. Calvin imprime un bloc de versets puis le commente : un passage du
corpus = un de ces blocs, lié à la page du PDF où il s'ouvre (#page=N). Un bloc
dont on ne sait pas lire le livre ou le chapitre est laissé de côté, jamais
deviné.

    python src/calvin.py          # importe les 4 tomes dans data/tradition/textes/calvin
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Callable

RACINE = Path(__file__).resolve().parent.parent
CACHE = RACINE / ".cache" / "calvin"
URL_TOME = "https://www.unige.ch/theologie/numerisation/Calvin_NT/volume{n}.pdf"
TOMES = (1, 2, 3, 4)
SEGOND_API = "https://api.getbible.net/v2/ls1910/{n}.json"  # contrôle de l'import seulement
RESSEMBLANCE, MARGE = 0.25, 1.4  # seuils réglés sur les 4 tomes le 2026-12-20
Identificateur = Callable[[list[tuple[int, str]], set[str]], "tuple[str, int] | None"]
MAX_TEXTE = 4000  # ce que lisent le rédacteur et le vérificateur (verifier.EXTRAIT)
MIN_TEXTE = 300  # en deçà, le commentaire n'a pas été retrouvé : passage écarté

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


def _unite(sigle: str, chapitre: int, page: int, tome: int, texte: str,
           versets: tuple[int, int] | None = None) -> dict:
    debut, fin = versets or (1, 999)
    plage = "" if versets is None else f", {debut}" if debut == fin else f", {debut}-{fin}"
    return {
        "id": f"calvin-{sigle}-{chapitre}" + (f"-{debut}" if versets else ""),
        "auteur": "calvin", "livre": sigle,
        "debut": [chapitre, debut], "fin": [chapitre, fin], "chapitre_herite": False,
        "lemme": "", "analyse": "",
        "titre": f"Commentaire sur {NOMS[sigle]} {chapitre}{plage}"
                 + (" (Harmonie évangélique)" if tome == 1 else ""),
        "page_pdf": page, "source_url": URL_TOME.format(n=tome) + f"#page={page}",
        "texte": re.sub(r"\s+", " ", texte).strip()[:MAX_TEXTE],
    }


def chapitres(pages: list[str], tome: int, livres: list[tuple[str, str]] | None = None) -> list[dict]:
    """Tomes 2 à 4 : où s'ouvre chaque chapitre (index 0 = page PDF 1)."""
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


_VERSET = re.compile(r"^\s*(\d{1,2})\s+(?=[^\W\d_]|/|«|\")(?![^\W\d_]+\.?,\s*[IVXLC]+\b)")
_COLONNE_VIDE = re.compile(r"^\s*(?:" + "|".join(m for _, m in _EVANGILES) + r")\s*\.?\s*$")


def _jetons(pages: list[str], tome: int, livres: list[tuple[str, str]] | None) -> list[dict]:
    """Les lignes utiles, dans l'ordre : numéros de verset et en-têtes. Pour
    les tomes 2 à 4, chaque verset connaît déjà son (livre, chapitre)."""
    ouvertures: dict[int, list[tuple[str, int]]] = {}
    derniere = len(pages)
    if tome != 1:
        for u in chapitres(pages, tome, livres):
            ouvertures.setdefault(u["page_pdf"], []).append((u["livre"], u["debut"][0]))
        derniere = next((i for i, p in enumerate(pages) if ouvertures and i > max(ouvertures)
                         and any(l.startswith("TABLE") for l in _haut(p))), len(pages))
    jetons: list[dict] = []
    cle, ligne = None, 0
    for i, page in enumerate(pages[:derniere], start=1):
        file = list(ouvertures.get(i, []))
        # Un chapitre s'ouvre à sa ligne CHAPITRE ; sans elle, en haut de page.
        for _ in range(len(file) - len(_CHAPITRE.findall(page))):
            cle = file.pop(0)
        for l in page.split("\n"):
            ligne += 1
            if file and _CHAPITRE.match(l):
                cle = file.pop(0)
                continue
            if tome == 1:
                m = _ENTETE_HARMONIE.match(l)
                if m:
                    sigle = next(x for x, motif in _EVANGILES if re.fullmatch(motif, m[1]))
                    n = romain(m[2], NB_CHAPITRES[sigle])
                    jetons.append({"entete": (sigle, n) if n else None, "ligne": ligne, "page": i})
                    continue
                if _COLONNE_VIDE.match(l):
                    jetons.append({"entete": None, "ligne": ligne, "page": i})
                    continue
            m = _VERSET.match(l)
            if m and (cle or tome == 1):
                jetons.append({"n": int(m[1]), "ligne": ligne, "page": i, "cle": cle})
    return jetons


def _suites(jetons: list[dict]) -> list[dict]:
    """Suites de versets qui montent sans grand trou, dans une même colonne."""
    suites: list[dict] = []
    entetes: list[tuple[str, int] | None] = []
    for j in jetons:
        if "n" not in j:
            entetes.append(j["entete"])
            continue
        s = suites[-1] if suites else None
        if s and not entetes and j["cle"] == s["cle"] and j["page"] == s["page"] \
                and 0 < j["n"] - s["fin"] <= 3:
            s["fin"], s["taille"] = j["n"], s["taille"] + 1
            s["lignes"].append((j["n"], j["ligne"]))
            continue
        suites.append({"debut": j["n"], "fin": j["n"], "taille": 1, "cle": j["cle"],
                       "page": j["page"], "ligne": j["ligne"], "entetes": entetes,
                       "lignes": [(j["n"], j["ligne"])]})
        entetes = []
    return suites


def _radicaux(texte: str) -> set[str]:
    """Quatre premières lettres des mots longs, sans accents : ce que le
    français de 1561 et celui de Segond ont en commun."""
    t = "".join(c for c in unicodedata.normalize("NFD", texte.lower()) if unicodedata.category(c) != "Mn")
    return {m[:4] for m in re.findall(r"[a-z]+", t) if len(m) > 3}


def identificateur(segond: dict[tuple[str, int], dict[int, str]]) -> Identificateur:
    """Renvoie une fonction qui situe un bloc : le chapitre dont les versets de
    mêmes numéros lui ressemblent nettement plus que tous les autres, ou None."""
    index = {c: {v: _radicaux(t) for v, t in versets.items()} for c, versets in segond.items()}
    tous = [r for versets in index.values() for r in versets.values()]
    frequence = Counter(x for r in tous for x in r)
    poids = {x: math.log(1 + len(tous) / n) for x, n in frequence.items()}

    def identifier(bloc: list[tuple[int, str]], livres: set[str]) -> tuple[str, int] | None:
        lus = [(n, _radicaux(t)) for n, t in bloc]
        notes = []
        for cle, versets in index.items():
            if cle[0] not in livres:
                continue
            total = commun = 0.0
            for n, mots in lus:
                attendus = versets.get(n, set())
                total += sum(poids[x] for x in attendus) or 20.0  # verset inexistant : pénalité
                commun += sum(poids[x] for x in attendus & mots)
            notes.append((commun / total, cle))
        notes.sort(reverse=True)
        if not notes or notes[0][0] < RESSEMBLANCE:
            return None
        if len(notes) > 1 and notes[0][0] < MARGE * notes[1][0]:
            return None
        return notes[0][1]
    return identifier


def decouper(pages: list[str], tome: int, livres: list[tuple[str, str]] | None = None,
             identifier: Identificateur | None = None) -> list[dict]:
    """Un passage par bloc de versets commenté (index 0 = page PDF 1). Avec
    `identifier`, seuls restent les blocs reconnus par leur texte."""
    suites = _suites(_jetons(pages, tome, livres))
    lignes = [l for p in pages for l in p.split("\n")]
    reperes = [l for s in suites for _, l in s["lignes"]]
    apres = dict(zip(reperes, reperes[1:]))

    def situer(s: dict) -> tuple[str, int] | None:
        bloc = [(n, " ".join(lignes[l - 1: min(apres.get(l, l + 6), l + 6) - 1])) for n, l in s["lignes"]]
        return identifier(bloc, {x for x, _ in _EVANGILES} if tome == 1 else {s["cle"][0]})

    finis: dict[tuple[str, int], int] = {}  # dernier verset imprimé, par chapitre
    blocs: list[dict] = []
    i = 0
    while i < len(suites):
        # Le commentaire reprend au premier verset du bloc (ou juste avant,
        # quand l'OCR a perdu celui-ci).
        groupe = [suites[i]]
        while tome == 1 and i + len(groupe) < len(suites):
            s = suites[i + len(groupe)]
            if s["page"] != groupe[0]["page"] or s["taille"] < 2 \
                    or any(-2 <= s["debut"] - g["debut"] <= 1 for g in groupe):
                break
            groupe.append(s)
        suivante = suites[i + len(groupe)] if i + len(groupe) < len(suites) else None
        ecart = suivante["debut"] - groupe[0]["debut"] if suivante else None
        reprise = ecart is not None and -2 <= ecart <= 1
        retenus = []
        for rang, s in enumerate(groupe):
            if s["taille"] < 2 or (s["taille"] == 2 and not reprise):
                continue
            cle = s["cle"]
            debut = s["debut"]
            if rang == 0 and reprise and ecart < 0 and suivante["cle"] == s["cle"] \
                    and not suivante["entetes"]:
                debut = max(1, suivante["debut"])
            if identifier:
                trouve = situer(s)
                cle = trouve if tome == 1 or trouve == cle else None
            elif tome == 1:
                cle = _colonne(groupe, rang, debut, finis)
            if not cle or debut <= finis.get(cle, 0):
                continue
            retenus.append((cle, debut, s["fin"]))
        if retenus:
            for cle, _, fin in retenus:
                finis[cle] = fin
            blocs.append({"page": groupe[0]["page"], "ligne": groupe[0]["ligne"], "versets": retenus,
                          "commentaire": suivante["ligne"] if reprise else groupe[0]["ligne"]})
            i += len(groupe)
        else:
            i += 1

    unites: dict[str, dict] = {}
    for k, bloc in enumerate(blocs):
        fin = blocs[k + 1]["ligne"] if k + 1 < len(blocs) else len(lignes) + 1
        texte = "\n".join(lignes[bloc["commentaire"] - 1: fin - 1])
        for (sigle, chapitre), a, b in bloc["versets"]:
            u = _unite(sigle, chapitre, bloc["page"], tome, texte, (a, b))
            unites.setdefault(u["id"], u)
    return list(unites.values())


def _colonne(groupe: list[dict], rang: int, debut: int,
             finis: dict[tuple[str, int], int]) -> tuple[str, int] | None:
    """Tome 1 : l'évangile d'un bloc. Un en-tête lisible juste avant lui, ou la
    suite exacte d'un bloc déjà situé ; sinon None."""
    entetes = [e for e in groupe[0]["entetes"] if e]
    if len(entetes) > 1:  # en-têtes groupés : un par colonne, dans l'ordre
        return entetes[rang] if len(entetes) == len(groupe) else None
    propres = [e for e in groupe[rang]["entetes"] if e]
    if len(propres) == 1:
        return propres[0]
    suites = [c for c, fin in finis.items() if fin + 1 == debut]
    return suites[0] if len(suites) == 1 else None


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


def segond_nt(cache: Path = CACHE) -> dict[tuple[str, int], dict[int, str]]:
    """Le Nouveau Testament Segond, en cache local : il sert à reconnaître les
    blocs de versets de Calvin, rien n'en est publié."""
    ordre = ["Mt", "Mc", "Lc", "Jn", "Ac", "Rm", "1Co", "2Co", "Ga", "Ep", "Ph", "Col", "1Th", "2Th",
             "1Tm", "2Tm", "Tt", "Phm", "He", "Jc", "1P", "2P", "1Jn", "2Jn", "3Jn", "Jude"]
    cache.mkdir(parents=True, exist_ok=True)
    sortie = {}
    for n, sigle in enumerate(ordre, start=40):
        f = cache / f"segond-{n}.json"
        if not f.exists():
            demande = urllib.request.Request(SEGOND_API.format(n=n), headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(demande, timeout=60) as r:
                f.write_bytes(r.read())
        for ch in json.loads(f.read_text(encoding="utf-8"))["chapters"]:
            sortie[sigle, ch["chapter"]] = {v["verse"]: v["text"] for v in ch["verses"]}
    return sortie


def importer(cache: Path = CACHE, racine: Path | None = None) -> int:
    from corpus import TEXTES, _enregistrer
    racine = TEXTES if racine is None else racine
    dossier = racine / "calvin" / "passages"
    if dossier.exists():
        for f in dossier.glob("*.json"):
            f.unlink()
    total = 0
    identifier = identificateur(segond_nt(cache))
    for n in TOMES:
        unites = decouper(pages(telecharger(n, cache)), n, identifier=identifier)
        unites = [u for u in unites if len(u["texte"]) >= MIN_TEXTE]
        for u in unites:
            _enregistrer(u, racine)
        print(f"✓ tome {n} : {len(unites)} passages")
        total += len(unites)
    return total


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    print(f"{importer()} passages Calvin enregistrés.")
