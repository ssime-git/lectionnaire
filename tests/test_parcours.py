"""Le script de la page, suivi dans un vrai navigateur (tests/js/parcours.mjs)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from lectionnaire.chemins import RACINE
from lectionnaire.rendu import render

# Une glose y revient dans plusieurs passages d'une même lecture : « La suite » y restait bloquée.
JOURS = ("2026-08-17", "2026-12-22")


class ParcoursTests(unittest.TestCase):
    def test_un_lecteur_arrive_au_bout(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            pages = []
            for jour in JOURS:
                pages.append(Path(t) / f"{jour}.html")
                pages[-1].write_text(render.rendre_html(render.charger_jour(jour)), encoding="utf-8")
            r = subprocess.run(["node", str(RACINE / "tests/js/parcours.mjs"), *map(str, pages)],
                               capture_output=True, text=True, timeout=300)
        # Sans navigateur, un poste local passe ; la CI, elle, doit en avoir un.
        if r.returncode == 3 and not os.environ.get("CI"):
            self.skipTest(r.stderr.strip())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
