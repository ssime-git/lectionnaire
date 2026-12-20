"""Numérotation de l'AELF → numérotation des éditions du dépôt."""

from __future__ import annotations


def psaume_hebreu(nombre: int, lettre: str) -> int:
    """Psaume donné sous son seul numéro liturgique (grec) → numéro hébreu."""
    if nombre == 9:
        return 10 if lettre == "b" else 9
    if nombre == 113:
        return 115 if lettre == "b" else 114
    if nombre in (114, 115):
        return 116
    if nombre in (146, 147):
        return 147
    return nombre + 1 if 10 <= nombre <= 145 else nombre


# (livre, chapitre, premier verset, dernier verset) → (chapitre Segond, décalage)
DECALAGES: dict[str, list[tuple[int, int, int, int, int]]] = {
    "Gn": [(32, 1, 1, 31, 54), (32, 2, 33, 32, -1)],
    "Ex": [(21, 37, 37, 22, -36), (22, 1, 30, 22, 1)],
    "Nb": [(17, 1, 15, 16, 35), (17, 16, 28, 17, -15)],
    "Dt": [(13, 1, 1, 12, 31), (13, 2, 19, 13, -1), (23, 1, 1, 22, 29), (23, 2, 26, 23, -1),
           (28, 69, 69, 29, -68), (29, 1, 28, 29, 1)],
    "1S": [(21, 1, 1, 20, 42), (21, 2, 16, 21, -1)],
    "2S": [(19, 1, 1, 18, 32), (19, 2, 44, 19, -1)],
    "1R": [(5, 1, 14, 4, 20), (5, 15, 32, 5, -14)],
    "2R": [(12, 1, 1, 11, 20), (12, 2, 22, 12, -1)],
    "1Ch": [(5, 27, 41, 6, -26), (6, 1, 66, 6, 15), (12, 5, 41, 12, -1)],
    "2Ch": [(1, 18, 18, 2, -17), (2, 1, 17, 2, 1)],
    "Ne": [(3, 33, 38, 4, -32), (4, 1, 17, 4, 6), (10, 1, 1, 9, 37), (10, 2, 40, 10, -1)],
    "Jb": [(38, 39, 41, 39, -38), (39, 1, 30, 39, 3), (40, 1, 5, 39, 33), (40, 6, 32, 40, -5),
           (41, 1, 1, 40, 27), (41, 2, 26, 41, -1)],
    "Qo": [(11, 9, 10, 12, -8), (12, 1, 14, 12, 2)],
    "Jr": [(8, 23, 23, 9, -22), (9, 1, 25, 9, 1)],
    # Dn 3, 24-90 : prière et cantique grecs, absents de Segond (chapitre 0 → aucun texte).
    "Dn": [(3, 24, 90, 0, 0), (3, 91, 97, 3, -67), (3, 98, 100, 4, -97), (4, 1, 34, 4, 3),
           (6, 1, 1, 5, 30), (6, 2, 29, 6, -1)],
    "Os": [(14, 1, 1, 13, 15), (14, 2, 10, 14, -1)],
    "Jl": [(3, 1, 5, 2, 27), (4, 1, 21, 3, 0)],
    "Za": [(2, 1, 4, 1, 17), (2, 5, 17, 2, -4)],
    "Ml": [(3, 19, 24, 4, -18)],
    # Crampon suit un autre texte grec : les versets qu'elle n'a pas → chapitre 0.
    "Si": [(3, 19, 19, 0, 0), (3, 20, 24, 3, -1), (3, 25, 25, 0, 0), (3, 26, 31, 3, -2),
           (10, 21, 21, 0, 0), (10, 22, 31, 10, -1),
           (11, 15, 16, 0, 0), (11, 17, 34, 11, -2), (13, 14, 14, 0, 0), (13, 15, 26, 13, -1),
           (16, 15, 16, 0, 0), (16, 17, 30, 16, -2), (48, 24, 25, 0, 0)],
}


# Chapitres où Crampon et l'AELF ne numérotent pas les mêmes versets, sans
# décalage simple : aucun texte plutôt qu'un verset à côté. Tobie et Judith y
# sont traduits d'un autre texte (la Vulgate).
NUMEROTATION_INCERTAINE: dict[str, set[int]] = {
    "Tb": set(range(1, 15)), "Jdt": set(range(1, 17)), "Ba": {6},
    "Si": {1, 17, 18, 19, 20, 22, 23, 24, 25, 26, 29, 32, 33, 34, 36, 39, 50},
    "1M": {1, 13}, "2M": {2, 15},
}


def vers_depot(sigle: str, chapitre: int, verset: int) -> tuple[int, int]:
    for ch, debut, fin, cible, decalage in DECALAGES.get(sigle, ()):
        if ch == chapitre and debut <= verset <= fin:
            return cible, verset + decalage
    return chapitre, verset
