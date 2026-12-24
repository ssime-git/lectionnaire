"""
sections.py — rédige UNE section manquante, par un appel court.

Quand la vérification ou la réparation laisse une section sous son minimum
(contexte, racines : voir `valider.SECTIONS`), on ne renvoie pas toute la page
au modèle — sur une grosse page, le JSON revenait coupé ou vide. On lui donne
seulement les lectures, leurs versets voisins et, pour les racines, les extraits
des sources. La section revient ensuite dans le contrat, puis à la vérification.

Aucune relance ici : les tentatives d'un appel vivent dans moteurs.py.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from lectionnaire.controle.dossier import Dossier
from lectionnaire.controle.valider import SECTIONS
from lectionnaire.redaction.composition import _filtrer_racines

Appel = Callable[[str, str], dict]


class SectionImpossible(ValueError):
    """Le modèle n'a rien rendu d'utilisable pour la section demandée."""


SECTION = """Tu rédiges UNE section d'une page d'étude biblique, tradition \
protestante, en français soigné et sobre. Tu reçois les lectures du jour, les \
versets qui les entourent et, pour les racines, des sources avec leur extrait. \
N'affirme RIEN qui ne soit pas dans ces textes : aucun fait, aucune date, aucun \
siècle, aucun auteur, aucun usage liturgique, aucune interprétation. Une section \
courte et vraie vaut mieux qu'une section pleine. Les balises HTML admises sont \
<p>, <em> et <span class="gr">. Tu réponds STRICTEMENT en JSON, sans texte autour, \
sous la forme demandée."""

CONSIGNES = {
    "contexte": (
        "Écris la clé contexte : une liste de 1 ou 2 {titre, corps_html, sources}. Situe les "
        "lectures d'après les seules lectures et leurs alentours fournis, en donnant la "
        "référence des versets utilisés. sources : liste vide."),
    "racines": (
        "Écris la clé racines : une liste de 1 à 3 {titre, corps_html, source, attribution}. "
        "Chaque racine s'appuie sur UNE entrée de sources_citables et donne son id dans la "
        "clé source ; l'attribution reprend l'auteur et le titre de cette entrée. Pour une "
        "source sous_droits, l'extrait est notre résumé, pas les mots de l'auteur : paraphrase "
        "sans guillemets, et ne cite que ce que l'extrait met déjà entre « », 200 caractères "
        "au plus. Une source en ancien français (Calvin) ne se recopie jamais : redis son idée "
        "en français d'aujourd'hui, sans guillemets. Tu ne dis que ce que dit son extrait. Si aucune source ne convient, rapproche "
        "la lecture d'un autre verset donné dans les textes, SANS nommer d'auteur : pas de clé "
        "source, attribution = la référence (ex. « Rm 8, 22 »). Une seule racine solide vaut "
        "mieux que trois dont deux sont remplies de mémoire."),
}


def _texte(valeur: object) -> str:
    return valeur.strip() if isinstance(valeur, str) else ""


def produire_section(nom: str, dossier: Dossier, appel: Appel, sources: list[dict] | None = None) -> list[dict]:
    """Rend les entrées de la section `nom`, filtrées : forme exacte, sources du
    dossier seulement. Lève SectionImpossible si rien n'est utilisable."""
    sources = list(dossier.sources.values()) if sources is None else sources
    demande = {"section": nom, "consigne": CONSIGNES[nom],
               "lectures": dossier.lectures, "alentours": dossier.alentours}
    if nom == "racines":
        demande["sources_citables"] = sources
    reponse = appel(SECTION, json.dumps(demande, ensure_ascii=False))
    brut = reponse.get(nom) if isinstance(reponse, dict) else None
    entrees = [e for e in brut if isinstance(e, dict)] if isinstance(brut, list) else []
    ids = {str(s.get("id")) for s in sources}
    plein = SECTIONS[nom][1]
    if nom == "contexte":
        gardees = [{"titre": _texte(e.get("titre")), "corps_html": _texte(e.get("corps_html")),
                    "sources": [s for s in e.get("sources") or [] if s in ids]}
                   for e in entrees if _texte(e.get("titre")) and _texte(e.get("corps_html"))]
    else:
        temporaire = {"racines": [{k: e[k] for k in ("titre", "corps_html", "source", "attribution") if k in e}
                                  for e in entrees if _texte(e.get("titre")) and _texte(e.get("corps_html"))]}
        _filtrer_racines(temporaire, ids)
        gardees = temporaire["racines"]
    if not gardees:
        raise SectionImpossible(f"section {nom} : rien d'utilisable dans la réponse du modèle")
    return gardees[:plein]
