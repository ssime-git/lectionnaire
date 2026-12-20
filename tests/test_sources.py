from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))

import sources  # noqa: E402


class ResoudreTests(unittest.TestCase):
    def test_resoudre_passage(self) -> None:
        s = sources.resoudre("chrysostome-Mt-L")
        self.assertIsNotNone(s)
        self.assertTrue(s["url"].startswith("https://fr.wikisource.org/"))
        self.assertEqual(s["regime"], "domaine_public")
        self.assertEqual(s["auteur"], "Jean Chrysostome")
        self.assertEqual(s["titre"], "Homélie L sur Matthieu")
        self.assertTrue(s["credit"])

    def test_resoudre_eclairage(self) -> None:
        s = sources.resoudre("lewis-charite")
        self.assertTrue(s["url"].startswith("https://www.cslewisinstitute.org/"))
        self.assertEqual(s["regime"], "sous_droits")
        self.assertEqual(s["auteur"], "C. S. Lewis")
        self.assertIn("Mere Christianity", s["titre"])

    def test_resoudre_inconnu(self) -> None:
        for ident in ("calvin-Inventé-9", "", "../x", None):
            with self.subTest(ident=ident):
                self.assertIsNone(sources.resoudre(ident))


class AttributionLibreTests(unittest.TestCase):
    def test_attribution_libre(self) -> None:
        for ok in ("Note historique", "Rm 8, 22", "1 Co 13", "Is 35, 1-10"):
            with self.subTest(ok=ok):
                self.assertTrue(sources.ATTRIBUTION_LIBRE.match(ok))
        for ko in ("Jean Calvin, Commentaires", "Calvin", "Augustin, Confessions X"):
            with self.subTest(ko=ko):
                self.assertFalse(sources.ATTRIBUTION_LIBRE.match(ko))


class EclairagesPourTests(unittest.TestCase):
    def test_eclairages_pour_inchange(self) -> None:
        d = json.loads((RACINE / "data" / "jours" / "2026-10-25.json").read_text(encoding="utf-8"))
        ids = [e["id"] for e in sources.eclairages_pour(d["lectures"])]
        self.assertTrue(ids)
        self.assertLessEqual(len(ids), 2)

    def test_citables_reunit_passages_et_eclairages(self) -> None:
        lectures = [{"reference": "Mt 22, 34-40"}]
        passage = {"id": "chrysostome-Mt-L", "auteur": "chrysostome",
                   "titre": "Homélie L sur Matthieu", "analyse": "résumé"}
        c = sources.citables(lectures, [passage])
        ids = {x["id"]: x for x in c}
        self.assertEqual(ids["chrysostome-Mt-L"]["regime"], "domaine_public")
        self.assertEqual(ids["lewis-charite"]["regime"], "sous_droits")
        for x in c:
            self.assertEqual(set(x), {"id", "auteur", "titre", "resume", "regime"})


if __name__ == "__main__":
    unittest.main()
