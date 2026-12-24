"""
langue.py — la page se lit-elle en français d'aujourd'hui ?

Une phrase peut être vraie, prouvée, et illisible : Calvin recopié dans son
français de 1561 (coquilles de numérisation comprises), une forme verbale
hébraïque nommée sans explication (« au piel »), de l'anglais resté du lexique.
Ces fautes se reconnaissent sans modèle ; elles partent en réécriture comme une
affirmation sans preuve (voir preuves.fautes).
"""

from __future__ import annotations

import html
import re
import unicodedata

# Formes relevées dans le corpus de Calvin et absentes du français moderne,
# sans accents. Les imparfaits en -oit et -oyent se reconnaissent à leur finale.
_ANCIENS = frozenset("""
    luy celuy cestuy iceluy icelle iceux icelles ceste cest cesle yci voyci voyla estre estant estans este estes
    mesme mesmes tousjours plustost tantost tost toutesfois pource parquoy desja neantmoins ains adonc doncques encores
    foy loy roy soy moy toy vray vraye vrayement joye voye quoy nostre vostre noslre vostres
    eust fust veu veue receu receue cognu cognoistre cognoissance scavoir scait veoir ouyr
    sainct saincts saincte escrit escriture escritures epistre apostre apostres chrestien chrestiens chrestienne
    enfans parens faict faicts droict poinct tesmoin tesmoins tesmoignage authorite proufit coustume maistre
    prins prinse soyent ayent doyvent povre povres autruy esl eslre
""".split())
_OIT_MODERNES = frozenset("""
    soit doit redoit boit croit accroit decroit surcroit voit revoit entrevoit prevoit pourvoit recoit apercoit percoit
    concoit decoit droit endroit adroit maladroit etroit detroit toit exploit benoit introit echoit dechoit
    assoit sursoit
""".split())
_IMPARFAIT = re.compile(r"[a-z]{2,}(?:oit|oyent)|[a-z]oyent")
_GRAMMAIRE = re.compile(
    r"\b(?:pi['’]?el|pu['’]?al|hi(?:ph|f)['’]?il|ho(?:ph|f)['’]?al|ni(?:ph|f)['’]?al|hith?pa['’]?el|qal|aoristes?)\b", re.I)
_ANGLAIS = re.compile(r"\b(?:the|and|of|which|with|that|from|to be)\b")


def _plat(mot: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", mot) if not unicodedata.combining(c))


def _est_ancien(mot: str) -> bool:
    plat = _plat(mot)
    return plat in _ANCIENS or bool(_IMPARFAIT.fullmatch(plat)) and plat not in _OIT_MODERNES


def fautes_de_langue(fragment: str) -> list[str]:
    """Ce qu'un lecteur d'aujourd'hui ne comprendrait pas, avec la correction à
    faire. Les mots hébreux et grecs balisés, et les noms propres, sont laissés."""
    sans_original = re.sub(r'<span class="gr">.*?</span>', " ", fragment, flags=re.S)
    texte = html.unescape(re.sub(r"<[^>]+>", "", sans_original))
    sortie = []
    anciens = [m for m in re.findall(r"[^\W\d_]+", texte) if m[0].islower() and _est_ancien(m)]
    if anciens:
        sortie.append(f"ancien français ({', '.join(dict.fromkeys(anciens))}) : illisible aujourd'hui. Redis l'idée "
                      "en français moderne, sans guillemets")
    if termes := _GRAMMAIRE.findall(texte):
        sortie.append(f"terme de grammaire hébraïque ou grecque ({', '.join(dict.fromkeys(termes))}) : le lecteur ne "
                      "le connaît pas. Dis ce que cette forme change au sens, sans la nommer")
    if anglais := _ANGLAIS.findall(texte):
        sortie.append(f"anglais dans le texte ({', '.join(dict.fromkeys(anglais))}) : traduis")
    return sortie
