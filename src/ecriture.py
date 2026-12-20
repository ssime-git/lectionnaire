"""
ecriture.py — le texte biblique vient du dépôt, jamais du modèle.

- `versets(reference)` lit une référence AELF (« 2 S 7, 1-5.8b-12 », « Ps 88
  (89), 2-3, 4-5 », « Ez 2, 8 – 3, 4 ») et rend le texte exact du corpus :
  Segond 1910, ou Crampon 1923 pour les deutérocanoniques présents.
- `poser(lecture)` remplace le texte écrit par le modèle par celui du corpus,
  en replaçant les boutons des gloses sur les mêmes mots.
- `ecarts(lecture)` compare une page au corpus, verset par verset.

L'AELF suit la numérotation hébraïque ; Segond s'en écarte par endroits
(Jl 4 = Jl 3, Ml 3, 19 = Ml 4, 1…). `vers_segond` fait la conversion. Le numéro
affiché reste celui de la référence du jour.

    python src/ecriture.py                    # écarts de toutes les pages
    python src/ecriture.py 2026-12-20         # écarts d'un jour
"""

from __future__ import annotations

import html
import json
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
DEPOT = "depot"  # valeur de lecture["texte_biblique"] quand le corpus fait foi
TRADUCTIONS = {"segond1910": "Segond 1910", "crampon1923": "Crampon 1923"}

# sigle AELF sans espace → (fichier, code USFM, noms en toutes lettres)
LIVRES: dict[str, tuple[str, str, str]] = {
    "Gn": ("genese", "GEN", "Genèse"), "Ex": ("exode", "EXO", "Exode"),
    "Lv": ("levitique", "LEV", "Lévitique"), "Nb": ("nombres", "NUM", "Nombres"),
    "Dt": ("deuteronome", "DEU", "Deutéronome"), "Jos": ("josue", "JOS", "Josué"),
    "Jg": ("juges", "JDG", "Juges"), "Rt": ("ruth", "RUT", "Ruth"),
    "1S": ("samuel1", "1SA", "1 Samuel"), "2S": ("samuel2", "2SA", "2 Samuel"),
    "1R": ("rois1", "1KI", "1 Rois"), "2R": ("rois2", "2KI", "2 Rois"),
    "1Ch": ("chroniques1", "1CH", "1 Chroniques"), "2Ch": ("chroniques2", "2CH", "2 Chroniques"),
    "Esd": ("esdras", "EZR", "Esdras"), "Ne": ("nehemie", "NEH", "Néhémie"),
    "Est": ("esther", "EST", "Esther"), "Jb": ("job", "JOB", "Job"),
    "Ps": ("psaumes", "PSA", "Psaume"), "Pr": ("proverbes", "PRO", "Proverbes"),
    "Qo": ("ecclesiaste", "ECC", "Ecclésiaste"), "Ct": ("cantique", "SNG", "Cantique"),
    "Is": ("esaie", "ISA", "Ésaïe|Isaïe"), "Jr": ("jeremie", "JER", "Jérémie"),
    "Lm": ("lamentations", "LAM", "Lamentations"), "Ez": ("ezechiel", "EZK", "Ézéchiel"),
    "Dn": ("daniel", "DAN", "Daniel"), "Os": ("osee", "HOS", "Osée"),
    "Jl": ("joel", "JOL", "Joël"), "Am": ("amos", "AMO", "Amos"),
    "Ab": ("abdias", "OBA", "Abdias"), "Jon": ("jonas", "JON", "Jonas"),
    "Mi": ("michee", "MIC", "Michée"), "Na": ("nahum", "NAM", "Nahum"),
    "Ha": ("habacuc", "HAB", "Habacuc"), "So": ("sophonie", "ZEP", "Sophonie"),
    "Ag": ("aggee", "HAG", "Aggée"), "Za": ("zacharie", "ZEC", "Zacharie"),
    "Ml": ("malachie", "MAL", "Malachie"), "Mt": ("matthieu", "MAT", "Matthieu"),
    "Mc": ("marc", "MRK", "Marc"), "Lc": ("luc", "LUK", "Luc"), "Jn": ("jean", "JHN", "Jean"),
    "Ac": ("actes", "ACT", "Actes"), "Rm": ("romains", "ROM", "Romains"),
    "1Co": ("corinthiens1", "1CO", "1 Corinthiens"), "2Co": ("corinthiens2", "2CO", "2 Corinthiens"),
    "Ga": ("galates", "GAL", "Galates"), "Ep": ("ephesiens", "EPH", "Éphésiens"),
    "Ph": ("philippiens", "PHP", "Philippiens"), "Col": ("colossiens", "COL", "Colossiens"),
    "1Th": ("thessaloniciens1", "1TH", "1 Thessaloniciens"),
    "2Th": ("thessaloniciens2", "2TH", "2 Thessaloniciens"),
    "1Tm": ("timothee1", "1TI", "1 Timothée"), "2Tm": ("timothee2", "2TI", "2 Timothée"),
    "Tt": ("tite", "TIT", "Tite"), "Phm": ("philemon", "PHM", "Philémon"),
    "He": ("hebreux", "HEB", "Hébreux"), "Jc": ("jacques", "JAS", "Jacques"),
    "1P": ("pierre1", "1PE", "1 Pierre"), "2P": ("pierre2", "2PE", "2 Pierre"),
    "1Jn": ("jean1", "1JN", "1 Jean"), "2Jn": ("jean2", "2JN", "2 Jean"),
    "3Jn": ("jean3", "3JN", "3 Jean"), "Jude": ("jude", "JUD", "Jude"),
    "Ap": ("apocalypse", "REV", "Apocalypse"),
}
# Absents de Segond : Crampon 1923.
DEUTEROS = {
    "Tb": ("tobie", "Tobie"), "Jdt": ("judith", "Judith"), "Sg": ("sagesse", "Sagesse"),
    "Si": ("siracide", "Siracide"), "Ba": ("baruch", "Baruch"),
    "1M": ("maccabees1", "1 Maccabées"), "2M": ("maccabees2", "2 Maccabées"),
}
UN_SEUL_CHAPITRE = {"Phm", "2Jn", "3Jn", "Jude", "Ab"}


def _plat(s: str) -> str:
    s = s.lower().replace("œ", "oe").replace("æ", "ae")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


_SIGLES = {_plat(s): s for s in (*LIVRES, *DEUTEROS)}
for _s, (*_, _noms) in (*LIVRES.items(), *DEUTEROS.items()):
    _SIGLES.update({_plat(n).replace(" ", ""): _s for n in _noms.split("|")})


# --------- Lire une référence ----------

def _psaume_hebreu(nombre: int, lettre: str) -> int:
    """Psaume donné sous son seul numéro liturgique (grec) → numéro hébreu."""
    if nombre == 9:
        return 10 if lettre == "b" else 9
    if nombre == 113:
        return 115 if lettre == "b" else 114
    if nombre in (114, 115):
        return 116
    if nombre in (146, 147):
        return 147
    return nombre + 1 if 10 <= nombre <= 145 else nombre


def analyser(reference: str) -> tuple[str, list[tuple[int, int]]] | None:
    """« Ez 2, 8 – 3, 1 » → ("Ez", [(2, 8), (2, 9), (2, 10), (3, 1)]), dans la
    numérotation de la référence. None si elle n'est pas comprise : mieux vaut
    aucun texte qu'un texte à côté."""
    r = re.sub(r"\([^)\d]*\)", "", re.sub(r"\s+", " ", reference.replace("–", "-").replace("—", "-")))
    r = re.sub(r"\bet\b", ",", r).strip().rstrip(".")
    m = re.match(r"([123] ?)?([^\W\d_]+)\.? ?(?=\d)(.+)$", r)
    if m:
        sigle = _SIGLES.get(_plat((m[1] or "").strip() + m[2]))
        reste = m[3]
    elif re.match(r"\d+ ?[AB]? ?\(\d+", r, re.I):  # l'AELF omet parfois « Ps »
        sigle, reste = "Ps", r
    else:
        return None
    if not sigle:
        return None
    if sigle == "Ps":
        m = re.match(r"(\d+) ?([AB])? ?(?:\((\d+) ?[AB]?\))? ?, ?(.+)$", reste, re.I)
        if not m:
            return None
        a, b = int(m[1]), int(m[3]) if m[3] else None
        # La liturgie écrit « 88 (89) » ; certaines pages « 89 (88) ».
        chapitre = max(a, b) if b else _psaume_hebreu(a, (m[2] or "").lower())
        corps = m[4]
    elif sigle in UN_SEUL_CHAPITRE and "," not in reste.split("-")[0]:
        chapitre, corps = 1, reste
    else:
        m = re.match(r"(\d+) ?, ?(.+)$", reste)
        if not m:
            m = re.match(r"(\d+)[a-z]*(, ?\d.*)$", reste) if sigle in UN_SEUL_CHAPITRE else None
            if not m:
                return None
            chapitre, corps = 1, m[1] + m[2]
        else:
            chapitre, corps = int(m[1]), m[2]
            if sigle in UN_SEUL_CHAPITRE and chapitre != 1:
                return None
    return _lire_versets(sigle, chapitre, corps)


_CHANGEMENT = re.compile(r"(?:(?P<pv>;)|(?P<tiret> - )) ?(?P<ch>\d+) ?, ?")


def _lire_versets(sigle: str, chapitre: int, corps: str) -> tuple[str, list[tuple[int, int]]] | None:
    # « Mt 21, 33-22, 14 » : sans espaces, seul un recul de numéro trahit le
    # changement de chapitre (« 2-3, 4-5 » n'en est pas un).
    def _colle(m: re.Match) -> str:
        a, b = int(m[1]), int(m[3])
        return f"{m[1]}{m[2]} - {b}, " if b == chapitre + 1 and b < a else m[0]
    corps = re.sub(r"(\d+)([a-z]*)-(\d+) ?, ?(?=\d)", _colle, corps)

    morceaux: list[tuple[int, str, bool]] = []  # chapitre, versets, suite du précédent ?
    debut, lie = 0, False
    for m in _CHANGEMENT.finditer(corps):
        morceaux.append((chapitre, corps[debut:m.start()], lie))
        chapitre, debut, lie = int(m["ch"]), m.end(), bool(m["tiret"])
    morceaux.append((chapitre, corps[debut:], lie))

    sortie: list[tuple[int, int]] = []
    for i, (ch, texte, suite) in enumerate(morceaux):
        blocs: list[tuple[int, int]] = []
        for bloc in filter(None, re.split(r"[.,;]", texte.replace(" ", ""))):
            if re.fullmatch(r"[a-z]+", bloc) and blocs:
                continue  # « 3-4a.c » : une autre partie du même verset
            m = re.fullmatch(r"(\d+)[a-z]*(?:-(\d+)[a-z]*)?", bloc)
            if not m or int(m[2] or m[1]) < int(m[1]):
                return None
            blocs.append((int(m[1]), int(m[2] or m[1])))
        if not blocs:
            return None
        if suite:  # « 14 – 27, 66 » : du début du chapitre, et les chapitres sautés
            for saute in range(morceaux[i - 1][0] + 1, ch):
                sortie += [(saute, v) for v in range(1, dernier_verset(sigle, saute) + 1)]
            blocs[0] = (1, blocs[0][1])
        if i + 1 < len(morceaux) and morceaux[i + 1][2]:
            blocs[-1] = (blocs[-1][0], max(blocs[-1][1], dernier_verset(sigle, ch)))
        sortie += [(ch, v) for a, b in blocs for v in range(a, b + 1)]
    return sigle, list(dict.fromkeys(sortie))


# --------- Numérotation hébraïque (AELF) → Segond ----------

# (livre, chapitre, premier verset, dernier verset) → (chapitre Segond, décalage)
_DECALAGES: dict[str, list[tuple[int, int, int, int, int]]] = {
    "Gn": [(32, 1, 1, 31, 54), (32, 2, 33, 32, -1)],
    "Ex": [(21, 37, 37, 22, -36), (22, 1, 30, 22, 1)],
    "Nb": [(17, 1, 15, 16, 35), (17, 16, 28, 17, -15)],
    "Dt": [(13, 1, 1, 12, 31), (13, 2, 19, 13, -1), (23, 1, 1, 22, 29), (23, 2, 26, 23, -1),
           (28, 69, 69, 29, -68), (29, 1, 28, 29, 1)],
    "1S": [(21, 1, 1, 20, 42), (21, 2, 16, 21, -1)],
    "2S": [(19, 1, 1, 18, 32), (19, 2, 44, 19, -1)],
    "1R": [(5, 1, 14, 4, 20), (5, 15, 32, 5, -14)],
    "2R": [(12, 1, 1, 11, 20), (12, 2, 22, 12, -1)],
    "1Ch": [(5, 27, 41, 6, -26), (6, 1, 66, 6, 15), (12, 5, 41, 12, -1)],
    "2Ch": [(1, 18, 18, 2, -17), (2, 1, 17, 2, 1)],
    "Ne": [(3, 33, 38, 4, -32), (4, 1, 17, 4, 6), (10, 1, 1, 9, 37), (10, 2, 40, 10, -1)],
    "Jb": [(38, 39, 41, 39, -38), (39, 1, 30, 39, 3), (40, 1, 5, 39, 33), (40, 6, 32, 40, -5),
           (41, 1, 1, 40, 27), (41, 2, 26, 41, -1)],
    "Qo": [(11, 9, 10, 12, -8), (12, 1, 14, 12, 2)],
    "Jr": [(8, 23, 23, 9, -22), (9, 1, 25, 9, 1)],
    # Dn 3, 24-90 : prière et cantique grecs, absents de Segond (chapitre 0 → aucun texte).
    "Dn": [(3, 24, 90, 0, 0), (3, 91, 97, 3, -67), (3, 98, 100, 4, -97), (4, 1, 34, 4, 3),
           (6, 1, 1, 5, 30), (6, 2, 29, 6, -1)],
    "Os": [(14, 1, 1, 13, 15), (14, 2, 10, 14, -1)],
    "Jl": [(3, 1, 5, 2, 27), (4, 1, 21, 3, 0)],
    "Za": [(2, 1, 4, 1, 17), (2, 5, 17, 2, -4)],
    "Ml": [(3, 19, 24, 4, -18)],
    # Crampon suit un autre texte grec : les versets qu'elle n'a pas → chapitre 0.
    "Si": [(3, 19, 19, 0, 0), (3, 20, 24, 3, -1), (3, 25, 25, 0, 0), (3, 26, 31, 3, -2),
           (10, 21, 21, 0, 0), (10, 22, 31, 10, -1),
           (11, 15, 16, 0, 0), (11, 17, 34, 11, -2), (13, 14, 14, 0, 0), (13, 15, 26, 13, -1),
           (16, 15, 16, 0, 0), (16, 17, 30, 16, -2), (48, 24, 25, 0, 0)],
}

# Chapitres où Crampon et l'AELF ne numérotent pas les mêmes versets, sans
# décalage simple : aucun texte plutôt qu'un verset à côté. Tobie et Judith y
# sont traduits d'un autre texte (la Vulgate).
NUMEROTATION_INCERTAINE: dict[str, set[int]] = {
    "Tb": set(range(1, 15)), "Jdt": set(range(1, 17)), "Ba": {6},
    "Si": {1, 17, 18, 19, 20, 22, 23, 24, 25, 26, 29, 32, 33, 34, 36, 39, 50},
    "1M": {1, 13}, "2M": {2, 15},
}


def vers_segond(sigle: str, chapitre: int, verset: int) -> tuple[int, int]:
    for ch, debut, fin, cible, decalage in _DECALAGES.get(sigle, ()):
        if ch == chapitre and debut <= verset <= fin:
            return cible, verset + decalage
    return chapitre, verset


def dernier_verset(sigle: str, chapitre: int) -> int:
    """Dernier verset du chapitre, dans la numérotation de l'AELF."""
    # Versets de Segond que l'AELF range dans un autre chapitre (2 S 18, 33 = 19, 1).
    ailleurs = {(cible, v + d) for ch, a, b, cible, d in _DECALAGES.get(sigle, ())
                if ch != chapitre for v in range(a, b + 1)}
    v = 0
    while _texte(sigle, chapitre, v + 1) is not None and \
            vers_segond(sigle, chapitre, v + 1) not in ailleurs:
        v += 1
    return v


# --------- Le corpus ----------

@lru_cache(maxsize=None)
def _livre(chemin: Path) -> dict:
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}


def _dossier(sigle: str) -> tuple[str, str]:
    if sigle in LIVRES:
        return "segond1910", LIVRES[sigle][0]
    return "crampon1923", DEUTEROS[sigle][0]


def _texte(sigle: str, chapitre: int, verset: int) -> str | None:
    if chapitre in NUMEROTATION_INCERTAINE.get(sigle, ()):
        return None
    dossier, fichier = _dossier(sigle)
    c, v = vers_segond(sigle, chapitre, verset)
    return _livre(DATA / dossier / f"{fichier}.json").get(str(c), {}).get(str(v))


def versets(reference: str) -> tuple[list[tuple[int, str]], str]:
    """(versets numérotés, traduction), ou ([], "") dès qu'un seul verset
    manque : une lecture à trous ne doit pas passer pour complète."""
    lue = analyser(reference)
    if not lue:
        return [], ""
    sigle, refs = lue
    textes = [(v, _texte(sigle, c, v)) for c, v in refs]
    if not textes or any(t is None for _, t in textes):
        return [], ""
    return textes, TRADUCTIONS[_dossier(sigle)[0]]  # type: ignore[return-value]


# --------- Poser le texte sur la page ----------

_MOT = re.compile(r"[^\W_]+")
_BOUTON = re.compile(r"<button\b[^>]*>(.*?)</button>", re.S)
_NUMERO = re.compile(r'<span class="s">\s*(\d+)[a-z]*\s*</span>')


def mots(texte: str) -> list[str]:
    return _MOT.findall(_plat(texte))


def _nu(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment))


def _trouver(texte: str, cherche: str) -> tuple[int, int] | None:
    """Où se trouvent ces mots dans le verset (accents et casse indifférents).
    À défaut de l'expression entière, son mot le plus long, au radical près."""
    places = [(m.start(), m.end(), _plat(m[0])) for m in _MOT.finditer(texte)]
    voulus = mots(cherche)
    for i in range(len(places) - len(voulus) + 1) if voulus else ():
        if [p[2] for p in places[i:i + len(voulus)]] == voulus:
            return places[i][0], places[i + len(voulus) - 1][1]
    for mot in sorted(voulus, key=len, reverse=True):
        for a, b, p in places:
            if len(mot) >= 5 and p[:5] == mot[:5]:
                return a, b
    return None


def poser(lecture: dict) -> bool:
    """Écrit le texte du corpus dans `corps_html`. Les boutons du modèle sont
    replacés sur leurs mots ; celui qui ne se retrouve pas disparaît, et le
    validateur signale alors sa glose orpheline. False si le corpus n'a pas la
    lecture : la page garde le texte du modèle, sans la marque `depot`."""
    lecture.pop("texte_biblique", None)
    textes, traduction = versets(lecture.get("reference", ""))
    if not textes:
        return False
    corps = lecture.get("corps_html") or ""
    poses: dict[int, list[tuple[int, int, str]]] = {i: [] for i in range(len(textes))}
    for b in _BOUTON.finditer(corps):
        numeros = _NUMERO.findall(corps[:b.start()])
        ici = int(numeros[-1]) if numeros else None
        ordre = sorted(range(len(textes)), key=lambda i: textes[i][0] != ici)
        for i in ordre:
            place = _trouver(textes[i][1], _nu(b[1]))
            if place and all(place[1] <= a or place[0] >= z for a, z, _ in poses[i]):
                poses[i].append((*place, b[0][:b[0].index(">") + 1]))
                break
    sortie = []
    for i, (numero, texte) in enumerate(textes):
        morceau, fin = "", 0
        for a, z, balise in sorted(poses[i]):
            morceau += (html.escape(texte[fin:a], quote=False) + balise
                        + html.escape(texte[a:z], quote=False) + "</button>")
            fin = z
        morceau += html.escape(texte[fin:], quote=False)
        sortie.append(f'<span class="s">{numero}</span> {morceau}')
    if lecture.get("classe") == "psaume":
        lecture["corps_html"] = "".join(f"<p>{s}</p>" for s in sortie)
    else:
        lecture["corps_html"] = " ".join(sortie)
    lecture["traduction"] = traduction
    lecture["texte_biblique"] = DEPOT
    return True


# --------- Comparer une page au corpus ----------

def ecarts(lecture: dict) -> list[str] | None:
    """Versets qui diffèrent du corpus (ponctuation, casse et accents
    indifférents), ou None si le corpus n'a pas cette lecture."""
    textes, _ = versets(lecture.get("reference", ""))
    if not textes:
        return None
    corps = lecture.get("corps_html") or ""
    if mots(_nu(_NUMERO.sub("", corps))) == mots(" ".join(t for _, t in textes)):
        return []
    morceaux = _NUMERO.split(corps)
    page: dict[int, list[str]] = {}
    tete = morceaux[0]
    for n, t in zip(morceaux[1::2], morceaux[2::2]):
        page[int(n)] = page.get(int(n), []) + mots(_nu(tete + t))
        tete = ""  # la lettrine précède le premier numéro
    fautes = []
    attendus: dict[int, list[str]] = {}
    clair: dict[int, str] = {}
    for n, t in textes:
        attendus[n] = attendus.get(n, []) + mots(t)
        clair[n] = f"{clair.get(n, '')} {t}".strip()
    for n, m in attendus.items():
        if n not in page:
            fautes.append(f"v. {n} absent de la page")
        elif page[n] != m:
            fautes.append(f"v. {n} : « {' '.join(page[n])} » au lieu de « {clair[n]} »")
    fautes += [f"v. {n} en trop" for n in page if n not in attendus]
    return fautes or ["ordre ou découpage des versets différent"]


def main(args: list[str]) -> int:
    fichiers = [DATA / "jours" / f"{d}.json" for d in args] or sorted((DATA / "jours").glob("*.json"))
    total = 0
    for f in fichiers:
        for lecture in json.loads(f.read_text(encoding="utf-8")).get("lectures", []):
            e = ecarts(lecture)
            if e is None:
                print(f"{f.stem}  {lecture.get('reference')} : texte absent du dépôt")
            elif e:
                total += len(e)
                print(f"{f.stem}  {lecture.get('reference')} : {len(e)} écart(s)")
                for x in e:
                    print(f"    {x}")
    print(f"{total} écart(s) sur {len(fichiers)} page(s).")
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
