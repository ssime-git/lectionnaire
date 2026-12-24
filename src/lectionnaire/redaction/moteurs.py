"""Appels aux modèles : Claude Code (abonnement) ou Workers AI."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from typing import Any

import requests

# Moteur optionnel (MOTEUR=workers-ai). Kimi K2.6 exige désormais un moyen de
# paiement Cloudflare : sur l'offre gratuite l'appel répond 403. Le moteur par
# défaut est Claude (voir Makefile) ; le quota Workers AI sert au carnet.
MODELE_REDACTION = "@cf/moonshotai/kimi-k2.6"


WORKERS_AI_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"


# Moteur de secours : Claude Code en mode headless, couvert par l'abonnement
# Claude Pro (voie officiellement supportée : `claude setup-token` +
# CLAUDE_CODE_OAUTH_TOKEN). Sélection par LECTIONNAIRE_MOTEUR=claude.
# Opus écrit le premier jet, un seul appel par page ; Sonnet, plus économe en
# limites d'abonnement, fait le reste (gravure, vérification, réécriture, choix).
MODELE_REDACTEUR = "claude-opus-5-6"
MODELE_CLAUDE = "claude-sonnet-5-6"


def _appel(systeme: str, user: str, max_tokens: int = 12000, modele: str = MODELE_CLAUDE) -> str:
    """Route l'appel vers le moteur choisi et retourne le texte du modèle."""
    if os.environ.get("LECTIONNAIRE_MOTEUR") == "claude":
        return _appel_claude(systeme, user, modele)
    return _appel_workers_ai(systeme, user, max_tokens)


# Une sortie en erreur sans message, ou vide, est passagère (nuit du 19 décembre
# 2026 : code 1 en 9 secondes, page perdue). On relance après une attente.
# Le délai de 15 minutes, lui, n'est pas relancé : ce serait une heure perdue.
ATTENTES_CLAUDE = (30, 120)


def _appel_claude(systeme: str, user: str, modele: str = MODELE_CLAUDE) -> str:
    """Appelle Claude Code en mode headless (`claude -p`), sans outils :
    le prompt entre par stdin, le JSON ressort par stdout."""
    for attente in ATTENTES_CLAUDE:
        try:
            return _un_appel_claude(systeme, user, modele)
        except _EchecPassager as exc:
            print(f"⚠  {exc} Nouvel essai dans {attente} s.")
            time.sleep(attente)
    return _un_appel_claude(systeme, user, modele)


class _EchecPassager(RuntimeError):
    """Claude Code a répondu en erreur ou à vide : un nouvel essai a ses chances."""


def _un_appel_claude(systeme: str, user: str, modele: str = MODELE_CLAUDE) -> str:
    cmd = [
        "claude", "-p",
        "--model", modele,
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
        raise _EchecPassager(
            f"Échec de Claude Code (code {r.returncode}) : {(r.stderr.strip() or r.stdout.strip())[:400]}"
        )
    if not r.stdout.strip():
        raise _EchecPassager("Claude Code n'a renvoyé aucun texte.")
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
