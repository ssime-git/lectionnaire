"""
render.py — JSON du jour + template Jinja2 → page HTML statique.

C'est le cœur de l'étape 1 : il ne dépend d'AUCUN LLM.
Tu écris (ou génères) un JSON dans data/jours/AAAA-MM-JJ.json, tu lances :

    python -m lectionnaire.rendu.render 2026-07-08

et tu obtiens docs/2026-07-08.html + la mise à jour de docs/index.html.

Tant que ce script produit une page parfaite sur plusieurs jours écrits à la
main, le template est validé. Ensuite seulement on branche generate.py.
"""

from __future__ import annotations

import html as html_lib
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from lectionnaire.chemins import JOURS, RACINE
from lectionnaire.controle.valider import charger_oeuvres
from lectionnaire.rendu.art import oeuvre
from lectionnaire.tradition.corpus import AUTEURS, MAX_PAR_AUTEUR, charger_passages, passages_pour
from lectionnaire.tradition.sources import ATTRIBUTION_LIBRE, eclairages_pour, est_sourcee, resoudre
from lectionnaire.videos import CHAINE, charger_catalogue, telecharger_vignette

TEMPLATE_DIR = RACINE / "template"
DOCS = RACINE / "docs"
METEO = RACINE / "data" / "meteo.json"


# La date affichée se compose ici, en français et sans locale système :
# le `date_humaine` d'AELF est parfois tronqué (« mardi » tout court), ce qui
# laissait le lecteur deviner de quel jour parlait la page.
JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
           "août", "septembre", "octobre", "novembre", "décembre"]


def _date_complete(jour_iso: str) -> str:
    try:
        d = datetime.strptime(jour_iso, "%Y-%m-%d").date()
    except ValueError:
        return jour_iso
    return f"{JOURS_FR[d.weekday()]} {d.day} {MOIS_FR[d.month - 1]} {d.year}"


def charger_jour(jour: str) -> dict:
    chemin = JOURS / f"{jour}.json"
    if not chemin.exists():
        raise FileNotFoundError(
            f"Pas de JSON pour {jour} ({chemin}). "
            f"Écris-le à la main (étape 1) ou lance generate.py (étape 2)."
        )
    donnees = json.loads(chemin.read_text(encoding="utf-8"))
    donnees["date_complete"] = _date_complete(donnees.get("date", jour))
    _resoudre_analogie(donnees)
    _valider(donnees, chemin)
    _preparer_videos(donnees, charger_catalogue(), DOCS / "vignettes")
    donnees.setdefault("carnet", [])
    donnees["oeuvres"] = charger_oeuvres()
    donnees["meteo"] = json.loads(METEO.read_text()) if METEO.exists() else {}
    donnees["eclairages"] = _eclairages(donnees)
    donnees["peres"] = _tradition(donnees)  # sources du fil du jour
    resoudre_sources(donnees)
    _preparer_lecture(donnees)
    donnees["oeuvre_du_jour"] = oeuvre(donnees.get("date", jour))
    donnees["pauses"] = [p for p in donnees.get("pauses") or [] if p.get("question")][:1]
    return donnees


# Une lecture mise en forme à la main (généalogie, lettrine, refrain) reste
# entière : la découper casserait ses balises.
_MISE_EN_FORME = re.compile(r'<(?:ul|li|br|div|h\d)\b|class="(?:init|section|chaine)')
_ECRITURE_ORIGINALE = re.compile(r"[\u0370-\u03ff\u0590-\u05ff\u1f00-\u1fff]")


def versets(corps_html: str) -> list[str]:
    """Le texte verset par verset, ou une liste vide s'il ne se découpe pas."""
    if _MISE_EN_FORME.search(corps_html):
        return []
    sans_p = re.sub(r"</?p\b[^>]*>", " ", corps_html)
    morceaux = [m.strip() for m in re.split(r'(?=<span class="s">)', sans_p) if m.strip()]
    entiers = all(m.count(f"<{b}") == m.count(f"</{b}>") for m in morceaux for b in ("span", "button", "em"))
    return morceaux if len(morceaux) > 1 and entiers else []


def mot_original(glose: dict) -> str:
    """Le mot hébreu ou grec de la glose ; à défaut, sa transcription."""
    formes = [_texte(x) for x in re.findall(r'<span class="gr">(.*?)</span>', glose.get("html", ""))]
    courtes = [x for x in formes if x and len(x) <= 24]
    return (next((x for x in courtes if _ECRITURE_ORIGINALE.search(x)), "") or (courtes[0] if courtes else "")
            or glose.get("lemme") or glose["id"])


def _preparer_lecture(d: dict) -> None:
    """Versets, nom court d'onglet, mots d'origine, et le mot de l'ouverture :
    pris dans la dernière lecture (l'évangile) si elle en porte un."""
    for lec in d["lectures"]:
        lec["versets"] = versets(lec["corps_html"])
        nom = lec.get("etiquette", "")
        lec["onglet"] = nom if len(nom) <= 18 else "Évangile" if lec.get("classe") == "evangile" else lec["reference"]
        for g in lec.get("gloses", []):
            g["original"] = mot_original(g)
    mots = [(g, lec) for lec in reversed(d["lectures"]) for g in reversed(lec.get("gloses", []))]
    choisi = next((m for m in mots if _ECRITURE_ORIGINALE.search(m[0]["original"])), mots[0] if mots else None)
    d["mot_du_jour"] = dict(choisi[0], reference=choisi[1]["reference"]) if choisi else None


def _preparer_videos(d: dict, catalogue: dict[str, str], dossier: Path) -> None:
    """Complète les vidéos choisies : titre du catalogue (jamais celui du
    modèle), vignette locale, études de mots avant panoramas de livres."""
    preparees = []
    for groupe in ("mot", "livre"):
        for v in d.get("videos") or []:
            if v.get("groupe") != groupe:
                continue
            fichier = telecharger_vignette(v["id"], dossier)
            preparees.append({
                "id": v["id"],
                "titre": catalogue.get(v["id"], v["id"]),
                "raison": v.get("raison", ""),
                "groupe": groupe,
                "vignette": f"vignettes/{fichier.name}" if fichier else None,
            })
    d["videos"] = preparees
    d["chaine"] = CHAINE


def _resoudre_analogie(d: dict) -> None:
    """Le JSON de travail porte plusieurs variantes d'analogie (le choix
    éditorial). La page n'en rend qu'UNE. On résout ici :
    analogie.variantes + analogie.choisi → analogie.paragraphes (rendu).

    Rétrocompatible : si 'paragraphes' existe déjà sans 'variantes', on ne
    touche à rien."""
    a = d.get("analogie") or {}
    variantes = a.get("variantes")
    if not variantes:
        return
    i = a.get("choisi", 0)
    if not isinstance(i, int) or not (0 <= i < len(variantes)):
        raise ValueError(
            f"analogie.choisi = {i!r} hors de [0, {len(variantes) - 1}]. "
            f"Indiquer quelle variante publier."
        )
    a["paragraphes"] = [variantes[i]]


# Le template exige ces clés. Mieux vaut échouer ici, avec un message clair,
# que rendre une page où la couleur liturgique ou les racines manquent.
CLES_REQUISES = {
    "date_humaine", "semaine", "ferie", "liturgie", "titre", "titre_html",
    "sous_titre", "gravure_alt", "gravure_svg", "lectures", "contexte",
    "analogie", "invitation", "question", "racines", "references_brutes",
    "traduction_globale",
}


def _valider(d: dict, chemin: Path) -> None:
    manquantes = sorted(CLES_REQUISES - set(d))
    if manquantes:
        raise ValueError(
            f"{chemin.name} : contrat incomplet, clés manquantes → "
            f"{', '.join(manquantes)}"
        )
    lit = d.get("liturgie") or {}
    if not {"nom", "hex", "hex_sombre"} <= set(lit):
        raise ValueError(
            f"{chemin.name} : 'liturgie' doit porter nom, hex et hex_sombre "
            f"(le mode sombre casserait sans hex_sombre). Utilise "
            f"src/liturgie.py : depuis_cle('vert').as_dict()"
        )
    for i, lec in enumerate(d.get("lectures", [])):
        for g in lec.get("gloses", []):
            if f'data-g="{g["id"]}"' not in lec.get("corps_html", ""):
                raise ValueError(
                    f"{chemin.name} : lecture {i}, la glose '{g['id']}' n'a "
                    f"aucun bouton correspondant dans corps_html."
                )


def _texte(fragment: str) -> str:
    """HTML → texte brut, espaces normalisés."""
    blocs = re.sub(r"</(p|div|li|h\d)>|<br\s*/?>", " ", fragment or "")
    sans = re.sub(r"<[^>]+>", "", blocs)  # balises en ligne : aucun espace ajouté
    return re.sub(r"\s+", " ", html_lib.unescape(sans)).strip()


MAX_TRADITION = 5


def _tradition(d: dict) -> list[dict]:
    """Les passages des Pères qui commentent les lectures du jour — plusieurs
    auteurs peuvent se croiser —, recopiés tels quels avec leur source : le
    carnet libre ne cite que cela. Aucun accès réseau ici (le corpus se
    complète la nuit). Si le brouillon a confirmé ses passages
    (« passages_tradition »), eux seuls font foi."""
    confirmes = d.get("passages_tradition")
    extraits: list[dict] = []
    for cle, auteur in AUTEURS.items():
        stock, pris = charger_passages(cle), 0
        # L'évangile d'abord (dernière lecture), puis on remonte ; un passage
        # par lecture et par auteur, le plus proche du texte.
        for lec in reversed(d.get("lectures", [])):
            for u in passages_pour(lec.get("reference", ""), stock)[:1]:
                if pris >= MAX_PAR_AUTEUR or len(extraits) >= MAX_TRADITION \
                        or any(e["id"] == u["id"] for e in extraits):
                    continue
                if confirmes is not None and u["id"] not in confirmes:
                    continue
                texte = u.get("texte", "")
                pris += 1
                extraits.append({
                    "id": u["id"],
                    "titre": f"{auteur.nom}, {u['titre']}",
                    "lecture": lec.get("reference", ""),
                    "analyse": u.get("analyse", ""),
                    "extrait": texte[:1500],
                    "url": u.get("source_url", ""),
                    "credit": auteur.credit,
                })
    return extraits


def contexte_du_jour(d: dict) -> dict:
    """Ce que le carnet libre sait du jour : le contenu de la page, en texte.
    Publié en statique, lu côté serveur — jamais envoyé par le navigateur."""
    return {
        "date": d.get("date", ""),
        "titre": d.get("titre", ""),
        "references": d.get("references_brutes", ""),
        "lectures": [{"etiquette": l.get("etiquette", ""), "reference": l.get("reference", ""),
                      "texte": _texte(l.get("corps_html", ""))} for l in d.get("lectures", [])],
        "gloses": [{"lemme": g.get("lemme", ""), "texte": _texte(g.get("html", ""))}
                   for l in d.get("lectures", []) for g in l.get("gloses", [])],
        "contexte": [{"titre": c.get("titre", ""), "texte": _texte(c.get("corps_html", ""))}
                     for c in d.get("contexte", [])],
        "carnet": [{"question": q.get("question", ""), "reponse": _texte(q.get("reponse_html", ""))}
                   for q in d.get("carnet") or []],
        "tradition": _tradition(d),
    }


def resoudre_sources(d: dict) -> None:
    """Chaque racine et chaque source du carnet reçoit son lien d'origine
    (`lien`), lu dans le corpus ou les éclairages — jamais dans le JSON du
    jour. `sources_verifiees` : toute attribution de la page est liée ou libre
    (note historique, référence biblique)."""
    verifiees = bool(d.get("racines"))
    for r in d.get("racines") or []:
        r["lien"] = resoudre(r.get("source"))
        if not r["lien"] and not ATTRIBUTION_LIBRE.match(str(r.get("attribution", "")).strip()):
            verifiees = False
    for qr in d.get("carnet") or []:
        for t in (qr.get("sources") or {}).get("tradition") or []:
            t["lien"] = resoudre(t.get("source"))
            if not t["lien"]:
                verifiees = False
    # Pages sourcées : un lien ne suffit pas, il faut que la seconde lecture
    # ait comparé les citations à leur source (verifier.py).
    if est_sourcee(d) and (d.get("verification") or {}).get("etat") != "faite":
        verifiees = False
    d["sources_verifiees"] = verifiees


def _eclairages(d: dict) -> list[dict]:
    """Les voix d'aujourd'hui ancrées sur les lectures (voir sources.py),
    sans celles que les lectures de la veille appelaient déjà."""
    hier = eclairages_pour([{"reference": r} for r in d.get("veille") or []])
    return eclairages_pour(d.get("lectures", []), sauf={e["id"] for e in hier})


def _environnement() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        # autoescape désactivé : le contenu porte du HTML volontaire (| safe).
        # C'est acceptable car la source est TON JSON, pas une entrée externe.
        # Si un jour le contenu vient d'ailleurs, réactive-le et assainis.
        autoescape=select_autoescape(enabled_extensions=(), default=False),
        trim_blocks=True,
        lstrip_blocks=True,
        # Le template est truffé de CSS : `{#carte{...}}` fait croire à Jinja
        # qu'un commentaire {# ... #} commence. On déplace les délimiteurs de
        # commentaire vers des tokens absents du CSS. (Variables {{ }} et blocs
        # {% %} ne collisionnent pas avec du CSS valide.)
        comment_start_string="{##",
        comment_end_string="##}",
    )


def rendre_html(donnees: dict) -> str:
    """Rend la page d'un jour déjà chargé, sans rien écrire."""
    return _environnement().get_template("jour.html.j2").render(**donnees)


def rendre(jour: str) -> Path:
    donnees = charger_jour(jour)
    html = rendre_html(donnees)
    (DOCS / "contexte").mkdir(parents=True, exist_ok=True)
    (DOCS / "contexte" / f"{jour}.json").write_text(
        json.dumps(contexte_du_jour(donnees), ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")

    DOCS.mkdir(exist_ok=True)
    sortie = DOCS / f"{jour}.html"
    sortie.write_text(html, encoding="utf-8")
    print(f"✓ {sortie.relative_to(RACINE)}  ({len(html) // 1024} Ko)")

    reconstruire_index()
    return sortie


def _fiche(jour: str) -> dict:
    """Ce que l'accueil montre d'un jour : titre, références, œuvre."""
    d = json.loads((JOURS / f"{jour}.json").read_text(encoding="utf-8")) if (JOURS / f"{jour}.json").exists() else {}
    complete = _date_complete(jour)
    return {
        "jour": jour,
        "date": complete,
        "court": complete.rsplit(" ", 1)[0],
        "mois": " ".join(complete.split(" ")[2:]),
        "titre": d.get("titre", ""),
        "sous_titre": d.get("sous_titre", ""),
        "semaine": d.get("semaine", ""),
        "references": " · ".join(lec.get("reference", "") for lec in d.get("lectures", [])),
        "fond": oeuvre(jour)["fond"],
    }


def reconstruire_index() -> None:
    """Reconstruit docs/index.html (le jour, puis l'archive par mois), la liste
    des jours et l'image de chaque jour. Gratuit : tout est un fichier figé."""
    jours = sorted((p.stem for p in DOCS.glob("20*.html")), reverse=True)
    (DOCS / "oeuvres").mkdir(exist_ok=True)
    for j in jours:
        image, svg = DOCS / "oeuvres" / f"{j}.svg", oeuvre(j)["svg"]
        if not image.exists() or image.read_text(encoding="utf-8") != svg:
            image.write_text(svg, encoding="utf-8")
    fiches = [_fiche(j) for j in jours]
    mois: dict[str, list[dict]] = {}
    for f in fiches:
        mois.setdefault(f["mois"], []).append(f)
    (DOCS / "index.html").write_text(
        _environnement().get_template("pages/accueil.html.j2").render(page="accueil", fiches=fiches, mois=mois),
        encoding="utf-8")
    # Liste des jours publiés : le fil du jour y trouve la veille et le
    # lendemain sans re-rendre les pages voisines à chaque publication.
    (DOCS / "jours.json").write_text(json.dumps(sorted(jours)), encoding="utf-8")
    print(f"✓ docs/index.html  ({len(jours)} jour·s)")


# Le guide montre un vrai mot, pris dans une page relue.
EXEMPLE_DU_GUIDE = ("2026-12-07", "g-midbar")
# Les pages fixes ont chacune leur image : une date de la rotation.
PAGES_FIXES = {"guide": "2026-12-12", "calendrier": "2026-12-09", "approche": "2026-12-10"}


def rendre_pages() -> None:
    """Guide, année liturgique, approche : template/pages/*.html.j2 → docs/."""
    jour, mot = EXEMPLE_DU_GUIDE
    lectures = json.loads((JOURS / f"{jour}.json").read_text(encoding="utf-8"))["lectures"]
    lec, glose = next((lec, g) for lec in lectures for g in lec["gloses"] if g["id"] == mot)
    exemple = dict(glose, original=mot_original(glose), reference=lec["reference"],
                   verset=next(v for v in versets(lec["corps_html"]) if f'data-g="{mot}"' in v))
    for nom, date_image in PAGES_FIXES.items():
        (DOCS / f"{nom}.html").write_text(
            _environnement().get_template(f"pages/{nom}.html.j2").render(
                page=nom, image=oeuvre(date_image), exemple=exemple),
            encoding="utf-8")
        print(f"✓ docs/{nom}.html")


if __name__ == "__main__":
    if sys.argv[1:] == ["pages"]:
        rendre_pages()
    else:
        rendre(sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat())
