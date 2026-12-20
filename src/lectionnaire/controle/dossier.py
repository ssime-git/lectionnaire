"""
dossier.py — le dossier de preuves d'une page.

Tout ce que la page a le droit d'affirmer se trouve ici, assemblé par le
programme et jamais par le modèle : texte biblique du dépôt, mots hébreux et
grecs avec leur définition, extraits des auteurs enregistrés, lectures de la
veille, titres des vidéos.

    python -m lectionnaire.controle.dossier AAAA-MM-JJ     (ou : make dossier)
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field

from lectionnaire.bible import mots as mots_bibliques
from lectionnaire.bible.ecriture import _SIGLES, _plat, analyser, dernier_verset, versets
from lectionnaire.chemins import JOURS
from lectionnaire.tradition.corpus import texte_passage
from lectionnaire.tradition.sources import eclairages_pour, fiche_eclairage, resoudre
from lectionnaire.videos import charger_catalogue

# Le rédacteur et le vérificateur lisent exactement le même extrait.
EXTRAIT = 4000
ALENTOURS = 8

# « Rm 10, 19 », « Ps 22 (23), 4 », « 1 Corinthiens 15, 54-55 », « Mt 5,5 »
_REFERENCE = re.compile(
    r"(?<!\w)((?:[123] ?)?[A-ZÉ][a-zéèêëîïôûç]{0,14}) (\d{1,3}(?: ?\(\d{1,3}\))?) ?, ?"
    r"(\d{1,3}[a-d]?(?: ?[-–.] ?\d{1,3}[a-d]?(?!\d| ?, ?\d))*)")


def texte_de_la_source(ident: str) -> str:
    """Le texte enregistré (domaine public) ou notre fiche (auteur sous droits)."""
    texte = texte_passage(ident) if isinstance(ident, str) else None
    if texte:
        return texte[:EXTRAIT]
    fiche = fiche_eclairage(ident) or {}
    return "\n".join(str(fiche[k]) for k in ("analyse", "lien", "limite") if fiche.get(k))


def references_citees(texte: str) -> list[str]:
    """Les références bibliques écrites dans un texte, livres connus seulement."""
    return [re.sub(r"\s+", " ", f"{m[1]} {m[2]}, {m[3]}") for m in _REFERENCE.finditer(texte)
            if _plat(m[1]).replace(" ", "") in _SIGLES]


def _texte_biblique(reference: str) -> str:
    return " ".join(f"[{n}] {t}" for n, t in versets(reference)[0])


def _alentours(reference: str) -> dict[str, str]:
    """Les versets qui précèdent et suivent la lecture dans son chapitre : de
    quoi la situer sans rien tirer de sa mémoire."""
    lue = analyser(reference)
    if not lue or lue[0] == "Ps":
        return {}
    sigle, refs = lue
    (c1, v1), (c2, v2) = refs[0], refs[-1]
    plages = [(c1, max(1, v1 - ALENTOURS), v1 - 1), (c2, v2 + 1, min(dernier_verset(sigle, c2), v2 + ALENTOURS))]
    return {r: t for c, a, b in plages if a <= b and (t := _texte_biblique(r := f"{sigle} {c}, {a}-{b}"))}


@dataclass
class Dossier:
    lectures: dict[str, str] = field(default_factory=dict)     # référence → texte
    mots: dict[str, list[dict]] = field(default_factory=dict)  # référence → mots du texte original
    sources: dict[str, dict] = field(default_factory=dict)     # id → {auteur, titre, extrait…}
    alentours: dict[str, str] = field(default_factory=dict)
    veille: dict[str, str] = field(default_factory=dict)
    videos: dict[str, str] = field(default_factory=dict)       # id → titre au catalogue

    def mot(self, strong: str, lecture: str) -> dict | None:
        """La fiche d'un mot, seulement s'il est bien dans cette lecture."""
        emplois = [m for m in self.mots.get(lecture, []) if m["strong"] == strong]
        fiche = mots_bibliques.fiche(strong)
        return {**fiche, "emplois": emplois} if emplois and fiche else None

    def pour_redaction(self) -> dict:
        """Ce que reçoit le rédacteur. Chaque définition n'y figure qu'une fois."""
        strongs = dict.fromkeys(m["strong"] for liste in self.mots.values() for m in liste)
        lexique = {s: f for s in strongs if (f := mots_bibliques.fiche(s))}
        return {
            "lectures": self.lectures,
            "mots_originaux": {ref: [f"v. {m['verset']} | {m['strong']} | {m['mot']} | {m['translitteration']} | "
                                     f"{m['sens']}" for m in liste] for ref, liste in self.mots.items()},
            "lexique": {s: f"{f['mot']} | {f['translitteration']} | {f['definition'][:260]}" for s, f in lexique.items()},
            "sources": list(self.sources.values()),
            "alentours": self.alentours,
            "veille": self.veille,
        }

    def pour_bloc(self, bloc) -> dict:
        """Les preuves recevables pour un bloc : ses mots, ses sources, les
        versets qu'il cite. Les lectures du jour valent pour tous."""
        preuves: dict = {}
        if bloc.mots:
            preuves["mots"] = [m for s in bloc.mots if (m := self.mot(s, bloc.lecture))]
            ici = {e["verset"] for m in preuves["mots"] for e in m["emplois"]}
            preuves["mots_du_verset"] = [m for m in self.mots.get(bloc.lecture, []) if m["verset"] in ici]
        if bloc.sources:
            preuves["sources"] = [self.sources[s] for s in bloc.sources if s in self.sources]
        if cites := {r: t for r in references_citees(bloc.texte) if (t := _texte_biblique(r))}:
            preuves["versets_cites"] = cites
        if bloc.cle == "suite_hier":
            preuves["veille"] = self.veille
        if bloc.cle.startswith("video-"):
            preuves["titre_de_la_video"] = self.videos.get(bloc.cle.removeprefix("video-"), "")
        return preuves


def monter(references: list[str], sources: list[str], veille: list[str] = ()) -> Dossier:
    d = Dossier(videos=charger_catalogue())
    for ref in references:
        if texte := _texte_biblique(ref):
            d.lectures[ref] = texte
            d.mots[ref] = mots_bibliques.mots_de(ref)
            d.alentours |= _alentours(ref)
    for ident in sources:
        s, extrait = resoudre(ident), texte_de_la_source(ident)
        if s and extrait:
            d.sources[ident] = {"id": ident, "auteur": s["auteur"], "titre": s["titre"],
                                "regime": s["regime"], "extrait": extrait}
    d.veille = {r: t for r in veille if (t := _texte_biblique(r))}
    return d


def depuis_contrat(contrat: dict) -> Dossier:
    """Le même dossier, retrouvé depuis la page écrite : c'est lui qui permet
    de revérifier une page après une retouche."""
    references = [lec.get("reference", "") for lec in contrat.get("lectures") or []]
    sources = list(contrat.get("passages_tradition") or [])
    sources += [e["id"] for e in eclairages_pour(contrat.get("lectures") or [], maximum=None)]
    return monter(references, sources, contrat.get("veille") or [])


if __name__ == "__main__":
    page = json.loads((JOURS / f"{sys.argv[1]}.json").read_text(encoding="utf-8"))
    print(json.dumps(depuis_contrat(page).pour_redaction(), ensure_ascii=False, indent=1))
