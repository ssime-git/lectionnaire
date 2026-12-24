"""RIEN n'est inventé : blocs, contrôles du programme, seconde lecture, boucle."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lectionnaire.bible import mots
from lectionnaire.bible.ecriture import poser
from lectionnaire.controle import blocs, dossier, preuves, valider, verifier
from lectionnaire.redaction import generate, sections, verification
from lectionnaire.rendu import render

SOURCE = "chrysostome-Mt-L"


def _page() -> dict:
    """Une page stricte, petite mais complète, sur És 7, 9."""
    lecture = {
        "reference": "Is 7, 9", "classe": "", "etiquette": "Première lecture",
        "corps_html": '<span class="s">9</span> <button class="mot" data-g="g-c">croyez</button>',
        "gloses": [{"id": "g-c", "lemme": "croyez", "mots": ["H0539"],
                    "html": 'Le verbe <span class="gr">aman</span> veut dire soutenir.',
                    "aujourdhui": "Sur quoi t'appuies-tu ?"}],
    }
    poser(lecture)
    return {
        "date": "2026-12-22", "date_humaine": "22 décembre", "semaine": "", "ferie": "férie",
        "liturgie": {"nom": "violet", "hex": "#000000", "hex_sombre": "#ffffff"}, "deuterocanonique": False,
        "titre": "Tenir", "titre_html": "Tenir", "sous_titre": "Croire, c'est tenir.",
        "traduction_globale": "Louis Segond 1910", "references_brutes": "Is 7, 9",
        "gravure_alt": "un pilier", "gravure_svg": "", "citations": "sourcees", "preuves": "strictes",
        "veille": [], "suite_hier": None, "lectures": [lecture],
        "contexte": [{"titre": "Samarie", "corps_html": "Le verset nomme Samarie."}],
        "analogie": {"titre": "Appui", "variantes": ["Tu doutes.", "Tu attends.", "Tu pries."], "choisi": 0},
        "invitation": {"intro": "Lis.", "geste": "Écris.", "note": "Garde."}, "question": "Où tiens-tu ?",
        "racines": [{"titre": "La foi", "corps_html": "La foi vient de ce qu'on entend.", "attribution": "Rm 10, 17"}],
        "carnet": [], "videos": [], "pauses": [], "passages_tradition": [],
    }


def _glose(page: dict, html: str) -> list[str]:
    page["lectures"][0]["gloses"][0]["html"] = html
    bloc = next(b for b in blocs.blocs(page) if b.cle == "glose-0-g-c")
    return preuves.fautes(bloc, dossier.depuis_contrat(page))


def _verificateur(refuser: str = "", extrait: str = "La Samarie est la tête d’Éphraïm"):
    """Un faux vérificateur : prouve les savoirs, refuse les phrases qui contiennent `refuser`."""
    def appel(systeme: str, demande: str) -> dict:
        sortie = []
        for b in json.loads(demande)["blocs"]:
            phrases = []
            for n, p in b["phrases"].items():
                if refuser and refuser in p:
                    phrases.append({"n": int(n), "verdict": "refusee", "motif": "absent"})
                else:
                    phrases.append({"n": n, "verdict": "prouvee", "extrait": extrait})
            sortie.append({"cle": b["cle"], "phrases": phrases})
        return {"blocs": sortie}
    return appel


class MotsTests(unittest.TestCase):
    def test_mots_du_verset_et_lexique(self) -> None:
        self.assertIn("H0539", [m["strong"] for m in mots.mots_de("Is 7, 9")])
        self.assertIn("support", mots.fiche("H0539")["definition"])

    def test_deuterocanonique_sans_mots(self) -> None:
        self.assertEqual(mots.mots_de("Sg 3, 1"), [])


class BlocsTests(unittest.TestCase):
    def test_tout_texte_redige_est_dans_un_bloc(self) -> None:
        """Chaque champ rédigé reçoit un jeton : aucun ne doit échapper au contrôle."""
        page = _page()
        page["suite_hier"] = "x"
        page["videos"] = [{"id": "v", "lecture": "Is 7, 9", "raison": "x", "groupe": "mot"}]
        page["pauses"] = [{"question": "x", "suite": "x"}]
        page["carnet"] = [{"question": "x", "reponse_html": "x", "sources": {"jour": [], "tradition": []}}]
        hors_controle = {
            "date", "date_humaine", "semaine", "ferie", "nom", "hex", "hex_sombre", "traduction_globale",
            "references_brutes", "gravure_svg", "citations", "preuves", "reference", "classe", "etiquette", "id",
            "groupe", "attribution",
            "lecture@videos", "raison",      # composées par le programme, hors vérification (voir SectionsTests)
 "traduction", "texte_biblique", "mots",
            "corps_html@lectures",           # texte biblique, comparé au dépôt
            "titre_html", "lemme",           # ramenés au titre et au mot du verset
        }
        jetons: dict[str, str] = {}

        def marquer(x, cle="", parent=""):
            if isinstance(x, dict):
                return {k: marquer(v, k, cle) for k, v in x.items()}
            if isinstance(x, list):
                return [marquer(v, cle, parent) for v in x]
            if not isinstance(x, str) or cle in hors_controle or f"{cle}@{parent}" in hors_controle:
                return x
            jeton = f"jeton{len(jetons)}z"
            jetons[jeton] = f"{parent}.{cle}"
            return jeton
        vus = " ".join(b.texte for b in blocs.blocs(marquer(page)))
        self.assertEqual([ou for j, ou in jetons.items() if j not in vus], [])
        self.assertGreater(len(jetons), 18)

    def test_empreinte_ignore_le_choix_de_l_analogie(self) -> None:
        page = _page()
        avant = blocs.empreinte(page)
        page["analogie"]["choisi"] = 2
        self.assertEqual(blocs.empreinte(page), avant)
        page["question"] = "Autre ?"
        self.assertNotEqual(blocs.empreinte(page), avant)

    def test_retirer_une_glose_garde_le_texte(self) -> None:
        page = _page()
        next(b for b in blocs.blocs(page) if b.cle == "glose-0-g-c").retirer()
        self.assertEqual(page["lectures"][0]["gloses"], [])
        self.assertNotIn("<button", page["lectures"][0]["corps_html"])
        self.assertIn("croyez", page["lectures"][0]["corps_html"])


class DossierTests(unittest.TestCase):
    def test_references_citees(self) -> None:
        self.assertEqual(dossier.references_citees("Voir Rm 10, 19 et Is 14, 13-15, puis En 2017, 3 fois."),
                         ["Rm 10, 19", "Is 14, 13-15"])

    def test_alentours(self) -> None:
        self.assertEqual(list(dossier.monter(["Is 7, 9"], []).alentours), ["Is 7, 1-8", "Is 7, 10-17"])

    def test_source_lue_dans_le_depot(self) -> None:
        d = dossier.monter(["Mt 14, 27"], [SOURCE, "inconnue"])
        self.assertEqual(list(d.sources), [SOURCE])
        self.assertLessEqual(len(d.sources[SOURCE]["extrait"]), dossier.EXTRAIT)
        self.assertIn("éditorial", dossier.texte_de_la_source("lewis-charite"))


class PreuvesTests(unittest.TestCase):
    def test_glose_fondee(self) -> None:
        self.assertEqual(_glose(_page(), 'Le verbe <span class="gr">aman</span>, soutenir (Rm 10, 17).'), [])

    def test_ce_qui_est_invente_est_refuse(self) -> None:
        cas = {
            'Le mot <span class="gr">shalom</span>.': "mot original",
            "Les rabbins y lisaient une promesse.": "rabbins",
            "Les Pères y ont vu le Christ.": "Pères",
            "Calvin y voit la foi.": "Calvin",
            "La Septante traduit autrement.": "septante",
            "En 734, Achaz tremble.": "734",
            "Au VIIIe siècle, Achaz tremble.": "siècle",
            "Il dit « ayez confiance et vous serez tous sauvés demain ».": "citation introuvable",
            "Voir Rm 45, 3.": "Rm 45, 3",
        }
        for html, attendu in cas.items():
            self.assertTrue(any(attendu in f for f in _glose(_page(), html)), (html, _glose(_page(), html)))

    def test_resume_de_notre_fiche_jamais_cite_comme_l_auteur(self) -> None:
        page = _page()
        page["lectures"][0]["reference"] = "Lc 1, 46-55"
        fiche = dossier.texte_de_la_source("bonhoeffer-magnificat-dieu-des-petits")
        phrase = " ".join(fiche.split()[:9])
        for corps, refusee in ((f"Il écrit : « {phrase} ».", True), (f"Pour lui, {phrase}.", False)):
            page["racines"][0] = {"titre": "R", "corps_html": corps, "source": "bonhoeffer-magnificat-dieu-des-petits"}
            bloc = next(b for b in blocs.blocs(page) if b.cle == "racine-0")
            fautes = preuves.fautes(bloc, dossier.depuis_contrat(page))
            self.assertEqual(any("pas les mots de l'auteur" in f for f in fautes), refusee, fautes)

    def test_anglais_du_lexique_refuse(self) -> None:
        self.assertTrue(any("anglais" in f for f in _glose(_page(), "Le verbe veut dire « be faithful ».")))

    def test_numero_strong_hors_de_la_page(self) -> None:
        self.assertTrue(any("Strong" in f for f in _glose(_page(), "Le verbe H0539.")))

    def test_mots_ordinaires_acceptes(self) -> None:
        self.assertEqual(_glose(_page(), "Nos pères ont connu le temps pascal, comme toi."), [])

    def test_mot_d_un_autre_verset_refuse(self) -> None:
        page = _page()
        page["lectures"][0]["gloses"][0]["mots"] = ["G4100"]
        self.assertTrue(any("G4100" in f for f in _glose(page, "Croire.")))

    def test_racine_sans_source_refusee(self) -> None:
        page = _page()
        page["racines"][0] = {"titre": "Note", "corps_html": "Un usage ancien.", "attribution": "Note historique"}
        bloc = next(b for b in blocs.blocs(page) if b.cle == "racine-0")
        self.assertTrue(any("sans source" in f for f in preuves.fautes(bloc, dossier.depuis_contrat(page))))


class SecondeLectureTests(unittest.TestCase):
    def _controler(self, appel) -> tuple:
        page = _page()
        return verifier.controler(blocs.blocs(page), dossier.depuis_contrat(page), appel)

    def test_tout_prouve(self) -> None:
        refus, trouvees, _ = self._controler(_verificateur())
        self.assertEqual(refus, {})
        self.assertEqual(trouvees["glose-0-g-c"][0]["extrait"], "La Samarie est la tête d’Éphraïm")

    def test_extrait_absent_du_dossier_refuse(self) -> None:
        refus, *_ = self._controler(_verificateur(extrait="une preuve que le modèle invente"))
        self.assertIn("preuve introuvable", refus["glose-0-g-c"][0])

    def test_mot_seul_ne_prouve_rien(self) -> None:
        self.assertIn("glose-0-g-c", self._controler(_verificateur(extrait="Samarie"))[0])

    def test_phrase_sans_verdict_refusee(self) -> None:
        refus, *_ = self._controler(lambda *_: {"blocs": [{"cle": "question", "phrases": []}]})
        self.assertIn("question", refus)
        self.assertIn("glose-0-g-c", refus)

    def test_phrase_libre_d_un_savoir_gardee_pour_l_humain(self) -> None:
        def mixte(_, demande):
            sortie = []
            for b in json.loads(demande)["blocs"]:
                phrases = [{"n": n, "verdict": "libre"} for n in b["phrases"]]
                phrases[0] = {"n": 1, "verdict": "prouvee", "extrait": "La Samarie est la tête d’Éphraïm"}
                sortie.append({"cle": b["cle"], "phrases": phrases})
            return {"blocs": sortie}
        page = _page()
        page["contexte"][0]["corps_html"] = "Le verset nomme Samarie. On peut y voir une ville fière."
        refus, trouvees, _ = verifier.controler(blocs.blocs(page), dossier.depuis_contrat(page), mixte)
        self.assertNotIn("contexte-0", refus)
        self.assertEqual(trouvees["contexte-0"][-1], {"phrase": "On peut y voir une ville fière.", "libre": True})

    def test_savoir_tout_libre_refuse(self) -> None:
        def libre(_, demande):
            return {"blocs": [{"cle": b["cle"], "phrases": [{"n": n, "verdict": "libre"} for n in b["phrases"]]}
                              for b in json.loads(demande)["blocs"]]}
        refus, *_ = self._controler(libre)
        self.assertEqual(set(refus), {"glose-0-g-c", "contexte-0", "racine-0"})

    def test_reponse_illisible_leve(self) -> None:
        with self.assertRaises(verifier.VerificationIndisponible):
            self._controler(lambda *_: {"autre": 1})


class BoucleTests(unittest.TestCase):
    def _appel(self, refuser: str, reecriture: dict | None):
        verdict = _verificateur(refuser)

        def appel(systeme: str, demande: str) -> dict:
            if systeme == verification.REECRIVAIN:
                self.reecritures += 1
                return {"blocs": [{"cle": b["cle"], **(reecriture or {"textes": b["textes"]})}
                                  for b in json.loads(demande)["blocs"]]}
            return verdict(systeme, demande)
        self.reecritures = 0
        return appel

    def test_page_acceptee(self) -> None:
        page = verification.derouler(_page(), self._appel("", None))
        v = page["verification"]
        self.assertEqual((v["etat"], v["retires"], v["reecrits"]), ("faite", [], []))
        self.assertTrue(verification.a_jour(page))
        self.assertEqual(valider._verification_absente(page), [])

    def test_reverification_garde_alertes_et_essais(self) -> None:
        page = _page()
        page["verification"] = {"alertes": ["Pas de bois gravé."], "essais": {"nombre": 2, "echecs": ["x"]},
                                "retires": [{"quoi": "ancien", "motif": "ancien"}]}
        v = verification.derouler(page, self._appel("", None))["verification"]
        self.assertEqual((v["alertes"], v["essais"]["nombre"], v["retires"]), (["Pas de bois gravé."], 2, []))

    def test_bloc_refuse_puis_reecrit(self) -> None:
        page = _page()
        page["contexte"][0]["corps_html"] = "Une INVENTION."
        neuf = {"textes": {"titre": "Samarie", "corps_html": "Le verset nomme Samarie."}}
        verification.derouler(page, self._appel("INVENTION", neuf))
        self.assertEqual(page["contexte"][0]["corps_html"], "Le verset nomme Samarie.")
        self.assertEqual(page["verification"]["reecrits"], ["contexte « Samarie »"])

    def test_bloc_toujours_refuse_retire(self) -> None:
        page = _page()
        page["lectures"][0]["gloses"][0]["html"] = "Une INVENTION."
        verification.derouler(page, self._appel("INVENTION", None))
        self.assertEqual(self.reecritures, verification.TOURS - 1)
        self.assertEqual(page["lectures"][0]["gloses"], [])
        self.assertEqual([r["quoi"] for r in page["verification"]["retires"]], ["glose « croyez »"])
        self.assertNotIn("INVENTION", json.dumps([b.textes for b in blocs.blocs(page)]))

    def test_bloc_indispensable_refuse_arrete_tout(self) -> None:
        page = _page()
        page["question"] = "Une INVENTION ?"
        with self.assertRaises(verification.PageRefusee):
            verification.derouler(page, self._appel("INVENTION", None))
        self.assertNotIn("verification", page)

    def test_texte_humain_jamais_reecrit(self) -> None:
        page = _page()
        page["contexte"][0]["corps_html"] = "Une INVENTION."
        avant = copy.deepcopy(page)
        with self.assertRaisesRegex(verification.PageRefusee, "INVENTION"):
            verification.derouler(page, self._appel("INVENTION", None), reecrire=False)
        self.assertEqual(page, avant)

    def test_panne_du_verificateur_leve_sans_seconde_relance(self) -> None:
        # Les relances d'une panne de Claude vivent dans moteurs.py : pas ici.
        with patch("lectionnaire.redaction.verification._appel", side_effect=RuntimeError("panne")) as appel:
            with self.assertRaises(verifier.VerificationIndisponible):
                verification.derouler(_page())
        self.assertEqual(appel.call_count, 1)

    def test_reponse_illisible_redemandee(self) -> None:
        with patch("lectionnaire.redaction.verification._appel", return_value="pas du JSON") as appel:
            with self.assertRaises(verifier.VerificationIndisponible):
                verification.derouler(_page())
        self.assertEqual(appel.call_count, verification.RELECTURES_JSON + 1)

    def test_champs_deterministes(self) -> None:
        self.assertLessEqual({"verification", "preuves", "veille"}, set(generate.CHAMPS_DETERMINISTES))


class MemoireTests(unittest.TestCase):
    """Les verdicts acquis survivent d'un lancement à l'autre ; second avis avant refus."""

    def _compteur(self, refuser: str = "", premier_refus: str = "", fonde: bool = False):
        """Un faux appel qui compte les blocs envoyés au vérificateur. `refuser` : refus à chaque fois ;
        `premier_refus` : refus la première fois seulement (un avis qui diverge) ; `fonde` : verdict de l'arbitre."""
        base, deja = _verificateur(refuser), set()
        self.jugements: list[str] = []
        self.arbitres: list[str] = []
        self.reecritures = 0

        def appel(systeme: str, demande: str) -> dict:
            if systeme == verification.ARBITRE:
                cles = [b["cle"] for b in json.loads(demande)["blocs"]]
                self.arbitres += cles
                return {"blocs": [{"cle": c, "fonde": fonde, "motif": "Anne a déjà l'enfant"} for c in cles]}
            if systeme == verification.REECRIVAIN:
                self.reecritures += 1
                return {"blocs": [{"cle": b["cle"], "textes": b["textes"]} for b in json.loads(demande)["blocs"]]}
            charge = json.loads(demande)
            self.jugements += [b["cle"] for b in charge["blocs"]]
            if premier_refus and premier_refus not in deja:
                deja.add(premier_refus)
                return _verificateur(premier_refus)(systeme, demande)
            return base(systeme, demande)
        return appel

    def _verifiee(self) -> dict:
        return verification.derouler(_page(), _verificateur())

    def test_page_inchangee_sans_appel(self) -> None:
        page = self._verifiee()
        avant = copy.deepcopy(page)
        appel = self._compteur()
        verification.derouler(page, appel)
        self.assertEqual(self.jugements, [])
        self.assertEqual(page, avant)

    def test_format_des_signatures(self) -> None:
        v = self._verifiee()["verification"]
        self.assertEqual(set(v["signatures"]), set(v["preuves"]))
        self.assertTrue(all(len(h) == 16 for h in v["signatures"].values()))
        self.assertEqual(v["divergences"], [])

    def test_bloc_retouche_seul_rejuge(self) -> None:
        page = self._verifiee()
        page["contexte"][0]["corps_html"] = "Le verset nomme Samarie encore."
        verification.derouler(page, self._compteur())
        self.assertEqual(self.jugements, ["contexte-0"])

    def test_extrait_disparu_du_dossier_rejuge(self) -> None:
        page = self._verifiee()
        page["verification"]["preuves"]["contexte-0"][0]["extrait"] = "un extrait qui n'est plus là"
        verification.derouler(page, self._compteur())
        self.assertEqual(self.jugements, ["contexte-0"])

    def test_refus_du_modele_contredit_par_le_second_avis(self) -> None:
        page = _page()
        appel = self._compteur(premier_refus="Samarie")
        verification.derouler(page, appel)
        self.assertEqual(self.reecritures, 0)
        v = page["verification"]
        self.assertEqual(v["retires"], [])
        self.assertEqual([d["quoi"] for d in v["divergences"]], ["contexte « Samarie »"])
        self.assertIn("absent", v["divergences"][0]["motif"])
        self.assertEqual(self.jugements.count("contexte-0"), 2)
        self.assertEqual(self.arbitres, ["contexte-0"])
        self.assertEqual(v["divergences"][0]["arbitre"], "Anne a déjà l'enfant")
        # La divergence survit à une revérification sans changement.
        verification.derouler(page, self._compteur())
        self.assertEqual(len(page["verification"]["divergences"]), 1)

    def test_premier_refus_fonde_selon_l_arbitre_reecrit_puis_retire(self) -> None:
        # #182 : la pause disait qu'Anne attendait encore, alors que le récit montre
        # l'enfant déjà né. Un second avis l'avait gardée ; l'arbitre la renvoie.
        page = _page()
        page["contexte"].append({"titre": "Anne", "corps_html": "Anne attend encore l'enfant."})
        base, motifs = self._compteur(premier_refus="attend encore", fonde=True), []

        def appel(systeme: str, demande: str) -> dict:
            if systeme == verification.REECRIVAIN:
                lot = json.loads(demande)["blocs"]
                motifs.extend(m for b in lot for m in b["motifs"])
                return {"blocs": [{"cle": b["cle"], "textes": {"titre": "Anne", "corps_html": "Anne rend l'enfant."}}
                                  for b in lot]}
            return base(systeme, demande)
        verification.derouler(page, appel)
        self.assertEqual(page["contexte"][1]["corps_html"], "Anne rend l'enfant.")
        self.assertEqual(motifs, ["« Anne attend encore l'enfant. » : absent", "arbitre : Anne a déjà l'enfant"])
        self.assertEqual(page["verification"]["divergences"], [])

    def test_arbitre_sans_verdict_clair_refuse(self) -> None:
        page = _page()
        base = self._compteur(premier_refus="Samarie")

        def appel(systeme: str, demande: str) -> dict:
            return {"blocs": []} if systeme == verification.ARBITRE else base(systeme, demande)
        with self.assertRaises(verification.PageRefusee):
            verification.derouler(page, appel, reecrire=False)

    def _interpretation(self, fonde: bool):
        """Le vérificateur juge « libre » une phrase du contexte ; l'arbitre tranche."""
        base = self._compteur(fonde=fonde)

        def appel(systeme: str, demande: str) -> dict:
            reponse = base(systeme, demande)
            if systeme == verifier.VERIFICATEUR:
                for b in reponse["blocs"]:
                    for p in b["phrases"]:
                        if b["cle"] == "contexte-0" and str(p["n"]) == "3":
                            p.update(verdict="libre", extrait="")
            if systeme == verification.REECRIVAIN:
                for b in reponse["blocs"]:
                    b["textes"] = {"titre": "Samarie", "corps_html": "Le verset nomme Samarie."}
            return reponse
        page = _page()
        page["contexte"][0]["corps_html"] = "Le verset nomme Samarie. On peut y voir une ville fière."
        return page, appel

    def test_interpretation_gardee_par_l_arbitre(self) -> None:
        page, appel = self._interpretation(fonde=False)
        verification.derouler(page, appel)
        libre = page["verification"]["preuves"]["contexte-0"][-1]
        self.assertEqual((libre["phrase"], libre["arbitre"]), ("On peut y voir une ville fière.", "Anne a déjà l'enfant"))
        texte = verifier.rapport(page)
        self.assertIn("Interprétation sans preuve gardée par l'arbitre", texte)
        self.assertNotIn("- [ ] Sans preuve", texte)

    def test_interpretation_refusee_par_l_arbitre_est_reecrite(self) -> None:
        page, appel = self._interpretation(fonde=True)
        verification.derouler(page, appel)
        self.assertIn("contexte-0", self.arbitres)
        self.assertEqual(self.reecritures, 1)
        self.assertEqual(page["contexte"][0]["corps_html"], "Le verset nomme Samarie.")

    def test_divergence_et_interpretation_posees_ensemble(self) -> None:
        page, appel_base = self._interpretation(fonde=False)
        page["contexte"][0]["corps_html"] += " Samarie divise."
        vues, premier = [], {"fait": False}

        def appel(systeme: str, demande: str) -> dict:
            if systeme == verification.ARBITRE:
                vues.extend(json.loads(demande)["blocs"])
            reponse = appel_base(systeme, demande)
            if systeme == verifier.VERIFICATEUR and not premier["fait"]:
                premier["fait"] = True
                for b in reponse["blocs"]:
                    for p in b["phrases"]:
                        if b["cle"] == "contexte-0" and str(p["n"]) == "4":
                            p.update(verdict="refusee", motif="absent")
            return reponse
        verification.derouler(page, appel)
        bloc = next(b for b in vues if b["cle"] == "contexte-0")
        self.assertEqual((bloc["refus"] != "", bloc["interpretations"]),
                         (True, ["On peut y voir une ville fière."]))

    def test_retouche_humaine_interpretation_non_arbitree(self) -> None:
        page, appel = self._interpretation(fonde=True)
        verification.derouler(page, appel, reecrire=False)
        self.assertEqual(self.arbitres, [])
        self.assertIn("- [ ] Sans preuve, jugé interprétation", verifier.rapport(page))

    def test_refus_confirme_par_les_deux_avis(self) -> None:
        page = _page()
        page["lectures"][0]["gloses"][0]["html"] = "Une INVENTION."
        verification.derouler(page, self._compteur("INVENTION"))
        self.assertEqual(self.reecritures, verification.TOURS - 1)
        self.assertEqual(page["lectures"][0]["gloses"], [])
        self.assertEqual(page["verification"]["divergences"], [])
        # un premier avis + un second, à chaque tour
        self.assertEqual(self.jugements.count("glose-0-g-c"), 2 * verification.TOURS)

    def test_refus_du_programme_sans_second_avis(self) -> None:
        page = _page()
        page["racines"][0] = {"titre": "Note", "corps_html": "Un usage ancien.", "attribution": "Note historique"}
        with self.assertRaises(verification.PageRefusee) as ctx:
            verification.derouler(page, self._compteur(), reecrire=False)
        self.assertEqual(ctx.exception.refuses, ["racine-0"])
        self.assertNotIn("racine-0", self.jugements)

    def test_extrait_introuvable_est_un_refus_du_programme(self) -> None:
        page = _page()
        refus, _, par_modele = verifier.controler(
            blocs.blocs(page), dossier.depuis_contrat(page), _verificateur(extrait="une preuve inventée"))
        self.assertIn("glose-0-g-c", refus)
        self.assertEqual(par_modele, set())

    def test_rapport_affiche_les_divergences(self) -> None:
        page = _page()
        verification.derouler(page, self._compteur(premier_refus="Samarie"))
        texte = verifier.rapport(page)
        self.assertIn("- Gardé, contexte « Samarie » : un premier refus (", texte)
        self.assertIn("écarté par l'arbitre : Anne a déjà l'enfant.", texte)
        self.assertNotIn("- [ ] Gardé", texte)
        # Une page d'avant l'arbitre garde sa case à cocher.
        del page["verification"]["divergences"][0]["arbitre"]
        self.assertIn("- [ ] Gardé malgré un premier refus du vérificateur, contexte « Samarie »",
                      verifier.rapport(page))

    def test_stabilite(self) -> None:
        self.assertEqual(verification.stabilite(_page(), self._compteur()), [])
        # Le contexte est refusé aux deux avis du premier passage seulement.
        jugements, base = [], _verificateur("Samarie")

        def appel(systeme: str, demande: str) -> dict:
            if any(b["cle"] == "contexte-0" for b in json.loads(demande)["blocs"]):
                jugements.append(1)
                if len(jugements) > 2:
                    return _verificateur()(systeme, demande)
            return base(systeme, demande)
        self.assertEqual(verification.stabilite(_page(), appel), ["contexte « Samarie »"])


class SectionsTests(unittest.TestCase):
    """Les minimums du contrat, la section régénérée, la raison des vidéos."""
    NEUF = {"contexte": [{"titre": "Samarie", "corps_html": "Le verset nomme Samarie."}]}

    def _appel(self, section: dict | None, refuser: str = "INVENTION"):
        verdict = _verificateur(refuser)
        self.vus: list[str] = []

        def appel(systeme: str, demande: str) -> dict:
            self.vus.append(systeme)
            if systeme == verification.REECRIVAIN:   # le modèle s'obstine
                return {"blocs": [{"cle": b["cle"], "textes": b["textes"]} for b in json.loads(demande)["blocs"]]}
            if systeme == sections.SECTION:
                return section or {}
            return verdict(systeme, demande)
        return appel

    def _page_sans_bon_contexte(self) -> dict:
        page = _page()
        page["contexte"][0]["corps_html"] = "Une INVENTION."
        return page

    def test_les_minimums_viennent_de_valider(self) -> None:
        self.assertIs(verification.SECTIONS, valider.SECTIONS)
        self.assertEqual(valider.SECTIONS, {"contexte": (1, 2), "racines": (1, 3)})
        with patch.dict(valider.SECTIONS, {"contexte": (2, 2)}):
            self.assertEqual(list(valider.fautes_de_sections(_page())), ["contexte"])
            self.assertTrue(any("contexte" in f for f in valider.valider_contrat(_page())))
        self.assertEqual(valider.fautes_de_sections(_page()), {})

    def test_retirer_le_dernier_contexte_regenere_la_section_puis_la_verifie(self) -> None:
        page = self._page_sans_bon_contexte()
        verification.derouler(page, self._appel(self.NEUF))
        self.assertEqual(self.vus.count(verification.REECRIVAIN), verification.TOURS - 1)
        self.assertEqual(self.vus.count(sections.SECTION), 1)
        # Après la section, un dernier appel : sa vérification.
        self.assertNotIn(self.vus[-1], (verification.REECRIVAIN, sections.SECTION))
        self.assertGreater(len(self.vus) - 1, self.vus.index(sections.SECTION))
        v = page["verification"]
        self.assertEqual((v["regeneres"], [r["quoi"] for r in v["retires"]]), (["contexte"], ["contexte « Samarie »"]))
        self.assertEqual(page["contexte"][0]["corps_html"], "Le verset nomme Samarie.")
        self.assertIn("contexte-0", v["preuves"])
        self.assertEqual(valider.valider_contrat(page), [])
        self.assertEqual(valider._verification_absente(page), [])

    def test_section_regeneree_refusee_refuse_la_page(self) -> None:
        page = self._page_sans_bon_contexte()
        mauvaise = {"contexte": [{"titre": "Autre", "corps_html": "Une INVENTION."}]}
        with self.assertRaisesRegex(verification.PageRefusee, "contexte rédigée de nouveau, toujours refusée"):
            verification.derouler(page, self._appel(mauvaise))
        self.assertEqual(self.vus.count(sections.SECTION), 1)   # pas de seconde chance

    def test_section_impossible_a_rediger_refuse_la_page(self) -> None:
        with self.assertRaisesRegex(verification.PageRefusee, "impossible à rédiger"):
            verification.derouler(self._page_sans_bon_contexte(), self._appel({"contexte": []}))

    def test_au_dessus_du_minimum_rien_n_est_regenere(self) -> None:
        page = self._page_sans_bon_contexte()
        page["contexte"].append({"titre": "Juda", "corps_html": "Le verset nomme Juda."})
        verification.derouler(page, self._appel(self.NEUF))
        self.assertNotIn(sections.SECTION, self.vus)
        self.assertEqual(page["verification"]["regeneres"], [])
        self.assertEqual([c["titre"] for c in page["contexte"]], ["Juda"])

    def test_le_minimum_de_valider_commande_la_regeneration(self) -> None:
        page = self._page_sans_bon_contexte()
        page["contexte"].append({"titre": "Juda", "corps_html": "Le verset nomme Juda."})
        with patch.dict(valider.SECTIONS, {"contexte": (2, 2)}):
            verification.derouler(page, self._appel(self.NEUF))
        self.assertEqual(page["verification"]["regeneres"], ["contexte"])
        self.assertEqual([c["titre"] for c in page["contexte"]], ["Juda", "Samarie"])

    def test_la_raison_d_une_video_n_est_pas_verifiee(self) -> None:
        page = _page()
        page["videos"] = [{"id": "v", "lecture": "Is 7, 9", "groupe": "mot",
                           "raison": "En lien avec Is 7, 9 : « Shema / Écouter »"}]
        envoyes: list[str] = []
        verdict = _verificateur()

        def appel(systeme: str, demande: str) -> dict:
            envoyes.extend(b["cle"] for b in json.loads(demande)["blocs"])
            return verdict(systeme, demande)
        v = verification.derouler(page, appel)["verification"]
        self.assertTrue(envoyes)
        self.assertFalse([c for c in envoyes + list(v["preuves"]) if c.startswith("video-")])
        self.assertFalse([b for b in blocs.blocs(page) if "raison" in b.champs])
        # Mais l'empreinte la suit : la retoucher à la main se voit.
        avant = blocs.empreinte(page)
        page["videos"][0]["raison"] = "Autre"
        self.assertNotEqual(blocs.empreinte(page), avant)


class CommandeTests(unittest.TestCase):
    def _lancer(self, page: dict, **k) -> tuple[int, dict]:
        with tempfile.TemporaryDirectory() as t, patch.object(verification, "JOURS", Path(t)), \
                patch("lectionnaire.redaction.verification._appel", **k):
            f = Path(t) / "2026-12-22.json"
            f.write_text(json.dumps(page), encoding="utf-8")
            return verification.main(["2026-12-22"]), json.loads(f.read_text(encoding="utf-8"))

    def test_retouche_revue_puis_enregistree(self) -> None:
        code, page = self._lancer(_page(), side_effect=lambda s, d: json.dumps(_verificateur()(s, d)))
        self.assertEqual(code, 0)
        self.assertTrue(verification.a_jour(page))

    def test_retouche_refusee_ne_touche_pas_au_fichier(self) -> None:
        page = _page()
        code, apres = self._lancer(page, side_effect=lambda s, d: json.dumps(_verificateur("Samarie")(s, d)))
        self.assertEqual((code, apres), (1, page))

    def test_rien_de_change_pas_d_appel(self) -> None:
        page = verification.derouler(_page(), _verificateur())
        page["analogie"]["choisi"] = 1
        self.assertEqual(self._lancer(page, side_effect=AssertionError("appel inutile"))[0], 0)

    def test_page_verifiee_avant_une_regle_de_langue_est_revue(self) -> None:
        page = _page()
        page["contexte"][0]["corps_html"] = "Le verset nommoit Samarie."
        page["verification"] = {"etat": "faite", "empreinte": blocs.empreinte(page)}
        self.assertTrue(verification.a_jour(page))
        code, _ = self._lancer(page, side_effect=lambda s, d: json.dumps(_verificateur()(s, d)))
        self.assertEqual(code, 1)

    def test_balise_dans_un_champ_de_texte_simple_est_otee(self) -> None:
        page = _page()
        glose = page["lectures"][0]["gloses"][0]
        glose["aujourdhui"] = 'Sur <span class="gr">quoi</span> t\'appuies-tu ?'
        html = glose["html"]
        page["verification"] = {"etat": "faite", "empreinte": blocs.empreinte(page)}
        with contextlib.redirect_stdout(io.StringIO()):
            verification.derouler(page, _verificateur())
        self.assertEqual(glose["aujourdhui"], "Sur quoi t'appuies-tu ?")
        self.assertEqual(glose["html"], html)
        bloc = next(b for b in blocs.blocs(page) if b.cle.startswith("aujourdhui"))
        bloc.ecrire({"aujourdhui": "<em>Et toi ?</em>"})
        self.assertEqual(glose["aujourdhui"], "Et toi ?")

    def test_page_ancienne_ignoree(self) -> None:
        self.assertEqual(self._lancer({"date": "x"}, side_effect=AssertionError("appel inutile"))[0], 0)


class ValiderStrictTests(unittest.TestCase):
    def _fautes(self, page: dict) -> list[str]:
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "j.json"
            f.write_text(json.dumps(page), encoding="utf-8")
            return valider.valider(f)

    def test_page_verifiee_valide(self) -> None:
        self.assertEqual(self._fautes(verification.derouler(_page(), _verificateur())), [])

    def test_page_non_verifiee_ou_modifiee_refusee(self) -> None:
        self.assertTrue(any("non vérifiée" in f for f in self._fautes(_page())))
        page = verification.derouler(_page(), _verificateur())
        page["sous_titre"] = "Autre chose."
        self.assertTrue(any("modifié depuis" in f for f in self._fautes(page)))

    def test_note_historique_et_glose_sans_mot_refusees(self) -> None:
        page = _page()
        page["racines"][0]["attribution"] = "Note historique"
        del page["lectures"][0]["gloses"][0]["mots"]
        fautes = " ".join(valider.valider_contrat(page))
        self.assertIn("ni source ni référence", fautes)
        self.assertIn("sans mot original", fautes)


class RapportTests(unittest.TestCase):
    def test_rapport_d_une_page_stricte(self) -> None:
        page = verification.derouler(_page(), _verificateur())
        page["verification"]["retires"] = [{"quoi": "contexte « T »", "motif": "hors sujet"}]
        page["racines"][0]["source"] = SOURCE
        r = verifier.rapport(page)
        for attendu in ("blocs relus", "contexte « T » : hors sujet", "https://fr.wikisource.org/",
                        "repris mot pour mot du dépôt", "preuve : « La Samarie est la tête d’Éphraïm »"):
            self.assertIn(attendu, r)

    def test_rapport_separe_le_verifie_de_l_incertain(self) -> None:
        page = verification.derouler(_page(), _verificateur())
        page["verification"]["alertes"] = ["Pas de bois gravé pour ce jour."]
        page["verification"]["preuves"]["contexte-0"].append({"phrase": "Samarie est une capitale.", "libre": True})
        page["verification"]["essais"] = {"nombre": 2, "echecs": ["essai 1 : RuntimeError : panne"]}
        page["videos"] = [{"id": "abc", "raison": "le même psaume"}]
        r = verifier.rapport(page)
        verifie, incertain = r.split("### 🔎 À trancher par toi")
        self.assertIn("### ✅ Vérifié par la machine", verifie)
        self.assertIn("2ᵉ essai", verifie)
        self.assertIn("essai 1 : RuntimeError : panne", verifie)
        for attendu in ("- [ ] Pas de bois gravé", "contexte « Samarie »", "« Samarie est une capitale. »",
                        "Vidéo `abc`", "Analogie : choisir"):
            self.assertIn(attendu, incertain)
        self.assertNotIn("Samarie est une capitale", r.split("Les preuves, phrase par phrase")[1])

    def test_titres_et_questions_hors_de_la_liste_a_trancher(self) -> None:
        page = verification.derouler(_page(), _verificateur())
        page["verification"]["preuves"]["contexte-0"].append({"phrase": "Samarie", "libre": True})
        page["verification"]["retires"] = [{"quoi": "glose « x »", "motif": "sans source."}]
        texte = verifier.rapport(page)
        incertain = texte.split("### 🔎 À trancher par toi")[1].split("<details>")[0]
        self.assertNotIn("contexte « Samarie »", incertain)
        # Un retrait est tranché par la machine : pour information, sans case.
        self.assertIn("- Retiré faute de preuve, glose « x » : sans source.", texte.split("### 🔎")[0])

    def test_rapport_texte_absent(self) -> None:
        r = verifier.rapport({**_page(), "lectures": [{"reference": "Tb 3, 1"}]})
        self.assertIn("NON VÉRIFIÉ", r)
        self.assertIn("renvoie le lecteur à sa Bible : Tb 3, 1", r)

    def test_rapport_page_ancienne(self) -> None:
        r = verifier.rapport({"verification": {"etat": "faite", "controles": 2}})
        self.assertIn("avant le dossier de preuves", r)

    def test_mention_complete_seulement_si_verifie(self) -> None:
        for etat, attendu in (("faite", True), ("indisponible", False)):
            d = {"citations": "sourcees", "verification": {"etat": etat},
                 "racines": [{"source": SOURCE}], "carnet": []}
            render.resoudre_sources(d)
            self.assertEqual(d["sources_verifiees"], attendu)


if __name__ == "__main__":
    unittest.main()
