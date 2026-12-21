"""Vidéos et analogie : choisies par un juge à la génération, plus par la relecture."""

from __future__ import annotations

import json
import unittest

from lectionnaire.controle import blocs, verifier
from lectionnaire.controle.verifier import VerificationIndisponible
from lectionnaire.redaction import choix
from tests.test_verifier import _page


def _videos(page: dict) -> dict:
    page["videos"] = [{"id": "AAA", "lecture": "Is 7, 9", "raison": "En lien avec Is 7, 9 : « Isaïe »", "groupe": "mot"},
                      {"id": "BBB", "lecture": "Is 7, 9", "raison": "En lien avec Is 7, 9 : « Gloire »", "groupe": "mot"}]
    page["verification"] = {"etat": "faite", "empreinte": blocs.empreinte(page)}
    return page


class ChoixTests(unittest.TestCase):
    def test_videos_triees_et_analogie_choisie(self) -> None:
        page = _videos(_page())
        vu = []

        def juge(systeme: str, demande: str) -> dict:
            vu.append(json.loads(demande))
            return {"videos": [{"id": "AAA", "garder": True, "motif": "le livre"},
                               {"id": "BBB", "garder": False, "motif": "un mot commun"}],
                    "analogie": {"choisi": 2, "motif": "la plus concrète"}}
        choix.choisir(page, juge)
        self.assertEqual(vu[0]["analogie"], {"0": "Tu doutes.", "1": "Tu attends.", "2": "Tu pries."})
        self.assertEqual([v["id"] for v in vu[0]["videos"]], ["AAA", "BBB"])
        self.assertEqual([v["id"] for v in page["videos"]], ["AAA"])
        self.assertEqual(page["analogie"]["choisi"], 2)
        self.assertEqual(page["verification"]["empreinte"], blocs.empreinte(page))
        texte = verifier.rapport(page)
        self.assertIn("Vidéo `BBB` écartée : un mot commun", texte)
        self.assertIn("Analogie : variante 2 choisie (la plus concrète)", texte)
        self.assertNotIn("- [ ] Vidéo", texte)
        self.assertNotIn("- [ ] Analogie", texte)

    def test_video_sans_verdict_ecartee_et_choix_hors_bornes_ignore(self) -> None:
        page = _videos(_page())
        choix.choisir(page, lambda *_: {"videos": [{"id": "AAA", "garder": True}], "analogie": {"choisi": 7}})
        self.assertEqual([v["id"] for v in page["videos"]], ["AAA"])
        self.assertEqual(page["analogie"]["choisi"], 0)
        self.assertNotIn("analogie", page["verification"]["choix"])
        # Sans choix du juge, l'analogie reste à trancher.
        self.assertIn("- [ ] Analogie : choisir la variante", verifier.rapport(page))

    def test_juge_indisponible_ne_change_rien_et_alerte(self) -> None:
        page = _videos(_page())

        def panne(*_):
            raise VerificationIndisponible("panne")
        choix.choisir(page, panne)
        self.assertEqual(len(page["videos"]), 2)
        self.assertIn("Choix automatique indisponible", page["verification"]["alertes"][0])
        texte = verifier.rapport(page)
        self.assertIn("- [ ] Vidéo `AAA`", texte)
        self.assertIn("- [ ] Analogie : choisir la variante", texte)

    def test_page_non_verifiee_garde_son_empreinte(self) -> None:
        page = _videos(_page())
        page["verification"]["empreinte"] = "perimee"
        choix.choisir(page, lambda *_: {"videos": [], "analogie": {"choisi": 1}})
        self.assertEqual(page["verification"]["empreinte"], "perimee")


if __name__ == "__main__":
    unittest.main()
