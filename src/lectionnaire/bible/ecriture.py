"""
ecriture.py — le texte biblique vient du dépôt, jamais du modèle.

- `versets(reference)` lit une référence AELF (« 2 S 7, 1-5.8b-12 », « Ps 88
  (89), 2-3, 4-5 », « Ez 2, 8 – 3, 4 ») et rend le texte exact du corpus :
  Segond 1910, ou Crampon 1923 pour les deutérocanoniques présents.
- `poser(lecture)` remplace le texte écrit par le modèle par celui du corpus,
  en replaçant les boutons des gloses sur les mêmes mots.
- `ecarts(lecture)` compare une page au corpus, verset par verset.

L'AELF suit la numérotation hébraïque ; Segond s'en écarte par endroits
(Jl 4 = Jl 3, Ml 3, 19 = Ml 4, 1…). `vers_depot` fait la conversion. Le numéro
affiché reste celui de la référence du jour.

    python -m lectionnaire.bible.ecriture                    # écarts de toutes les pages
    python -m lectionnaire.bible.ecriture 2026-12-20         # écarts d'un jour
"""

from __future__ import annotations

import html
import json
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

from lectionnaire.bible.livres import DEUTEROS, LIVRES, TRADUCTIONS, UN_SEUL_CHAPITRE
from lectionnaire.bible.numerotation import DECALAGES, NUMEROTATION_INCERTAINE, psaume_hebreu, vers_depot
from lectionnaire.chemins import DATA

DEPOT = "depot"  # valeur de lecture["texte_biblique"] quand le corpus fait foi


def _plat(s: str) -> str:
    s = s.lower().replace("œ", "oe").replace("æ", "ae")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


_SIGLES = {_plat(s): s for s in (*LIVRES, *DEUTEROS)}
for _s, (*_, _noms) in (*LIVRES.items(), *DEUTEROS.items()):
    _SIGLES.update({_plat(n).replace(" ", ""): _s for n in _noms.split("|")})


# --------- Lire une référence ----------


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
        chapitre = max(a, b) if b else psaume_hebreu(a, (m[2] or "").lower())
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


def dernier_verset(sigle: str, chapitre: int) -> int:
    """Dernier verset du chapitre, dans la numérotation de l'AELF."""
    # Versets de Segond que l'AELF range dans un autre chapitre (2 S 18, 33 = 19, 1).
    ailleurs = {(cible, v + d) for ch, a, b, cible, d in DECALAGES.get(sigle, ())
                if ch != chapitre for v in range(a, b + 1)}
    v = 0
    while _texte(sigle, chapitre, v + 1) is not None and \
            vers_depot(sigle, chapitre, v + 1) not in ailleurs:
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
    c, v = vers_depot(sigle, chapitre, verset)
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
