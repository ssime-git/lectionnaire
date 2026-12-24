"""
preuves.py — les contrôles qui ne demandent aucun modèle.

Un modèle peut se tromper en vérifiant un modèle. Ce qui peut être décidé par
comparaison l'est donc ici : mots hébreux et grecs, citations entre guillemets,
références bibliques, autorités nommées, dates, langue lisible.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import replace

from lectionnaire.bible.ecriture import mots, versets
from lectionnaire.controle.blocs import SAVOIR, Bloc, nu
from lectionnaire.controle.dossier import _REFERENCE, Dossier, references_citees
from lectionnaire.controle.langue import fautes_de_langue
from lectionnaire.tradition.corpus import AUTEURS
from lectionnaire.tradition.sources import SOUS_DROITS, _eclairages

# En dessous, les guillemets encadrent un mot ou un sens, pas une citation.
CITATION = 5

# Autorités qu'on invoque volontiers de mémoire. Elles ne passent que si une
# preuve du bloc les nomme. Les noms propres se reconnaissent à leur majuscule
# (« nos pères » et « le temps pascal » ne sont pas des citations).
AUTORITES = (
    "rabbins", "rabbin", "rabbinique", "rabbiniques", "rabbi", "talmud", "midrash", "targum", "targoum", "targums",
    "mishna", "qumran", "septante", "lxx", "vulgate", "massoretes", "massoretique", "patristique", "commentateurs",
    "exegetes", "historiens", "archeologues", "archeologie", "reformateurs",
)
NOMS = (
    "Pères", "Rachi", "Maïmonide", "Philon", "Josèphe", "Didachè", "Origène", "Jérôme", "Athanase", "Basile",
    "Ambroise", "Irénée", "Tertullien", "Cyprien", "Cyrille", "Hilaire", "Eusèbe", "Éphrem", "Théodoret", "Hippolyte",
    "Cassien", "Bernard", "Luther", "Melanchthon", "Zwingli", "Bucer", "Wesley", "Pascal", "Kierkegaard", "Aquin",
    "Nysse", "Nazianze", "Olivétan", "Ratzinger",
)
_ETRANGER = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff\u0590-\u05ff]+")
_DATE = re.compile(r"\b(?:1\d{3}|20\d{2}|[1-9]\d{2})\b|\b[ivx]+e siecle\b|\bsiecles?\b|\bav(?:ant)? j ?-?c\b")


def _lettres(mot: str) -> str:
    """Un mot hébreu, grec ou translittéré, réduit à ses lettres."""
    plat = "".join(c for c in unicodedata.normalize("NFD", mot.lower()) if unicodedata.category(c) == "Ll"
                   or unicodedata.category(c) == "Lo")
    return plat.replace("ς", "σ")


def suite(texte: str) -> str:
    return f" {' '.join(mots(texte))} "


def contient(corpus: str, extrait: str) -> bool:
    """L'extrait, coupures « … » et « [...] » admises, est-il dans le corpus ?"""
    morceaux = [suite(m) for m in re.split(r"…|\.\.\.|\[[^\]]*\]|\(\.\.\.\)", extrait)]
    morceaux = [m for m in morceaux if m.strip()]
    return bool(morceaux) and all(m in corpus for m in morceaux)


def corpus_du_bloc(bloc: Bloc, dossier: Dossier) -> str:
    """Tout le texte recevable comme preuve de ce bloc, en une seule suite."""
    textes = [*dossier.lectures.values(), *dossier.alentours.values()]

    def feuilles(x) -> None:
        if isinstance(x, dict):
            for v in x.values():
                feuilles(v)
        elif isinstance(x, list):
            for v in x:
                feuilles(v)
        else:
            textes.append(str(x))
    feuilles(dossier.pour_bloc(bloc))
    # Les numéros de versets couperaient une citation à cheval sur deux versets.
    return " | ".join(suite(re.sub(r"\[\d+\] ?", "", t)) for t in textes)


def _corpus_citable(bloc: Bloc, dossier: Dossier) -> str:
    """Ce qu'on peut recopier entre « ». D'un auteur sous droits, l'extrait est
    notre résumé : ses phrases ne sont pas les siennes, sauf celles que la
    fiche met elle-même entre guillemets."""
    sources = {i: {**s, "extrait": " | ".join(re.findall(r"«\s*([^«»]+?)\s*»", s["extrait"]))}
               if s["regime"] == SOUS_DROITS else s for i, s in dossier.sources.items()}
    return corpus_du_bloc(bloc, replace(dossier, sources=sources))


def _mots_admis(bloc: Bloc, dossier: Dossier) -> set[str]:
    admis: set[str] = set()
    for m in dossier.pour_bloc(bloc).get("mots_du_verset", []):
        admis |= {_lettres(x) for x in (m["mot"], m["translitteration"])}
    for m in dossier.pour_bloc(bloc).get("mots", []):
        admis |= {_lettres(x) for x in (m["mot"], m["translitteration"])}
        admis |= {_lettres(x) for x in _ETRANGER.findall(m["definition"])}
    for s in bloc.sources:
        admis |= {_lettres(x) for x in _ETRANGER.findall(dossier.sources.get(s, {}).get("extrait", ""))}
    if "יהוה" in admis or "H3068" in bloc.mots:
        admis.add("yhwh")
    return admis - {""}


def _auteurs() -> dict[str, str]:
    """Nom de famille → nom complet, pour tout auteur du registre."""
    noms = [a.nom for a in AUTEURS.values()] + [e["auteur"] for e in _eclairages()]
    return {re.split(r" d[’']", nom)[0].replace(")", "").split()[-1]: nom for nom in noms}


def fautes(bloc: Bloc, dossier: Dossier) -> list[str]:
    sortie: list[str] = []
    brut = " ".join(bloc.textes.values())
    texte, corpus = nu(brut), corpus_du_bloc(bloc, dossier)
    plat = suite(texte)

    if bloc.cle.startswith("glose-"):
        if not bloc.mots:
            sortie.append("glose sans mot original (clé mots)")
        for s in bloc.mots:
            if not dossier.mot(s, bloc.lecture):
                sortie.append(f"le mot {s} n'est pas dans {bloc.lecture}")
    for s in bloc.sources:
        if s not in dossier.sources:
            sortie.append(f"source {s} absente du dossier")
    if bloc.cle.startswith("racine-") and not bloc.sources and not references_citees(
            f"{bloc.cible.get('attribution', '')} {texte}"):
        sortie.append("racine sans source enregistrée ni référence biblique")

    etrangers = re.findall(r'<span class="gr">(.*?)</span>', brut, re.S)
    etrangers = [m for e in etrangers for m in nu(e).split()] + _ETRANGER.findall(texte)
    admis = _mots_admis(bloc, dossier)
    for m in dict.fromkeys(etrangers):
        if _lettres(m) and _lettres(m) not in admis:
            sortie.append(f"mot original « {m} » absent du texte et du lexique fournis")

    citable = _corpus_citable(bloc, dossier)
    for cite in re.findall(r"«\s*([^«»]+?)\s*»|“([^”]+)”", texte):
        cite = cite[0] or cite[1]
        if bloc.nature == SAVOIR and len(mots(cite)) >= CITATION and not contient(citable, cite):
            sortie.append(f"citation introuvable dans les preuves : « {cite[:90]} »"
                          + (" (résumé de notre fiche, pas les mots de l'auteur : paraphrase sans guillemets)"
                             if contient(corpus, cite) else ""))
    if re.search(r"\b[HG]\d{4}\b", texte):
        sortie.append("numéro Strong écrit dans le texte : il va dans la clé mots")

    anglais = " | ".join(suite(m[c]) for m in dossier.pour_bloc(bloc).get("mots", []) for c in ("sens", "definition"))
    anglais += " | ".join(suite(e["sens"]) for m in dossier.pour_bloc(bloc).get("mots", []) for e in m["emplois"])
    for cite in re.findall(r"«\s*([^«»]+?)\s*»", texte):
        if len(mots(cite)) >= 2 and suite(cite) in anglais:
            sortie.append(f"anglais du lexique recopié au lieu d'être traduit : « {cite} »")

    for ref in references_citees(texte):
        if not versets(ref)[0]:
            sortie.append(f"référence {ref} introuvable dans le dépôt")

    preuves = suite(json.dumps(dossier.pour_bloc(bloc), ensure_ascii=False))
    nommables = {m for s in bloc.sources for m in mots(dossier.sources.get(s, {}).get("auteur", ""))}
    if " lxx " in preuves:
        nommables.add("septante")
    for autorite in AUTORITES:
        if f" {autorite} " in plat and f" {autorite} " not in preuves and autorite not in nommables:
            sortie.append(f"autorité invoquée sans source : {autorite}")
    noms = {n: n for n in NOMS} | _auteurs()
    for nom, complet in noms.items():
        cle = mots(nom)[0]
        if re.search(rf"\b{re.escape(nom)}\b", texte) and cle not in nommables and f" {cle} " not in preuves:
            sortie.append(f"{complet} nommé sans source")

    # Les chiffres d'une référence biblique ne sont pas des dates.
    sans_references = suite(_REFERENCE.sub(" ", texte))
    for date in dict.fromkeys(m[0] for m in _DATE.finditer(sans_references)):
        if f" {date} " not in corpus:
            sortie.append(f"date ou siècle sans source : {date}")
    sortie += fautes_de_langue(brut)
    return list(dict.fromkeys(sortie))

