"""Compose la demande faite au modèle et trie ce qu'il rend."""

from __future__ import annotations

import re

from lectionnaire.bible.ecriture import versets
from lectionnaire.controle.dossier import references_citees, texte_de_la_source
from lectionnaire.controle.valider import GROUPES_VIDEO, MAX_CARNET, MAX_VIDEOS
from lectionnaire.tradition.corpus import AUTEURS
from lectionnaire.tradition.corpus import oublier as oublier_passage
from lectionnaire.tradition.sources import ATTRIBUTION_LIBRE, resoudre
from lectionnaire.videos import raison_video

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
        " Ajoute aussi la clé videos (0 à 8 {id, lecture, groupe: 'mot'|'livre'}) : "
        "uniquement des ids de catalogue_videos (BibleProject - Français) ; "
        "'mot' pour une étude de mot ou un thème qui touche un verset précis du "
        "jour, 'livre' pour le panorama d'un livre lu ce jour ; lecture = la "
        "référence EXACTE de la lecture du jour que la vidéo éclaire, recopiée de "
        "lectures. N'écris aucune raison : le programme la compose avec le titre "
        "de la vidéo. Une liste vide vaut mieux qu'une vidéo sans lien réel avec "
        "les textes."
    )


def _filtrer_videos(contrat: dict, catalogue: dict[str, str]) -> None:
    """Ce qui n'existe pas ne passe pas : ids hors catalogue, doublons, vidéos
    dont la lecture n'est pas une lecture du jour ou de groupe inconnu sont
    retirés avant la validation. Le modèle ne choisit que la vidéo et la lecture :
    la raison est recomposée ici (celle qu'il aurait écrite est ignorée) et le
    titre vient du catalogue, jamais de lui."""
    lectures = {str(lec.get("reference", "")).strip() for lec in contrat.get("lectures") or []
                if isinstance(lec, dict)}
    gardees, vues = [], set()
    for v in contrat.get("videos") or []:
        if not isinstance(v, dict):
            continue
        vid, lecture = v.get("id"), str(v.get("lecture", "")).strip()
        if (vid not in catalogue or vid in vues or lecture not in lectures
                or v.get("groupe") not in GROUPES_VIDEO):
            continue
        vues.add(vid)
        gardees.append({"id": vid, "lecture": lecture, "raison": raison_video(lecture, catalogue[vid]),
                        "groupe": v["groupe"]})
    contrat["videos"] = gardees[:MAX_VIDEOS]


def _assembler(fixes: dict, contenu: dict) -> dict:
    """Le contrat : la langue vient du modèle, mais les champs déterministes
    (date, couleur, marque des citations…) ne peuvent pas être écrasés."""
    return {**contenu, **fixes}


def _ajouter_sources(demande: dict, sources: list[dict]) -> None:
    """Ce que le modèle peut citer aujourd'hui : un id par source, jamais d'URL
    (le lien d'origine est retrouvé au rendu)."""
    demande["sources_citables"] = sources
    demande["consigne"] += (
        " RACINES : chaque racine s'appuie sur UNE entrée de sources_citables et "
        "donne son id dans la clé source ; l'attribution reprend l'auteur et le "
        "titre de cette entrée. Pour une source sous_droits, l'extrait est "
        "notre résumé, pas les mots de l'auteur : paraphrase sans guillemets, et ne "
        "cite que ce que l'extrait met déjà entre « », 200 caractères au plus. Tu ne dis "
        "que ce que dit son extrait. Si aucune source ne convient, la racine "
        "rapproche la lecture d'un autre verset, SANS nommer d'auteur : pas de clé "
        "source, attribution = la référence (ex. « Rm 8, 22 »). Une seule racine "
        "solide vaut mieux que trois dont deux sont remplies de mémoire."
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
        "homélie) lue dans son extrait, sinon une chaîne vide ; n'invente aucune citation ; mieux "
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
        elif ATTRIBUTION_LIBRE.match(a := str(r.get("attribution", "")).strip()) and versets(a)[0]:
            gardees.append({k: v for k, v in r.items() if k != "source"})
    contrat["racines"] = gardees


def _reperage(t: dict) -> str:
    """Le repère donné par le modèle (« § 3 »), si ses chiffres sont dans la
    source ; sinon rien : le lien et le titre suffisent."""
    repere = str(t.get("reference") or "").strip()
    source = f"{(resoudre(t['source']) or {}).get('titre', '')} {texte_de_la_source(t['source'])}"
    chiffres = re.findall(r"\d+", repere)
    return repere if chiffres and all(re.search(rf"\b{c}\b", source) for c in chiffres) else ""


def _filtrer_carnet(contrat: dict, permis: set[str]) -> None:
    """Une question mal formée ou qui cite une source non permise est retirée,
    plutôt que de faire échouer la nuit."""
    gardees = []
    for qr in contrat.get("carnet") or []:
        if not isinstance(qr, dict):
            continue
        q, r = str(qr.get("question", "")).strip(), str(qr.get("reponse_html", "")).strip()
        sources = qr.get("sources") if isinstance(qr.get("sources"), dict) else {}
        jour = [str(x) for x in sources.get("jour") or [] if str(x).strip()
                and all(versets(r)[0] for r in references_citees(str(x)))]
        tradition = sources.get("tradition") or []
        if not q or not r or not (jour or tradition):
            continue
        if any(not isinstance(t, dict) or t.get("source") not in permis for t in tradition):
            continue
        gardees.append({"question": q, "reponse_html": r, "sources": {
            "jour": jour,
            "tradition": [{"source": t["source"], "reference": _reperage(t)} for t in tradition],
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
    } for u in candidates]
    demande["consigne"] += (
        " Ajoute aussi la clé passages_tradition (liste des id de passages_tradition "
        "qui commentent réellement un passage lu aujourd'hui : compare verset_cite et "
        "resume aux lectures, l'extrait est dans sources_citables ; liste vide si aucun). Racines et carnet ne "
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
