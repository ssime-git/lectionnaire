#!/usr/bin/env python3
"""
valider.py — refuse un JSON du jour bancal avant qu'il n'atteigne le rendu.

Autonome : aucune dépendance hors bibliothèque standard. Sortie 0 si valide,
1 sinon, avec la liste précise des fautes.

    python scripts/valider.py data/jours/2026-12-17.json

Le validateur n'est pas une formalité. Il encode les fautes qui ont réellement
cassé le site : une palette sans variante sombre (titre noir sur noir), une
glose sans bouton (lien mort), un SVG avec des couleurs en dur (dessin figé en
vert un jour de carême).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from lectionnaire.bible.ecriture import DEPOT, ecarts, versets
from lectionnaire.chemins import DATA, TRADITION
from lectionnaire.controle.blocs import empreinte
from lectionnaire.tradition.sources import ATTRIBUTION_LIBRE, SOUS_DROITS, est_sourcee, est_stricte, resoudre

CLES_REQUISES = {
    "date", "date_humaine", "semaine", "ferie", "liturgie", "deuterocanonique",
    "titre", "titre_html", "sous_titre", "traduction_globale",
    "references_brutes", "gravure_alt", "gravure_svg", "lectures", "contexte",
    "analogie", "invitation", "question", "racines",
}

CLASSES_CONNUES = {"", "psaume", "evangile", "genealogie"}
TRAITS_AUTORISES = {"trait-encre", "trait-liturgie", "trait-rubrique"}
GROUPES_VIDEO = {"mot", "livre"}
MAX_VIDEOS = 8
CATALOGUE_VIDEOS = DATA / "videos.json"
OEUVRES_TRADITION = TRADITION / "oeuvres.json"
MAX_CARNET = 5
# Les comptes que le template attend : (minimum d'une page stricte, plein). Une
# page stricte en a parfois moins : on ne remplit pas pour remplir. La
# vérification s'y tient aussi : elle ne laisse jamais une section sous son minimum.
SECTIONS = {"contexte": (1, 2), "racines": (1, 3)}
TEXTES_TRADITION = TRADITION / "textes"
SOURCES_INTERDITES = re.compile(
    r"\b(TOB|Bible de Jérusalem|Segond 21|traduction liturgique)\b", re.I)


MAX_CITATION_SOUS_DROITS = 200


def _sans_balises(fragment: str) -> str:
    return re.sub(r"<[^>]+>", "", str(fragment))


def longueur_citee(fragment: str) -> int:
    """Caractères cités : entre « » (au niveau le plus extérieur, guillemets
    imbriqués compris) et entre “ ”."""
    texte, total, profondeur, morceau = _sans_balises(fragment), 0, 0, []
    for c in texte:
        if c == "«":
            profondeur += 1
            if profondeur == 1:
                morceau = []
                continue
        elif c == "»" and profondeur:
            profondeur -= 1
            if profondeur == 0:
                total += len("".join(morceau).strip())
                continue
        if profondeur:
            morceau.append(c)
    if profondeur:
        total += len("".join(morceau).strip())
    return total + sum(len(x.strip()) for x in re.findall(r"“([^”]*)”", texte))


def valider(chemin: Path) -> list[str]:
    try:
        d = json.loads(chemin.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"JSON invalide : {e}"]
    return valider_contrat(d) + _verification_absente(d)


def _verification_absente(d: dict) -> list[str]:
    """Une page stricte n'est publiable que vérifiée, et inchangée depuis."""
    if not est_stricte(d):
        return []
    v = d.get("verification") or {}
    if v.get("etat") != "faite":
        return ["page non vérifiée : lancer « make verifier DATE=… »"]
    if v.get("empreinte") != empreinte(d):
        return ["texte modifié depuis sa vérification : lancer « make verifier DATE=… »"]
    return []


def minimum_section(champ: str, stricte: bool) -> int:
    """Le moins d'entrées qu'une section peut avoir."""
    mini, plein = SECTIONS[champ]
    return mini if stricte else plein


def fautes_de_sections(d: dict) -> dict[str, str]:
    """champ → faute, pour chaque section dont le compte est hors des bornes."""
    stricte = est_stricte(d)
    sortie = {}
    for champ, (_, plein) in SECTIONS.items():
        n = len(d.get(champ) or [])
        if not minimum_section(champ, stricte) <= n <= plein:
            sortie[champ] = f"{champ} : {n} entrées, {'1 à ' if stricte else ''}{plein} attendues"
    return sortie


def _ids_du_catalogue() -> set[str]:
    if not CATALOGUE_VIDEOS.exists():
        return set()
    d = json.loads(CATALOGUE_VIDEOS.read_text(encoding="utf-8"))
    return {v["id"] for v in d.get("videos", [])}


def charger_oeuvres(chemin: Path = OEUVRES_TRADITION) -> dict[str, str]:
    """La liste blanche des œuvres citables : id → « Auteur, Titre (date) »."""
    if not chemin.exists():
        return {}
    oeuvres = {}
    for o in json.loads(chemin.read_text(encoding="utf-8")).get("oeuvres", []):
        nom = f"{o['auteur']}, {o['titre']}" if o.get("auteur") else o["titre"]
        oeuvres[o["id"]] = f"{nom} ({o['date']})" if o.get("date") else nom
    return oeuvres


def valider_contrat(d: dict, catalogue: set[str] | None = None,
                    oeuvres: set[str] | None = None) -> list[str]:
    """Même contrôle que `valider`, mais sur un dict déjà chargé — pour que
    generate.py puisse refuser (et faire réparer) un contrat avant de l'écrire."""
    fautes: list[str] = []

    # 1. Clés du contrat
    for k in sorted(CLES_REQUISES - set(d)):
        fautes.append(f"clé manquante : {k}")

    # 2. Couleur liturgique — le mode sombre casse sans hex_sombre
    lit = d.get("liturgie") or {}
    if not {"nom", "hex", "hex_sombre"} <= set(lit):
        fautes.append("liturgie : il faut nom, hex ET hex_sombre "
                      "(sinon le mode sombre est illisible). "
                      "Utiliser scripts/liturgie.py, ne pas écrire à la main.")

    # 3. Bois gravé — aucune couleur en dur, uniquement des classes de trait
    svg = d.get("gravure_svg", "")
    if svg:
        for hexa in set(re.findall(r"#[0-9A-Fa-f]{6}", svg)):
            fautes.append(f"gravure_svg : couleur en dur {hexa}. "
                          f"Utiliser les classes {sorted(TRAITS_AUTORISES)}.")
        for cls in set(re.findall(r'class="([^"]+)"', svg)):
            if cls not in TRAITS_AUTORISES:
                fautes.append(f"gravure_svg : classe inconnue {cls!r}")
        if not re.search(r"<svg[^>]*viewBox=", svg):
            fautes.append("gravure_svg : viewBox manquant")

    # 4. Lectures : classes connues, gloses appariées, lettrine bien placée
    for i, lec in enumerate(d.get("lectures", [])):
        ref = lec.get("reference", f"lecture {i}")
        classe = lec.get("classe", "")
        if classe not in CLASSES_CONNUES:
            fautes.append(f"{ref} : classe inconnue {classe!r}. "
                          f"Si le texte ne rentre pas, proposer une variante "
                          f"plutôt que de le forcer.")
        corps = lec.get("corps_html", "")
        if lec.get("texte_biblique") == DEPOT:
            differents = ecarts(lec)
            if differents is None:
                fautes.append(f"{ref} : marquée « {DEPOT} », mais ce texte n'est pas dans le dépôt")
            for e in differents or []:
                fautes.append(f"{ref} : texte biblique différent du dépôt, {e}")
        boutons = set(re.findall(r'data-g="([^"]+)"', corps))
        gloses = {g.get("id") for g in lec.get("gloses", [])}
        for orph in sorted(gloses - boutons):
            fautes.append(f"{ref} : glose {orph!r} sans bouton correspondant")
        for mort in sorted(boutons - gloses):
            fautes.append(f"{ref} : bouton {mort!r} sans glose — lien mort")
        for g in lec.get("gloses", []):
            lemme = g.get("lemme", "")
            if lemme and len(lemme.split()) > 6:
                fautes.append(f"{ref} : lemme trop long ({lemme[:30]}…), "
                              f"2 à 5 mots")
            if "aujourdhui" in g and not str(g["aujourdhui"]).strip():
                fautes.append(f"{ref} : glose {g.get('id')!r}, « aujourdhui » vide")
        if classe == "genealogie" and "<ul" in corps and corps.strip().startswith("<p>") is False:
            pass  # la structure exacte est libre, le rendu l'enveloppe dans un div
        if classe == "psaume" and 'class="init"' in corps:
            fautes.append(f"{ref} : un psaume ne porte pas de lettrine")

    # 5. Analogie : trois variantes distinctes, un index choisi
    a = d.get("analogie") or {}
    variantes = a.get("variantes") or a.get("paragraphes", [])
    if len(variantes) < 3:
        fautes.append(f"analogie : {len(variantes)} variante(s), il en faut 3 "
                      f"distinctes (clé 'variantes') — un humain choisira.")
    if "variantes" in a:
        i = a.get("choisi")
        if not isinstance(i, int) or not (0 <= i < len(variantes)):
            fautes.append(f"analogie.choisi = {i!r} : index hors bornes. "
                          f"Indiquer la variante à publier (0 à {len(variantes)-1}).")

    # 6. Contexte et racines : les comptes attendus par le template
    #    Une page stricte en a parfois moins : on ne remplit pas pour remplir.
    stricte = est_stricte(d)
    fautes += fautes_de_sections(d).values()
    if stricte:
        for lec in d.get("lectures", []):
            for g in lec.get("gloses") or []:
                if not g.get("mots"):
                    fautes.append(f"{lec.get('reference')} : glose {g.get('id')!r} sans mot original "
                                  f"(clé mots : [numéros Strong de cette lecture])")
        for c in d.get("contexte") or []:
            for s in c.get("sources") or []:
                if resoudre(s) is None:
                    fautes.append(f"contexte {c.get('titre', '?')!r} : source inconnue {s!r}")

    # 7. Sources sous droits
    texte_entier = json.dumps(d, ensure_ascii=False)
    for m in set(SOURCES_INTERDITES.findall(texte_entier)):
        fautes.append(f"source sous droits citée : {m!r}. "
                      f"Domaine public uniquement (Segond 1910, Calvin, Pères).")

    # 8. Traçabilité des racines : pas de lien, pas de citation (pages
    #    sourcées ; les pages plus anciennes gardent l'ancienne règle).
    sourcee = est_sourcee(d)
    for r in d.get("racines", []):
        nom = f"racine {r.get('titre', '?')!r}"
        if not sourcee:
            if not r.get("attribution"):
                fautes.append(f"{nom} : attribution manquante. "
                              f"Le site est anonyme : son autorité vient de ses sources.")
            continue
        if r.get("source"):
            s = resoudre(r["source"])
            if s is None:
                fautes.append(f"{nom} : source inconnue {r['source']!r} "
                              f"(ni passage du corpus, ni éclairage).")
            elif s["regime"] == SOUS_DROITS:
                cite = longueur_citee(r.get("corps_html", ""))
                if cite > MAX_CITATION_SOUS_DROITS:
                    fautes.append(f"{nom} : citation trop longue ({cite} caractères entre « », "
                                  f"{MAX_CITATION_SOUS_DROITS} au plus pour un auteur sous droits).")
        elif stricte and not versets(str(r.get("attribution", "")))[0]:
            fautes.append(f"{nom} : ni source ni référence biblique lisible dans le dépôt "
                          f"({r.get('attribution')!r}).")
        elif not ATTRIBUTION_LIBRE.match(str(r.get("attribution", "")).strip()):
            fautes.append(f"{nom} : attribution sans source {r.get('attribution')!r}. "
                          f"Donner une source (id du corpus ou d'éclairage), ou « Note historique ».")

    # 9. Vidéos (optionnelles) : uniquement le catalogue, chacune justifiée
    videos = d.get("videos") or []
    if videos:
        ids = _ids_du_catalogue() if catalogue is None else catalogue
        if len(videos) > MAX_VIDEOS:
            fautes.append(f"videos : {len(videos)} vidéos, au plus {MAX_VIDEOS}.")
        vues: set[str] = set()
        for v in videos:
            vid = v.get("id", "")
            if ids and vid not in ids:
                fautes.append(f"vidéo {vid!r} hors catalogue (data/videos.json) — "
                              f"jamais d'id inventé.")
            if vid in vues:
                fautes.append(f"vidéo {vid!r} en doublon.")
            vues.add(vid)
            if not str(v.get("raison", "")).strip():
                fautes.append(f"vidéo {vid!r} : raison manquante (une phrase qui la "
                              f"relie à un verset ou un livre du jour).")
            if v.get("groupe") not in GROUPES_VIDEO:
                fautes.append(f"vidéo {vid!r} : groupe inconnu {v.get('groupe')!r} "
                              f"({' ou '.join(sorted(GROUPES_VIDEO))}).")

    # 10. Carnet (optionnel) : réponses sourcées, œuvres de la liste blanche
    carnet = d.get("carnet") or []
    if carnet:
        permises = set(charger_oeuvres()) if oeuvres is None else oeuvres
        if len(carnet) > MAX_CARNET:
            fautes.append(f"carnet : {len(carnet)} questions, au plus {MAX_CARNET}.")
        for qr in carnet:
            q = str(qr.get("question", "")).strip()
            etiquette = f"carnet {q[:40]!r}"
            if not q or not str(qr.get("reponse_html", "")).strip():
                fautes.append(f"{etiquette} : question ou réponse vide.")
            sources = qr.get("sources") or {}
            jour, tradition = sources.get("jour") or [], sources.get("tradition") or []
            if not jour and not tradition:
                fautes.append(f"{etiquette} : réponse sans source.")
            if any((resoudre(t.get("source")) or {}).get("regime") == SOUS_DROITS for t in tradition):
                cite = longueur_citee(qr.get("reponse_html", ""))
                if cite > MAX_CITATION_SOUS_DROITS:
                    fautes.append(f"{etiquette} : citation trop longue ({cite} caractères entre guillemets, "
                                  f"{MAX_CITATION_SOUS_DROITS} au plus pour un auteur sous droits).")
            for t in tradition:
                if sourcee or "source" in t:
                    if resoudre(t.get("source")) is None:
                        fautes.append(f"{etiquette} : source inconnue {t.get('source')!r}.")
                    if not stricte and not str(t.get("reference", "")).strip():
                        fautes.append(f"{etiquette} : référence manquante pour {t.get('source')!r}.")
                    continue
                if t.get("oeuvre") not in permises:
                    fautes.append(f"{etiquette} : œuvre {t.get('oeuvre')!r} hors liste blanche "
                                  f"(data/tradition/oeuvres.json).")
                if not str(t.get("reference", "")).strip():
                    fautes.append(f"{etiquette} : référence manquante pour {t.get('oeuvre')!r}.")

    # 11. Passages des Pères confirmés (optionnel) : uniquement des textes enregistrés
    for p in d.get("passages_tradition") or []:
        chemin = TEXTES_TRADITION / str(p).split("-", 1)[0] / "passages" / f"{p}.json"
        if not isinstance(p, str) or not chemin.exists():
            fautes.append(f"passage inconnu {p!r} (absent de data/tradition/textes/<auteur>/passages).")

    # 12. Pauses (optionnel) : une question, une phrase pour rester dans le silence
    pauses = d.get("pauses")
    if pauses is not None:
        if not isinstance(pauses, list) or len(pauses) > 1:
            fautes.append("pauses : une liste d'au plus une pause {question, suite}.")
        else:
            for p in pauses:
                if not isinstance(p, dict) or not str(p.get("question", "")).strip():
                    fautes.append("pauses : chaque pause porte une question.")

    return fautes


def main() -> int:
    if len(sys.argv) < 2:
        print("usage : python scripts/valider.py data/jours/AAAA-MM-JJ.json")
        return 2
    chemin = Path(sys.argv[1])
    if not chemin.exists():
        print(f"✗ fichier introuvable : {chemin}")
        return 1

    fautes = valider(chemin)
    if not fautes:
        print(f"✓ {chemin.name} — contrat valide")
        return 0
    print(f"✗ {chemin.name} — {len(fautes)} faute(s) :")
    for f in fautes:
        print(f"   · {f}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
