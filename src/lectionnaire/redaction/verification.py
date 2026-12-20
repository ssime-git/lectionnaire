"""
verification.py — la boucle suivie par chaque génération et chaque retouche.

    contrôles → seconde lecture → réécriture des blocs refusés → contrôles…

Un bloc toujours refusé au dernier tour est retiré. S'il est indispensable, ou
si le vérificateur ne répond pas, tout s'arrête : une page non vérifiée n'est
jamais écrite.

    python -m lectionnaire.redaction.verification AAAA-MM-JJ [--reecrire]
"""

from __future__ import annotations

import json
import sys

from lectionnaire.chemins import JOURS
from lectionnaire.controle.blocs import Bloc, blocs, empreinte
from lectionnaire.controle.dossier import Dossier, depuis_contrat
from lectionnaire.controle.verifier import Appel, VerificationIndisponible, controler
from lectionnaire.redaction.moteurs import _appel, _json_propre
from lectionnaire.tradition.sources import est_stricte

TOURS = 3
# Une réponse illisible (JSON cassé) se redemande, deux fois au plus. Une panne
# de Claude, elle, est déjà relancée par moteurs.py : pas de seconde couche.
RELECTURES_JSON = 2

REECRIVAIN = """Tu corriges des blocs d'une page d'étude biblique, refusés parce \
qu'ils affirment des choses sans preuve. Pour chaque bloc tu reçois ses textes, \
les motifs du refus et les preuves recevables. Récris-le en n'affirmant QUE ce \
que disent les lectures du jour, les versets voisins et ces preuves : supprime ce qui est refusé, \
n'ajoute aucun fait, aucun auteur, aucune date, aucune tradition de mémoire. \
Plus court vaut mieux qu'inventé. Garde la voix (français soigné, sobre, deux à \
quatre phrases), les balises HTML, et mets tout mot hébreu ou grec dans <span \
class="gr">…</span>, recopié des preuves. Traduis le lexique anglais, sans \
citer l'anglais ni le numéro Strong. Une citation entre « » est recopiée \
mot pour mot, ancienne orthographe comprise ; dans le doute, paraphrase sans \
guillemets. Si les preuves ne permettent rien de solide, demande le retrait.
Réponds STRICTEMENT en JSON, sans texte autour : {"blocs": [{"cle": "…", \
"textes": {mêmes champs que reçus}}, {"cle": "…", "retirer": true}]}. Pour une \
glose dont le mot original est faux, ajoute "mots": ["H0000"], pris dans \
mots_de_la_lecture."""


class PageRefusee(ValueError):
    """La page contient des affirmations sans preuve qu'on n'a pas pu ôter."""


def appel_json(systeme: str, demande: str) -> dict:
    for essai in range(1, RELECTURES_JSON + 2):
        try:
            brut = _appel(systeme, demande)
        except RuntimeError as exc:
            raise VerificationIndisponible(str(exc)) from exc
        try:
            return _json_propre(brut)
        except ValueError as exc:  # JSONDecodeError comprise
            print(f"⚠  Vérification : réponse illisible ({exc}), essai {essai}/{RELECTURES_JSON + 1}.")
    raise VerificationIndisponible("réponse du vérificateur illisible")


def _signature(b: Bloc) -> str:
    return json.dumps([b.quoi, b.lecture, b.textes, b.mots, b.sources], ensure_ascii=False)


def _reecrire(refuses: list[Bloc], refus: dict[str, list[str]], dossier: Dossier, appel: Appel) -> list[Bloc]:
    """Fait récrire les blocs refusés ; rend ceux dont le modèle demande le retrait."""
    charge = []
    for b in refuses:
        bloc = {"cle": b.cle, "textes": b.textes, "motifs": refus[b.cle], "preuves": dossier.pour_bloc(b)}
        if b.cle.startswith("glose-"):
            bloc["mots_de_la_lecture"] = [f"{m['strong']} | {m['mot']} | {m['translitteration']} | {m['sens']}"
                                          for m in dossier.mots.get(b.lecture, [])]
        charge.append(bloc)
    reponse = appel(REECRIVAIN, json.dumps({"lectures_du_jour": dossier.lectures, "versets_voisins": dossier.alentours,
                                          "blocs": charge}, ensure_ascii=False))
    recus = reponse.get("blocs") if isinstance(reponse, dict) else None
    par_cle = {r.get("cle"): r for r in recus if isinstance(r, dict)} if isinstance(recus, list) else {}
    a_retirer = []
    for b in refuses:
        r = par_cle.get(b.cle, {})
        if r.get("retirer") is True:
            a_retirer.append(b)
            continue
        b.ecrire(r.get("textes"))
        if b.cle.startswith("glose-") and isinstance(r.get("mots"), list):
            b.cible["mots"] = [str(m) for m in r["mots"]]
    return a_retirer


def derouler(contrat: dict, appel: Appel = appel_json, reecrire: bool = True,
             dossier: Dossier | None = None) -> dict:
    """Vérifie toute la page, sur place. Sans `reecrire` (texte retouché par un
    humain), rien n'est modifié : un refus lève PageRefusee avec la liste."""
    dossier = dossier or depuis_contrat(contrat)
    valides: dict[str, list[dict]] = {}   # bloc accepté → ses preuves
    reecrits: dict[str, None] = {}
    retires: list[dict] = []

    def retirer(b: Bloc, motifs: list[str]) -> None:
        if b.retirer is None:
            raise PageRefusee(f"{b.quoi}, indispensable, reste sans preuve : {' ; '.join(motifs)}")
        b.retirer()
        retires.append({"quoi": b.quoi, "motif": " ; ".join(motifs)})
        print(f"⚠  {b.quoi} : retiré. {' ; '.join(motifs)}")

    for tour in range(1, TOURS + 1):
        a_voir = [b for b in blocs(contrat) if _signature(b) not in valides]
        refus, preuves = controler(a_voir, dossier, appel)
        valides |= {_signature(b): preuves[b.cle] for b in a_voir if b.cle in preuves}
        refuses = [b for b in a_voir if b.cle in refus]
        print(f"Vérification, tour {tour}/{TOURS} : {len(a_voir) - len(refuses)} bloc(s) accepté(s), "
              f"{len(refuses)} refusé(s).")
        if not refuses:
            break
        if not reecrire:
            raise PageRefusee("\n".join(f"- {b.quoi} : {' ; '.join(refus[b.cle])}" for b in refuses))
        if tour == TOURS:
            for b in refuses:
                retirer(b, refus[b.cle])
            break
        for b in refuses:
            print(f"   · {b.quoi} : {' ; '.join(refus[b.cle])}")
        for b in _reecrire(refuses, refus, dossier, appel):
            if b.retirer is None:
                continue  # indispensable : il repasse au tour suivant
            retirer(b, refus[b.cle])
        ote = {r["quoi"] for r in retires}
        reecrits |= {b.quoi: None for b in refuses if b.quoi not in ote}

    restants = blocs(contrat)
    oublies = [b.quoi for b in restants if _signature(b) not in valides]
    if oublies:  # ne doit pas arriver : un bloc changé sans être revu
        raise PageRefusee(f"blocs jamais vérifiés : {', '.join(oublies)}")
    ote = {r["quoi"] for r in retires}
    # Ce que la génération a noté (alertes, essais) survit à une revérification.
    gardes = {k: v for k, v in (contrat.get("verification") or {}).items() if k in ("alertes", "essais")}
    contrat["verification"] = {
        **gardes, "etat": "faite", "empreinte": empreinte(contrat), "controles": len(restants),
        "reecrits": [q for q in reecrits if q not in ote], "retires": retires,
        "preuves": {b.cle: valides[_signature(b)] for b in restants},
    }
    return contrat


def a_jour(contrat: dict) -> bool:
    v = contrat.get("verification") or {}
    return v.get("etat") == "faite" and v.get("empreinte") == empreinte(contrat)


def main(args: list[str]) -> int:
    chemin = JOURS / f"{args[0]}.json"
    contrat = json.loads(chemin.read_text(encoding="utf-8"))
    if not est_stricte(contrat):
        print(f"{chemin.name} : page antérieure au dossier de preuves, rien à revérifier.")
        return 0
    if a_jour(contrat):
        print(f"✓ {chemin.name} : rien n'a changé depuis la dernière vérification.")
        return 0
    try:
        derouler(contrat, reecrire="--reecrire" in args)
    except (PageRefusee, VerificationIndisponible) as exc:
        print(f"✗ {chemin.name} : page refusée.\n{exc}")
        return 1
    chemin.write_text(json.dumps(contrat, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✓ {chemin.name} : {contrat['verification']['controles']} blocs vérifiés.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
