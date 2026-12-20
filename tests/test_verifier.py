from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import generate  # noqa: E402
import render  # noqa: E402
import verifier  # noqa: E402

SOURCE = "chrysostome-Mt-L"


def _contrat() -> dict:
    note = {"titre": "Note", "corps_html": "x", "attribution": "Note historique"}
    return {
        "racines": [{"titre": "Le trouble de Marie", "corps_html": "Il parle de <em>Zacharie</em>.",
                     "source": SOURCE, "attribution": ""}, dict(note), dict(note)],
        "carnet": [
            {"question": "Q1 ?", "reponse_html": "<p>R1</p>", "sources": {
                "jour": ["Lc 1, 26"], "tradition": [{"source": "lewis-charite", "reference": "III, 9"}]}},
            {"question": "Q2 ?", "reponse_html": "<p>R2</p>", "sources": {"jour": ["Lc 1, 26"], "tradition": []}},
        ],
    }


def _verdicts(**fideles: bool) -> dict:
    return {"verdicts": [{"cle": k.replace("_", "-"), "fidele": v, "motif": "hors sujet" if not v else ""}
                         for k, v in fideles.items()]}


class ElementsTests(unittest.TestCase):
    def test_seulement_ce_qui_cite_un_auteur(self) -> None:
        e = verifier.elements(_contrat())
        self.assertEqual([x["cle"] for x in e], ["racine-0", "carnet-0"])
        self.assertIn("Le trouble de Marie", e[0]["affirmation"])
        self.assertIn("Zacharie", e[0]["affirmation"])
        self.assertNotIn("<em>", e[0]["affirmation"])

    def test_la_source_est_le_texte_enregistre(self) -> None:
        e = verifier.elements(_contrat())
        self.assertIn("solitude", e[0]["sources"][0]["texte"])
        self.assertLessEqual(len(e[0]["sources"][0]["texte"]), verifier.EXTRAIT)
        fiche = e[1]["sources"][0]["texte"]
        self.assertIn("Lewis", fiche)       # analyse
        self.assertIn("éditorial", fiche)   # limite


class ControlerTests(unittest.TestCase):
    def test_infidele_releve_avec_motif(self) -> None:
        r = verifier.controler(_contrat(), lambda *_: _verdicts(racine_0=False, carnet_0=True))
        self.assertEqual(r, {"racine-0": "hors sujet"})

    def test_verdict_manquant_ou_ambigu_vaut_infidele(self) -> None:
        r = verifier.controler(_contrat(), lambda *_: {"verdicts": [{"cle": "racine-0", "fidele": "oui"}]})
        self.assertEqual(set(r), {"racine-0", "carnet-0"})

    def test_rien_a_verifier_pas_d_appel(self) -> None:
        c = _contrat()
        c["racines"], c["carnet"] = c["racines"][1:], []
        self.assertEqual(verifier.controler(c, lambda *_: self.fail("appel inutile")), {})

    def test_reponse_illisible_leve(self) -> None:
        with self.assertRaises(verifier.VerificationIndisponible):
            verifier.controler(_contrat(), lambda *_: {"autre": 1})


class BoucleTests(unittest.TestCase):
    """generate._verifier : retire, fait réécrire, revérifie."""

    def _lancer(self, reponses: list, repare: dict | None = None) -> tuple[dict, list]:
        appels, suite = [], iter(reponses)

        def verdict(*_):
            r = next(suite)
            if isinstance(r, Exception):
                raise r
            return json.dumps(r)

        def reparer(contrat, fautes, **k):
            appels.append((copy.deepcopy(contrat), fautes, k))
            return copy.deepcopy(repare)

        with patch("generate._appel", side_effect=verdict), patch("generate._reparer", side_effect=reparer):
            c = generate._verifier(_contrat(), permis={SOURCE, "lewis-charite"}, sources=[
                {"id": SOURCE, "auteur": "a", "titre": "t", "resume": "", "regime": "domaine_public"},
                {"id": "non-permis", "auteur": "a", "titre": "t", "resume": "", "regime": "domaine_public"}])
        return c, appels

    def test_tout_fidele(self) -> None:
        c, appels = self._lancer([_verdicts(racine_0=True, carnet_0=True)])
        self.assertEqual(appels, [])
        self.assertEqual(c["verification"], {"etat": "faite", "controles": 2, "retires": []})
        self.assertEqual(len(c["racines"]), 3)

    def test_carnet_infidele_retire_sans_reparation(self) -> None:
        c, appels = self._lancer([_verdicts(racine_0=True, carnet_0=False)])
        self.assertEqual(appels, [])
        self.assertEqual([q["question"] for q in c["carnet"]], ["Q2 ?"])
        self.assertEqual(c["verification"]["retires"],
                         [{"quoi": "carnet", "titre": "Q1 ?", "sources": ["lewis-charite"], "motif": "hors sujet"}])

    def test_racine_infidele_reecrite_puis_reverifiee(self) -> None:
        neuf = _contrat()
        neuf["racines"][0]["titre"] = "Neuve"
        c, appels = self._lancer([_verdicts(racine_0=False, carnet_0=True),
                                  _verdicts(racine_0=True, carnet_0=True)], neuf)
        contrat, fautes, k = appels[0]
        self.assertEqual(len(contrat["racines"]), 2)
        self.assertTrue(any("hors sujet" in f for f in fautes))
        self.assertEqual([s["id"] for s in k["sources"]], [SOURCE])
        self.assertIn("solitude", k["sources"][0]["extrait"])
        self.assertEqual(c["racines"][0]["titre"], "Neuve")
        self.assertEqual(c["verification"]["retires"][0]["titre"], "Le trouble de Marie")

    def test_racine_toujours_infidele_echec_bruyant(self) -> None:
        with self.assertRaises(ValueError):
            self._lancer([_verdicts(racine_0=False, carnet_0=True)] * 5, _contrat())

    def test_verificateur_en_panne_ne_casse_pas_la_nuit(self) -> None:
        c, _ = self._lancer([RuntimeError("panne")] * 3)
        self.assertEqual(c["verification"]["etat"], "indisponible")
        self.assertEqual(len(c["racines"]), 3)

    def test_champ_deterministe(self) -> None:
        self.assertIn("verification", generate.CHAMPS_DETERMINISTES)


class RapportTests(unittest.TestCase):
    def test_rapport(self) -> None:
        c = {**_contrat(), "lectures": [{"reference": "Lc 1, 26-38"}], "verification": {
            "etat": "faite", "controles": 2,
            "retires": [{"quoi": "racine", "titre": "T", "sources": [SOURCE], "motif": "hors sujet"}]}}
        r = verifier.rapport(c)
        self.assertIn("2 passages contrôlés", r)
        self.assertIn("« T »", r)
        self.assertIn("hors sujet", r)
        self.assertIn("https://fr.wikisource.org/", r)
        self.assertIn("Lc 1, 26-38", r)  # texte biblique non contrôlé

    def test_rapport_texte_du_depot(self) -> None:
        r = verifier.rapport({**_contrat(), "lectures": [
            {"reference": "Lc 1, 26-38", "texte_biblique": "depot"}, {"reference": "Sg 3, 1-6.9"}]})
        self.assertIn("repris mot pour mot du dépôt", r)
        self.assertNotIn("Lc 1, 26-38", r)
        self.assertIn("Sg 3, 1-6.9", r)

    def test_rapport_indisponible(self) -> None:
        r = verifier.rapport({**_contrat(), "lectures": [], "verification": {"etat": "indisponible"}})
        self.assertIn("NON VÉRIFIÉ", r)

    def test_mention_complete_seulement_si_verifie(self) -> None:
        for etat, attendu in (("faite", True), ("indisponible", False)):
            d = {"citations": "sourcees", "verification": {"etat": etat},
                 "racines": [{"source": SOURCE}], "carnet": []}
            render.resoudre_sources(d)
            self.assertEqual(d["sources_verifiees"], attendu)


if __name__ == "__main__":
    unittest.main()
