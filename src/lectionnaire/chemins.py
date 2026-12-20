"""Emplacements du dépôt, définis une seule fois."""

from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
DATA = RACINE / "data"
JOURS = DATA / "jours"
TRADITION = DATA / "tradition"
