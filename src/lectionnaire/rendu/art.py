"""
art.py — l'œuvre du jour, dessinée sans modèle et sans réseau.

La date choisit la famille, les couleurs et la composition :
    oeuvre("2026-12-07")  → {"nom", "fond", "svg"}

Même date, même image. Les huit familles se relaient : deux jours de suite
n'ont jamais la même. « fond » est la teinte claire qui accompagne l'œuvre
(ouverture et barre de la page).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date

L, H = 600, 720
PALETTES = [
    ["#0F5450", "#E06A48", "#FFC93C", "#FFC9B4", "#FFF8E7"],
    ["#123B3A", "#F2A07F", "#FFC93C", "#8CC7D8", "#FFF8E7"],
    ["#4B3F87", "#E8956F", "#FFDF8A", "#B9ABE6", "#FFF8E7"],
    ["#2E6E8E", "#E06A48", "#FFC93C", "#A9DDBD", "#FFF8E7"],
    ["#7A3E2C", "#E8956F", "#FFDF8A", "#8FC3B4", "#FFF8E7"],
]
FONDS = ["#BFE4EE", "#D3EFDD", "#E6DFF8", "#FFE3A6", "#FFD3C2"]
ORIGINE = date(2026, 12, 7)  # premier jour de la rotation

Alea = Callable[[], float]


def _alea(graine: int) -> Alea:
    """Mulberry32 : petit générateur stable d'une version de Python à l'autre."""
    m = 0xFFFFFFFF
    etat = graine & m

    def suivant() -> float:
        nonlocal etat
        etat = (etat + 0x6D2B79F5) & m
        t = ((etat ^ etat >> 15) * (1 | etat)) & m
        t = ((t + ((t ^ t >> 7) * (61 | t) & m)) & m) ^ t
        return ((t ^ t >> 14) & m) / 4294967296

    return suivant


def _n(x: float) -> str:
    s = f"{x:.1f}".removesuffix(".0")
    return "0" if s == "-0" else s


def _couche(rang: float, contenu: str) -> str:
    """Un calque ; il arrive à son tour quand la page s'ouvre."""
    return f'<g style="animation-delay:{round(rang * 45)}ms">{contenu}</g>'


def _disque(x: float, y: float, r: float, c: str) -> str:
    return f'<circle cx="{_n(x)}" cy="{_n(y)}" r="{_n(r)}" fill="{c}"/>'


def _rect(x: float, y: float, w: float, h: float, c: str) -> str:
    return f'<rect x="{_n(x)}" y="{_n(y)}" width="{_n(w)}" height="{_n(h)}" fill="{c}"/>'


def _trace(d: str, c: str) -> str:
    return f'<path d="{d}" fill="{c}"/>'


def _aube(h: Alea, p: list[str]) -> str:
    x, y, r = L * (.35 + h() * .3), H * (.5 + h() * .1), 330 + h() * 60
    c = [p[3], p[4], p[2], p[1]]
    o = "".join(_couche(i * 3, _disque(x, y, r * (1 - i * .235), k)) for i, k in enumerate(c))
    o += _couche(10, _rect(0, y, L, H - y, p[0]))
    for i in range(7):
        w = r * (1.35 - i * .16) * (.75 + h() * .4)
        o += _couche(12 + i, _rect(x - w / 2, y + 24 + i * i * 5 + i * 14, w, 7 + i * 1.6, c[(i + 2) % 4]))
    return o


def _mosaique(h: Alea, p: list[str]) -> str:
    t, o = 120, ""
    for j in range(6):
        for i in range(5):
            a = int(h() * 5)
            b = (a + 1 + int(h() * 4)) % 5
            c = (b + 1 + int(h() * 3)) % 5
            x, y, k = i * t, j * t, int(h() * 5)
            while c in (a, b):
                c = (c + 1) % 5
            s = _rect(x, y, t + .5, t + .5, p[a])
            coin = int(h() * 4)
            cx, cy = x + (coin % 2) * t, y + (t if coin > 1 else 0)
            sx, sy = (-1 if coin % 2 else 1), (-1 if coin > 1 else 1)

            def quart(r: float, cx=cx, cy=cy, sx=sx, sy=sy) -> str:
                return (f"M{cx} {cy}h{_n(sx * r)}A{_n(r)} {_n(r)} 0 0 {1 if sx * sy > 0 else 0} "
                        f"{cx} {_n(cy + sy * r)}Z")

            if k == 0:
                s += _disque(x + t / 2, y + t / 2, t * .36, p[b])
            elif k == 1:
                s += _trace(quart(t), p[b]) + _trace(quart(t * .5), p[c])
            elif k == 2:
                s += (_trace(f"M{x} {y + t}A60 60 0 0 1 {x + t} {y + t}Z", p[b])
                      + _trace(f"M{x} {y + 60}A60 60 0 0 1 {x + t} {y + 60}Z", p[c]))
            elif k == 3:
                s += _trace(f"M{x} {y}A{t} {t} 0 0 1 {x + t} {y + t}A{t} {t} 0 0 1 {x} {y}Z", p[b])
            else:
                s += _trace(quart(t), p[b])
            o += _couche((i + j) * 2.2, s)
    return o


def _collines(h: Alea, p: list[str]) -> str:
    o = _couche(0, _rect(0, 0, L, H, p[4])
                + _disque(L * (.2 + h() * .6), H * (.2 + h() * .12), 70 + h() * 50, p[2]))
    for i, k in enumerate([p[3], p[2], p[1], p[3], p[0]]):
        y, a, u, v = H * (.36 + i * .135), 55 - i * 4, h() * 6, .006 + h() * .005
        crete = "".join(f"L{x} {_n(y + math.sin(x * v + u) * a + math.sin(x * v * 2.3 + u * 2) * a * .3)}"
                        for x in range(0, L + 1, 20))
        o += _couche(4 + i * 3, _trace(f"M0 {H}{crete}L{L} {H}Z", k))
    return o


def _vitrail(h: Alea, p: list[str]) -> str:
    """Des éclats (cellules de Voronoï) autour d'une rosace de lumière."""
    o, x, y = _couche(0, _rect(0, 0, L, H, p[4])), L * (.3 + h() * .4), H * (.3 + h() * .3)
    sites = [((i + .1 + h() * .8) * 100, (j + .1 + h() * .8) * 103) for j in range(7) for i in range(6)]
    for a in sites:
        forme = [(-9.0, -9.0), (L + 9.0, -9.0), (L + 9.0, H + 9.0), (-9.0, H + 9.0)]
        for b in sites:
            if b is a or not forme:
                continue
            dx, dy = b[0] - a[0], b[1] - a[1]
            d = math.hypot(dx, dy)

            def cote(z, a=a, dx=dx, dy=dy, d=d) -> float:
                return ((z[0] - a[0]) * dx + (z[1] - a[1]) * dy) / d - (d / 2 - 4)

            reste = []
            for n, u in enumerate(forme):
                v = forme[(n + 1) % len(forme)]
                gu, gv = cote(u), cote(v)
                if gu <= 0:
                    reste.append(u)
                if gu * gv < 0:
                    t = gu / (gu - gv)
                    reste.append((u[0] + (v[0] - u[0]) * t, u[1] + (v[1] - u[1]) * t))
            forme = reste
        ecart, hasard = math.hypot(a[0] - x, a[1] - y), h()
        k = (2 if ecart < 120 else (1 if hasard < .7 else 2) if ecart < 235
             else (3 if hasard < .6 else 1) if ecart < 360 else (0 if hasard < .7 else 3))
        if forme:
            o += _couche(ecart / 28, _trace("M" + "L".join(f"{_n(z[0])} {_n(z[1])}" for z in forme) + "Z", p[k]))
    return o


def _eaux(h: Alea, p: list[str]) -> str:
    o = _couche(0, _rect(0, 0, L, H, p[0]))
    a, b, cx, cy, r = h() * 6, h() * 6, L * (.25 + h() * .5), H * (.3 + h() * .35), 120 + h() * 50
    for i in range(27):
        y0, points = i * 29 - 12, []
        for x in range(-10, L + 11, 15):
            y = y0 + math.sin(x * .011 + a + i * .16) * 20 + math.sin(x * .021 + b - i * .1) * 8
            y += (-1 if y0 < cy else 1) * 46 * math.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (r * r))
            points.append(f"{x} {_n(y)}")
        c = p[1 if i % 2 else 2] if abs(y0 - cy) < r * .75 else p[4 if i % 5 == 0 else 3]
        o += _couche(i * .8, f'<path d="M{"L".join(points)}" fill="none" stroke="{c}" stroke-width="{_n(6 + h() * 9)}"/>')
    return o


def _rameaux(h: Alea, p: list[str]) -> str:
    o = _couche(0, _rect(0, 0, L, H, p[4]) + _disque(L * (.3 + h() * .4), H * .36, 150 + h() * 50, p[2]))
    for t in range(3):
        x, haut, c = L * (.2 + t * .3) + h() * 40 - 20, H * (.1 + h() * .2), (h() - .5) * 120
        k, c1, c2 = 8 + int(h() * 3), p[[0, 1, 0][t]], p[[3, 3, 1][t]]
        s = (f'<path d="M{_n(x)} {H + 10}Q{_n(x + c)} {_n((H + haut) / 2)} {_n(x)} {_n(haut)}" fill="none" '
             f'stroke="{c1}" stroke-width="6" stroke-linecap="round"/>')
        for i in range(k):
            u = .1 + i / k * .88
            fx, fy, f = x + 2 * u * (1 - u) * c, H + (haut - H) * u, (1 - u * .55) * (92 + h() * 26)
            for z in (-1, 1):
                angle = (218 if z < 0 else -38) + (h() - .5) * 14
                couleur = c2 if i % 3 == (1 if z < 0 else 2) else c1
                s += (f'<path transform="translate({_n(fx)} {_n(fy)}) rotate({_n(angle)})" d="M0 0Q{_n(f * .45)} '
                      f'{_n(-f * .36)} {_n(f)} 0Q{_n(f * .45)} {_n(f * .36)} 0 0Z" fill="{couleur}"/>')
        o += _couche(5 + t * 5, s)
    return o


def _semences(h: Alea, p: list[str]) -> str:
    sombre = h() < .5
    o = _couche(0, _rect(0, 0, L, H, p[0 if sombre else 4]))
    x, y, tour = L * (.4 + h() * .2), H * (.4 + h() * .15), 2.39996 + (0 if h() < .5 else .0021)
    c, e, s = [p[2], p[1], p[3], p[4 if sombre else 0]], 3 + h() * 3, ""
    for i in range(1, 431):
        r, a = 21 * math.sqrt(i), i * tour
        s += _disque(x + math.cos(a) * r, y + math.sin(a) * r, 6 + r * .02, c[int(r / (436 / (e * 2))) % 4])
        if i % 24 == 0 or i == 430:
            o, s = o + _couche(i / 20, s), ""
    return o


def _papiers(h: Alea, p: list[str]) -> str:
    o, ordre = _couche(0, _rect(0, 0, L, H, p[4])), [0, 1, 2, 3, 1, 0]
    for i in range(6):
        x, y, k = (i % 2) * 300, (i // 2) * 240, ordre[(i + int(h() * 2)) % 6]
        o += _couche(i * 2, _rect(x, y, 300.5, 240.5, p[[3, 4, 0, 2][k]]))
        branches, u, pts = 5 + int(h() * 4), h() * 6, []
        for j in range(branches * 2):
            a, r = u + j * math.pi / branches, (38 + h() * 14 if j % 2 else 108 + h() * 28)
            pts += [(x + 150 + math.cos(a + w) * r * 1.04, y + 120 + math.sin(a + w) * r * .86) for w in (-.13, .13)]
        z = pts[-1]
        d = f"M{_n((z[0] + pts[0][0]) / 2)} {_n((z[1] + pts[0][1]) / 2)}"
        for n, q in enumerate(pts):
            s = pts[(n + 1) % len(pts)]
            d += f"Q{_n(q[0])} {_n(q[1])} {_n((q[0] + s[0]) / 2)} {_n((q[1] + s[1]) / 2)}"
        o += _couche(i * 2 + 4, _trace(d + "Z", p[k]))
    return o


FAMILLES = [("Aube", _aube), ("Mosaïque", _mosaique), ("Collines", _collines), ("Vitrail", _vitrail),
            ("Eaux", _eaux), ("Rameaux", _rameaux), ("Semences", _semences), ("Papiers découpés", _papiers)]


def oeuvre(jour_iso: str) -> dict[str, str]:
    j = (date.fromisoformat(jour_iso) - ORIGINE).days
    nom, dessiner = FAMILLES[j % 8]
    dessin = dessiner(_alea((j + 9001) * 2654435761), PALETTES[(j % 5 * 2) % 5])
    return {
        "nom": nom,
        "fond": FONDS[j % 5],
        "svg": (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {L} {H}" preserveAspectRatio="xMidYMid slice" aria-hidden="true">'
                f'<g id="oeuvre"><rect width="{L}" height="{H}" fill="{FONDS[(j % 5 + 2) % 5]}"/>{dessin}</g></svg>'),
    }
