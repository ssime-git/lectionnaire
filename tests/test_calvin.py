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


class ChapitresTests(unittest.TestCase):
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
        u = {x["id"]: x for x in calvin.chapitres(pages, 4)}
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
        u = {x["id"]: x for x in calvin.chapitres(pages, 4, livres=tome4)}
        self.assertEqual(u["calvin-Phm-1"]["page_pdf"], 3)
        self.assertEqual(u["calvin-He-1"]["page_pdf"], 4)

    def test_remise_a_un_passe_au_livre_suivant_de_la_meme_famille(self) -> None:
        pages = [_page("CHAPITRE PREMIER.", "1 Co"), _page("CHAPITRE II.", "x"),
                 _page("SUR LA 11« EPISTRE AUX CORINTHIENS.", "CHAPITRE PREMIER.", "2 Co")]
        tome = [("1Co", r"CORINTH"), ("2Co", r"CORINTH")]
        ids = [x["id"] for x in calvin.chapitres(pages, 3, livres=tome)]
        self.assertEqual(ids, ["calvin-1Co-1", "calvin-1Co-2", "calvin-2Co-1"])

    def test_argument_avant_le_premier_chapitre(self) -> None:
        """L'« Argument » porte déjà le titre du livre : le CHAPITRE PREMIER qui
        suit ouvre ce même livre, pas le suivant."""
        pages = [_page("ARGUMENT", "SUR L'EPISTRE AUX ROMAINS.", "intro"),
                 _page("CHAPITRE PREMIER.", "Rm 1"), _page("CHAPITRE II.", "Rm 2"),
                 _page("SUR LA 1« EPISTRE AUX CORINTHIENS.", "argument"),
                 _page("CHAPITRE PREMIER.", "1 Co 1")]
        tome = [("Rm", r"ROMAINS"), ("1Co", r"CORINTH"), ("2Co", r"CORINTH")]
        u = {x["id"]: x["page_pdf"] for x in calvin.chapitres(pages, 3, livres=tome)}
        self.assertEqual(u, {"calvin-Rm-1": 1, "calvin-Rm-2": 3, "calvin-1Co-1": 4})

    def test_table_finale_ignoree(self) -> None:
        pages = [_page("CHAPITRE PREMIER.", "Jean"), _page("TABLE.", "CHAPITRE II.")]
        ids = [x["id"] for x in calvin.chapitres(pages, 2)]
        self.assertEqual(ids, ["calvin-Jn-1"])


class PericopesTests(unittest.TestCase):
    """Calvin imprime un bloc de versets puis les commente un à un : un passage
    = un bloc, lié à la page où il s'ouvre."""

    EPITRE = [
        _page("SUR L'EPISTRE AUX GALATIENS.", "CHAPITRE PREMIER.", "1 Paul apostre", "2 Et tous les freres",
              "3 Grace vous soit", "1 Paul apostre. Il use de ce titre."),
        _page("suite du commentaire", "2 Et tous. Il adjouste.", "3 Grace. Comme ailleurs."),
        _page("4 Qui s'est donné", "5 Auquel soit gloire", "6 Je m'esmerveille", "4 Qui s'est donné. Il loue.",
              "44 L'espreuve de 1 Cor., bruit"),
        _page("CHAPITRE II.", "1 Depuis quatorze ans", "2 Or j'y montay", "1 Depuis. Il raconte."),
    ]

    def _u(self, pages, tome, **k):
        return {x["id"]: x for x in calvin.decouper(pages, tome, **k)}

    def test_un_passage_par_bloc_de_versets(self) -> None:
        u = self._u(self.EPITRE, 3, livres=[("Ga", r"GALAT")])
        self.assertEqual([(i, x["debut"], x["fin"], x["page_pdf"]) for i, x in u.items()], [
            ("calvin-Ga-1-1", [1, 1], [1, 3], 1),
            ("calvin-Ga-1-4", [1, 4], [1, 6], 3),
            ("calvin-Ga-2-1", [2, 1], [2, 2], 4)])
        self.assertEqual(u["calvin-Ga-1-4"]["titre"], "Commentaire sur Galates 1, 4-6")
        self.assertTrue(u["calvin-Ga-1-4"]["source_url"].endswith("volume3.pdf#page=3"))

    def test_le_texte_est_celui_du_commentaire_du_bloc(self) -> None:
        u = self._u(self.EPITRE, 3, livres=[("Ga", r"GALAT")])
        self.assertTrue(u["calvin-Ga-1-1"]["texte"].startswith("1 Paul apostre. Il use"))
        self.assertIn("Comme ailleurs", u["calvin-Ga-1-1"]["texte"])
        self.assertNotIn("Il loue", u["calvin-Ga-1-1"]["texte"])
        self.assertLessEqual(len(u["calvin-Ga-1-1"]["texte"]), calvin.MAX_TEXTE)

    def test_premier_verset_perdu_par_l_ocr(self) -> None:
        """« 26 » illisible dans le bloc, mais le commentaire reprend à 26."""
        pages = [_page("LUC I.", "21 Or le peuple", "23 Adveint", "25 Certes", "21 Or le peuple. Car"),
                 _page("27 A une vierge", "28 Et quand l'Ange", "29 Et quand elle", "26 Au sixieme mois. Ceci")]
        u = self._u(pages, 1)
        self.assertEqual(u["calvin-Lc-1-26"]["debut"], [1, 26])
        self.assertEqual(u["calvin-Lc-1-26"]["page_pdf"], 2)

    def test_colonnes_paralleles(self) -> None:
        pages = [_page("MATTH. XI.", "LUC V I I .", "2 Or Jehan ayant", "3 Luy dire", "4 Et Jesus",
                       "18 Toutes ces choses", "19 Les envoya", "20 Eux venus", "2 Or Jehan. C'est")]
        u = self._u(pages, 1)
        self.assertEqual(set(u), {"calvin-Mt-11-2", "calvin-Lc-7-18"})
        self.assertEqual(u["calvin-Lc-7-18"]["titre"], "Commentaire sur Luc 7, 18-20 (Harmonie évangélique)")

    def test_bloc_sans_entete_sur_jamais_devine(self) -> None:
        """Colonne vide (« MARC. ») ou en-tête perdu : rien, plutôt qu'un
        mauvais évangile."""
        pages = [_page("MARC.", "9 Et il dit", "10 Eux allans", "11 Or estant", "9 Et il dit. Car")]
        self.assertEqual(self._u(pages, 1), {})


class IdentifierTests(unittest.TestCase):
    """À l'import, un bloc n'est gardé que si ses versets ressemblent nettement
    à ceux du chapitre annoncé (texte Segond) ; l'Harmonie, dont l'OCR perd les
    en-têtes, est située par ce même moyen."""

    SEGOND = {
        ("Mt", 11): {2: "Jean, ayant entendu parler dans sa prison des oeuvres du Christ",
                     3: "Es-tu celui qui doit venir, ou devons-nous en attendre un autre",
                     4: "Jésus leur répondit: Allez rapporter à Jean ce que vous entendez"},
        ("Mt", 2): {2: "Où est le roi des Juifs qui vient de naître",
                    3: "Le roi Hérode fut troublé et tout Jérusalem avec lui",
                    4: "Il assembla tous les principaux sacrificateurs et les scribes"},
        ("Ga", 1): {1: "Paul, apôtre, non de la part des hommes", 2: "et tous les frères qui sont avec moi",
                    3: "que la grâce et la paix vous soient données"},
        ("Ga", 2): {1: "Quatorze ans après, je montai à Jérusalem", 2: "et ce fut d'après une révélation",
                    3: "Mais Tite, qui était avec moi, et qui était Grec"},
    }
    BLOC = ["2 Or Jehan ayant ouy en la prison les oeuvres de Christ", "3 Es-tu celuy qui devoit venir, ou si nous en attendons un autre",
            "4 Et Jesus respondant, Allez et rapportez à Jehan ce que vous oyez", "2 Or Jehan. Ce n'est"]

    def test_bloc_situe_malgre_entete_perdu_ou_faux(self) -> None:
        idf = calvin.identificateur(self.SEGOND)
        for entete in ([], ["MATTH. II."], ["MARC."]):
            with self.subTest(entete=entete):
                u, = calvin.decouper([_page(*entete, *self.BLOC)], 1, identifier=idf)
                self.assertEqual(u["id"], "calvin-Mt-11-2")

    def test_bloc_sans_ressemblance_ecarte(self) -> None:
        idf = calvin.identificateur(self.SEGOND)
        pages = [_page("MATTH. XI.", "2 Bruit sans rapport", "3 Encore du bruit", "4 Toujours", "2 Bruit. Car")]
        self.assertEqual(calvin.decouper(pages, 1, identifier=idf), [])

    def test_epitre_au_mauvais_chapitre_ecartee(self) -> None:
        idf = calvin.identificateur(self.SEGOND)
        bloc = ["1 Quatorze ans apres je montay en Jerusalem", "2 Et y montay par revelation",
                "3 Et mesme Tite qui estoit avec moy, combien qu'il fust Grec", "1 Quatorze ans. Il"]
        bon = calvin.decouper([_page("CHAPITRE PREMIER.", "x"), _page("CHAPITRE II.", *bloc)], 3,
                              livres=[("Ga", r"GALAT")], identifier=idf)
        self.assertEqual([u["id"] for u in bon], ["calvin-Ga-2-1"])
        faux = calvin.decouper([_page("CHAPITRE PREMIER.", *bloc)], 3, livres=[("Ga", r"GALAT")], identifier=idf)
        self.assertEqual(faux, [])


if __name__ == "__main__":
    unittest.main()
