from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import calvin  # noqa: E402


def _page(*lignes: str) -> str:
    return "\n".join(lignes) + "\n"


class RomainTests(unittest.TestCase):
    def test_romain_ocr(self) -> None:
        self.assertEqual(calvin.romain("VI."), 6)
        self.assertEqual(calvin.romain("IL"), 2)      # II lu IL
        self.assertEqual(calvin.romain("XL", 16), 11)  # XI lu XL dans un livre court
        self.assertEqual(calvin.romain("I I I"), 3)
        self.assertEqual(calvin.romain("PREMIER."), 1)
        self.assertIsNone(calvin.romain("ABC"))


class DecouperEpitresTests(unittest.TestCase):
    """Tomes 2 à 4 : titres courants (« SUR L'EPISTRE AUX ROMAINS. ») et
    lignes « CHAPITRE N. » qui ouvrent chaque chapitre."""

    def test_chapitres_et_livres_successifs(self) -> None:
        pages = [
            _page("PRÉFACE", "texte"),                                          # 1 : hors livre
            _page("CHAPITRE PREMIER.", "1 Jacques serviteur de Dieu"),           # 2 : He? non, tome 4 → Ph
            _page("SUR L'EPISTRE AUX PHILIPPIENS.", "suite du chap. 1"),         # 3
            _page("COMMENTAIRES", "CHAPITRE IL", "texte du chap. 2"),            # 4
            _page("CHAP. 50", "bruit d'OCR, pas un chapitre"),                   # 5
            _page("SUR L'EPISTRE AUX COLOSSIENS.", "CHAPITRE PREMIER.", "Col"),  # 6
        ]
        u = {x["id"]: x for x in calvin.decouper(pages, 4)}
        self.assertEqual(set(u), {"calvin-Ph-1", "calvin-Ph-2", "calvin-Col-1"})
        self.assertEqual(u["calvin-Ph-1"]["page_pdf"], 2)
        self.assertEqual(u["calvin-Ph-2"]["page_pdf"], 4)
        self.assertIn("bruit d'OCR", u["calvin-Ph-2"]["texte"])
        self.assertEqual(u["calvin-Col-1"]["debut"], [1, 1])
        self.assertEqual(u["calvin-Col-1"]["fin"], [1, 999])
        self.assertTrue(u["calvin-Ph-2"]["source_url"].endswith("volume4.pdf#page=4"))
        self.assertEqual(u["calvin-Ph-2"]["titre"], "Commentaire sur Philippiens 2")

    def test_livre_d_un_seul_chapitre_par_titre_courant(self) -> None:
        """Philémon n'a pas de ligne CHAPITRE : son titre courant suffit."""
        pages = [
            _page("CHAPITRE PREMIER.", "Tite"),
        ] + [_page("SUR L'EPISTRE A TITE.", "x")] + [
            _page("SUR L'EPISTRE A PHILEMON.", "Philémon"),
            _page("CHAPITRE PREMIER.", "Hébreux"),
        ]
        tome4 = [("Tt", r"\bTITE\b"), ("Phm", r"PHIL[ÉE]MON"), ("He", r"H[ÉE][BR]RIEUX")]
        u = {x["id"]: x for x in calvin.decouper(pages, 4, livres=tome4)}
        self.assertEqual(u["calvin-Phm-1"]["page_pdf"], 3)
        self.assertEqual(u["calvin-He-1"]["page_pdf"], 4)

    def test_remise_a_un_passe_au_livre_suivant_de_la_meme_famille(self) -> None:
        pages = [_page("CHAPITRE PREMIER.", "1 Co"), _page("CHAPITRE II.", "x"),
                 _page("SUR LA 11« EPISTRE AUX CORINTHIENS.", "CHAPITRE PREMIER.", "2 Co")]
        tome = [("1Co", r"CORINTH"), ("2Co", r"CORINTH")]
        ids = [x["id"] for x in calvin.decouper(pages, 3, livres=tome)]
        self.assertEqual(ids, ["calvin-1Co-1", "calvin-1Co-2", "calvin-2Co-1"])

    def test_argument_avant_le_premier_chapitre(self) -> None:
        """L'« Argument » porte déjà le titre du livre : le CHAPITRE PREMIER qui
        suit ouvre ce même livre, pas le suivant."""
        pages = [_page("ARGUMENT", "SUR L'EPISTRE AUX ROMAINS.", "intro"),
                 _page("CHAPITRE PREMIER.", "Rm 1"), _page("CHAPITRE II.", "Rm 2"),
                 _page("SUR LA 1« EPISTRE AUX CORINTHIENS.", "argument"),
                 _page("CHAPITRE PREMIER.", "1 Co 1")]
        tome = [("Rm", r"ROMAINS"), ("1Co", r"CORINTH"), ("2Co", r"CORINTH")]
        u = {x["id"]: x["page_pdf"] for x in calvin.decouper(pages, 3, livres=tome)}
        self.assertEqual(u, {"calvin-Rm-1": 1, "calvin-Rm-2": 3, "calvin-1Co-1": 4})

    def test_table_finale_ignoree(self) -> None:
        pages = [_page("CHAPITRE PREMIER.", "Jean"), _page("TABLE.", "CHAPITRE II.")]
        ids = [x["id"] for x in calvin.decouper(pages, 2)]
        self.assertEqual(ids, ["calvin-Jn-1"])


class DecouperConcordanceTests(unittest.TestCase):
    """Tome 1 : l'Harmonie évangélique met en colonnes Matthieu, Marc, Luc."""

    def test_entetes_de_colonnes(self) -> None:
        pages = [
            _page("COMMENTAIRES", "texte"),
            _page("MATTH. III.", "MARC I.", "LUC III.", "1 En ce temps-là"),
            _page("LCC IV.", "1 Alors Jésus"),
            _page("MATTH. VI.", "1 Gardez que"),
            _page("MATTH. XL", "hors bornes ? non : XI"),
            _page("LUC LXXV", "hors bornes"),
        ]
        u = {x["id"]: x for x in calvin.decouper(pages, 1)}
        self.assertEqual(u["calvin-Mt-3"]["page_pdf"], 2)
        self.assertEqual(u["calvin-Mc-1"]["page_pdf"], 2)
        self.assertEqual(u["calvin-Lc-3"]["page_pdf"], 2)
        self.assertEqual(u["calvin-Lc-4"]["page_pdf"], 3)
        self.assertEqual(u["calvin-Mt-6"]["page_pdf"], 4)
        self.assertIn("calvin-Mt-11", u)
        self.assertNotIn("calvin-Lc-75", u)
        self.assertTrue(u["calvin-Mt-6"]["source_url"].endswith("volume1.pdf#page=4"))
        self.assertEqual(u["calvin-Mc-1"]["titre"], "Commentaire sur Marc 1 (Harmonie évangélique)")

    def test_variantes_ocr_des_entetes(self) -> None:
        pages = [_page("MABC V I I .", "x"), _page("MATTH. XXI11.", "x"),
                 _page("MARC V i l .", "x"), _page("L l C XXIII.", "x")]
        u = {x["id"]: x["page_pdf"] for x in calvin.decouper(pages, 1)}
        self.assertEqual(u, {"calvin-Mc-7": 1, "calvin-Mt-23": 2, "calvin-Lc-23": 4})

    def test_page_sans_entete_ne_cree_rien(self) -> None:
        self.assertEqual(calvin.decouper([_page("texte courant sans en-tête")], 1), [])


if __name__ == "__main__":
    unittest.main()
