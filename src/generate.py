"""
generate.py — ÉTAPE 2. Produit le JSON du jour (le « contrat ») via inférence.

Ne PAS brancher tant que render.py n'est pas validé sur plusieurs jours écrits
à la main. Ici on remplace l'humain qui écrit le JSON par le LLM — le template,
lui, ne change plus.

Principe : ce qui est déterministe reste local ; Workers AI ne rédige que les
champs éditoriaux du contrat.

Secrets attendus (repository secrets GitHub, jamais dans le code) :
  CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_AI_API_TOKEN
"""

from __future__ import annotations
import json
import os
import re
import subprocess
import time
import unicodedata
from pathlib import Path
from typing import Any

import requests

from ecriture import poser, versets  # type: ignore
from refs import recuperer  # type: ignore
from liturgie import depuis_aelf  # type: ignore
from valider import (CLASSES_CONNUES, GROUPES_VIDEO, MAX_CARNET, MAX_VIDEOS,  # type: ignore
                     valider_contrat)
from videos import charger_catalogue  # type: ignore
from verifier import (EXTRAIT, VerificationIndisponible, controler, elements,  # type: ignore
                      texte_de_la_source)
from sources import ATTRIBUTION_LIBRE, CITATIONS_SOURCEES, citables, eclairages_pour  # type: ignore
from corpus import AUTEURS, oublier as oublier_passage, preparer as preparer_passages  # type: ignore

RACINE = Path(__file__).resolve().parent.parent
DATA_JOURS = RACINE / "data" / "jours"

# Moteur optionnel (MOTEUR=workers-ai). Kimi K2.6 exige désormais un moyen de
# paiement Cloudflare : sur l'offre gratuite l'appel répond 403. Le moteur par
# défaut est Claude (voir Makefile) ; le quota Workers AI sert au carnet.
MODELE_REDACTION = "@cf/moonshotai/kimi-k2.6"
WORKERS_AI_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"


# Moteur de secours : Claude Code en mode headless, couvert par l'abonnement
# Claude Pro (voie officiellement supportée : `claude setup-token` +
# CLAUDE_CODE_OAUTH_TOKEN). Sélection par LECTIONNAIRE_MOTEUR=claude.
# Sonnet 5 : excellent en prose française, économe en limites d'abonnement.
MODELE_CLAUDE = "claude-sonnet-5"


def _appel(systeme: str, user: str, max_tokens: int = 12000) -> str:
    """Route l'appel vers le moteur choisi et retourne le texte du modèle."""
    if os.environ.get("LECTIONNAIRE_MOTEUR") == "claude":
        return _appel_claude(systeme, user)
    return _appel_workers_ai(systeme, user, max_tokens)


def _appel_claude(systeme: str, user: str) -> str:
    """Appelle Claude Code en mode headless (`claude -p`), sans outils :
    le prompt entre par stdin, le JSON ressort par stdout."""
    cmd = [
        "claude", "-p",
        "--model", MODELE_CLAUDE,
        "--system-prompt", systeme,
    ]
    try:
        r = subprocess.run(
            cmd, input=user, capture_output=True, text=True, timeout=900,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            "CLI `claude` introuvable — installer @anthropic-ai/claude-code."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Claude Code n'a pas répondu en 15 minutes.") from exc
    if r.returncode != 0:
        raise RuntimeError(
            f"Échec de Claude Code (code {r.returncode}) : {r.stderr.strip()[:400]}"
        )
    if not r.stdout.strip():
        raise RuntimeError("Claude Code n'a renvoyé aucun texte.")
    return r.stdout


def _appel_workers_ai(systeme: str, user: str, max_tokens: int = 12000) -> str:
    """Appelle Workers AI et retourne uniquement la réponse textuelle du modèle."""
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    token = os.environ.get("CLOUDFLARE_AI_API_TOKEN")
    if not account:
        raise RuntimeError("CLOUDFLARE_ACCOUNT_ID manquant")
    if not token:
        raise RuntimeError("CLOUDFLARE_AI_API_TOKEN manquant")

    url = WORKERS_AI_URL.format(account=account, model=MODELE_REDACTION)
    payload: dict[str, Any] = {
        "messages": [
            {"role": "system", "content": systeme},
            {"role": "user", "content": user},
        ],
        "max_tokens": max_tokens,
        "temperature": 0.7,
        "response_format": {"type": "json_object"},
        # Sans ceci, Kimi « pense » en reasoning_content et épuise le budget
        # de tokens avant d'écrire le JSON final (run 29159734572).
        "chat_template_kwargs": {"thinking": False},
        # Un modèle de classe frontière met plusieurs minutes à rédiger une
        # page : sans streaming, la passerelle Cloudflare coupe en 408. En
        # SSE, la connexion reste vivante tant que des tokens arrivent.
        "stream": True,
    }
    derniere_erreur: Exception | None = None
    for tentative in range(4):
        try:
            r = requests.post(
                url,
                headers={"Authorization": f"Bearer {token}"},
                json=payload,
                timeout=300,
                stream=True,
            )
            r.raise_for_status()
            # Le flux SSE arrive sans charset déclaré : sans ceci, requests
            # décode en latin-1 et chaque accent devient du mojibake (Ã©…).
            r.encoding = "utf-8"
            texte, echantillon = _lire_flux(r)
            if texte.strip():
                return texte
            raise RuntimeError(
                "Workers AI n'a renvoyé aucun token dans le flux SSE. "
                f"Premières lignes reçues : {echantillon!r}"
            )
        except requests.Timeout as exc:
            derniere_erreur = exc
            print(f"⚠  Timeout Workers AI (tentative {tentative + 1}/4)")
        except requests.RequestException as exc:
            reponse_http = getattr(exc, "response", None)
            if reponse_http is not None and reponse_http.status_code == 429:
                # Un 429 est ambigu : quota quotidien épuisé, OU modèle
                # momentanément saturé. Le corps de la réponse tranche ; on
                # réessaie avec attente croissante avant d'abandonner.
                detail = (reponse_http.text or "")[:400]
                derniere_erreur = RuntimeError(
                    "Workers AI renvoie 429 après plusieurs tentatives. "
                    "Si le détail parle de quota : 10 000 neurons gratuits "
                    "par jour, retour à zéro à 00:00 UTC. Détail : " + detail
                )
                attente = 30 * (tentative + 1)
                print(f"⚠  429 Workers AI (tentative {tentative + 1}/4), "
                      f"nouvel essai dans {attente} s. Détail : {detail}")
                time.sleep(attente)
                continue
            raise RuntimeError(f"Échec de l'appel Workers AI : {exc}") from exc
    raise RuntimeError(
        f"Échec de l'appel Workers AI : {derniere_erreur}"
    ) from derniere_erreur


def _lire_flux(r: Any) -> tuple[str, list[str]]:
    """Accumule un flux SSE Workers AI et garde un échantillon brut pour le
    diagnostic. Deux dialectes selon le modèle : {"response": "delta"} (Meta)
    ou {"choices": [{"delta": {"content": …}}]} (format OpenAI — Kimi,
    gpt-oss…)."""
    morceaux: list[str] = []
    echantillon: list[str] = []
    for ligne in r.iter_lines(decode_unicode=True):
        if len(echantillon) < 10 and ligne:
            echantillon.append(ligne[:300])
        if not ligne or not ligne.startswith("data:"):
            continue
        donnee = ligne[len("data:"):].strip()
        if donnee == "[DONE]":
            break
        try:
            paquet = json.loads(donnee)
        except json.JSONDecodeError:
            continue
        delta = paquet.get("response")
        if not isinstance(delta, str):
            choices = paquet.get("choices")
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                contenu = (choices[0].get("delta") or {}).get("content")
                delta = contenu if isinstance(contenu, str) else None
        if delta:
            morceaux.append(delta)
    return "".join(morceaux), echantillon


def _json_propre(txt: str) -> dict:
    """Retire d'éventuelles clôtures ```json … ``` avant de parser."""
    txt = re.sub(r"^```(?:json)?|```$", "", txt.strip(), flags=re.MULTILINE)
    return json.loads(txt.strip())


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
dit son extrait ; si rien ne convient, une note historique sans nommer d'auteur, \
sans source, attribution « Note historique ».
Tu réponds STRICTEMENT avec le JSON complet corrigé, sans texte autour."""

# Ce qui ne vient pas du modèle n'est jamais repris de sa réponse.
CHAMPS_DETERMINISTES = (
    "date", "date_humaine", "semaine", "ferie", "liturgie", "deuterocanonique",
    "references_brutes", "traduction_globale", "gravure_svg", "passages_tradition",
    "citations", "verification",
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
        print(f"⚠  {len(lectures)} lecture(s) rendues par le modèle, {len(references)} attendues.")
        return
    for lec, reference in zip(lectures, references):
        lec["reference"] = reference


def _poser_textes(contrat: dict, abandonner: bool = False) -> None:
    """Le texte biblique vient du dépôt, quoi qu'ait écrit le modèle. Avec
    `abandonner`, une glose dont le mot n'est pas dans le verset est retirée :
    la perdre vaut mieux que perdre la page."""
    for lec in contrat.get("lectures", []):
        if not poser(lec):
            print(f"⚠  {lec.get('reference')} : texte absent du dépôt, écrit par le modèle.")
        elif abandonner:
            corps = lec["corps_html"]
            gardees = [g for g in lec.get("gloses", []) if f'data-g="{g.get("id")}"' in corps]
            for g in lec.get("gloses", []):
                if g not in gardees:
                    print(f"⚠  Glose retirée, mot absent du verset : {g.get('lemme')}")
            lec["gloses"] = gardees


def _reparer(contrat: dict, fautes: list[str], essais: int = 2,
             catalogue: dict[str, str] | None = None,
             permis: set[str] | None = None, sources: list[dict] | None = None) -> dict:
    """Renvoie le contrat au modèle avec ses fautes jusqu'à ce que la
    validation passe. Lève ValueError une fois les essais épuisés."""
    for essai in range(essais):
        print(f"⚠  Contrat refusé ({len(fautes)} faute(s)), "
              f"réparation {essai + 1}/{essais}…")
        # La gravure sort d'un circuit déjà validé : inutile de l'exposer.
        allege = {k: v for k, v in contrat.items() if k != "gravure_svg"}
        charge = {"json_a_reparer": allege, "fautes": fautes}
        if sources is not None:
            charge["sources_citables"] = sources  # pour remplacer une racine retirée
        demande = json.dumps(charge, ensure_ascii=False)
        try:
            repare = _json_propre(_appel(REPARATEUR, demande))
        except (RuntimeError, json.JSONDecodeError) as exc:
            print(f"⚠  Réparation {essai + 1} échouée ({exc}).")
            continue
        for cle in CHAMPS_DETERMINISTES:
            if cle in contrat:
                repare[cle] = contrat[cle]
        _fixer_references(repare, [l.get("reference", "") for l in contrat.get("lectures", [])])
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
    raise ValueError(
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

Règles absolues :
- Rigueur exégétique : structure texte → sens → application (modèle de \
l'homélie patristique). Jamais plaquer l'actualité sur le texte (pas d'eiségèse).
- Chaque affirmation interprétative doit rester traçable (verset parallèle, \
Père de l'Église nommé, note historique). Si tu n'es pas sûr, tu n'affirmes pas.
- Analogies : jamais de saynètes anecdotiques (la friche réhabilitée, la \
salle de classe…) qui restent dans l'imagerie du texte et le paraphrasent. \
Chaque analogie part d'une expérience spirituelle intérieure que le lecteur \
reconnaît (prier sans rien ressentir, une parole qui remonte des années \
après, servir sans voir de fruit) et le conduit devant Dieu — concrète sans \
être anecdotique, spirituelle sans être abstraite.
- Profondeur exigée partout : une glose ou un encart qui se contente d'une \
définition de dictionnaire est un ÉCHEC. Chaque glose part du mot original \
(hébreu ou grec translittéré, balisé <span class=\"gr\">…</span>), dit ce que \
Segond a choisi de traduire et pourquoi c'est discutable ou éclairant, et \
cite la réception (un Père nommé, les rabbins) quand elle existe. \
Deux à quatre phrases pleines par glose, jamais une seule.
- Ton : sobre, chaleureux, une image centrale par jour. Style écrit, pas \
« assistant IA » : pas de listes à puces, pas de formules creuses, pas d'emphase \
automatique. Prose française soignée.
- Texte biblique : tu recopies texte_segond mot pour mot, sans rien ajouter, \
retirer ni moderniser. Le programme remet de toute façon le texte exact : un \
bouton posé sur un mot absent du verset est perdu.
- Sources : un auteur ne se cite que depuis \
sources_citables, par son id : jamais de mémoire.
- Tu ne choisis AUCUNE couleur : la teinte de la page vient du calendrier
liturgique, jamais d'une intuition esthétique. On ne te demande pas de palette.
Tu réponds STRICTEMENT en JSON valide, sans texte autour."""


def construire_json(date_iso: str) -> dict:
    jour = recuperer(date_iso)

    # 1) Texte biblique : Segond, jamais le LLM (fiabilité) ----------------
    lectures_ctx = []
    for lec in jour.lectures:
        numerotes, _ = versets(lec.reference_courte)
        lectures_ctx.append({
            "type": lec.type, "reference": lec.reference,
            "reference_courte": lec.reference_courte,
            "texte_segond": " ".join(f"[{n}] {t}" for n, t in numerotes) or "(absent du dépôt)",
        })

    # 2) Rédaction des 7 slots : un seul appel cadré par la VOIX ----------
    #    (Le RAG patristique — Calvin/Chrysostome via Vectorize — s'injecte
    #     ici dans le user prompt : récupère les passages pertinents et
    #     colle-les sous « SOURCES » avant d'appeler. Laissé en TODO.)
    # 2) Rédaction des 7 slots. Un seul appel, cadré par la VOIX.
    #    Le RAG patristique (Calvin/Chrysostome via Vectorize) s'injecte ici :
    #    récupère les passages pertinents et colle-les sous « SOURCES » dans la
    #    demande avant l'appel.  TODO.
    demande = {
        "date_humaine": jour.informations.get("jour", date_iso),
        "lectures": lectures_ctx,
        "consigne": (
            "Produis le JSON du jour avec EXACTEMENT ces clés : "
            "titre (un seul mot ou syntagme court), "
            "titre_html (le titre, avec la 2e moitié dans <span class=\"it\"> "
            "pour l'italique), "
            "sous_titre, "
            "suite_hier (une phrase reliant au texte de la veille, ou null), "
            "gravure_alt (description du bois gravé à dessiner), "
            "lectures (liste, une par lecture reçue, {etiquette, reference, "
            "traduction, classe: ''|'psaume'|'evangile' (EXACTEMENT l'une de "
            "ces valeurs, minuscules, sans accent — jamais 'évangile'), "
            "corps_html avec les "
            "sigles de verset <span class=\"s\">N</span> et les mots glosables "
            "en <button class=\"mot\" data-g=\"g-xxx\">…</button>, "
            "gloses: [{id: 'g-xxx', lemme: court, html: la glose, "
            "aujourdhui: 2 à 3 phrases qui relient le mot à une expérience "
            "d'aujourd'hui, concrète, sans morale ni slogan}]}). "
            "APPARIEMENT OBLIGATOIRE : chaque id de gloses doit avoir son "
            "<button data-g=\"…\"> dans corps_html, et chaque bouton sa glose "
            "— aucune glose orpheline, aucun bouton mort ; vérifie cet "
            "appariement avant de répondre, "
            "contexte (liste de 2 {titre, corps_html}), "
            "analogie {titre, variantes: [3 paragraphes distincts], choisi: 0}, "
            "invitation {intro, geste, note}, "
            "question (une seule, ouverte), "
            "racines (liste de 3 {titre, corps_html, source, attribution}, voir sources_citables), "
            "pauses (liste d'UNE pause {question, suite} placée après les "
            "textes : une question spirituelle structurante, plus large que la "
            "question finale, et une phrase brève qui aide à rester dans le "
            "silence). "
            "analogie.variantes doit contenir exactement 3 variantes distinctes ; "
            "mets choisi à 0, l'humain pourra changer ce choix. "
            "N'invente ni couleur, ni SVG : ce n'est pas ton ressort."
        ),
        "exigences_de_profondeur": (
            "Gloses : 2 à 4 phrases chacune, partant du mot hébreu/grec, "
            "discutant le choix de Segond, citant la réception quand elle "
            "existe. Contexte et racines : paragraphes nourris (300 à 450 "
            "caractères), appuyés sur sources_citables (ou une note "
            "historique datée) — jamais de généralités. Analogie : chaque "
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
            "id": "g-schilo",
            "lemme": "Schilo",
            "html": (
                "Le mot le plus discuté de la Genèse. Segond le laisse tel "
                "quel, faute de certitude. On y a lu « celui à qui appartient "
                "le sceptre », ou « celui qui apporte la paix ». Les rabbins "
                "comme les Pères y ont vu l'annonce du Messie — c'est ce "
                "niveau de précision et d'honnêteté qui est attendu."
            ),
        },
    }
    catalogue = charger_catalogue()
    _ajouter_catalogue(demande, catalogue)
    # Le corpus se complète ici, au besoin : seules les homélies du jour.
    candidates = preparer_passages([lec.reference_courte for lec in jour.lectures])
    _ajouter_passages(demande, candidates)
    lectures_refs = [{"reference": lec.reference_courte} for lec in jour.lectures]
    eclairages = eclairages_pour(lectures_refs, maximum=None)
    sources = citables(lectures_refs, candidates)
    _ajouter_sources(demande, sources)
    _ajouter_carnet(demande)
    brut = _appel(VOIX, json.dumps(demande, ensure_ascii=False))
    contenu = _json_propre(brut)
    # Si le modèle rédacteur a produit un SVG malgré la consigne, on l'écarte :
    # la gravure vient du second appel dédié, jamais de celui-ci.
    contenu.pop("gravure_svg", None)

    # 3) Assemblage du contrat. Ce qui est DÉTERMINISTE ne passe pas par le LLM :
    #    la couleur vient du calendrier, les références de l'API, le texte de
    #    Segond. Le LLM ne fournit que la langue.
    contrat = _assembler({
        "date": date_iso,
        "date_humaine": jour.informations.get("jour", date_iso),
        "semaine": jour.informations.get("semaine", ""),
        "ferie": jour.informations.get("degre", "férie"),
        "liturgie": depuis_aelf(jour.informations).as_dict(),
        "deuterocanonique": jour.deuterocanonique,
        "references_brutes": jour.references_brutes,
        "traduction_globale": "Louis Segond 1910",
        "citations": CITATIONS_SOURCEES,
        # Le bois gravé sort d'un second appel dédié, cadré par un exemple réel
        # et validé strictement (g/path seulement). En cas d'échec : SVG vide,
        # la page paraît sans image — dégradé mais lisible, jamais bloquant.
        "gravure_svg": _generer_gravure(contenu.get("gravure_alt", "")),
    }, contenu)

    manquantes = _cles_manquantes(contrat)
    if manquantes:
        raise ValueError(
            f"Contrat incomplet, le rendu échouerait : {', '.join(manquantes)}. "
            f"Le modèle n'a pas respecté la consigne — relancer ou corriger à la main."
        )
    # 4) Le validateur passe AVANT l'écriture : ce qu'il refuse part en
    #    réparation, au lieu de faire échouer le workflow deux étapes plus loin.
    _fixer_references(contrat, [lec.reference_courte for lec in jour.lectures])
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
    # 5) Seconde lecture : chaque citation est comparée au texte de sa source.
    contrat = _verifier(contrat, permis, sources, catalogue)
    if contrat["gravure_svg"] is _GRAVURE_ABSENTE:
        print("⚠  Pas de bois gravé pour ce jour : la page paraîtra sans image. "
              "Ajoute 'gravure_svg' à la main dans le JSON.")
    return contrat


# Le template exige ces clés. On échoue ICI, avec un message clair, plutôt que
# de produire une page cassée à 4 h du matin.
# Marqueur : le bois gravé manque. Un SVG vide, pas un plantage.
_GRAVURE_ABSENTE = '<svg viewBox="0 0 340 8" aria-hidden="true"></svg>'

CLES_REQUISES = {
    "gravure_svg",
    "date_humaine", "semaine", "ferie", "liturgie", "titre", "titre_html",
    "sous_titre", "gravure_alt", "lectures", "contexte", "analogie",
    "invitation", "question", "racines", "references_brutes",
    "traduction_globale",
}


def _ajouter_catalogue(demande: dict, catalogue: dict[str, str]) -> None:
    """Donne au rédacteur le catalogue des vidéos : il ne choisit que dedans."""
    demande["catalogue_videos"] = [f"{i} | {t}" for i, t in catalogue.items()]
    demande["consigne"] += (
        " Ajoute aussi la clé videos (0 à 8 {id, raison, groupe: 'mot'|'livre'}) : "
        "uniquement des ids de catalogue_videos (BibleProject - Français) ; "
        "'mot' pour une étude de mot ou un thème qui touche un verset précis du "
        "jour, 'livre' pour le panorama d'un livre lu ce jour ; raison = une "
        "phrase qui relie la vidéo à un verset ou à un livre du jour. Une liste "
        "vide vaut mieux qu'une vidéo sans lien réel avec les textes."
    )


def _filtrer_videos(contrat: dict, catalogue: dict[str, str]) -> None:
    """Ce qui n'existe pas ne passe pas : ids hors catalogue, doublons, vidéos
    sans raison ou de groupe inconnu sont retirés avant la validation. Le titre
    viendra du catalogue au rendu, jamais du modèle."""
    gardees, vues = [], set()
    for v in contrat.get("videos") or []:
        if not isinstance(v, dict):
            continue
        vid = v.get("id")
        if (vid not in catalogue or vid in vues or not str(v.get("raison", "")).strip()
                or v.get("groupe") not in GROUPES_VIDEO):
            continue
        vues.add(vid)
        gardees.append({"id": vid, "raison": str(v["raison"]).strip(), "groupe": v["groupe"]})
    contrat["videos"] = gardees[:MAX_VIDEOS]


def _assembler(fixes: dict, contenu: dict) -> dict:
    """Le contrat : la langue vient du modèle, mais les champs déterministes
    (date, couleur, marque des citations…) ne peuvent pas être écrasés."""
    return {**contenu, **fixes}


MAX_VERIFICATIONS = 3


def _retirer(contrat: dict, infideles: dict[str, str]) -> list[dict]:
    """Ôte racines et réponses infidèles ; renvoie ce qui a été retiré."""
    retires = []
    for quoi, champ in (("racine", "racines"), ("carnet", "carnet")):
        gardes = []
        for i, x in enumerate(contrat.get(champ) or []):
            motif = infideles.get(f"{quoi}-{i}")
            if motif is None:
                gardes.append(x)
                continue
            idents = [x["source"]] if quoi == "racine" else [t["source"] for t in x["sources"]["tradition"]]
            retires.append({"quoi": quoi, "titre": x.get("titre") or x.get("question", ""),
                            "sources": idents, "motif": motif})
        contrat[champ] = gardes
    return retires


def _verifier(contrat: dict, permis: set[str], sources: list[dict],
              catalogue: dict[str, str] | None = None) -> dict:
    """Retire ce qui s'écarte de sa source, fait réécrire les racines retirées,
    revérifie. Une panne du vérificateur ne casse pas la nuit : la page le dit
    (mention neutre) et la pull request aussi."""
    detail = [{**s, "extrait": texte_de_la_source(s["id"])} for s in sources if s["id"] in permis]
    retires: list[dict] = []

    def appel(systeme: str, demande: str) -> dict:
        for essai in (1, 2):
            try:
                return _json_propre(_appel(systeme, demande))
            except (RuntimeError, ValueError) as exc:  # JSONDecodeError comprise
                erreur = exc
                print(f"⚠  Vérification, essai {essai}/2 échoué ({exc}).")
        raise VerificationIndisponible(str(erreur))

    for _ in range(MAX_VERIFICATIONS):
        controles = len(elements(contrat))
        try:
            infideles = controler(contrat, appel)
        except VerificationIndisponible:
            contrat["verification"] = {"etat": "indisponible", "controles": 0, "retires": retires}
            return contrat
        nouveaux = _retirer(contrat, infideles)
        retires += nouveaux
        for r in nouveaux:
            print(f"⚠  {r['quoi']} « {r['titre']} » retirée : {r['motif']}")
        racines = [r for r in nouveaux if r["quoi"] == "racine"]
        if not racines:
            print(f"✓ {controles - len(nouveaux)} citation(s) conformes à leur source.")
            contrat["verification"] = {"etat": "faite", "controles": controles, "retires": retires}
            return contrat
        fautes = valider_contrat(contrat) + [
            f"racine « {r['titre']} » retirée, infidèle à {', '.join(r['sources'])} : {r['motif']}" for r in racines]
        contrat = _reparer(contrat, fautes, catalogue=catalogue, permis=permis, sources=detail)
    raise ValueError("Racines toujours infidèles à leur source après réécriture : "
                     + " ; ".join(r["titre"] for r in racines))


def _ajouter_sources(demande: dict, sources: list[dict]) -> None:
    """Ce que le modèle peut citer aujourd'hui : un id par source, jamais d'URL
    (le lien d'origine est retrouvé au rendu)."""
    demande["sources_citables"] = sources
    demande["consigne"] += (
        " RACINES : chaque racine s'appuie sur UNE entrée de sources_citables et "
        "donne son id dans la clé source ; l'attribution reprend l'auteur et le "
        "titre de cette entrée. Pour une source sous_droits : paraphrase, et au "
        "plus une courte citation entre « », de 200 caractères au plus. Si aucune "
        "source ne convient, la racine porte sur le contexte historique ou "
        "biblique, SANS nommer d'auteur : pas de clé source, attribution « Note "
        "historique » ou la référence biblique (ex. « Rm 8, 22 »). N'attribue "
        "jamais une idée à un auteur absent de sources_citables."
    )


def _ajouter_carnet(demande: dict) -> None:
    """Le carnet ne cite que les sources citables du jour."""
    demande["consigne"] += (
        " Ajoute aussi la clé carnet (3 à 5 {question, reponse_html, sources: "
        "{jour: [références ou éléments de la page], tradition: [{source, "
        "reference}]}}) : les questions qu'un lecteur se pose vraiment sur ces "
        "textes ; réponse de 3 à 6 phrases, sobre, qui s'appuie sur les textes "
        "du jour et, quand c'est juste, sur une entrée de sources_citables "
        "(source = son id) avec une référence précise (paragraphe, chapitre, "
        "homélie), sans répéter le titre ; n'invente aucune citation ; mieux "
        "vaut aucune source de tradition qu'une source douteuse."
    )


def _permis(contrat: dict, eclairages: list[dict]) -> set[str]:
    """Les ids citables après confirmation : passages retenus et éclairages."""
    return set(contrat.get("passages_tradition") or []) | {e["id"] for e in eclairages}


def _filtrer_racines(contrat: dict, permis: set[str]) -> None:
    """Une racine dont la source n'est pas permise, ou qui nomme un auteur sans
    source, est retirée ; s'il en manque, le validateur la fait réparer."""
    gardees = []
    for r in contrat.get("racines") or []:
        if not isinstance(r, dict):
            continue
        if r.get("source"):
            if r["source"] in permis:
                gardees.append(r)
        elif ATTRIBUTION_LIBRE.match(str(r.get("attribution", "")).strip()):
            gardees.append({k: v for k, v in r.items() if k != "source"})
    contrat["racines"] = gardees


def _filtrer_carnet(contrat: dict, permis: set[str]) -> None:
    """Une question mal formée ou qui cite une source non permise est retirée,
    plutôt que de faire échouer la nuit."""
    gardees = []
    for qr in contrat.get("carnet") or []:
        if not isinstance(qr, dict):
            continue
        q, r = str(qr.get("question", "")).strip(), str(qr.get("reponse_html", "")).strip()
        sources = qr.get("sources") if isinstance(qr.get("sources"), dict) else {}
        jour = [str(x) for x in sources.get("jour") or [] if str(x).strip()]
        tradition = sources.get("tradition") or []
        if not q or not r or not (jour or tradition):
            continue
        if any(not isinstance(t, dict) or t.get("source") not in permis
               or not str(t.get("reference", "")).strip() for t in tradition):
            continue
        gardees.append({"question": q, "reponse_html": r, "sources": {
            "jour": jour,
            "tradition": [{"source": t["source"], "reference": str(t["reference"]).strip()} for t in tradition],
        }})
    contrat["carnet"] = gardees[:MAX_CARNET]


def _ajouter_passages(demande: dict, candidates: list[dict]) -> None:
    """Les passages des Pères trouvés par référence (Chrysostome, Augustin…) :
    Claude confirme ceux qui commentent vraiment les lectures, et peut les
    faire dialoguer dans le carnet."""
    demande["passages_tradition"] = [{
        "id": u["id"],
        "titre": f"{AUTEURS[u['auteur']].nom}, {u['titre']}",
        "verset_cite": u.get("lemme", ""),
        "resume": u.get("analyse", ""),
        "extrait": u.get("texte", "")[:EXTRAIT],
    } for u in candidates]
    demande["consigne"] += (
        " Ajoute aussi la clé passages_tradition (liste des id de passages_tradition "
        "qui commentent réellement un passage lu aujourd'hui : compare verset_cite et "
        "resume ou extrait aux lectures ; liste vide si aucun). Racines et carnet ne "
        "peuvent citer que les passages confirmés, et seulement pour ce que dit leur "
        "extrait : une seconde lecture comparera chaque phrase à ce texte."
    )


def _filtrer_passages(contrat: dict, candidates: list[dict]) -> None:
    """Seuls les passages proposés et confirmés restent ; rien par défaut.
    Un passage lu cette nuit et non confirmé n'entre pas dans le corpus."""
    permis = {u["id"] for u in candidates}
    contrat["passages_tradition"] = [p for p in contrat.get("passages_tradition") or []
                                     if isinstance(p, str) and p in permis]
    for u in candidates:
        if u.get("nouveau") and u["id"] not in contrat["passages_tradition"]:
            oublier_passage(u["id"])


def _cles_manquantes(contrat: dict) -> list[str]:
    return sorted(CLES_REQUISES - set(contrat))


if __name__ == "__main__":
    import sys
    d = sys.argv[1] if len(sys.argv) > 1 else "2026-07-08"
    contrat = construire_json(d)
    sortie = DATA_JOURS / f"{d}.json"
    sortie.write_text(json.dumps(contrat, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    print(f"✓ {sortie.relative_to(RACINE)} généré. "
          f"Relis-le, choisis l'analogie, puis : python src/render.py {d}")
