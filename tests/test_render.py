from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lectionnaire.rendu import render


class DateCompleteTests(unittest.TestCase):
    def test_compose_la_date_francaise_complete(self) -> None:
        self.assertEqual(render._date_complete("2026-07-14"), "mardi 14 juillet 2026")
        self.assertEqual(render._date_complete("2026-12-17"), "jeudi 17 décembre 2026")
        self.assertEqual(render._date_complete("2026-02-21"), "samedi 21 février 2026")

    def test_retombe_sur_la_chaine_brute_si_date_invalide(self) -> None:
        self.assertEqual(render._date_complete("pas-une-date"), "pas-une-date")


CATALOGUE = {"1g4u57TSY0g": "Shema / Écouter", "GIdz46OiA5s": "Exode 19–40 - Panorama",
             "cXwM1xW8LEI": "Me'od / Force"}


class PreparerVideosTests(unittest.TestCase):
    def test_preparer_ordonne_et_reprend_le_titre(self) -> None:
        d = {"videos": [
            {"id": "GIdz46OiA5s", "raison": "Ex 22.", "groupe": "livre"},
            {"id": "1g4u57TSY0g", "raison": "Le Shema.", "groupe": "mot", "titre": "inventé"},
            {"id": "cXwM1xW8LEI", "raison": "Me'od.", "groupe": "mot"},
        ]}
        with tempfile.TemporaryDirectory() as tmp, \
                patch("lectionnaire.rendu.render.telecharger_vignette", side_effect=lambda vid, dossier: dossier / f"{vid}.jpg"):
            render._preparer_videos(d, CATALOGUE, Path(tmp))
        self.assertEqual([v["id"] for v in d["videos"]], ["1g4u57TSY0g", "cXwM1xW8LEI", "GIdz46OiA5s"])
        self.assertEqual(d["videos"][0]["titre"], "Shema / Écouter")
        self.assertEqual(d["videos"][0]["vignette"], "vignettes/1g4u57TSY0g.jpg")
        self.assertEqual(d["chaine"]["nom"], "BibleProject - Français")

    def test_vignette_absente_ne_bloque_pas(self) -> None:
        d = {"videos": [{"id": "1g4u57TSY0g", "raison": "Le Shema.", "groupe": "mot"}]}
        with tempfile.TemporaryDirectory() as tmp, patch("lectionnaire.rendu.render.telecharger_vignette", return_value=None):
            render._preparer_videos(d, CATALOGUE, Path(tmp))
        self.assertIsNone(d["videos"][0]["vignette"])
        self.assertEqual(d["videos"][0]["titre"], "Shema / Écouter")

    def test_sans_videos_liste_vide(self) -> None:
        d: dict = {}
        render._preparer_videos(d, CATALOGUE, Path("/inutile"))
        self.assertEqual(d["videos"], [])


def _video(vid: str, titre: str, groupe: str = "mot", vignette: str | None = "auto") -> dict:
    return {"id": vid, "titre": titre, "raison": f"Raison de {titre}.", "groupe": groupe,
            "vignette": f"vignettes/{vid}.jpg" if vignette == "auto" else vignette}


def _jour(videos: list[dict]) -> dict:
    d = render.charger_jour("2026-10-25")  # jour réel, sans vidéos : aucun réseau
    d["videos"] = videos
    return d


class TemplateCompagnonTests(unittest.TestCase):
    def test_compagnon_redimensionnable(self) -> None:
        html = render.rendre_html(_jour([_video("1g4u57TSY0g", "Shema / Écouter")]))
        self.assertIn('<div class="poignee" role="separator" tabindex="0"', html)
        self.assertIn('<div class="corps">', html)  # l'en-tête reste visible, le corps défile
        self.assertIn("width:var(--panneau,460px)", html)
        self.assertIn("height:var(--volet,78vh)", html)

    def test_sans_videos_compagnon_pour_demander(self) -> None:
        html = render.rendre_html(_jour([]))
        self.assertNotIn('data-porte="voir"', html)
        self.assertTrue('class="compagnon"' in html, 'Le carnet libre doit avoir son panneau sans vidéos ni questions relues')
        self.assertIn('data-porte="lire"', html)
        self.assertIn('data-porte="comprendre"', html)
        self.assertIn("rédigés avec l'aide d'une IA, relus avant publication ; "
                      "la question libre du carnet ne l'est pas.", html)

    def test_videos_affichees_avec_credit_et_sans_youtube_avant_clic(self) -> None:
        html = render.rendre_html(_jour([
            _video("1g4u57TSY0g", "Shema / Écouter"),
            _video("FuQp4baBpPU", "Lev / Cœur"),
            _video("GIdz46OiA5s", "Exode 19–40 - Panorama", "livre"),
        ]))
        self.assertIn('data-porte="voir"', html)
        self.assertIn('class="compagnon"', html)
        self.assertIn('Vidéo : <a href="https://www.youtube.com/@BibleProject-Fran%C3%A7ais"', html)
        self.assertIn("BibleProject - Français</a>", html)
        self.assertIn('href="https://www.youtube.com/watch?v=1g4u57TSY0g"', html)
        self.assertIn('data-yt="1g4u57TSY0g"', html)
        self.assertIn("Vidéo 1 sur 3", html)
        self.assertIn('class="pellicule"', html)
        self.assertIn("Les mots du jour", html)
        self.assertIn("Situer les livres", html)
        self.assertIn('src="vignettes/1g4u57TSY0g.jpg"', html)
        self.assertNotIn("i.ytimg.com", html)
        self.assertNotIn("<iframe", html)
        self.assertIn("youtube-nocookie.com/embed/", html)

    def test_une_video_sans_pellicule(self) -> None:
        html = render.rendre_html(_jour([_video("GIdz46OiA5s", "Exode 19–40 - Panorama", "livre")]))
        self.assertIn('data-yt="GIdz46OiA5s"', html)
        self.assertNotIn('class="pellicule"', html)
        self.assertNotIn("Vidéo 1 sur 1", html)

    def test_titre_echappe_dans_les_attributs(self) -> None:
        html = render.rendre_html(_jour([_video("cXwM1xW8LEI", "Me'od / Force")]))
        self.assertIn('data-titre="Me&#39;od / Force"', html)

    def test_vignette_absente_affiche_le_titre(self) -> None:
        html = render.rendre_html(_jour([_video("1g4u57TSY0g", "Shema / Écouter", vignette=None)]))
        self.assertNotIn('src="None"', html)
        self.assertIn('class="facade-titre"', html)


def _qr(question: str = "Pourquoi deux commandements ?") -> dict:
    return {"question": question, "reponse_html": "<p>Jésus récite le Shema.</p>",
            "sources": {"jour": ["Mt 22, 34-40"],
                        "tradition": [{"oeuvre": "heidelberg", "reference": "Q. 4"}]}}


class TemplateCarnetTests(unittest.TestCase):
    def _jour(self, videos: list[dict], carnet: list[dict]) -> str:
        d = _jour(videos)
        d["carnet"] = carnet
        return render.rendre_html(d)

    def test_carnet_affiche_avertissement_et_sources(self) -> None:
        html = self._jour([_video("1g4u57TSY0g", "Shema / Écouter")], [_qr(), _qr("Qui est mon prochain ?")])
        self.assertIn('data-porte="demander"', html)
        self.assertIn('data-onglet="voir"', html)
        self.assertIn("Généré par intelligence artificielle. Les réponses peuvent se tromper : "
                      "relis-les et vérifie toujours dans les textes cités.", html)
        self.assertEqual(html.count("Réponse générée par IA — à vérifier."), 2)
        self.assertIn("Pères et Réformateurs", html)
        self.assertIn("Catéchisme de Heidelberg (1563), Q. 4", html)
        self.assertIn("<p>Jésus récite le Shema.</p>", html)
        # Saisie libre présente mais cachée : elle ne s'ouvre que si /api/carnet répond.
        self.assertIn('<form class="carnet-libre" hidden', html)

    def test_carnet_sans_videos(self) -> None:
        html = self._jour([], [_qr()])
        self.assertIn('class="compagnon"', html)
        self.assertIn('data-porte="demander"', html)
        self.assertNotIn('data-porte="voir"', html)
        self.assertNotIn('<button data-onglet', html)
        self.assertNotIn('id="ecran"', html)

    def test_videos_sans_carnet_avec_onglet_demander(self) -> None:
        html = self._jour([_video("1g4u57TSY0g", "Shema / Écouter")], [])
        self.assertTrue('data-onglet="demander"' in html, 'Les vidéos et le carnet libre ont deux onglets')
        self.assertTrue('data-porte="demander"' in html, 'Demander doit rester accessible sans questions relues')
        self.assertIn('id="ecran"', html)

    def test_sans_carnet_porte_demander_presente(self) -> None:
        html = self._jour([], [])
        self.assertTrue('data-porte="demander"' in html, 'Demander doit rester accessible sans questions relues')
        self.assertTrue('class="compagnon"' in html, 'Le carnet libre doit avoir son panneau sans vidéos ni questions relues')

    def test_question_echappee(self) -> None:
        html = self._jour([], [_qr('Pourquoi "semblable" <et> pas égal ?')])
        self.assertIn("Pourquoi &#34;semblable&#34; &lt;et&gt; pas égal ?", html)


class ContexteTests(unittest.TestCase):
    def test_contexte_compact_sans_html(self) -> None:
        d = render.charger_jour("2026-10-25")
        d["carnet"] = [{"question": "Pourquoi deux ?", "reponse_html": "<p>Parce <em>que</em>.</p>",
                        "sources": {"jour": ["Mt 22"], "tradition": []}}]
        c = render.contexte_du_jour(d)
        self.assertEqual(set(c), {"date", "titre", "references", "lectures", "gloses", "contexte", "carnet", "tradition"})
        self.assertEqual(c["date"], "2026-10-25")
        self.assertEqual(c["lectures"][0]["reference"], "Ex 22, 20-26")
        self.assertTrue(c["lectures"][0]["texte"].startswith("20 Tu ne maltraiteras point l’étranger"))
        self.assertNotIn("<", json.dumps(c, ensure_ascii=False))
        self.assertEqual(c["carnet"], [{"question": "Pourquoi deux ?", "reponse": "Parce que."}])
        self.assertTrue(any(g["lemme"] == "ger" for g in c["gloses"]))

    def test_rendre_ecrit_le_contexte(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch("lectionnaire.rendu.render.DOCS", Path(tmp)), \
                patch("lectionnaire.rendu.render.RACINE", Path(tmp)), patch("lectionnaire.rendu.render.reconstruire_index"):
            render.rendre("2026-10-25")
            c = json.loads((Path(tmp) / "contexte" / "2026-10-25.json").read_text(encoding="utf-8"))
        self.assertEqual(c["titre"], "Un seul amour")


class TemplateCarnetLibreTests(unittest.TestCase):
    def test_formulaire_cache_present_avec_carnet(self) -> None:
        d = _jour([])
        d["carnet"] = [_qr()]
        html = render.rendre_html(d)
        self.assertIn('<form class="carnet-libre" hidden', html)
        self.assertIn('data-date="2026-10-25"', html)
        self.assertIn("Réponse générée par IA, non relue — à vérifier.", html)
        self.assertIn('<div class="libre-sources sources" hidden></div>', html)
        self.assertNotIn("challenges.cloudflare.com/turnstile/v0/api.js\"", html)  # pas de <script src>
        self.assertNotIn('<script src="https://challenges.cloudflare.com', html)

    def test_formulaire_cache_present_sans_carnet(self) -> None:
        for videos in ([], [_video("1g4u57TSY0g", "Shema / Écouter")]):
            with self.subTest(videos=bool(videos)):
                html = render.rendre_html(_jour(videos))
                self.assertTrue('<form class="carnet-libre" hidden' in html,
                                "Le champ libre doit exister même sans questions relues")
                self.assertNotIn('<script src="https://challenges.cloudflare.com', html)


class ContexteTraditionTests(unittest.TestCase):
    INDEX = {
        "chrysostome": {"Mt": [
            {"id": "chrysostome-Mt-LXXI", "auteur": "chrysostome", "livre": "Mt", "homelie": "LXXI",
             "titre": "Homélie LXXI sur Matthieu", "debut": [22, 34], "fin": [22, 999],
             "analyse": "1. Du premier et du second commandement.", "source_url": "https://fr.wikisource.org/wiki/X"}]},
        "augustin": {"Ps": [
            {"id": "augustin-Ps-17", "auteur": "augustin", "livre": "Ps", "numero": 17,
             "titre": "Discours sur le psaume 17", "debut": [17, 1], "fin": [17, 999],
             "analyse": "Le Christ et l’Église chantent leur délivrance.", "source_url": "https://fr.wikisource.org/wiki/Y"}]},
    }
    TEXTES = {"chrysostome-Mt-LXXI": "1. " + "Texte de l’homélie. " * 200,
              "augustin-Ps-17": "1. Je vous aimerai, Seigneur, ma force."}

    def _contexte(self, d: dict) -> dict:
        stock = {a: {s: [{**u, "texte": self.TEXTES[u["id"]]} for u in us] for s, us in livres.items()}
                 for a, livres in self.INDEX.items()}
        with patch("lectionnaire.rendu.render.charger_passages", side_effect=lambda a: stock.get(a, {})):
            return render.contexte_du_jour(d)

    def test_plusieurs_auteurs_sur_un_meme_jour(self) -> None:
        c = self._contexte(render.charger_jour("2026-10-25"))
        self.assertEqual([t["titre"] for t in c["tradition"]],
                         ["Jean Chrysostome, Homélie LXXI sur Matthieu",
                          "Augustin d’Hippone, Discours sur le psaume 17"])
        chryso, augustin = c["tradition"]
        self.assertEqual(chryso["lecture"], "Mt 22, 34-40")
        self.assertLessEqual(len(chryso["extrait"]), 1500)
        self.assertEqual(chryso["credit"], "trad. Jeannin (1864-1867), Wikisource, CC BY-SA")
        self.assertEqual(augustin["lecture"], "Ps 17 (18), 2-3, 4.20, 47.51ab")
        self.assertEqual(augustin["credit"], "éd. Raulx (1864), Wikisource, CC BY-SA")
        self.assertEqual(augustin["url"], "https://fr.wikisource.org/wiki/Y")

    def test_passages_confirmes_par_le_brouillon_font_foi(self) -> None:
        d = render.charger_jour("2026-10-25")
        d["passages_tradition"] = ["augustin-Ps-17"]
        self.assertEqual([t["titre"] for t in self._contexte(d)["tradition"]],
                         ["Augustin d’Hippone, Discours sur le psaume 17"])

    def test_sans_index_tradition_vide(self) -> None:
        d = render.charger_jour("2026-10-25")
        with patch("lectionnaire.rendu.render.charger_passages", return_value={}):
            self.assertEqual(render.contexte_du_jour(d)["tradition"], [])

class PrioriteEvangileTests(unittest.TestCase):
    def test_evangile_d_abord_un_passage_par_lecture(self) -> None:
        d = render.charger_jour("2026-10-25")
        d["lectures"] = [{"reference": "Ep 2, 1-22", "corps_html": ""}, {"reference": "Mt 22, 34-40", "corps_html": ""}]
        u = lambda i, livre, deb, fin: {"id": i, "auteur": "chrysostome", "livre": livre, "titre": i,
                                         "debut": deb, "fin": fin, "analyse": "", "texte": "1. x", "source_url": ""}
        stock = {"chrysostome": {
            "Ep": [u("chrysostome-Ep-IV", "Ep", [2, 1], [2, 10]), u("chrysostome-Ep-V", "Ep", [2, 11], [2, 16]),
                   u("chrysostome-Ep-VI", "Ep", [2, 17], [3, 8])],
            "Mt": [u("chrysostome-Mt-LXXI", "Mt", [22, 34], [22, 999]),
                   u("chrysostome-Mt-LXX", "Mt", [22, 15], [22, 34])]}}
        with patch("lectionnaire.rendu.render.charger_passages", side_effect=lambda a: stock.get(a, {})):
            ids = [t["id"] for t in render.contexte_du_jour(d)["tradition"]]
        self.assertEqual(ids, ["chrysostome-Mt-LXXI", "chrysostome-Ep-IV"])


class FilDuJourTests(unittest.TestCase):
    """Volet gauche : se repérer (jour, lectures, plan, sources)."""

    def setUp(self) -> None:
        self.html = render.rendre_html(_jour([_video("1g4u57TSY0g", "Shema / Écouter")]))

    def test_volet_present_et_repliable(self) -> None:
        self.assertIn('<aside class="fil" id="fil"', self.html)
        self.assertIn('id="ouvrir-fil"', self.html)
        self.assertIn('class="replier"', self.html)
        self.assertIn("width:var(--fil,330px)", self.html)

    def test_lectures_cliquables(self) -> None:
        for i, ref in enumerate(["Ex 22, 20-26", "Mt 22, 34-40"]):
            self.assertIn(ref, self.html)
        self.assertIn('data-lecture="3"', self.html)

    def test_plan_de_la_page(self) -> None:
        for ancre in ("#textes", "#contexte", "#analogie", "#invitation", "#question", "#racines"):
            self.assertIn(f'<a href="{ancre}" data-plan', self.html)

    def test_sources(self) -> None:
        self.assertIn("Segond 1910", self.html)
        self.assertIn("https://www.aelf.org/2026-10-25/romain/messe", self.html)
        self.assertIn("De la doctrine chrétienne", self.html)  # attribution d'une racine
        self.assertIn("BibleProject - Français", self.html)

    def test_le_fil_reprend_le_pied_de_page(self) -> None:
        self.assertIn('<a href="./guide.html">Comment lire une page</a>', self.html.split('id="fil"')[1])
        self.assertIn("Objet d'étude, pas une autorité", self.html.split('id="fil"')[1])

    def test_peres_du_corpus_avec_lien(self) -> None:
        d = _jour([])
        d["peres"] = [{"titre": "Jean Chrysostome, Homélie LXXI sur Matthieu", "url": "https://fr.wikisource.org/wiki/X",
                       "credit": "trad. Jeannin (1864-1867), Wikisource, CC BY-SA"}]
        html = render.rendre_html(d)
        self.assertIn('<a href="https://fr.wikisource.org/wiki/X" target="_blank" rel="noopener">Jean Chrysostome, Homélie LXXI sur Matthieu</a>', html)
        # … et sous « Ce que les anciens y ont lu », pas seulement dans le fil.
        self.assertIn('https://fr.wikisource.org/wiki/X', html.split('id="racines"')[1])


class ListeDesJoursTests(unittest.TestCase):
    def test_index_ecrit_la_liste_des_jours(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp)
            for j in ("2026-10-24", "2026-10-25"):
                (docs / f"{j}.html").write_text("x", encoding="utf-8")
            with patch("lectionnaire.rendu.render.DOCS", docs):
                render.reconstruire_index()
            self.assertEqual(json.loads((docs / "jours.json").read_text(encoding="utf-8")),
                             ["2026-10-24", "2026-10-25"])
            # L'accueil montre chaque jour avec son image et son titre.
            index = (docs / "index.html").read_text(encoding="utf-8")
            for j in ("2026-10-24", "2026-10-25"):
                self.assertTrue((docs / "oeuvres" / f"{j}.svg").exists())
                self.assertIn(f'href="./{j}.html"', index)
            self.assertIn("Un seul amour", index)

if __name__ == "__main__":
    unittest.main()


class CitationsSourceesRenduTests(unittest.TestCase):
    """Chaque attribution mène à sa source d'origine ; l'URL vient du corpus."""

    def _jour(self) -> dict:
        d = render.charger_jour("2026-10-25")
        return d

    def _avec_racines(self, *racines: dict) -> dict:
        d = self._jour()
        d["citations"] = "sourcees"
        d["verification"] = {"etat": "faite"}
        base = {"titre": "Note", "corps_html": "Un paragraphe.", "attribution": "Note historique"}
        d["racines"] = list(racines) + [dict(base)] * (3 - len(racines))
        d["carnet"] = []
        render.resoudre_sources(d)
        return d

    def test_attribution_derivee_de_la_source(self) -> None:
        d = self._avec_racines({"titre": "R", "corps_html": "x", "source": "chrysostome-Mt-L",
                                "attribution": "Jean Calvin, sur Matthieu 14"})
        html = render.rendre_html(d)
        self.assertIn("Jean Chrysostome, Homélie L sur Matthieu", html)
        self.assertIn('href="https://fr.wikisource.org/', html)
        self.assertIn("Lire la source", html)
        self.assertNotIn("Jean Calvin, sur Matthieu 14", html)

    def test_racine_sous_droits_reformulation(self) -> None:
        html = render.rendre_html(self._avec_racines(
            {"titre": "R", "corps_html": "x", "source": "lewis-charite", "attribution": ""}))
        self.assertIn("Reformulation · C. S. Lewis", html)
        self.assertIn('href="https://www.cslewisinstitute.org/', html)

    def test_mention_sources_citees_si_tout_est_lie(self) -> None:
        d = self._avec_racines({"titre": "R", "corps_html": "x", "source": "chrysostome-Mt-L"})
        self.assertTrue(d["sources_verifiees"])
        html = render.rendre_html(d)
        self.assertIn("à partir de sources citées, relu avant publication", html)
        self.assertIn('href="./approche.html"', html)

    def test_jour_ancien_mention_neutre(self) -> None:
        d = render.charger_jour("2026-12-07")
        self.assertFalse(d["sources_verifiees"])
        html = render.rendre_html(d)
        self.assertNotIn("à partir de sources citées", html)
        self.assertIn("Rédigé avec l'aide d'une IA, relu avant publication.", html)
        self.assertIn(d["racines"][0]["attribution"], html)
        self.assertNotIn('href=""', html)

    def test_carnet_lie_ou_ancien_format(self) -> None:
        d = self._jour()
        d["carnet"] = [
            {"question": "Q1 ?", "reponse_html": "<p>R</p>",
             "sources": {"jour": [], "tradition": [{"source": "chrysostome-Mt-L", "reference": "§ 2"}]}},
            {"question": "Q2 ?", "reponse_html": "<p>R</p>",
             "sources": {"jour": [], "tradition": [{"oeuvre": "heidelberg", "reference": "Q. 4"}]}},
        ]
        render.resoudre_sources(d)
        html = render.rendre_html(d)
        self.assertRegex(html, r'class="trad"><a href="https://fr\.wikisource\.org/[^"]+"[^>]*><span>Jean Chrysostome')
        self.assertIn("Catéchisme de Heidelberg", html)

    def test_carnet_libre_non_relu_lie_a_approche(self) -> None:
        html = render.rendre_html(self._jour())
        self.assertRegex(html, r"non relue — à vérifier\.\s*<a href=\"\./approche\.html\"")


class PageApprocheTests(unittest.TestCase):
    def test_liens_approche(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.object(render, "DOCS", Path(tmp)):
            render.reconstruire_index()
            index = (Path(tmp) / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="./approche.html"', index)
        html = render.rendre_html(render.charger_jour("2026-10-25"))
        self.assertGreaterEqual(html.count('href="./approche.html"'), 3)  # fil, pied, mentions

    def test_page_approche(self) -> None:
        page = (render.DOCS / "approche.html").read_text(encoding="utf-8")
        for attendu in ("Dt 4, 2", "Pr 30, 6", "Ap 22, 18-19", "relu", "Segond 1910",
                        "Wikisource", "Université de Genève"):
            with self.subTest(attendu=attendu):
                self.assertIn(attendu, page)
        self.assertIn('href="./approche.html"', (render.DOCS / "guide.html").read_text(encoding="utf-8"))


class PagesFixesTests(unittest.TestCase):
    def test_les_pages_publiees_sont_celles_des_modeles(self) -> None:
        """Oublier « make pages » après avoir touché un modèle se voit ici."""
        with tempfile.TemporaryDirectory() as tmp, patch.object(render, "DOCS", Path(tmp)):
            render.rendre_pages()
            neuves = {p.name: p.read_text(encoding="utf-8") for p in Path(tmp).glob("*.html")}
        self.assertEqual(set(neuves), {"guide.html", "calendrier.html", "approche.html"})
        for nom, page in neuves.items():
            with self.subTest(page=nom):
                self.assertEqual(page, (render.DOCS / nom).read_text(encoding="utf-8"))


class ApprocheVeriteTests(unittest.TestCase):
    def test_pas_de_promesse_non_tenue(self) -> None:
        page = (render.DOCS / "approche.html").read_text(encoding="utf-8")
        self.assertNotIn("publiée par\nl'éditeur ou les ayants droit", page)
        self.assertNotIn("L'IA ne cite pas de mémoire. Elle", page)
        # Segond n'est pas encore dans le dépôt : le modèle écrit le texte.
        self.assertNotIn("n'écrit jamais le texte biblique", page)
        self.assertNotIn("reprise telle quelle", " ".join(page.split()))


class JourLiturgiqueTests(unittest.TestCase):
    def test_sans_le_champ_la_page_garde_sa_semaine(self) -> None:
        d = _jour([])
        self.assertNotIn("jour_liturgique", d)   # pages écrites avant le champ
        html = render.rendre_html(d)
        self.assertIn(f'<p class="semaine">{d["semaine"]}', html)

    def test_le_champ_remplace_la_semaine_dans_l_en_tete(self) -> None:
        d = _jour([])
        d["jour_liturgique"] = "4e dimanche de l'Avent — année C"
        html = render.rendre_html(d)
        self.assertIn('<p class="semaine">4e dimanche de l\'Avent — année C, vert', html)
