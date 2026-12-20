from __future__ import annotations

import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lectionnaire.tradition import corpus


class ParserReferenceTests(unittest.TestCase):
    def test_chapitre_romain_et_jusqua(self) -> None:
        self.assertEqual(corpus.parser_reference("(CHAP. I, VERS. 1, 2 JUSQU’À 7)", None), ((1, 1), (1, 7), False))

    def test_chapitre_herite(self) -> None:
        self.assertEqual(corpus.parser_reference("(8 JUSQU’A 17)", 1), ((1, 8), (1, 17), True))

    def test_verset_seul_herite(self) -> None:
        self.assertEqual(corpus.parser_reference("(VERSET 1)", 1), ((1, 1), (1, 1), True))

    def test_chapitre_arabe_virgule(self) -> None:
        self.assertEqual(corpus.parser_reference("(CHAP. 12,33, JUSQU’AU VERSET 37)", None), ((12, 33), (12, 37), False))
        self.assertEqual(corpus.parser_reference("(CHAP. 1, V. 1, JUSQU’AU VERSET 16)", None), ((1, 1), (1, 16), False))

    def test_a_cheval_sur_deux_chapitres(self) -> None:
        self.assertEqual(
            corpus.parser_reference("(CHAP. XIII, VERSET 53, JUSQU’AU VERSET 13 DU CHAP. XIV)", None),
            ((13, 53), (14, 13), False))

    def test_vers_jusquau_vers(self) -> None:
        self.assertEqual(corpus.parser_reference("(VERS. 20, JUSQU’AU VERS. 30)", 8), ((8, 20), (8, 30), True))

    def test_forme_courte_romaine(self) -> None:
        self.assertEqual(corpus.parser_reference("(V, 19-23)", None), ((5, 19), (5, 23), False))
        self.assertEqual(corpus.parser_reference("(II, 11, 12 JUSQU’À 16)", None), ((2, 11), (2, 16), False))

    def test_jusqua_la_fin_du_chapitre(self) -> None:
        self.assertEqual(corpus.parser_reference("(IX, JUSQU’A LA FIN DU CHAPITRE)", 8), ((9, 1), (9, 999), False))

    def test_illisible_renvoie_none(self) -> None:
        self.assertIsNone(corpus.parser_reference("(voyez plus haut)", 3))
        self.assertIsNone(corpus.parser_reference("(8 JUSQU’A 17)", None))  # chapitre inconnu


TEXTE = (
    "Préface sans homélie. "
    "HOMÉLIE I. [ modifier ] PAUL, SERVITEUR DE JÉSUS-CHRIST. (CHAP. I, VERS. 1, 2 JUSQU’À 7) "
    "Analyse. [ modifier ] 1. Explication très-détaillée. 2. Du salut. "
    "1. Paul commence ainsi sa lettre. Corps de la première homélie. "
    "HOMÉLIE II. [ modifier ] PREMIÈREMENT, JE RENDS GRÂCES. (8 JUSQU’A 17) "
    "Analyse. [ modifier ] 1. Comment l’on doit rendre grâces. "
    "1. Corps de la deuxième homélie. "
    "HOMÉLIE III. [ modifier ] SANS RÉFÉRENCE LISIBLE. "
    "Analyse. 1. Rien. 1. Corps. "
)


class DecouperTests(unittest.TestCase):
    def test_decoupe_et_indexe(self) -> None:
        unites, ignorees = corpus.decouper_homelies(TEXTE, "Rm", "https://fr.wikisource.org/wiki/X")
        self.assertEqual([u["homelie"] for u in unites], ["I", "II"])
        self.assertEqual(ignorees, ["III"])
        u1, u2 = unites
        self.assertEqual((u1["debut"], u1["fin"], u1["chapitre_herite"]), ([1, 1], [1, 7], False))
        self.assertEqual((u2["debut"], u2["fin"], u2["chapitre_herite"]), ([1, 8], [1, 17], True))
        self.assertEqual(u1["id"], "chrysostome-Rm-I")
        self.assertEqual(u1["lemme"], "PAUL, SERVITEUR DE JÉSUS-CHRIST.")
        self.assertEqual(u1["analyse"], "1. Explication très-détaillée. 2. Du salut.")
        self.assertTrue(u1["texte"].startswith("1. Paul commence ainsi sa lettre."))
        self.assertNotIn("HOMÉLIE II", u1["texte"])
        self.assertNotIn("[ modifier ]", u2["texte"] + u2["analyse"])
        self.assertEqual(u1["source_url"], "https://fr.wikisource.org/wiki/X")


class EtendueLectureTests(unittest.TestCase):
    def test_sigles_avec_chiffre_et_lettres_de_verset(self) -> None:
        self.assertEqual(corpus.etendue("1 Th 1, 5c-10"), ("1Th", (1, 5), (1, 10)))
        self.assertEqual(corpus.etendue("Mt 22, 34-40"), ("Mt", (22, 34), (22, 40)))
        self.assertEqual(corpus.etendue("Os 10, 1-3.7-8.12"), ("Os", (10, 1), (10, 12)))
        self.assertEqual(corpus.etendue("Ep 2, 19-22"), ("Ep", (2, 19), (2, 22)))

    def test_illisible(self) -> None:
        self.assertIsNone(corpus.etendue("Is 9 (8), 1"))  # double numérotation hors psaumes
        self.assertIsNone(corpus.etendue("n'importe quoi"))


class PassagesTests(unittest.TestCase):
    UNITES = {"Mt": [
        {"id": "a", "debut": [22, 15], "fin": [22, 34]},
        {"id": "b", "debut": [22, 34], "fin": [22, 46]},
        {"id": "c", "debut": [23, 1], "fin": [23, 12]},
    ]}

    def test_chevauchement(self) -> None:
        ids = [u["id"] for u in corpus.passages_pour("Mt 22, 34-40", self.UNITES)]
        self.assertEqual(ids, ["b", "a"])  # meilleur recouvrement d'abord

    def test_au_plus_deux(self) -> None:
        self.assertEqual(len(corpus.passages_pour("Mt 22, 1-46", self.UNITES)), 2)

    def test_aucun(self) -> None:
        self.assertEqual(corpus.passages_pour("Mt 5, 1-12", self.UNITES), [])
        self.assertEqual(corpus.passages_pour("Lc 6, 12-19", self.UNITES), [])


class AuBesoinTests(unittest.TestCase):
    """Chaque nuit : seule la page utile est lue, seuls les passages du jour
    sont enregistrés (texte + fiche). Pas d'index à part."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.racine = Path(self._tmp.name) / "textes"
        self.cache = Path(self._tmp.name) / "cache"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_preparer_ne_garde_que_le_passage_du_jour(self) -> None:
        with patch("lectionnaire.tradition.corpus._html_de_la_page", return_value="<p>" + TEXTE + "</p>") as lire:
            extraits = corpus.preparer(["Rm 1, 8-10", "Lc 6, 12-19"], racine=self.racine, cache=self.cache)
        self.assertEqual([u["id"] for u in extraits], ["chrysostome-Rm-II"])
        self.assertTrue(extraits[0]["nouveau"])
        self.assertEqual(lire.call_count, 1)  # une page pour Romains, rien pour Luc
        fichiers = sorted(p.name for p in (self.racine / "chrysostome" / "passages").iterdir())
        self.assertEqual(fichiers, ["chrysostome-Rm-II.json"])
        fiche = json.loads((self.racine / "chrysostome" / "passages" / fichiers[0]).read_text(encoding="utf-8"))
        self.assertEqual(fiche["titre"], "Homélie II sur l'Épître aux Romains")
        self.assertEqual((fiche["debut"], fiche["fin"]), ([1, 8], [1, 17]))
        self.assertTrue(fiche["texte"].startswith("1. Corps de la deuxième homélie."))
        self.assertFalse(list(self.racine.rglob("*.index.json")))

    def test_un_passage_deja_enregistre_ne_relit_rien(self) -> None:
        with patch("lectionnaire.tradition.corpus._html_de_la_page", return_value="<p>" + TEXTE + "</p>"):
            corpus.preparer(["Rm 1, 8-10"], racine=self.racine, cache=self.cache)
        with patch("lectionnaire.tradition.corpus._html_de_la_page") as lire:
            extraits = corpus.preparer(["Rm 1, 8-10"], racine=self.racine, cache=self.cache)
        lire.assert_not_called()
        self.assertEqual([(u["id"], u["nouveau"]) for u in extraits], [("chrysostome-Rm-II", False)])

    def test_panne_reseau_ne_bloque_pas_la_nuit(self) -> None:
        with patch("lectionnaire.tradition.corpus._html_de_la_page", side_effect=RuntimeError("Wikisource indisponible")):
            self.assertEqual(corpus.preparer(["Rm 1, 8-10"], racine=self.racine, cache=self.cache), [])
        self.assertFalse(self.racine.exists() and any(self.racine.rglob("*.json")))

    def test_hors_ligne_rien_n_est_lu(self) -> None:
        with patch("lectionnaire.tradition.corpus._html_de_la_page") as lire:
            self.assertEqual(corpus.preparer(["Rm 1, 8-10"], racine=self.racine, cache=self.cache,
                                             reseau=False), [])
        lire.assert_not_called()

    def test_oublier_retire_un_passage_non_confirme(self) -> None:
        with patch("lectionnaire.tradition.corpus._html_de_la_page", return_value="<p>" + TEXTE + "</p>"):
            corpus.preparer(["Rm 1, 8-10"], racine=self.racine, cache=self.cache)
        corpus.oublier("chrysostome-Rm-II", self.racine)
        self.assertEqual(corpus.charger_passages("chrysostome", self.racine), {})

    def test_passages_enregistres_relus(self) -> None:
        with patch("lectionnaire.tradition.corpus._html_de_la_page", return_value="<p>" + TEXTE + "</p>"):
            corpus.preparer(["Rm 1, 8-10"], racine=self.racine, cache=self.cache)
        stock = corpus.charger_passages("chrysostome", self.racine)
        self.assertEqual([u["id"] for u in stock["Rm"]], ["chrysostome-Rm-II"])
        self.assertTrue(corpus.texte_passage("chrysostome-Rm-II", self.racine).startswith("1. Corps"))
        self.assertIsNone(corpus.texte_passage("chrysostome-Rm-I", self.racine))

class DecouperCasReelsTests(unittest.TestCase):
    def test_parenthese_ouvrante_manquante(self) -> None:
        t = ("HOMÉLIE XVI. [ modifier ] AU COMMENCEMENT. (CHAP. I, VERSET 19) Analyse. 1. A. 1. Corps. "
             "HOMÉLIE XVII. [ modifier ] VOICI L’AGNEAU DE DIEU. VERS. 28, 29, JUSQU’AU VERS. 34) "
             "ANALYSE. [ modifier ] 1. B. 1. Corps.")
        unites, ignorees = corpus.decouper_homelies(t, "Jn", "u")
        self.assertEqual(ignorees, [])
        self.assertEqual(unites[1]["debut"], [1, 28])
        self.assertEqual(unites[1]["fin"], [1, 34])

    def test_commentaire_commence_au_chapitre_un(self) -> None:
        t = "HOMÉLIE II. [ modifier ] AU COMMENCEMENT ÉTAIT LE VERBE. (VERSET 1) ANALYSE. 1. A. 1. Corps."
        unites, _ = corpus.decouper_homelies(t, "Jn", "u")
        self.assertEqual((unites[0]["debut"], unites[0]["chapitre_herite"]), ([1, 1], True))


class FinDeChapitreDecoupeTests(unittest.TestCase):
    def test_reference_sans_chiffre_fin_du_chapitre(self) -> None:
        t = ("HOMÉLIE XVI. [ modifier ] JE DIS LA VÉRITÉ. (IX, JUSQU’A LA FIN DU CHAPITRE) "
             "Analyse. [ modifier ] 1. A. 1. Corps.")
        unites, ignorees = corpus.decouper_homelies(t, "Rm", "u")
        self.assertEqual(ignorees, [])
        self.assertEqual((unites[0]["debut"], unites[0]["fin"]), ([9, 1], [9, 999]))


class SansParentheseTests(unittest.TestCase):
    def test_reference_sans_aucune_parenthese(self) -> None:
        t = ("HOMÉLIE XVI. [ modifier ] X. (CHAP. I, VERSET 19) Analyse. 1. A. 1. Corps. "
             "HOMÉLIE XVII. [ modifier ] VOICI L’AGNEAU DE DIEU. VERS. 28, 29, JUSQU’AU VERS. 35 "
             "ANALYSE. [ modifier ] 1. B. 1. Corps.")
        unites, ignorees = corpus.decouper_homelies(t, "Jn", "u")
        self.assertEqual(ignorees, [])
        self.assertEqual((unites[1]["debut"], unites[1]["fin"]), ([1, 28], [1, 35]))


class FormatsReelsTests(unittest.TestCase):
    """En-têtes relevés tels quels dans l'édition Jeannin sur Wikisource."""
    def test_fin_dans_un_autre_chapitre_forme_courte(self) -> None:
        self.assertEqual(corpus.parser_reference("(CHAP. 2,9-12 JUSQU’À III, 4)", None), ((2, 9), (3, 4), False))
        self.assertEqual(corpus.parser_reference("(I, 28, JUSQU’À II, 16)", None), ((1, 28), (2, 16), False))

    def test_fin_du_chap_sans_chapitre_de_depart(self) -> None:
        self.assertEqual(corpus.parser_reference("(VERS. 49, 50, JUSQU’AU VERS. 4 DU CHAP. II)", 1), ((1, 49), (2, 4), True))
        self.assertEqual(corpus.parser_reference("(VERSET 23, JUSQU’AU VERSET 4 DU CHAPITRE III)", 2), ((2, 23), (3, 4), True))
        self.assertEqual(corpus.parser_reference("(CHAP. 17,21, 22, JUSQU’AU VERSET 7, DU CHAP. XVIII)", None),
                         ((17, 21), (18, 7), False))

    def test_nombres_nus_sont_des_versets(self) -> None:
        self.assertEqual(corpus.parser_reference("(26, 27)", 1), ((1, 26), (1, 27), True))

    def test_point_virgule_change_de_chapitre(self) -> None:
        self.assertEqual(corpus.parser_reference("(IV, 32 ; V, 1, 2, JUSQU’À 4)", None), ((4, 32), (5, 4), False))

    def test_fin_du_chapitre_avec_chapitre_herite(self) -> None:
        self.assertEqual(corpus.parser_reference("(VERS. 54, 55, JUSQU’À LA FIN DU CHAPITRE)", 6), ((6, 54), (6, 999), True))
        self.assertEqual(corpus.parser_reference("(III, 8-11 JUSQU’À LA FIN DU CHAP)", None), ((3, 8), (3, 999), False))


class ControlesTests(unittest.TestCase):
    def test_chapitre_hors_du_livre_et_recul_ecartes(self) -> None:
        t = ("HOMÉLIE LXXI. [ modifier ] A. (CHAP. 22,34, JUSQU’AU VERSET 46) Analyse. 1. A. 1. Corps. "
             "HOMÉLIE LXXII. [ modifier ] B. (CHAP. 33,1, 2, 3, JUSQU’AU VERSET 13) Analyse. 1. B. 1. Corps. "
             "HOMÉLIE LXXIII. [ modifier ] C. (CHAP. 23,14, JUSQU’AU VERSET 29) Analyse. 1. C. 1. Corps. "
             "HOMÉLIE LXXIV. [ modifier ] D. (CHAP. 21, 1-5) Analyse. 1. D. 1. Corps.")
        unites, ignorees = corpus.decouper_homelies(t, "Mt", "u", nb_chapitres=28)
        self.assertEqual([u["homelie"] for u in unites], ["LXXI", "LXXIII"])
        self.assertEqual(ignorees, ["LXXII", "LXXIV"])


class PagesSuccessivesTests(unittest.TestCase):
    def test_etat_transmis_et_doublons_ignores(self) -> None:
        p1 = "HOMÉLIE L. [ modifier ] A. (CHAP. 7, VERS. 25, JUSQU’AU VERS. 36) Analyse. 1. A. 1. Corps."
        p2 = ("HOMÉLIE L. [ modifier ] A. (VERS. 25, 26, 27, JUSQU’AU VERS. 36) Analyse. 1. A. 1. Corps. "
              "HOMÉLIE LI. [ modifier ] B. (VERSET 37, 38, JUSQU’AU VERS. 44) Analyse. 1. B. 1. Corps.")
        u1, _ = corpus.decouper_homelies(p1, "Jn", "u1", nb_chapitres=21)
        u2, ig2 = corpus.decouper_homelies(p2, "Jn", "u2", nb_chapitres=21, precedentes=u1)
        self.assertEqual([(u["homelie"], u["debut"]) for u in u2], [("LI", [7, 37])])
        self.assertEqual(ig2, [])


class ChaineRompueTests(unittest.TestCase):
    def test_pas_d_heritage_apres_une_homelie_ecartee(self) -> None:
        t = ("HOMÉLIE LXXXIV. [ modifier ] A. (CHAP. 19, VERS. 16, JUSQU’AU VERS. 42) Analyse. 1. A. 1. Corps. "
             "HOMÉLIE LXXXV. [ modifier ] B. SANS RÉFÉRENCE. Analyse. 1. B. 1. Corps. "
             "HOMÉLIE LXXXVI. [ modifier ] C. (VERS. 30, JUSQU’AU VERS. 40) Analyse. 1. C. 1. Corps. "
             "HOMÉLIE LXXXVII. [ modifier ] D. (CHAP. 21, VERS. 1, JUSQU’AU VERS. 14) Analyse. 1. D. 1. Corps.")
        unites, ignorees = corpus.decouper_homelies(t, "Jn", "u", nb_chapitres=21)
        self.assertEqual([u["homelie"] for u in unites], ["LXXXIV", "LXXXVII"])
        self.assertEqual(ignorees, ["LXXXV", "LXXXVI"])


    def test_introduction_en_tete_de_livre_ne_rompt_pas(self) -> None:
        t = ("HOMÉLIE I. [ modifier ] TRADUCTION REVUE. ANALYSE. 1. Éloge. 1. Corps. "
             "HOMÉLIE II. [ modifier ] AU COMMENCEMENT. (VERSET 1) ANALYSE. 1. A. 1. Corps.")
        unites, ignorees = corpus.decouper_homelies(t, "Jn", "u", nb_chapitres=21)
        self.assertEqual([(u["homelie"], u["debut"]) for u in unites], [("II", [1, 1])])
        self.assertEqual(ignorees, ["I"])


class SuiteSansDepartTests(unittest.TestCase):
    def test_jusquau_seul_reprend_apres_la_precedente(self) -> None:
        t = ("HOMÉLIE V. [ modifier ] A. (VERSET 3, JUSQU’AU VERSET 6) Analyse. 1. A. 1. Corps. "
             "HOMÉLIE VI. [ modifier ] B. (JUSQU’AU VERSET 9) Analyse. 1. B. 1. Corps. "
             "HOMÉLIE VII. [ modifier ] C. (VERSET 9) Analyse. 1. C. 1. Corps. "
             "HOMÉLIE VIII. [ modifier ] D. (JUSQU’AU VERSET 9) Analyse. 1. D. 1. Corps.")
        unites, ignorees = corpus.decouper_homelies(t, "Jn", "u", nb_chapitres=21)
        self.assertEqual(ignorees, [])
        self.assertEqual([(u["debut"], u["fin"]) for u in unites],
                         [([1, 3], [1, 6]), ([1, 7], [1, 9]), ([1, 9], [1, 9]), ([1, 9], [1, 9])])


class NettoyageTests(unittest.TestCase):
    def test_marqueur_modifier_toutes_variantes(self) -> None:
        t = ("HOMÉLIE V. [\xa0modifier\xa0] A. (II, 11, 12 JUSQU’À 16) Analyse. [modifier] "
             "1 et 2. De la vocation des gentils. 3 et 4. Des rapports de l’âme. 1. Bien des choses montrent.")
        u = corpus.decouper_homelies(t, "Ep", "u")[0][0]
        self.assertNotIn("modifier", u["lemme"] + u["analyse"] + u["texte"])
        self.assertEqual(u["analyse"], "1 et 2. De la vocation des gentils. 3 et 4. Des rapports de l’âme.")
        self.assertTrue(u["texte"].startswith("1. Bien des choses montrent."))


class CorrectionsTests(unittest.TestCase):
    def test_corrections_appliquees_et_motivees(self) -> None:
        unites = [{"homelie": "LXXXVII", "debut": [19, 24], "fin": [21, 15]},
                  {"homelie": "LXXXVIII", "debut": [21, 15], "fin": [21, 25]}]
        corrections = {"LXXXVII": {"debut": [20, 24], "fin": [21, 15], "motif": "Thomas : Jn 20, 24"}}
        corpus.appliquer_corrections(unites, corrections)
        self.assertEqual(unites[0]["debut"], [20, 24])
        self.assertEqual(unites[0]["correction"], "Thomas : Jn 20, 24")
        self.assertNotIn("correction", unites[1])

    def test_fichier_de_corrections_jean(self) -> None:
        c = json.loads((corpus.TEXTES / "chrysostome" / "corrections.json").read_text(encoding="utf-8"))["Jn"]
        self.assertEqual(c["LXXXVII"]["debut"], [20, 24])
        self.assertTrue(all(v.get("motif") for v in c.values()))


class AbreviationsPhilippiensTests(unittest.TestCase):
    def test_ch_abrege(self) -> None:
        self.assertEqual(corpus.parser_reference("(CH. 1,8 – 11 JUSQU’À 19)", None), ((1, 8), (1, 19), False))
        self.assertEqual(corpus.parser_reference("(CH. 1,18-20)", None), ((1, 18), (1, 20), False))

    def test_homelie_premiere(self) -> None:
        t = ("HOMÉLIE PREMIÈRE. [ modifier ] PAUL ET TIMOTHÉE. (CH. 1,1-7) Analyse. 1. A. 1. Corps. "
             "HOMÉLIE II. [ modifier ] CAR DIEU M’EST TÉMOIN. (CH. 1,8 – 11 JUSQU’À 19) Analyse. 1. B. 1. Corps.")
        unites, ignorees = corpus.decouper_homelies(t, "Ph", "u", nb_chapitres=4)
        self.assertEqual([(u["id"], u["debut"], u["fin"]) for u in unites],
                         [("chrysostome-Ph-I", [1, 1], [1, 7]), ("chrysostome-Ph-II", [1, 8], [1, 19])])


PSAUMES = (
    "Saint Augustin Discours sur les psaumes : Psaumes XI à XX Œuvres complètes ( éd. Raulx, 1864) "
    "DISCOURS SUR LE PSAUME 17 [ modifier ] CHANT DE DÉLIVRANCE. [ modifier ] Le Christ et l’Église chantent "
    "leur délivrance. POUR LA FIN, AU SERVITEUR DU SEIGNEUR (Ps. 17,1). [ modifier ] 1. Je vous aimerai, "
    "Seigneur, ma force. Corps du discours dix-sept. "
    "PREMIER DISCOURS SUR LE PSAUME 18. [ modifier ] LE VERBE DE DIEU. [ modifier ] Argument. "
    "(Ps. 18). 1. Corps du premier discours sur dix-huit. "
    "DEUXIÈME DISCOURS SUR LE MÊME PSAUME. [ modifier ] Argument deux. 1. Corps du second discours. "
    "DISCOURS SUR LE PSAUME XII. [ modifier ] EN DÉSORDRE. Argument. 1. Corps. "
    "DISCOURS SUR LE PSAUME XIX. [ modifier ] LE CHRIST DANS SA PASSION. Argument. 1. Corps du dix-neuf."
)


class AugustinPsaumesTests(unittest.TestCase):
    def test_decoupe_les_discours(self) -> None:
        unites, ignorees = corpus.decouper_discours_psaumes(PSAUMES, "Ps", "u")
        self.assertEqual([(u["id"], u["debut"], u["fin"]) for u in unites], [
            ("augustin-Ps-17", [17, 1], [17, 999]),
            ("augustin-Ps-18", [18, 1], [18, 999]),
            ("augustin-Ps-18-2", [18, 1], [18, 999]),
            ("augustin-Ps-19", [19, 1], [19, 999]),
        ])
        self.assertEqual(ignorees, ["12"])  # numéro qui recule : jamais deviné
        u = unites[0]
        self.assertEqual(u["lemme"], "CHANT DE DÉLIVRANCE.")
        self.assertIn("Le Christ et l’Église chantent leur délivrance.", u["analyse"])
        self.assertTrue(u["texte"].startswith("1. Je vous aimerai, Seigneur, ma force."))
        self.assertNotIn("DISCOURS SUR LE PSAUME 18", u["texte"])
        self.assertEqual(u["numero"], 17)

    def test_titres(self) -> None:
        unites, _ = corpus.decouper_discours_psaumes(PSAUMES, "Ps", "u")
        titres = [corpus.AUTEURS["augustin"].titre(u) for u in unites]
        self.assertEqual(titres[:3], ["Discours sur le psaume 17", "Discours sur le psaume 18",
                                      "Discours sur le psaume 18 (2e discours)"])

    def test_etendue_des_psaumes_numerotation_grecque(self) -> None:
        self.assertEqual(corpus.etendue("Ps 17 (18), 2-3, 4.20, 47.51ab"), ("Ps", (17, 1), (17, 999)))
        self.assertEqual(corpus.etendue("Ps 22, 1-6"), ("Ps", (22, 1), (22, 999)))


class MultiAuteursTests(unittest.TestCase):
    def test_un_jour_croise_plusieurs_auteurs_une_page_chacun(self) -> None:
        lues = []

        def page(nom: str, cache: Path) -> str:
            lues.append(nom)
            return "<p>" + (PSAUMES if "psaumes" in nom.lower() else TEXTE) + "</p>"
        with tempfile.TemporaryDirectory() as tmp, patch("lectionnaire.tradition.corpus._html_de_la_page", side_effect=page):
            extraits = corpus.preparer(["Rm 1, 8-10", "Ps 17 (18), 2-3"], racine=Path(tmp),
                                       cache=Path(tmp) / "c")
            self.assertEqual([(u["auteur"], u["id"]) for u in extraits],
                             [("chrysostome", "chrysostome-Rm-II"), ("augustin", "augustin-Ps-17")])
            self.assertTrue((Path(tmp) / "augustin" / "passages" / "augustin-Ps-17.json").exists())
        self.assertEqual(lues, ["Commentaire sur l’Épître de saint Paul aux Romains",
                                "Discours sur les psaumes (Augustin)/Psaumes XI à XX"])

    def test_page_du_psaume(self) -> None:
        a = corpus.AUTEURS["augustin"]
        self.assertEqual(a.pages_pour("Ps", 17), ["Discours sur les psaumes (Augustin)/Psaumes XI à XX"])
        self.assertEqual(a.pages_pour("Ps", 150), ["Discours sur les psaumes (Augustin)/Psaumes CXLI à CL"])
        self.assertEqual(a.pages_pour("Ps", 10), ["Discours sur les psaumes (Augustin)/Psaumes I à X"])
        self.assertEqual(len(corpus.AUTEURS["chrysostome"].pages_pour("Mt", 22)), 3)  # livre entier

    def test_registre(self) -> None:
        a = corpus.AUTEURS["augustin"]
        self.assertEqual(a.nom, "Augustin d’Hippone")
        self.assertEqual(a.oeuvre, "augustin-enarrationes")
        self.assertEqual(a.credit, "éd. Raulx (1864), Wikisource, CC BY-SA")
        self.assertEqual(corpus.AUTEURS["chrysostome"].credit, "trad. Jeannin (1864-1867), Wikisource, CC BY-SA")

class PrioritePreparerTests(unittest.TestCase):
    def test_derniere_lecture_d_abord_un_passage_par_lecture(self) -> None:
        texte = ("HOMÉLIE I. [ modifier ] A. (CHAP. I, VERS. 1 JUSQU’À 7) Analyse. 1. A. 1. Corps. "
                 "HOMÉLIE II. [ modifier ] B. (8 JUSQU’A 17) Analyse. 1. B. 1. Corps. "
                 "HOMÉLIE III. [ modifier ] C. (CHAP. II, VERS. 1 JUSQU’À 16) Analyse. 1. C. 1. Corps.")
        with tempfile.TemporaryDirectory() as tmp, \
                patch("lectionnaire.tradition.corpus._html_de_la_page", return_value="<p>" + texte + "</p>"):
            extraits = corpus.preparer(["Rm 1, 1-17", "Rm 2, 1-5"], racine=Path(tmp), cache=Path(tmp) / "c")
        # Rm 1, 1-17 : l'homélie II (8-17) recouvre mieux la lecture que la I (1-7).
        self.assertEqual([u["id"] for u in extraits], ["chrysostome-Rm-III", "chrysostome-Rm-II"])


if __name__ == "__main__":
    unittest.main()


class AncreWikisourceTests(unittest.TestCase):
    """Une page Wikisource regroupe plusieurs homélies : le lien vise la bonne."""

    IDS = ["headertemplate", "HOMÉLIE_XL", "ANALYSE.", "HOMÉLIE_XLI", "HOMÉLIE_L.", "HOMÉLIE_LI."]

    def test_homelie_exacte(self) -> None:
        self.assertEqual(corpus.ancre_passage({"auteur": "chrysostome", "homelie": "L"}, self.IDS), "HOMÉLIE_L.")
        self.assertEqual(corpus.ancre_passage({"auteur": "chrysostome", "homelie": "XL"}, self.IDS), "HOMÉLIE_XL")

    def test_appel_de_note_dans_l_ancre(self) -> None:
        self.assertEqual(corpus.ancre_passage({"auteur": "chrysostome", "homelie": "IX"},
                                              ["HOMÉLIE_IX[8].", "HOMÉLIE_XIX."]), "HOMÉLIE_IX[8].")
        self.assertEqual(corpus.ancre_passage({"auteur": "augustin", "numero": 94, "rang": 1},
                                              ["DISCOURS_SUR_LE_PSAUME_94[191]."]), "DISCOURS_SUR_LE_PSAUME_94[191].")

    def test_homelie_absente(self) -> None:
        self.assertIsNone(corpus.ancre_passage({"auteur": "chrysostome", "homelie": "IX"}, self.IDS))

    def test_psaume_augustin_arabe_ou_romain(self) -> None:
        ids = ["DISCOURS_SUR_LE_PSAUME_84", "SERMON_AU_PEUPLE.", "DISCOURS_SUR_LE_PSAUME_LXXXV."]
        self.assertEqual(corpus.ancre_passage({"auteur": "augustin", "numero": 84, "rang": 1}, ids),
                         "DISCOURS_SUR_LE_PSAUME_84")
        self.assertEqual(corpus.ancre_passage({"auteur": "augustin", "numero": 85, "rang": 1}, ids),
                         "DISCOURS_SUR_LE_PSAUME_LXXXV.")

    def test_ids_de_titres(self) -> None:
        html = '<h3 id="HOMÉLIE_L." class="x"><span id="HOM.C3.89LIE_L."></span> HOMÉLIE L.</h3><p id="321">'
        self.assertEqual(corpus.ids_de_titres(html), ["HOMÉLIE_L."])

    def test_lire_ancre_les_passages(self) -> None:
        html = '<h3 id="HOMÉLIE_L.">HOMÉLIE L.</h3>'
        unite = {"id": "chrysostome-Mt-L", "livre": "Mt", "homelie": "L", "debut": [14, 23],
                 "fin": [14, 999], "source_url": "https://fr.wikisource.org/wiki/P"}
        faux = dataclasses.replace(corpus.AUTEURS["chrysostome"], decouper=lambda *a, **k: ([unite], []),
                                   choisir_pages=lambda *a: ["P"])
        with patch("lectionnaire.tradition.corpus._html_de_la_page", return_value=html), \
                patch("lectionnaire.tradition.corpus._texte_de_html", return_value=""), \
                patch.dict(corpus.AUTEURS, {"chrysostome": faux}):
            u, = corpus._lire("chrysostome", "Mt", 14, Path(tempfile.gettempdir()))
        self.assertEqual(u["source_url"], "https://fr.wikisource.org/wiki/P#HOMÉLIE_L.")


class CalvinCorpusTests(unittest.TestCase):
    """Calvin est importé une fois depuis les PDF : la nuit ne lit que le dépôt."""

    def test_concordance_trouvee_depuis_marc(self) -> None:
        # Mc 2, 1-12 servait d'exemple : ce passage avait ses deux colonnes mêlées
        # et n'est plus importé. Mc 10, 13-16 est lu proprement.
        self.assertTrue(corpus.passages_pour("Mc 10, 13-16", corpus.charger_passages("calvin")))

    def test_epitre_trouvee(self) -> None:
        u, = corpus.passages_pour("Ga 4, 4-7", corpus.charger_passages("calvin"))[:1]
        self.assertEqual(u["livre"], "Ga")
        self.assertEqual(u["debut"][0], 4)
        self.assertLessEqual(u["debut"][1], 7)

    def test_preparer_ne_lit_jamais_le_reseau_pour_calvin(self) -> None:
        appels = []
        def lire(cle, *a, **k):
            appels.append(cle)
            return []
        with tempfile.TemporaryDirectory() as tmp, patch("lectionnaire.tradition.corpus._lire", side_effect=lire):
            choisis = corpus.preparer(["Ga 4, 4-7"], racine=Path(tmp), reseau=True)
        self.assertNotIn("calvin", appels)
        self.assertEqual(choisis, [])  # dépôt vide : rien, et pas de réseau

    def test_calvin_dans_le_depot_choisi_sans_reseau(self) -> None:
        def lire(cle, *a, **k):
            self.assertNotEqual(cle, "calvin")
            return []
        with patch("lectionnaire.tradition.corpus._lire", side_effect=lire):
            choisis = corpus.preparer(["Ga 4, 4-7"], reseau=True)
        self.assertTrue([c for c in choisis if c["auteur"] == "calvin"])

    def test_lien_vers_la_page_du_pdf(self) -> None:
        from lectionnaire.tradition import sources
        u = corpus.passages_pour("Mt 6, 1-4", corpus.charger_passages("calvin"))[0]
        s = sources.resoudre(u["id"])
        self.assertEqual(s["auteur"], "Jean Calvin")
        self.assertRegex(s["url"], r"^https://www\.unige\.ch/theologie/numerisation/Calvin_NT/volume1\.pdf#page=\d+$")
        self.assertEqual(s["regime"], "domaine_public")

    def test_aucun_commentaire_vide(self) -> None:
        for unites in corpus.charger_passages("calvin").values():
            for u in unites:
                self.assertGreaterEqual(len(u["texte"]), 300, u["id"])

    def test_annonciation_ouvre_la_bonne_page(self) -> None:
        """Régression du 2026-12-20 : le lien menait au début de Luc 1 (p. 30)."""
        u = corpus.passages_pour("Lc 1, 26-38", corpus.charger_passages("calvin"))[0]
        self.assertEqual(u["page_pdf"], 45)
        self.assertIn("Vierge", u["texte"])


class PsaumeSansSigleTests(unittest.TestCase):
    """L'AELF écrit parfois « 88 (89), 2-3 » sans « Ps »."""

    def test_etendue(self) -> None:
        self.assertEqual(corpus.etendue("88 (89), 2-3, 4-5, 27.29"), ("Ps", (88, 1), (88, 999)))
        self.assertEqual(corpus.etendue("146 (147A), 1-2, 3-4"), ("Ps", (146, 1), (146, 999)))

    def test_eclairages(self) -> None:
        from lectionnaire.tradition import sources
        self.assertEqual(sources._passage("22 (23), 1-6"), sources._passage("Ps 22 (23), 1-6"))
        self.assertEqual(sources._passage("146 (147A), 1-2")[:2], ("Ps", 147))

    def test_reference_a_l_entree(self) -> None:
        from lectionnaire.bible import refs
        j = refs._parse_aelf("2026-12-20", {"messes": [{"lectures": [
            {"type": "psaume", "ref": "88 (89), 2-3, 4-5"}, {"type": "evangile", "ref": "Lc 1, 26-38"}]}]})
        self.assertEqual([l.reference_courte for l in j.lectures], ["Ps 88 (89), 2-3, 4-5", "Lc 1, 26-38"])
        self.assertEqual(j.lectures[0].reference, "Ps 88 (89), 2-3, 4-5")
        self.assertEqual(j.lectures[0].sigle, "Ps")
