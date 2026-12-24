"""
blocs.py — découpe une page en blocs vérifiables.

Tout texte rédigé par le modèle appartient à un bloc, et tout bloc est
vérifié : un champ oublié ici serait un champ où l'on peut inventer.

- nature « savoir » : le bloc affirme quelque chose (glose, contexte, racine…) ;
  il lui faut au moins une preuve dans le dossier ;
- nature « adresse » : le bloc parle au lecteur (analogie, question…) ; il n'a
  pas besoin de preuve, mais ne peut rien affirmer que le dossier ne dise.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

SAVOIR, ADRESSE = "savoir", "adresse"
# Champs que la page affiche en texte simple : une balise s'y lirait telle quelle.
TEXTE_SIMPLE = frozenset({"aujourdhui", "titre", "sous_titre", "suite_hier", "gravure_alt", "question", "suite"})


@dataclass
class Bloc:
    cle: str
    nature: str
    quoi: str                       # nom lisible, pour le compte rendu
    cible: Any                      # dict ou liste qui porte le texte
    champs: tuple                   # clés (ou index) du texte dans la cible
    lecture: str = ""               # référence de la lecture commentée
    mots: list[str] = field(default_factory=list)     # numéros Strong
    sources: list[str] = field(default_factory=list)  # ids du registre
    retirer: Callable[[], None] | None = None         # None : bloc indispensable

    @property
    def textes(self) -> dict[str, str]:
        return {str(c): str(self.cible[c]) for c in self.champs if _present(self.cible, c)}

    @property
    def texte(self) -> str:
        return nu(" ".join(self.textes.values()))

    @property
    def phrases(self) -> list[str]:
        return [p for t in self.textes.values() for p in phrases(nu(t))]

    def ecrire(self, textes: dict) -> bool:
        """Remplace le texte du bloc ; refuse une réponse incomplète."""
        if not isinstance(textes, dict) or any(
                not isinstance(textes.get(c), str) or not textes[c].strip() for c in self.textes):
            return False
        for c in self.champs:
            if str(c) in self.textes:
                self.cible[c] = textes[str(c)].strip()
        self.depouiller()
        return True

    def depouiller(self) -> None:
        """Ôte les balises des champs affichés en texte simple."""
        for c in self.champs:
            if c in TEXTE_SIMPLE and _present(self.cible, c) and "<" in self.cible[c]:
                self.cible[c] = nu(self.cible[c])


def _present(cible: Any, champ: Any) -> bool:
    valeur = cible[champ] if isinstance(cible, list) else cible.get(champ)
    return isinstance(valeur, str) and bool(valeur.strip())


def nu(fragment: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", fragment)).strip()


def phrases(texte: str) -> list[str]:
    """Les phrases d'un texte : la seconde lecture se prononce sur chacune."""
    return [p for p in re.split(r"(?<=[.!?…])\s+(?=[A-ZÀ-ÖØ-Ý«“])", texte) if p.strip()]


def _ote(liste: list, element: Any) -> Callable[[], None]:
    def retirer() -> None:
        liste[:] = [x for x in liste if x is not element]
    return retirer


def _ote_glose(lecture: dict, glose: dict) -> Callable[[], None]:
    def retirer() -> None:
        ident = re.escape(str(glose.get("id")))
        lecture["corps_html"] = re.sub(rf'<button\b[^>]*data-g="{ident}"[^>]*>(.*?)</button>', r"\1",
                                       lecture.get("corps_html", ""), flags=re.S)
        lecture["gloses"] = [g for g in lecture["gloses"] if g is not glose]
    return retirer


def _ote_champ(cible: dict, champ: str, valeur: Any = None) -> Callable[[], None]:
    def retirer() -> None:
        cible[champ] = valeur
    return retirer


def _liste(valeur: Any) -> list:
    return valeur if isinstance(valeur, list) else []


def blocs(d: dict) -> list[Bloc]:
    sortie: list[Bloc] = []
    for i, lec in enumerate(_liste(d.get("lectures"))):
        ref = lec.get("reference", "")
        for g in _liste(lec.get("gloses")):
            base = {"lecture": ref, "mots": [str(m) for m in _liste(g.get("mots"))]}
            sortie.append(Bloc(f"glose-{i}-{g.get('id')}", SAVOIR, f"glose « {g.get('lemme')} »", g, ("html",),
                               retirer=_ote_glose(lec, g), **base))
            sortie.append(Bloc(f"aujourdhui-{i}-{g.get('id')}", ADRESSE, f"« aujourd'hui » de « {g.get('lemme')} »",
                               g, ("aujourdhui",), retirer=lambda g=g: g.pop("aujourdhui", None), **base))
    for i, c in enumerate(_liste(d.get("contexte"))):
        sortie.append(Bloc(f"contexte-{i}", SAVOIR, f"contexte « {c.get('titre')} »", c, ("titre", "corps_html"),
                           sources=[str(s) for s in _liste(c.get("sources"))], retirer=_ote(d["contexte"], c)))
    for i, r in enumerate(_liste(d.get("racines"))):
        sortie.append(Bloc(f"racine-{i}", SAVOIR, f"racine « {r.get('titre')} »", r, ("titre", "corps_html"),
                           sources=[r["source"]] if r.get("source") else [], retirer=_ote(d["racines"], r)))
    for i, q in enumerate(_liste(d.get("carnet"))):
        tradition = _liste((q.get("sources") or {}).get("tradition"))
        sortie.append(Bloc(f"carnet-{i}", SAVOIR, f"carnet « {q.get('question')} »", q, ("question", "reponse_html"),
                           sources=[t["source"] for t in tradition if t.get("source")], retirer=_ote(d["carnet"], q)))
    # Les vidéos n'ont pas de bloc : leur « raison » est composée par le programme
    # (videos.raison_video) à partir du titre du catalogue et de la lecture, et
    # n'affirme rien d'autre. Elle reste dans l'empreinte (voir plus bas).
    sortie.append(Bloc("suite_hier", SAVOIR, "lien avec la veille", d, ("suite_hier",),
                       retirer=_ote_champ(d, "suite_hier")))
    sortie.append(Bloc("ouverture", ADRESSE, "titre et sous-titre", d, ("titre", "sous_titre")))
    sortie.append(Bloc("gravure", ADRESSE, "description de la gravure", d, ("gravure_alt",)))
    analogie = d.get("analogie") or {}
    sortie.append(Bloc("analogie-titre", ADRESSE, "titre de l'analogie", analogie, ("titre",)))
    variantes = _liste(analogie.get("variantes"))
    sortie += [Bloc(f"analogie-{i}", ADRESSE, f"analogie {i + 1}", variantes, (i,)) for i in range(len(variantes))]
    sortie.append(Bloc("invitation", ADRESSE, "invitation", d.get("invitation") or {}, ("intro", "geste", "note")))
    sortie.append(Bloc("question", ADRESSE, "question", d, ("question",)))
    for i, p in enumerate(_liste(d.get("pauses"))):
        sortie.append(Bloc(f"pause-{i}", ADRESSE, "pause", p, ("question", "suite"), retirer=_ote(d["pauses"], p)))
    return [b for b in sortie if b.textes]


def empreinte(d: dict) -> str:
    """Change dès qu'un mot vérifié, ou une source, change. Le choix de
    l'analogie n'en fait pas partie : le relecteur le fait librement."""
    contenu: list = [[b.cle, b.textes, b.mots, b.sources] for b in blocs(d)]
    contenu.append([[lec.get("reference"), [g.get("lemme") for g in _liste(lec.get("gloses"))]]
                    for lec in _liste(d.get("lectures"))])
    contenu.append([r.get("attribution") for r in _liste(d.get("racines"))])
    contenu.append([(q.get("sources") or {}) for q in _liste(d.get("carnet"))])
    contenu.append([d.get("titre_html"), d.get("veille")])
    contenu.append([[v.get("id"), v.get("lecture"), v.get("raison")] for v in _liste(d.get("videos"))])
    return hashlib.sha256(json.dumps(contenu, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
