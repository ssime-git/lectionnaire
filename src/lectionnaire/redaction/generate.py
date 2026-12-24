"""
generate.py — produit le JSON du jour (le « contrat »).

Le déroulé est le même pour chaque page, et RIEN n'y est inventé :

1. références du jour (AELF) ;
2. dossier de preuves, monté par le programme (controle/dossier.py) ;
3. rédaction, à partir de ce seul dossier ;
4. contrat validé et texte biblique posé depuis le dépôt ;
5. vérification de chaque bloc, réécriture, retrait (redaction/verification.py).

Si l'étape 5 n'aboutit pas, aucune page n'est écrite.

Secrets attendus (jamais dans le code) : CLAUDE_CODE_OAUTH_TOKEN, ou
CLOUDFLARE_ACCOUNT_ID et CLOUDFLARE_AI_API_TOKEN avec MOTEUR=workers-ai.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, timedelta

from lectionnaire.bible.ecriture import mots, poser
from lectionnaire.bible.refs import recuperer
from lectionnaire.chemins import JOURS, RACINE
from lectionnaire.controle.blocs import nu
from lectionnaire.controle.dossier import depuis_contrat, monter
from lectionnaire.controle.valider import CLASSES_CONNUES, fautes_de_sections, minimum_section, valider, valider_contrat
from lectionnaire.liturgie import depuis_aelf
from lectionnaire.redaction.choix import choisir
from lectionnaire.redaction.composition import (
    _ajouter_carnet,
    _ajouter_catalogue,
    _ajouter_passages,
    _ajouter_sources,
    _assembler,
    _cles_manquantes,
    _filtrer_carnet,
    _filtrer_passages,
    _filtrer_racines,
    _filtrer_videos,
    _permis,
)
from lectionnaire.redaction.moteurs import MODELE_REDACTEUR, _appel, _json_propre
from lectionnaire.redaction.sections import produire_section
from lectionnaire.redaction.verification import PageRefusee, appel_json, derouler
from lectionnaire.tradition.corpus import preparer as preparer_passages
from lectionnaire.tradition.sources import CITATIONS_SOURCEES, PREUVES_STRICTES, citables, eclairages_pour, est_stricte
from lectionnaire.videos import charger_catalogue


class BrouillonRejete(ValueError):
    """Le modèle a rendu un brouillon inutilisable : un nouveau brouillon a ses chances."""


# Ce que la machine a dû laisser de côté ou dégrader pendant la génération :
# chaque alerte devient un point à trancher dans le compte rendu de la PR.
ALERTES: list[str] = []


def _alerte(message: str) -> None:
    print(f"⚠  {message}")
    ALERTES.append(message)

# --------- La gravure : un second appel, plus court, dédié au dessin -------
GRAVEUR = """Tu graves des bois pour un lectionnaire : des illustrations SVG \
minimales, dans l'esprit des gravures sur bois protestantes — quelques traits, \
une image forte, aucune couleur (les classes CSS colorent selon la liturgie).

Contraintes STRICTES :
- SVG racine : viewBox="0 0 340 150", xmlns, fill="none", stroke-width="1.3",
  stroke-linecap="round", stroke-linejoin="round".
- Uniquement des <g> et des <path>. Pas de texte, pas d'image, pas de script.
- Les <g> portent class="trait-encre" (traits principaux), et si utile
  class="trait-rubrique" ou class="trait-liturgie" pour UN élément à teinter.
- Sobriété : 5 à 20 chemins, lignes épurées, pas de détail réaliste.
Tu réponds STRICTEMENT en JSON valide : {"gravure_svg": "<svg …>…</svg>"}."""

GRAVURE_EXEMPLE = (
    '<svg viewBox="0 0 340 150" xmlns="http://www.w3.org/2000/svg" fill="none" '
    'stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round">'
    '<g class="trait-encre"><path d="M6 120 h328"/><path d="M170 20 v40"/>'
    '<path d="M157 33 h26"/></g>'
    '<g class="trait-rubrique"><path d="M90.0 120 q-11 -17 -1 -31 q-3 13 6 15 '
    'q7 -19 -3 -43 q14 22 3 43 q9 -6 6 -17 q8 19 -11 34"/></g>'
    '<g class="trait-liturgie"><path d="M242.0 80 q0 18 13 20 q13 -2 13 -20 z"/>'
    '<path d="M255.0 100 v14"/><path d="M244.0 120 h22"/></g></svg>'
)


def _gravure_sure(svg: str) -> bool:
    """N'accepte qu'un SVG épuré : viewBox attendu, seulement g/path/svg,
    aucun attribut événement ni lien."""
    import xml.etree.ElementTree as ET

    if not isinstance(svg, str) or 'viewBox="0 0 340 150"' not in svg:
        return False
    try:
        racine = ET.fromstring(svg)
    except ET.ParseError:
        return False
    for element in racine.iter():
        balise = element.tag.split("}")[-1]
        if balise not in {"svg", "g", "path"}:
            return False
        for attribut in element.attrib:
            nom = attribut.split("}")[-1].lower()
            if nom.startswith("on") or "href" in nom:
                return False
    return True


def _generer_gravure(alt: str) -> str:
    """Demande le bois gravé au modèle ; placeholder si le SVG est douteux."""
    demande = json.dumps(
        {
            "sujet": alt,
            "exemple_du_style_attendu": GRAVURE_EXEMPLE,
            "consigne": (
                "Grave ce sujet dans le style exact de l'exemple : mêmes "
                "attributs racine, mêmes classes, même sobriété."
            ),
        },
        ensure_ascii=False,
    )
    try:
        contenu = _json_propre(_appel(GRAVEUR, demande, max_tokens=3000))
        svg = contenu.get("gravure_svg", "")
    except (RuntimeError, json.JSONDecodeError) as exc:
        print(f"⚠  Gravure non générée ({exc}) : placeholder utilisé.")
        return _GRAVURE_ABSENTE
    if _gravure_sure(svg):
        return svg
    print("⚠  Gravure refusée par la validation : placeholder utilisé.")
    return _GRAVURE_ABSENTE


# --------- La réparation : le validateur dicte, le modèle corrige ----------
# Les fautes récurrentes (glose sans bouton, classe accentuée) ne justifient
# pas de jeter toute la page : on renvoie le JSON au modèle avec la liste
# exacte des fautes, deux fois au plus, avant d'abandonner.
REPARATEUR = """Tu répares un JSON de page d'étude biblique refusé par le \
validateur. Tu reçois le JSON et la liste exacte des fautes. Tu corriges \
UNIQUEMENT ce que les fautes exigent, sans réécrire le reste :
- une glose sans bouton : insère <button class="mot" data-g="ID">mot</button> \
dans corps_html, autour du mot que la glose commente, avec le même id ;
- un bouton sans glose : ajoute la glose manquante dans la liste gloses ;
- dans corps_html, le texte biblique ne se change jamais : le bouton entoure des \
mots qui y sont déjà, et le lemme de la glose s'y accorde ;
- une classe inconnue : remplace par '' ou 'psaume' ou 'evangile' ou \
'genealogie' — minuscules, sans accent, jamais 'évangile'.
- une racine manquante ou retirée : écris-en une nouvelle {titre, corps_html, \
source, attribution}, d'après UNE entrée de sources_citables et seulement ce que \
dit son extrait ; si rien ne convient, un rapprochement avec un autre verset, \
sans source, attribution = sa référence (« Rm 8, 22 »). N'ajoute aucun fait, \
aucun auteur, aucune date de mémoire.
Tu réponds STRICTEMENT avec le JSON complet corrigé, sans texte autour."""

# Ce qui ne vient pas du modèle n'est jamais repris de sa réponse.
CHAMPS_DETERMINISTES = (
    "date", "date_humaine", "semaine", "ferie", "liturgie", "deuterocanonique",
    "references_brutes", "traduction_globale", "gravure_svg", "passages_tradition", "jour_liturgique",
    "citations", "preuves", "veille", "verification",
)


def _normaliser_classes(contenu: dict) -> None:
    """Répare sans LLM la faute la plus courante : une classe accentuée ou
    majuscule ('évangile', 'Psaume') là où le contrat exige l'identifiant exact."""
    for lec in contenu.get("lectures", []):
        classe = lec.get("classe")
        if not isinstance(classe, str) or classe in CLASSES_CONNUES:
            continue
        aplati = (
            unicodedata.normalize("NFKD", classe)
            .encode("ascii", "ignore").decode("ascii").lower().strip()
        )
        if aplati in CLASSES_CONNUES:
            lec["classe"] = aplati


def _fixer_references(contrat: dict, references: list[str]) -> None:
    """Les références viennent de l'AELF : c'est d'elles que dépend le texte
    posé. Le modèle rend une lecture par référence, dans le même ordre ; s'il en
    a fusionné ou ajouté, on garde les siennes et on le signale."""
    lectures = contrat.get("lectures") or []
    if len(lectures) != len(references):
        _alerte(f"{len(lectures)} lecture(s) rendues par le modèle, {len(references)} attendues.")
        return
    for lec, reference in zip(lectures, references):
        lec["reference"] = reference


# Le modèle n'écrit jamais l'Écriture : s'il manque un texte, la page le dit.
TEXTE_ABSENT = ("Notre bibliothèque n'a pas encore ce texte dans une traduction libre de droits. "
                "Ouvre ta Bible à cette référence, ou suis le lien vers le lectionnaire romain.")

# Type AELF → (étiquette, classe) : deux champs que le modèle n'a pas à choisir.
ETIQUETTES = {
    "lecture_1": ("Première lecture", ""), "lecture_2": ("Deuxième lecture", ""),
    "psaume": ("Psaume", "psaume"), "cantique": ("Cantique", "psaume"), "evangile": ("Évangile", "evangile"),
}


def _fixer_libelles(contrat: dict, types: list[str]) -> None:
    """Les petits textes que la seconde lecture ne voit pas ne peuvent pas
    diverger de ce qu'elle a vu."""
    if nu(str(contrat.get("titre_html", ""))) != contrat.get("titre"):
        contrat["titre_html"] = contrat.get("titre", "")
    lectures = contrat.get("lectures") or []
    if len(lectures) == len(types):
        for lec, type_ in zip(lectures, types):
            if type_ in ETIQUETTES:
                etiquette, classe = ETIQUETTES[type_]
                lec["etiquette"] = etiquette
                if lec.get("classe") != "genealogie":
                    lec["classe"] = classe


def _fixer_lemmes(contrat: dict) -> None:
    """Le lemme d'une glose est le mot sur lequel elle est posée."""
    for lec in contrat.get("lectures") or []:
        corps = lec.get("corps_html", "")
        for g in lec.get("gloses") or []:
            m = re.search(rf'<button\b[^>]*data-g="{re.escape(str(g.get("id")))}"[^>]*>(.*?)</button>', corps, re.S)
            if m and not set(mots(str(g.get("lemme", "")))) <= set(mots(nu(corps))):
                g["lemme"] = nu(m[1])


def jour_liturgique(informations: dict) -> str:
    """« 4e dimanche de l'Avent — année C », d'après l'AELF seule ; vide si elle
    ne le donne pas. Le modèle ne l'écrit jamais : c'est un fait du calendrier."""
    nom = str(informations.get("jour_liturgique_nom") or "").strip()
    annee = str(informations.get("annee") or "").strip()
    return " — ".join(p for p in (nom, f"année {annee}" if nom and annee else "") if p)


def _veille(date_iso: str) -> list[str]:
    """Les références de la veille, pour que « suite_hier » parle d'un vrai texte."""
    try:
        jour = recuperer((date.fromisoformat(date_iso) - timedelta(days=1)).isoformat())
    except Exception as exc:  # l'API ou le réseau : la page se passe de cette phrase
        _alerte(f"Lectures de la veille indisponibles ({exc}) : pas de lien avec hier.")
        return []
    return [lec.reference_courte for lec in jour.lectures]


def _poser_textes(contrat: dict, abandonner: bool = False) -> None:
    """Le texte biblique vient du dépôt, quoi qu'ait écrit le modèle. Avec
    `abandonner`, une glose dont le mot n'est pas dans le verset est retirée :
    la perdre vaut mieux que perdre la page."""
    for lec in contrat.get("lectures", []):
        if not poser(lec):
            print(f"⚠  {lec.get('reference')} : texte absent du dépôt, la page renvoie à la Bible du lecteur.")
            lec.update(corps_html=TEXTE_ABSENT, traduction="", gloses=[])
        elif abandonner:
            corps = lec["corps_html"]
            gardees = [g for g in lec.get("gloses", []) if f'data-g="{g.get("id")}"' in corps]
            for g in lec.get("gloses", []):
                if g not in gardees:
                    _alerte(f"Glose « {g.get('lemme')} » retirée : son mot n'est pas dans le verset.")
            lec["gloses"] = gardees


def _appel_json(systeme: str, demande: str) -> dict:
    """Un appel qui rend du JSON ; ValueError s'il est illisible. Les tentatives
    d'un appel sont déjà comptées dans moteurs.py : aucune relance ici."""
    return _json_propre(_appel(systeme, demande))


def _sections_a_refaire(contrat: dict, fautes: list[str]) -> list[str]:
    """Les sections sous leur minimum, si ce sont les SEULES fautes du contrat."""
    stricte = est_stricte(contrat)
    manquantes = {c: f for c, f in fautes_de_sections(contrat).items()
                  if len(contrat.get(c) or []) < minimum_section(c, stricte)}
    return sorted(manquantes) if manquantes and sorted(fautes) == sorted(manquantes.values()) else []


def _reparer(contrat: dict, fautes: list[str], essais: int = 2,
             catalogue: dict[str, str] | None = None,
             permis: set[str] | None = None, sources: list[dict] | None = None) -> dict:
    """Renvoie le contrat au modèle avec ses fautes jusqu'à ce que la
    validation passe. Lève ValueError une fois les essais épuisés."""
    for essai in range(essais):
        print(f"⚠  Contrat refusé ({len(fautes)} faute(s)), "
              f"réparation {essai + 1}/{essais}…")
        if a_refaire := _sections_a_refaire(contrat, fautes):
            # Seule une section manque : on ne demande qu'elle, pas toute la page.
            try:
                dossier = depuis_contrat(contrat)
                for nom in a_refaire:
                    contrat[nom] = (contrat.get(nom) or []) + produire_section(nom, dossier, _appel_json, sources)
            except ValueError as exc:  # JSON illisible, ou section inutilisable
                print(f"⚠  Section {', '.join(a_refaire)} : réponse inutilisable ({exc}).")
                continue
            fautes = valider_contrat(contrat)
            if not fautes:
                print(f"✓ Contrat réparé : section {', '.join(a_refaire)}.")
                return contrat
            continue
        # La gravure sort d'un circuit déjà validé : inutile de l'exposer.
        allege = {k: v for k, v in contrat.items() if k != "gravure_svg"}
        charge = {"json_a_reparer": allege, "fautes": fautes}
        if sources is not None:
            charge["sources_citables"] = sources  # pour remplacer une racine retirée
        demande = json.dumps(charge, ensure_ascii=False)
        # Une panne de Claude (RuntimeError) remonte : elle n'a rien à voir avec
        # le brouillon et ne doit pas le faire régénérer.
        try:
            repare = _appel_json(REPARATEUR, demande)
        except json.JSONDecodeError as exc:
            print(f"⚠  Réparation {essai + 1} illisible ({exc}).")
            continue
        references = [lec.get("reference", "") for lec in contrat.get("lectures", [])]
        if len(repare.get("lectures") or []) != len(references):
            # Les références viennent de l'AELF : une réparation qui en ajoute ou
            # en fusionne ne peut pas les garder.
            print(f"⚠  Réparation {essai + 1} refusée : {len(repare.get('lectures') or [])} lecture(s), "
                  f"{len(references)} attendues.")
            continue
        for cle in CHAMPS_DETERMINISTES:
            if cle in contrat:
                repare[cle] = contrat[cle]
        _fixer_references(repare, references)
        _normaliser_classes(repare)
        _poser_textes(repare, abandonner=essai == essais - 1)
        if catalogue is not None:
            _filtrer_videos(repare, catalogue)
        if permis is not None:
            _filtrer_carnet(repare, permis)
            _filtrer_racines(repare, permis)
        contrat = repare
        fautes = valider_contrat(contrat)
        if not fautes:
            print("✓ Contrat réparé.")
            return contrat
    raise BrouillonRejete(
        "Contrat toujours invalide après réparation : " + " ; ".join(fautes)
    )


# --------- Le prompt système : c'est ICI que vit la VOIX du projet ---------
# La qualité ne vient pas du modèle mais de ce cadrage. C'est le garde-fou
# herméneutique + le ton (Chrysostome vulgarisateur, pas eiségèse actu).
VOIX = """Tu écris une page quotidienne d'étude biblique, tradition protestante \
(ÉPUdF), sur le lectionnaire romain. Public : tout âge, surtout jeunes, souvent \
peu familiers du texte. Objectif : rendre l'Écriture vivante et digeste SANS la \
diluer, et inviter à se laisser rejoindre par le Christ, jamais de façon \
moralisatrice.

Première règle : RIEN N'EST INVENTÉ.
- Tu écris uniquement à partir du dossier fourni : lectures, mots_originaux, \
lexique, alentours, veille, sources_citables. Ta mémoire n'est pas une source, \
même quand tu es sûr de toi.
- Chaque phrase qui affirme quelque chose sera comparée au dossier par un autre \
lecteur, qui devra recopier l'extrait qui la prouve. Sans extrait, elle est \
supprimée. Une page courte et vraie vaut mieux qu'une page pleine.
- Aucune tradition de mémoire : ni « les rabbins », ni « les Pères », ni la \
Septante ou la Vulgate, ni une date, un usage antique, une archéologie, un autre \
traducteur, si le dossier ne le dit pas.
- Un auteur ne se cite que depuis l'extrait de sources_citables, par son id.
- Un autre passage biblique se cite par sa référence exacte (« Rm 10, 19 ») ; tu \
n'en dis que ce que son texte dit. Entre « », tu recopies mot pour mot.
- Une source en ancien français ne se recopie jamais, même en partie : tu \
redis son idée en français d'aujourd'hui, sans guillemets.

Le reste :
- Rigueur exégétique : texte, puis sens, puis application. Jamais plaquer \
l'actualité sur le texte.
- Gloses : chacune part du mot hébreu ou grec (translittéré, balisé <span \
class=\"gr\">…</span>), dit ce que sa définition au lexique ouvre, ce que la \
traduction française a choisi, et ce que cela change dans CE verset. Deux à \
quatre phrases pleines. Ne parle de l'hébreu et du grec que là, et vérifie le \
numéro Strong avant de dire que deux mots français traduisent le même verbe. Le lexique est \
en anglais : traduis-le, sans citer l'anglais, ni le numéro, ni « le lexique ». Pas une définition de dictionnaire recopiée. \
Aucun terme de grammaire (piel, hiphil, qal, aoriste…) : le lecteur ne le connaît \
pas, dis ce que cette forme change au sens.
- Analogies : jamais de saynètes anecdotiques qui paraphrasent le texte. \
Chaque analogie part d'une expérience spirituelle intérieure que le lecteur \
reconnaît (prier sans rien ressentir, une parole qui remonte des années \
après, servir sans voir de fruit) et le conduit devant Dieu.
- Ton : sobre, chaleureux, une image centrale par jour. Pas de listes à puces, \
pas de formules creuses, pas d'emphase automatique. Prose française soignée.
- Texte biblique : tu recopies la lecture mot pour mot. Le programme remet de \
toute façon le texte exact : un bouton posé sur un mot absent du verset est perdu.
- Tu ne choisis AUCUNE couleur : elle vient du calendrier liturgique. Le jour \
liturgique (« 4e dimanche de l'Avent », l'année A, B ou C) vient lui aussi de \
l'AELF : ni le titre ni le sous-titre ne le disent.
Tu réponds STRICTEMENT en JSON valide, sans texte autour."""


def construire_json(date_iso: str) -> dict:
    ALERTES.clear()
    jour = recuperer(date_iso)

    references = [lec.reference_courte for lec in jour.lectures]
    veille = _veille(date_iso)

    # Le dossier de preuves : tout ce que la page aura le droit d'affirmer.
    # Le corpus se complète ici, au besoin : seules les homélies du jour.
    candidates = preparer_passages(references)
    lectures_refs = [{"reference": r} for r in references]
    eclairages = eclairages_pour(lectures_refs, maximum=None)
    sources = citables(lectures_refs, candidates)
    dossier = monter(references, [s["id"] for s in sources], veille)
    if not dossier.lectures:
        raise ValueError(f"Aucune lecture du {date_iso} n'est dans le dépôt : pas de page sans texte biblique.")
    sources = [{**s, "extrait": dossier.sources[s["id"]]["extrait"]} for s in sources if s["id"] in dossier.sources]

    demande = {
        "date_humaine": jour.informations.get("jour") or date_iso,
        "lectures": [{"type": lec.type, "reference": lec.reference_courte,
                      "texte": dossier.lectures.get(lec.reference_courte, "(absent du dépôt : ni texte, ni glose)")}
                     for lec in jour.lectures],
        "consigne": (
            "Produis le JSON du jour avec EXACTEMENT ces clés : "
            "titre (un seul mot ou syntagme court), "
            "titre_html (le titre, avec la 2e moitié dans <span class=\"it\"> "
            "pour l'italique), "
            "sous_titre (une phrase sur les textes ; sans le jour liturgique, "
            "le temps ni l'année liturgique : le programme les écrit), "
            "suite_hier (une phrase reliant à un texte de la clé veille, ou null), "
            "gravure_alt (description du bois gravé à dessiner), "
            "lectures (liste, une par lecture reçue, {reference, "
            "classe: ''|'psaume'|'evangile' (EXACTEMENT l'une de "
            "ces valeurs, minuscules, sans accent — jamais 'évangile'), "
            "corps_html avec les "
            "sigles de verset <span class=\"s\">N</span> et les mots glosables "
            "en <button class=\"mot\" data-g=\"g-xxx\">…</button>, "
            "gloses: [{id: 'g-xxx', lemme: court, mots: [numéros Strong des mots "
            "originaux commentés, pris dans mots_originaux de CETTE lecture, au "
            "même verset], html: la glose, "
            "aujourdhui: 2 à 3 phrases qui relient le mot à une expérience "
            "d'aujourd'hui, concrète, sans morale ni slogan, en texte simple : ni "
            "balise, ni mot hébreu ou grec}]}). "
            "APPARIEMENT OBLIGATOIRE : chaque id de gloses doit avoir son "
            "<button data-g=\"…\"> dans corps_html, et chaque bouton sa glose "
            "— aucune glose orpheline, aucun bouton mort ; vérifie cet "
            "appariement avant de répondre, "
            "Deux ou trois gloses par lecture, aucune pour une lecture sans "
            "mots_originaux. "
            "contexte (liste de 1 ou 2 {titre, corps_html, sources: [ids de "
            "sources_citables, souvent vide]}) : situe les lectures d'après "
            "alentours et lectures, en donnant la référence des versets utilisés, "
            "analogie {titre, variantes: [3 paragraphes distincts], choisi: 0}, "
            "invitation {intro, geste, note}, "
            "question (une seule, ouverte), "
            "racines (liste de 1 à 3 {titre, corps_html, source, attribution}, voir sources_citables), "
            "pauses (liste d'UNE pause {question, suite} placée après les "
            "textes : une question spirituelle structurante, plus large que la "
            "question finale, et une phrase brève qui aide à rester dans le "
            "silence). "
            "analogie.variantes doit contenir exactement 3 variantes distinctes ; "
            "mets choisi à 0, l'humain pourra changer ce choix. "
            "N'invente ni couleur, ni SVG : ce n'est pas ton ressort."
        ),
        "exigences_de_profondeur": (
            "Gloses : 2 à 4 phrases chacune, partant du mot hébreu/grec et de "
            "sa définition. Contexte et racines : 300 à 450 "
            "caractères si le dossier le permet, moins sinon, jamais de "
            "généralités pour remplir. Analogie : chaque "
            "variante part d'une expérience spirituelle intérieure du lecteur "
            "(adressée au « tu ») et l'amène à la promesse du texte du jour — "
            "PAS une petite scène illustrative vue de l'extérieur qui rejoue "
            "la parabole. Le lecteur doit finir devant Dieu, pas devant une "
            "anecdote. "
            "Question : ouverte, qui travaille le lecteur, pas une question "
            "de contrôle de lecture."
        ),
        "exemple_de_variante_d_analogie_attendue": (
            "Un verset appris par cœur dans l'enfance, récité sans le "
            "comprendre ou lu en hâte un matin sans qu'il te touche, peut "
            "rester enfoui vingt ou trente ans sans que tu y penses jamais. "
            "Puis un jour de deuil, ou de décision qu'il faut prendre seul, "
            "il remonte intact, avec les mots exacts que tu croyais avoir "
            "oubliés, et il porte alors ce qu'il ne portait pas au moment où "
            "tu l'as reçu. Tu n'as rien fait pour le garder vivant — c'est "
            "ce niveau d'intériorité et d'adresse au lecteur qui est attendu."
        ),
        "exemple_de_glose_attendue": {
            "id": "g-croyez",
            "lemme": "croyez",
            "mots": ["H0539"],
            "html": (
                "En hébreu, « croire » et « subsister » sont ici le même verbe, "
                "<span class=\"gr\">aman</span>, employé deux fois dans la phrase. "
                "Son premier sens est porter, soutenir, rendre ferme ; on le dit "
                "de piliers et de nourrices. Segond choisit deux verbes français "
                "et l'écho se perd : croire, pour Ésaïe, c'est s'appuyer, et qui "
                "ne s'appuie pas ne tient pas."
            ),
            "pourquoi": "tout vient d'És 7, 9 et de la fiche H0539 du lexique, rien de la mémoire",
        },
    }
    catalogue = charger_catalogue()
    _ajouter_catalogue(demande, catalogue)
    _ajouter_passages(demande, candidates)
    _ajouter_sources(demande, sources)
    _ajouter_carnet(demande)
    pieces = dossier.pour_redaction()
    demande |= {k: pieces[k] for k in ("mots_originaux", "lexique", "alentours", "veille")}
    brut = _appel(VOIX, json.dumps(demande, ensure_ascii=False), modele=MODELE_REDACTEUR)
    try:
        contenu = _json_propre(brut)
    except json.JSONDecodeError as exc:
        raise BrouillonRejete(f"réponse du rédacteur illisible : {exc}") from exc
    # Si le modèle rédacteur a produit un SVG malgré la consigne, on l'écarte :
    # la gravure vient du second appel dédié, jamais de celui-ci.
    contenu.pop("gravure_svg", None)

    # 3) Assemblage du contrat. Ce qui est DÉTERMINISTE ne passe pas par le LLM :
    #    la couleur vient du calendrier, les références de l'API, le texte de
    #    Segond. Le LLM ne fournit que la langue.
    contrat = _assembler({
        "date": date_iso,
        "date_humaine": jour.informations.get("jour") or date_iso,
        "semaine": jour.informations.get("semaine") or jour.informations.get("jour_liturgique_nom") or "",
        "ferie": jour.informations.get("degre") or "férie",
        "jour_liturgique": jour_liturgique(jour.informations),
        "liturgie": depuis_aelf(jour.informations).as_dict(),
        "deuterocanonique": jour.deuterocanonique,
        "references_brutes": jour.references_brutes,
        "traduction_globale": "Louis Segond 1910",
        "citations": CITATIONS_SOURCEES,
        "preuves": PREUVES_STRICTES,
        "veille": veille,
        "verification": {},
        # Le bois gravé sort d'un second appel dédié, cadré par un exemple réel
        # et validé strictement (g/path seulement). En cas d'échec : SVG vide,
        # la page paraît sans image — dégradé mais lisible, jamais bloquant.
        "gravure_svg": _generer_gravure(contenu.get("gravure_alt", "")),
    }, contenu)

    manquantes = _cles_manquantes(contrat)
    if manquantes:
        raise BrouillonRejete(
            f"Contrat incomplet, le rendu échouerait : {', '.join(manquantes)}. "
            f"Le modèle n'a pas respecté la consigne — relancer ou corriger à la main."
        )
    # 4) Le validateur passe AVANT l'écriture : ce qu'il refuse part en
    #    réparation, au lieu de faire échouer le workflow deux étapes plus loin.
    if len(contrat.get("lectures") or []) != len(references):
        raise BrouillonRejete(f"{len(contrat.get('lectures') or [])} lecture(s) rendues, {len(references)} attendues.")
    _fixer_references(contrat, references)
    _fixer_libelles(contrat, [lec.type for lec in jour.lectures])
    _normaliser_classes(contrat)
    _poser_textes(contrat)
    _filtrer_videos(contrat, catalogue)
    _filtrer_passages(contrat, candidates)
    permis = _permis(contrat, eclairages)
    _filtrer_carnet(contrat, permis)
    _filtrer_racines(contrat, permis)
    fautes = valider_contrat(contrat)
    if fautes:
        contrat = _reparer(contrat, fautes, catalogue=catalogue, permis=permis, sources=sources)
    if not veille:
        contrat["suite_hier"] = None
    _fixer_libelles(contrat, [lec.type for lec in jour.lectures])
    _fixer_lemmes(contrat)
    # 5) Chaque bloc est comparé au dossier, réécrit ou retiré. Lève si la page
    #    ne peut pas être vérifiée : rien n'est alors écrit.
    contrat = derouler(contrat)
    if fautes := valider_contrat(contrat):
        raise BrouillonRejete("Page refusée après vérification : " + " ; ".join(fautes))
    if contrat["gravure_svg"] is _GRAVURE_ABSENTE:
        _alerte("Pas de bois gravé pour ce jour : la page paraîtra sans image. "
                "Ajoute 'gravure_svg' à la main dans le JSON.")
    contrat["verification"]["alertes"] = list(ALERTES)
    # 6) Vidéos et analogie : choisies par un juge, plus par la relecture.
    return choisir(contrat, appel_json)


# Le template exige ces clés. On échoue ICI, avec un message clair, plutôt que
# de produire une page cassée à 4 h du matin.
# Marqueur : le bois gravé manque. Un SVG vide, pas un plantage.
_GRAVURE_ABSENTE = '<svg viewBox="0 0 340 8" aria-hidden="true"></svg>'


# --------- La boucle de la nuit : générer, tester, recommencer -----------
# Seul un brouillon rejeté (contrat invalide, page refusée, réponse illisible) est
# refait de zéro : un nouveau tirage du modèle peut réussir. Une panne (Claude,
# API AELF) est déjà relancée là où elle se produit ; un échec du test est un
# bug de code. Dans ces deux cas, régénérer brûlerait l'abonnement pour rien.
ESSAIS = 2
REJETS = (BrouillonRejete, PageRefusee)


def tester(date_iso: str) -> list[str]:
    """Ce que la CI refera derrière : le contrat écrit est valide, sa
    vérification à jour, et la page se rend. Rien n'est écrit dans docs/."""
    from lectionnaire.rendu.render import charger_jour, rendre_html

    fautes = valider(JOURS / f"{date_iso}.json")
    if fautes:
        return fautes
    try:
        rendre_html(charger_jour(date_iso))
    except Exception as exc:  # le gabarit sur un contrat inattendu
        return [f"rendu impossible : {type(exc).__name__} : {exc}"]
    return []


def _ecrire(sortie, contrat: dict) -> None:
    """Écrit d'un coup : un arrêt brutal ne laisse jamais un JSON tronqué."""
    provisoire = sortie.with_suffix(".json.tmp")
    provisoire.write_text(json.dumps(contrat, ensure_ascii=False, indent=2), encoding="utf-8")
    provisoire.replace(sortie)


def generer(date_iso: str, essais: int = ESSAIS) -> dict:
    """Génère et teste la page. Un brouillon rejeté est refait, `essais` fois
    au plus ; toute autre erreur arrête tout. Sans page, aucun fichier ne reste."""
    sortie = JOURS / f"{date_iso}.json"
    echecs: list[str] = []
    for essai in range(1, essais + 1):
        print(f"── Essai {essai}/{essais} pour le {date_iso}")
        try:
            contrat = construire_json(date_iso)
        except REJETS as exc:
            echecs.append(f"essai {essai} : brouillon rejeté : {str(exc)[:600]}")
            print(f"✗ {echecs[-1]}")
            continue
        except Exception as exc:
            raise RuntimeError(f"Génération du {date_iso} arrêtée, ce n'est pas le brouillon "
                               f"qui est en cause : {type(exc).__name__} : {exc}") from exc
        contrat["verification"]["essais"] = {"nombre": essai, "echecs": echecs}
        try:
            _ecrire(sortie, contrat)
            fautes = tester(date_iso)
        except BaseException:
            sortie.unlink(missing_ok=True)
            raise
        if fautes:
            sortie.unlink(missing_ok=True)
            raise RuntimeError(f"La page du {date_iso} a passé la vérification mais échoue au test, "
                               "c'est un bug de code : " + " ; ".join(fautes))
        return contrat
    raise RuntimeError(f"Aucune page pour le {date_iso} après {essais} brouillons rejetés :\n" + "\n".join(echecs))


if __name__ == "__main__":
    import sys
    d = sys.argv[1] if len(sys.argv) > 1 else "2026-07-08"
    try:
        generer(d)
    except RuntimeError as exc:
        print(f"✗ {exc}")
        raise SystemExit(1) from None
    print(f"✓ {(JOURS / f'{d}.json').relative_to(RACINE)} généré et testé. "
          f"Relis-le, puis : make render DATE={d}")
