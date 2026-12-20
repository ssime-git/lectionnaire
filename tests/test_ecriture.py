import json
import sys
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "src"))

import ecriture  # noqa: E402
import importer_crampon  # noqa: E402
import importer_segond  # noqa: E402
import refs  # noqa: E402
import valider  # noqa: E402


def lus(reference: str) -> list[str]:
    livre, vs = ecriture.analyser(reference)
    return [livre] + [f"{c}:{v}" for c, v in vs]


class AnalyserTests(unittest.TestCase):
    def test_formes_de_l_aelf(self) -> None:
        cas = {
            "2 S 7, 1-2.8b-9.14a": ["2S", "7:1", "7:2", "7:8", "7:9", "7:14"],
            "Ps 88 (89), 2-3, 4-5": ["Ps", "89:2", "89:3", "89:4", "89:5"],
            "88 (89), 27.29": ["Ps", "89:27", "89:29"],
            "Psaume 13 (12), 6": ["Ps", "13:6"],
            "Ps 50, 3-4": ["Ps", "51:3", "51:4"],  # numéro liturgique seul
            "Ps 9 B (10), 1-2": ["Ps", "10:1", "10:2"],
            "147 (147B), 12-13": ["Ps", "147:12", "147:13"],
            "97(98), 1, 2-3ab": ["Ps", "98:1", "98:2", "98:3"],
            "Ps 86 (87), 1-2, 3 et 5": ["Ps", "87:1", "87:2", "87:3", "87:5"],
            "Ps 77 (78), 3-4a.c, 34": ["Ps", "78:3", "78:4", "78:34"],
            "47 (48), 2-3a, 3b- 4, 9": ["Ps", "48:2", "48:3", "48:4", "48:9"],
            "Am 3, 1-2 ; 4, 11-12": ["Am", "3:1", "3:2", "4:11", "4:12"],
            "Jn\xa014,\xa015-16": ["Jn", "14:15", "14:16"],
            "Mt 6,1-2.16": ["Mt", "6:1", "6:2", "6:16"],
            "Phm 7-8": ["Phm", "1:7", "1:8"],
            "2 Jean 1a, 4-5": ["2Jn", "1:1", "1:4", "1:5"],
            "Ésaïe 41, 13": ["Is", "41:13"],
        }
        for reference, attendu in cas.items():
            with self.subTest(reference=reference):
                self.assertEqual(lus(reference), attendu)

    def test_changement_de_chapitre(self) -> None:
        self.assertEqual(lus("Ez 2, 8 – 3, 2"), ["Ez", "2:8", "2:9", "2:10", "3:1", "3:2"])
        self.assertEqual(lus("Mt 21, 45-22, 2"), ["Mt", "21:45", "21:46", "22:1", "22:2"])
        self.assertEqual(lus("2 S 18, 30 – 19, 1")[1:], ["18:30", "18:31", "18:32", "19:1"])

    def test_incompris_vaut_rien(self) -> None:
        for reference in ("", "Stabat Mater. Jn 19, 25-27", "Xy 3, 4", "Mt 5", "Mt 5, abc"):
            with self.subTest(reference=reference):
                self.assertIsNone(ecriture.analyser(reference))
                self.assertEqual(ecriture.versets(reference), ([], ""))


class VersetsTests(unittest.TestCase):
    def test_numerotation_hebraique(self) -> None:
        for reference, debut in {
            "Jl 4, 12": "Que les nations se réveillent",
            "Jl 3, 1": "Après cela, je répandrai mon esprit",
            "Ml 3, 20": "Mais pour vous qui craignez mon nom",
            "Os 14, 2": "Israël, reviens à l’Éternel",
            "Is 8, 23": "Mais les ténèbres ne régneront pas toujours",
            "Dn 3, 91": "Alors le roi Nebucadnetsar fut effrayé",
        }.items():
            with self.subTest(reference=reference):
                textes, _ = ecriture.versets(reference)
                self.assertTrue(textes[0][1].startswith(debut), textes[0][1])
                self.assertEqual(textes[0][0], int(reference.split(", ")[1]))

    def test_lecture_incomplete_vaut_absente(self) -> None:
        self.assertEqual(ecriture.versets("Dn 3, 52-56")[0], [])  # cantique grec
        self.assertEqual(ecriture.versets("Tb 3, 1-6")[0], [])  # numérotation incertaine
        self.assertEqual(ecriture.versets("Lc 1, 79-95")[0], [])

    def test_crampon_pour_les_deuterocanoniques(self) -> None:
        textes, traduction = ecriture.versets("Si 15, 1-6")
        self.assertEqual((len(textes), traduction), (6, "Crampon 1923"))
        self.assertEqual(len(ecriture.versets("Sg 1, 13-15 ; 2, 23-24")[0]), 5)

    def test_numerotation_de_crampon(self) -> None:
        # L'AELF compte un verset de plus que Crampon dans Si 3, puis deux.
        textes, _ = ecriture.versets("Si 3, 17-18.20.28-29")
        self.assertEqual([n for n, _ in textes], [17, 18, 20, 28, 29])
        self.assertTrue(textes[2][1].startswith("car la puissance du Seigneur est grande"))
        self.assertTrue(textes[4][1].startswith("Le cœur de l’homme intelligent"))
        self.assertEqual(ecriture.versets("Si 3, 19")[0], [])  # verset absent de Crampon

    def test_refs_lit_les_livres_numerotes(self) -> None:
        self.assertEqual(refs.texte_lecture("2 S 7, 16"), (
            ["Ta maison et ton règne seront pour toujours assurés, ton trône sera pour toujours affermi."],
            "Segond 1910"))


class CorpusTests(unittest.TestCase):
    def test_bible_complete(self) -> None:
        total = 0
        for fichier, _, _ in ecriture.LIVRES.values():
            livre = json.loads((RACINE / "data/segond1910" / f"{fichier}.json").read_text(encoding="utf-8"))
            for chapitre in livre.values():
                total += len(chapitre)
                for texte in chapitre.values():
                    self.assertTrue(texte)
                    self.assertNotRegex(texte, r"[\\|*<>]")
        self.assertEqual(total, importer_segond.NB_VERSETS)

    def test_deuterocanoniques_complets(self) -> None:
        for fichier, _ in ecriture.DEUTEROS.values():
            livre = json.loads((RACINE / "data/crampon1923" / f"{fichier}.json").read_text(encoding="utf-8"))
            self.assertEqual(len(livre), importer_crampon.CHAPITRES[fichier])
            for chapitre in livre.values():
                self.assertEqual([*map(int, chapitre)], list(range(1, len(chapitre) + 1)))
                for texte in chapitre.values():
                    self.assertTrue(texte)
                    self.assertNotRegex(texte, r"[\\|*<>0-9]")

    def test_lire_wikisource(self) -> None:
        numero = '<span id="1-{0}"><sup class="verset-num">{0}<span>. </span></sup></span>'
        page = ('<h3>PREMIÈRE PARTIE</h3><p><i>Résumé</i> (<span class="sc">i</span>, 1-2)</p><p>'
                + numero.format(1) + 'Aimez<sup class="reference">[1]</sup> la <i>justice</i>,<br/>vous les juges.</p>'
                '<h3>TITRE</h3><p>' + numero.format(2) + 'Suite.</p><span id="CH02"></span><div>2</div>')
        self.assertEqual(importer_crampon.lire_page(page), {"1": {"1": "Aimez la justice, vous les juges.", "2": "Suite."}})

    def test_lire_usfm(self) -> None:
        usfm = ("\\c 3\n\\s1 Titre ajouté\n\\q1\n\\v 1 \\x a \\xo 3.1 \\xt Ro 1. \\x*\\w Le|strong=\"H1\"\\w* "
                "\\w salut|strong=\"H2\"\\w*,\n\\q1 Oui. \\qs — Pause.\\qs*\n\\v 2 \\wj Suite\\wj*\n")
        self.assertEqual(importer_segond.lire_usfm(usfm), {"3": {"1": "Le salut, Oui.", "2": "Suite"}})


class PoserTests(unittest.TestCase):
    def lecture(self, **plus) -> dict:
        return {"reference": "2 S 7, 5.16", "classe": "", "traduction": "?", "gloses": [],
                "corps_html": '<span class="s">5</span>Est-ce toi qui bâtiras une <button class="mot" '
                              'data-g="g-m">maison</button> <span class="s">16</span>Ta <button class="mot" '
                              'data-g="g-n">maison</button>, ton trône devant toi', **plus}

    def test_le_texte_du_modele_est_remplace(self) -> None:
        lec = self.lecture()
        self.assertTrue(ecriture.poser(lec))
        self.assertEqual(ecriture.ecarts(lec), [])
        self.assertNotIn("devant toi", lec["corps_html"])
        v5, v16 = lec["corps_html"].split('<span class="s">16</span>')
        self.assertIn('data-g="g-m">maison</button>', v5)
        self.assertIn('data-g="g-n">maison</button>', v16)
        self.assertEqual((lec["traduction"], lec["texte_biblique"]), ("Segond 1910", "depot"))
        avant = lec["corps_html"]
        ecriture.poser(lec)
        self.assertEqual(lec["corps_html"], avant)  # rejouable sans effet

    def test_bouton_introuvable(self) -> None:
        lec = self.lecture(corps_html='<button class="mot" data-g="g-x">postérité</button>')
        ecriture.poser(lec)
        self.assertNotIn("button", lec["corps_html"])

    def test_lecture_absente_du_depot_inchangee(self) -> None:
        lec = self.lecture(reference="Tb 3, 1-6", texte_biblique="depot")
        avant = lec["corps_html"]
        self.assertFalse(ecriture.poser(lec))
        self.assertEqual(lec["corps_html"], avant)
        self.assertNotIn("texte_biblique", lec)

    def test_ecarts_nomme_le_verset(self) -> None:
        e = ecriture.ecarts(self.lecture())
        self.assertEqual(len(e), 2)
        self.assertTrue(e[1].startswith("v. 16"))
        lettrine = {"reference": "Lc 1, 37",
                    "corps_html": '<span class="init">C</span><span class="s">37</span>ar rien n\'est impossible à Dieu.'}
        self.assertEqual(ecriture.ecarts(lettrine), [])

    def test_le_validateur_refuse_un_texte_retouche(self) -> None:
        lec = self.lecture()
        ecriture.poser(lec)
        biblique = lambda: [f for f in valider.valider_contrat({"lectures": [lec]}) if "texte biblique" in f]  # noqa: E731
        self.assertEqual(biblique(), [])
        lec["corps_html"] = lec["corps_html"].replace("règne", "royaume")
        self.assertEqual(len(biblique()), 1)


if __name__ == "__main__":
    unittest.main()
