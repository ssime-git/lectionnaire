from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from lectionnaire.bible import ecriture, refs
from lectionnaire.controle import valider
from lectionnaire.redaction import composition, generate, moteurs, sections

SECRETS = {
    "CLOUDFLARE_ACCOUNT_ID": "account-id",
    "CLOUDFLARE_AI_API_TOKEN": "token",
}


def _reponse_sse(lignes: list[str]) -> Mock:
    response = Mock()
    response.iter_lines.return_value = iter(lignes)
    response.raise_for_status.return_value = None
    return response


class WorkersAiCallTests(unittest.TestCase):
    def test_appel_envoie_messages_au_modele_workers_ai(self) -> None:
        response = _reponse_sse(
            ['data: {"response": "{\\"titre\\": "}',
             'data: {"response": "\\"Essai\\"}"}',
             "data: [DONE]"]
        )
        with (
            patch.dict(os.environ, SECRETS, clear=True),
            patch("lectionnaire.redaction.moteurs.requests.post", return_value=response) as post,
        ):
            self.assertEqual(generate._appel("system", "user"), '{"titre": "Essai"}')

        self.assertIn(
            "/accounts/account-id/ai/run/@cf/moonshotai/kimi-k2.6",
            post.call_args.args[0],
        )
        corps = post.call_args.kwargs["json"]
        self.assertEqual(
            corps["messages"],
            [
                {"role": "system", "content": "system"},
                {"role": "user", "content": "user"},
            ],
        )
        self.assertEqual(corps["response_format"], {"type": "json_object"})
        self.assertEqual(corps["max_tokens"], 12000)
        self.assertEqual(corps["chat_template_kwargs"], {"thinking": False})
        self.assertTrue(corps["stream"])
        self.assertEqual(post.call_args.kwargs["timeout"], 300)
        self.assertTrue(post.call_args.kwargs["stream"])
        self.assertEqual(response.encoding, "utf-8")

    def test_appel_lit_le_dialecte_openai_de_kimi(self) -> None:
        response = _reponse_sse(
            ['data: {"choices": [{"delta": {"content": "{\\"titre\\": "}}]}',
             'data: {"choices": [{"delta": {"content": "\\"Kimi\\"}"}}]}',
             'data: {"choices": [{"delta": {}}]}',
             "data: [DONE]"]
        )
        with (
            patch.dict(os.environ, SECRETS, clear=True),
            patch("lectionnaire.redaction.moteurs.requests.post", return_value=response),
        ):
            self.assertEqual(generate._appel("system", "user"), '{"titre": "Kimi"}')

    def test_appel_refuse_secret_manquant(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "CLOUDFLARE_ACCOUNT_ID"):
                generate._appel("system", "user")

        with patch.dict(
            os.environ, {"CLOUDFLARE_ACCOUNT_ID": "account-id"}, clear=True
        ):
            with self.assertRaisesRegex(RuntimeError, "CLOUDFLARE_AI_API_TOKEN"):
                generate._appel("system", "user")

    def test_appel_traduit_le_refus_http_de_l_api(self) -> None:
        response = Mock()
        response.raise_for_status.side_effect = moteurs.requests.HTTPError(
            "403 Client Error"
        )
        with (
            patch.dict(os.environ, SECRETS, clear=True),
            patch("lectionnaire.redaction.moteurs.requests.post", return_value=response),
        ):
            with self.assertRaisesRegex(RuntimeError, "Échec de l'appel Workers AI"):
                generate._appel("system", "user")

    def test_appel_reessaie_puis_explique_le_429(self) -> None:
        reponse_http = Mock(status_code=429, text='{"errors": ["capacity"]}')
        erreur = moteurs.requests.HTTPError("429", response=reponse_http)
        response = Mock()
        response.raise_for_status.side_effect = erreur
        with (
            patch.dict(os.environ, SECRETS, clear=True),
            patch("lectionnaire.redaction.moteurs.requests.post", return_value=response) as post,
            patch("lectionnaire.redaction.moteurs.time.sleep") as sleep,
        ):
            with self.assertRaisesRegex(RuntimeError, "429 après plusieurs"):
                generate._appel("system", "user")
        self.assertEqual(post.call_count, 4)
        self.assertEqual(sleep.call_count, 4)

    def test_appel_se_remet_d_un_429_passager(self) -> None:
        reponse_http = Mock(status_code=429, text="capacity")
        erreur = moteurs.requests.HTTPError("429", response=reponse_http)
        rate_limited = Mock()
        rate_limited.raise_for_status.side_effect = erreur
        ok = _reponse_sse(
            ['data: {"response": "{\\"titre\\": \\"Essai\\"}"}', "data: [DONE]"]
        )
        with (
            patch.dict(os.environ, SECRETS, clear=True),
            patch("lectionnaire.redaction.moteurs.requests.post", side_effect=[rate_limited, ok]) as post,
            patch("lectionnaire.redaction.moteurs.time.sleep"),
        ):
            self.assertEqual(generate._appel("system", "user"), '{"titre": "Essai"}')
        self.assertEqual(post.call_count, 2)

    def test_appel_refuse_un_flux_vide(self) -> None:
        response = _reponse_sse(["data: [DONE]"])
        with (
            patch.dict(os.environ, SECRETS, clear=True),
            patch("lectionnaire.redaction.moteurs.requests.post", return_value=response),
        ):
            with self.assertRaisesRegex(RuntimeError, "aucun token"):
                generate._appel("system", "user")

    def test_appel_reessaie_une_fois_apres_timeout(self) -> None:
        response = _reponse_sse(
            ['data: {"response": "{\\"titre\\": \\"Essai\\"}"}', "data: [DONE]"]
        )
        with (
            patch.dict(os.environ, SECRETS, clear=True),
            patch(
                "lectionnaire.redaction.moteurs.requests.post",
                side_effect=[moteurs.requests.Timeout("lent"), response],
            ) as post,
        ):
            self.assertEqual(generate._appel("system", "user"), '{"titre": "Essai"}')
        self.assertEqual(post.call_count, 2)

    def test_appel_abandonne_apres_quatre_timeouts(self) -> None:
        with (
            patch.dict(os.environ, SECRETS, clear=True),
            patch(
                "lectionnaire.redaction.moteurs.requests.post",
                side_effect=moteurs.requests.Timeout("toujours lent"),
            ) as post,
        ):
            with self.assertRaisesRegex(RuntimeError, "Échec de l'appel Workers AI"):
                generate._appel("system", "user")
        self.assertEqual(post.call_count, 4)


class ClaudeFallbackTests(unittest.TestCase):
    SECRETS_CLAUDE = {**SECRETS, "LECTIONNAIRE_MOTEUR": "claude"}

    def test_appel_bascule_sur_claude_selon_l_environnement(self) -> None:
        resultat = Mock(returncode=0, stdout='{"titre": "Sonnet"}', stderr="")
        with (
            patch.dict(os.environ, self.SECRETS_CLAUDE, clear=True),
            patch("lectionnaire.redaction.moteurs.subprocess.run", return_value=resultat) as run,
            patch("lectionnaire.redaction.moteurs.requests.post") as post,
        ):
            self.assertEqual(generate._appel("système", "user"), '{"titre": "Sonnet"}')
        post.assert_not_called()
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[0], "claude")
        self.assertIn("-p", cmd)
        self.assertIn(moteurs.MODELE_CLAUDE, cmd)
        self.assertIn("système", cmd)
        self.assertEqual(run.call_args.kwargs["input"], "user")

    def test_le_modele_demande_est_celui_appele(self) -> None:
        ok = Mock(returncode=0, stdout="{}", stderr="")
        with patch.dict("os.environ", {"LECTIONNAIRE_MOTEUR": "claude"}), \
                patch("lectionnaire.redaction.moteurs.subprocess.run", return_value=ok) as run:
            moteurs._appel("système", "user", modele=moteurs.MODELE_REDACTEUR)
        self.assertIn(moteurs.MODELE_REDACTEUR, run.call_args.args[0])

    def test_appel_claude_traduit_un_echec_du_cli(self) -> None:
        resultat = Mock(returncode=1, stdout="", stderr="Invalid OAuth token")
        with (
            patch.dict(os.environ, self.SECRETS_CLAUDE, clear=True),
            patch("lectionnaire.redaction.moteurs.subprocess.run", return_value=resultat) as run,
            patch("lectionnaire.redaction.moteurs.time.sleep") as attente,
        ):
            with self.assertRaisesRegex(RuntimeError, "Invalid OAuth token"):
                generate._appel("système", "user")
        self.assertEqual(run.call_count, len(moteurs.ATTENTES_CLAUDE) + 1)
        self.assertEqual([c.args[0] for c in attente.call_args_list], list(moteurs.ATTENTES_CLAUDE))

    def test_appel_claude_relance_un_echec_passager(self) -> None:
        echec = Mock(returncode=1, stdout="", stderr="")
        reussite = Mock(returncode=0, stdout='{"titre": "Sonnet"}', stderr="")
        with (
            patch.dict(os.environ, self.SECRETS_CLAUDE, clear=True),
            patch("lectionnaire.redaction.moteurs.subprocess.run", side_effect=[echec, reussite]),
            patch("lectionnaire.redaction.moteurs.time.sleep"),
        ):
            self.assertEqual(generate._appel("système", "user"), '{"titre": "Sonnet"}')

    def test_appel_claude_ne_relance_pas_un_delai_depasse(self) -> None:
        with (
            patch.dict(os.environ, self.SECRETS_CLAUDE, clear=True),
            patch("lectionnaire.redaction.moteurs.subprocess.run",
                  side_effect=moteurs.subprocess.TimeoutExpired("claude", 900)) as run,
        ):
            with self.assertRaisesRegex(RuntimeError, "15 minutes"):
                generate._appel("système", "user")
        self.assertEqual(run.call_count, 1)

    def test_appel_claude_refuse_une_sortie_vide(self) -> None:
        resultat = Mock(returncode=0, stdout="   ", stderr="")
        with (
            patch.dict(os.environ, self.SECRETS_CLAUDE, clear=True),
            patch("lectionnaire.redaction.moteurs.subprocess.run", return_value=resultat),
            patch("lectionnaire.redaction.moteurs.time.sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "aucun texte"):
                generate._appel("système", "user")

    def test_le_moteur_workers_ai_reste_le_defaut(self) -> None:
        response = _reponse_sse(
            ['data: {"response": "{\\"titre\\": \\"Kimi\\"}"}', "data: [DONE]"]
        )
        with (
            patch.dict(os.environ, SECRETS, clear=True),
            patch("lectionnaire.redaction.moteurs.requests.post", return_value=response),
            patch("lectionnaire.redaction.moteurs.subprocess.run") as run,
        ):
            self.assertEqual(generate._appel("système", "user"), '{"titre": "Kimi"}')
        run.assert_not_called()


class LireFluxTests(unittest.TestCase):
    def test_ignore_les_lignes_non_sse_et_le_json_invalide(self) -> None:
        r = _reponse_sse(
            ["",
             ": commentaire",
             "data: pas-du-json",
             'data: {"response": "ok"}',
             "data: [DONE]",
             'data: {"response": "après done, jamais lu"}']
        )
        texte, echantillon = moteurs._lire_flux(r)
        self.assertEqual(texte, "ok")
        self.assertTrue(echantillon)


class GravureTests(unittest.TestCase):
    SVG_VALIDE = (
        '<svg viewBox="0 0 340 150" xmlns="http://www.w3.org/2000/svg" '
        'fill="none"><g class="trait-encre"><path d="M6 120 h328"/></g></svg>'
    )

    def test_accepte_un_svg_epure(self) -> None:
        self.assertTrue(generate._gravure_sure(self.SVG_VALIDE))

    def test_refuse_script_texte_mauvais_viewbox_et_liens(self) -> None:
        refusables = [
            "pas du svg",
            '<svg viewBox="0 0 100 100"><path d="M0 0"/></svg>',
            '<svg viewBox="0 0 340 150"><script>alert(1)</script></svg>',
            '<svg viewBox="0 0 340 150"><text>x</text></svg>',
            '<svg viewBox="0 0 340 150"><path d="M0 0" onclick="x()"/></svg>',
            '<svg viewBox="0 0 340 150"><path d="M0 0" href="http://x"/></svg>',
            '<svg viewBox="0 0 340 150"><path d="M0 0"',
        ]
        for svg in refusables:
            self.assertFalse(generate._gravure_sure(svg), svg[:60])

    def test_generer_gravure_retourne_le_svg_valide(self) -> None:
        reponse = f'{{"gravure_svg": {generate.json.dumps(self.SVG_VALIDE)}}}'
        with patch("lectionnaire.redaction.generate._appel", return_value=reponse):
            self.assertEqual(generate._generer_gravure("une vigne"), self.SVG_VALIDE)

    def test_generer_gravure_retombe_sur_le_placeholder(self) -> None:
        cas = [
            patch("lectionnaire.redaction.generate._appel", return_value='{"gravure_svg": "<svg>cassé"}'),
            patch("lectionnaire.redaction.generate._appel", return_value="pas du json"),
            patch("lectionnaire.redaction.generate._appel", side_effect=RuntimeError("api en panne")),
        ]
        for scenario in cas:
            with scenario:
                self.assertEqual(
                    generate._generer_gravure("une vigne"),
                    generate._GRAVURE_ABSENTE,
                )


class JsonPropreTests(unittest.TestCase):
    def test_json_propre_retire_les_clotures_markdown(self) -> None:
        brut = '```json\n{"titre": "Essai"}\n```'
        self.assertEqual(generate._json_propre(brut), {"titre": "Essai"})

    def test_json_propre_accepte_le_json_nu(self) -> None:
        self.assertEqual(generate._json_propre('{"a": 1}'), {"a": 1})


def _contrat_valide() -> dict:
    """Le plus petit contrat qui passe valider.valider_contrat sans faute."""
    return {
        "date": "2026-07-15",
        "date_humaine": "mercredi 15 juillet 2026",
        "semaine": "15e semaine du Temps Ordinaire",
        "ferie": "férie",
        "deuterocanonique": False,
        "liturgie": {"nom": "vert", "hex": "#2f6f4f", "hex_sombre": "#8fc9a8"},
        "titre": "Essai",
        "titre_html": 'Essai <span class="it">simple</span>',
        "sous_titre": "Un sous-titre",
        "traduction_globale": "Louis Segond 1910",
        "references_brutes": [],
        "gravure_alt": "une vigne",
        "gravure_svg": generate._GRAVURE_ABSENTE,
        "lectures": [{
            "reference": "Mt 11, 25-27",
            "classe": "evangile",
            "corps_html": '<p><button class="mot" data-g="g-loue">loue</button></p>',
            "gloses": [{"id": "g-loue", "lemme": "loue", "html": "Une glose."}],
        }],
        "contexte": [
            {"titre": "a", "corps_html": "b"},
            {"titre": "c", "corps_html": "d"},
        ],
        "analogie": {"titre": "t", "variantes": ["a", "b", "c"], "choisi": 0},
        "invitation": {"intro": "i", "geste": "g", "note": "n"},
        "question": "Une question ?",
        "racines": [
            {"titre": "r1", "corps_html": "c", "attribution": "Rm 10, 17"},
            {"titre": "r2", "corps_html": "c", "attribution": "Rm 8, 22"},
            {"titre": "r3", "corps_html": "c", "attribution": "Is 7, 9"},
        ],
    }


class NormaliserClassesTests(unittest.TestCase):
    def test_normalise_les_classes_accentuees_ou_majuscules(self) -> None:
        contenu = {"lectures": [
            {"classe": "évangile"},
            {"classe": "Psaume "},
            {"classe": "psaume"},
            {"classe": "inconnu"},
        ]}
        generate._normaliser_classes(contenu)
        self.assertEqual(
            [lec["classe"] for lec in contenu["lectures"]],
            ["evangile", "psaume", "psaume", "inconnu"],
        )


class ReparerTests(unittest.TestCase):
    def _casser(self, contrat: dict) -> dict:
        contrat["lectures"][0]["corps_html"] = "<p>loue</p>"  # glose orpheline
        return contrat

    def test_le_contrat_valide_de_reference_est_bien_valide(self) -> None:
        self.assertEqual(valider.valider_contrat(_contrat_valide()), [])

    def test_reparer_corrige_puis_valide(self) -> None:
        casse = self._casser(_contrat_valide())
        fautes = valider.valider_contrat(casse)
        self.assertTrue(fautes)
        repare = {k: v for k, v in _contrat_valide().items() if k != "gravure_svg"}
        with patch(
            "lectionnaire.redaction.generate._appel",
            return_value=generate.json.dumps(repare, ensure_ascii=False),
        ) as appel:
            resultat = generate._reparer(casse, fautes)
        self.assertEqual(valider.valider_contrat(resultat), [])
        self.assertEqual(appel.call_count, 1)
        # Les fautes exactes sont montrées au modèle, la gravure ne l'est pas.
        demande = appel.call_args.args[1]
        self.assertIn("g-loue", demande)
        self.assertNotIn("gravure_svg", demande)

    def test_reparer_refiltre_les_videos_du_reparateur(self) -> None:
        # Le réparateur peut réintroduire une vidéo inventée : elle est
        # retirée, au lieu de faire échouer la nuit.
        casse = self._casser(_contrat_valide())
        fautes = valider.valider_contrat(casse)
        repare = {k: v for k, v in _contrat_valide().items() if k != "gravure_svg"}
        repare["videos"] = [{"id": "inventee123", "lecture": "Mt 11, 25-27", "groupe": "mot"},
                            {"id": "1g4u57TSY0g", "lecture": "Mt 11, 25-27", "raison": "inventée", "groupe": "mot"}]
        with patch("lectionnaire.redaction.generate._appel", return_value=generate.json.dumps(repare, ensure_ascii=False)):
            resultat = generate._reparer(casse, fautes, catalogue={"1g4u57TSY0g": "Shema / Écouter"})
        self.assertEqual(resultat["videos"], [{"id": "1g4u57TSY0g", "lecture": "Mt 11, 25-27", "groupe": "mot",
                                               "raison": "En lien avec Mt 11, 25-27 : « Shema / Écouter »"}])

    def test_reparer_reimpose_les_champs_deterministes(self) -> None:
        casse = self._casser(_contrat_valide())
        fautes = valider.valider_contrat(casse)
        repare = {k: v for k, v in _contrat_valide().items() if k != "gravure_svg"}
        repare["liturgie"] = {"nom": "violet"}
        repare["date"] = "1999-01-01"
        with patch(
            "lectionnaire.redaction.generate._appel",
            return_value=generate.json.dumps(repare, ensure_ascii=False),
        ):
            resultat = generate._reparer(casse, fautes)
        self.assertEqual(resultat["liturgie"]["nom"], "vert")
        self.assertEqual(resultat["date"], "2026-07-15")
        self.assertEqual(resultat["gravure_svg"], generate._GRAVURE_ABSENTE)

    def test_glose_sans_mot_dans_le_verset_retiree_au_dernier_essai(self) -> None:
        casse = self._casser(_contrat_valide())
        repare = {k: v for k, v in self._casser(_contrat_valide()).items() if k != "gravure_svg"}
        with patch("lectionnaire.redaction.generate._appel", return_value=generate.json.dumps(repare, ensure_ascii=False)) as appel:
            resultat = generate._reparer(casse, valider.valider_contrat(casse))
        self.assertEqual(appel.call_count, 2)
        self.assertEqual(resultat["lectures"][0]["gloses"], [])

    def test_panne_de_claude_pendant_la_reparation_remonte(self) -> None:
        # Une panne n'est pas un brouillon rejeté : elle ne doit pas faire régénérer la page.
        casse = self._casser(_contrat_valide())
        with patch("lectionnaire.redaction.generate._appel", side_effect=RuntimeError("Claude en panne")):
            with self.assertRaises(RuntimeError) as ctx:
                generate._reparer(casse, valider.valider_contrat(casse))
        self.assertNotIsInstance(ctx.exception, generate.BrouillonRejete)

    def test_reparation_qui_change_le_nombre_de_lectures_refusee(self) -> None:
        casse = self._casser(_contrat_valide())
        repare = {k: v for k, v in _contrat_valide().items() if k != "gravure_svg"}
        repare["lectures"] = repare["lectures"] * 2
        with patch("lectionnaire.redaction.generate._appel",
                   return_value=generate.json.dumps(repare, ensure_ascii=False)):
            with self.assertRaises(generate.BrouillonRejete):
                generate._reparer(casse, valider.valider_contrat(casse))

    def test_reparer_remet_le_texte_et_la_reference(self) -> None:
        casse = self._casser(_contrat_valide())
        repare = {k: v for k, v in _contrat_valide().items() if k != "gravure_svg"}
        repare["lectures"][0]["reference"] = "Mt 5, 1"
        with patch("lectionnaire.redaction.generate._appel", return_value=generate.json.dumps(repare, ensure_ascii=False)):
            lec = generate._reparer(casse, valider.valider_contrat(casse))["lectures"][0]
        self.assertEqual(lec["reference"], "Mt 11, 25-27")
        self.assertIn("Je te <button class=\"mot\" data-g=\"g-loue\">loue</button>, Père", lec["corps_html"])
        self.assertEqual(ecriture.ecarts(lec), [])

    def test_reparer_abandonne_apres_deux_essais(self) -> None:
        casse = {**_contrat_valide(), "racines": []}
        fautes = valider.valider_contrat(casse)
        toujours_casse = {k: v for k, v in casse.items() if k != "gravure_svg"}
        with patch(
            "lectionnaire.redaction.generate._appel",
            return_value=generate.json.dumps(toujours_casse, ensure_ascii=False),
        ) as appel:
            with self.assertRaisesRegex(ValueError, "toujours invalide"):
                generate._reparer(casse, fautes)
        self.assertEqual(appel.call_count, 2)


class ContratTests(unittest.TestCase):
    def test_cles_manquantes_detecte_les_trous(self) -> None:
        contrat = {cle: "x" for cle in composition.CLES_REQUISES}
        self.assertEqual(generate._cles_manquantes(contrat), [])
        del contrat["titre"]
        del contrat["analogie"]
        self.assertEqual(generate._cles_manquantes(contrat), ["analogie", "titre"])


class VideosTests(unittest.TestCase):
    CATALOGUE = {f"vid{i:08d}": f"Titre {i}" for i in range(12)}
    LECTURES = [{"reference": "Lc 1, 26-38"}, {"reference": "Ps 24 (23), 1-6"}]

    def test_la_raison_est_composee_par_le_programme(self) -> None:
        contrat = {"lectures": self.LECTURES, "videos": [
            {"id": "vid00000003", "lecture": "Lc 1, 26-38", "raison": "Gabriel annonce un fils.", "groupe": "mot"}]}
        generate._filtrer_videos(contrat, self.CATALOGUE)
        self.assertEqual(contrat["videos"], [{"id": "vid00000003", "lecture": "Lc 1, 26-38", "groupe": "mot",
                                              "raison": "En lien avec Lc 1, 26-38 : « Titre 3 »"}])

    def test_une_lecture_qui_n_est_pas_du_jour_retire_la_video(self) -> None:
        contrat = {"lectures": self.LECTURES, "videos": [
            {"id": "vid00000001", "lecture": "Jn 3, 16", "groupe": "mot"},
            {"id": "vid00000002", "raison": "sans lecture", "groupe": "mot"}]}
        generate._filtrer_videos(contrat, self.CATALOGUE)
        self.assertEqual(contrat["videos"], [])

    def test_la_consigne_ne_demande_plus_de_raison(self) -> None:
        demande = {"consigne": "Produis le JSON."}
        generate._ajouter_catalogue(demande, self.CATALOGUE)
        self.assertIn("{id, lecture, groupe", demande["consigne"])
        self.assertNotIn("{id, raison", demande["consigne"])

    def test_filtrer_retire_inconnues_doublons_et_tronque(self) -> None:
        bonnes = [{"id": f"vid{i:08d}", "lecture": "Lc 1, 26-38", "groupe": "mot", "titre": "inventé"}
                  for i in range(10)]
        contrat = {"lectures": self.LECTURES,
                   "videos": [{"id": "inventee123", "lecture": "Lc 1, 26-38", "groupe": "mot"}, bonnes[0], *bonnes]}
        generate._filtrer_videos(contrat, self.CATALOGUE)
        ids = [v["id"] for v in contrat["videos"]]
        self.assertEqual(len(ids), 8)
        self.assertEqual(len(set(ids)), 8)
        self.assertNotIn("inventee123", ids)
        self.assertTrue(all("titre" not in v for v in contrat["videos"]))

    def test_filtrer_retire_sans_lecture_et_groupe_inconnu(self) -> None:
        contrat = {"lectures": self.LECTURES,
                   "videos": [{"id": "vid00000000", "lecture": " ", "groupe": "mot"},
                              {"id": "vid00000001", "lecture": "Lc 1, 26-38", "groupe": "theme"},
                              {"id": "vid00000002", "lecture": "Lc 1, 26-38", "groupe": "livre"}]}
        generate._filtrer_videos(contrat, self.CATALOGUE)
        self.assertEqual([v["id"] for v in contrat["videos"]], ["vid00000002"])

    def test_filtrer_sans_champ_donne_liste_vide(self) -> None:
        contrat: dict = {}
        generate._filtrer_videos(contrat, self.CATALOGUE)
        self.assertEqual(contrat["videos"], [])

    def test_demande_contient_le_catalogue(self) -> None:
        demande = {"consigne": "Produis le JSON."}
        generate._ajouter_catalogue(demande, {"1g4u57TSY0g": "Shema / Écouter"})
        self.assertEqual(demande["catalogue_videos"], ["1g4u57TSY0g | Shema / Écouter"])
        self.assertIn("videos (0 à 8", demande["consigne"])


class SectionManquanteTests(unittest.TestCase):
    """_reparer ne redemande que la section quand c'est la seule faute."""
    CONTEXTE = [{"titre": "Le lieu", "corps_html": "Le texte parle de Mt 11, 25."},
                {"titre": "La suite", "corps_html": "Le verset 27 continue."}]

    @staticmethod
    def _sans(champ: str) -> tuple[dict, list[str]]:
        casse = {**_contrat_valide(), champ: []}
        return casse, valider.valider_contrat(casse)

    def test_une_seule_faute_de_minimum_n_appelle_que_la_section(self) -> None:
        casse, fautes = self._sans("contexte")
        self.assertEqual(fautes, ["contexte : 0 entrées, 2 attendues"])
        with patch("lectionnaire.redaction.generate._appel",
                   return_value=generate.json.dumps({"contexte": self.CONTEXTE})) as appel:
            resultat = generate._reparer(casse, fautes)
        self.assertEqual(appel.call_count, 1)
        systeme, demande = appel.call_args.args
        self.assertEqual(systeme, sections.SECTION)
        charge = json.loads(demande)
        self.assertEqual(set(charge), {"section", "consigne", "lectures", "alentours"})
        self.assertIn("Mt 11, 25-27", charge["lectures"])
        self.assertEqual(valider.valider_contrat(resultat), [])
        self.assertEqual([c["titre"] for c in resultat["contexte"]], ["Le lieu", "La suite"])

    def test_les_racines_recoivent_les_sources_citables(self) -> None:
        casse, fautes = self._sans("racines")
        racines = [{"titre": f"r{i}", "corps_html": "c", "attribution": a}
                   for i, a in enumerate(("Rm 10, 17", "Rm 8, 22", "Is 7, 9"))]
        src = [{"id": "lewis-charite", "auteur": "C. S. Lewis", "titre": "t", "extrait": "x", "regime": "sous_droits"}]
        with patch("lectionnaire.redaction.generate._appel",
                   return_value=generate.json.dumps({"racines": racines})) as appel:
            resultat = generate._reparer(casse, fautes, sources=src)
        self.assertEqual(appel.call_count, 1)
        self.assertEqual(json.loads(appel.call_args.args[1])["sources_citables"], src)
        self.assertEqual(valider.valider_contrat(resultat), [])

    def test_une_autre_faute_garde_la_reparation_de_toute_la_page(self) -> None:
        casse, _ = self._sans("contexte")
        casse["lectures"][0]["corps_html"] = "<p>loue</p>"  # glose orpheline en plus
        fautes = valider.valider_contrat(casse)
        self.assertGreater(len(fautes), 1)
        repare = {k: v for k, v in _contrat_valide().items() if k != "gravure_svg"}
        with patch("lectionnaire.redaction.generate._appel",
                   return_value=generate.json.dumps(repare, ensure_ascii=False)) as appel:
            generate._reparer(casse, fautes)
        self.assertEqual(appel.call_args.args[0], generate.REPARATEUR)

    def test_section_illisible_compte_comme_un_essai_sans_relance(self) -> None:
        casse, fautes = self._sans("contexte")
        with patch("lectionnaire.redaction.generate._appel", return_value="pas du JSON") as appel:
            with self.assertRaisesRegex(generate.BrouillonRejete, "toujours invalide"):
                generate._reparer(casse, fautes)
        self.assertEqual(appel.call_count, 2)  # les deux essais de _reparer, rien de plus


class JourLiturgiqueTests(unittest.TestCase):
    INFOS = {"jour_liturgique_nom": "4e dimanche de l'Avent", "annee": "C", "couleur": "violet",
             "semaine": "4e semaine de l'Avent", "jour": "dimanche"}

    def test_compose_depuis_l_aelf(self) -> None:
        self.assertEqual(generate.jour_liturgique(self.INFOS), "4e dimanche de l'Avent — année C")
        self.assertEqual(generate.jour_liturgique({"jour_liturgique_nom": "Noël"}), "Noël")
        self.assertEqual(generate.jour_liturgique({"annee": "C"}), "")
        self.assertEqual(generate.jour_liturgique({}), "")

    def test_champ_deterministe(self) -> None:
        self.assertIn("jour_liturgique", generate.CHAMPS_DETERMINISTES)
        self.assertIn("ni le titre ni le sous-titre ne le disent", generate.VOIX)

    def test_construire_json_le_prend_de_l_aelf_et_non_du_modele(self) -> None:
        from lectionnaire.bible.refs import JourLiturgique, Lecture
        lecture = Lecture("evangile", "Mt", "Matthieu 11, 25-27", "Mt 11, 25-27")
        jour = JourLiturgique("2026-12-20", self.INFOS, [lecture])
        contenu = {k: v for k, v in _contrat_valide().items() if k not in ("gravure_svg", "date")}
        contenu["lectures"][0]["gloses"] = []
        contenu["lectures"][0]["corps_html"] = "<p>x</p>"
        contenu["jour_liturgique"] = "3e dimanche inventé"
        contenu["videos"] = [{"id": "1g4u57TSY0g", "lecture": "Mt 11, 25-27", "raison": "inventée", "groupe": "mot"}]
        vu: list[str] = []

        def appel(systeme: str, demande: str, **_) -> str:
            vu.append(demande)
            return generate.json.dumps(contenu, ensure_ascii=False)
        with patch.object(generate, "recuperer", return_value=jour), \
                patch.object(generate, "_veille", return_value=[]), \
                patch.object(generate, "preparer_passages", return_value=[]), \
                patch.object(generate, "charger_catalogue", return_value={"1g4u57TSY0g": "Shema / Écouter"}), \
                patch.object(generate, "_appel", side_effect=appel), \
                patch.object(generate, "_generer_gravure", return_value=generate._GRAVURE_ABSENTE), \
                patch.object(generate, "derouler", side_effect=lambda c: {**c, "verification": {}}), \
                patch.object(generate, "choisir", side_effect=lambda c, _: c):
            contrat = generate.construire_json("2026-12-20")
        self.assertEqual(contrat["jour_liturgique"], "4e dimanche de l'Avent — année C")
        self.assertIn("sans le jour liturgique", json.loads(vu[0])["consigne"])
        self.assertEqual(contrat["videos"][0]["raison"], "En lien avec Mt 11, 25-27 : « Shema / Écouter »")


class CarnetGenerationTests(unittest.TestCase):
    PERMIS = {"augustin-Ps-84", "lewis-charite"}

    @staticmethod
    def _qr(i: int, source: str = "augustin-Ps-84", jour: list | None = None) -> dict:
        return {"question": f"Question {i} ?", "reponse_html": "<p>Réponse.</p>",
                "sources": {"jour": ["Mt 22, 37"] if jour is None else jour,
                            "tradition": [{"source": source, "reference": "§ 3"}]}}

    def test_filtrer_carnet_retire_source_inconnue_et_tronque(self) -> None:
        contrat = {"carnet": [self._qr(0, "pseudo-denys")] + [self._qr(i) for i in range(1, 8)]}
        generate._filtrer_carnet(contrat, self.PERMIS)
        self.assertEqual(len(contrat["carnet"]), 5)
        self.assertEqual(contrat["carnet"][0]["question"], "Question 1 ?")
        self.assertEqual(contrat["carnet"][0]["sources"]["tradition"],
                         [{"source": "augustin-Ps-84", "reference": "§ 3"}])

    def test_filtrer_carnet_retire_ancien_format(self) -> None:
        ancien = self._qr(1)
        ancien["sources"]["tradition"] = [{"oeuvre": "heidelberg", "reference": "Q. 4"}]
        contrat = {"carnet": [ancien, self._qr(2)]}
        generate._filtrer_carnet(contrat, self.PERMIS)
        self.assertEqual([q["question"] for q in contrat["carnet"]], ["Question 2 ?"])

    def test_filtrer_carnet_retire_entree_sans_source_ou_vide(self) -> None:
        sans = self._qr(1, jour=[])
        sans["sources"]["tradition"] = []
        vide = self._qr(2)
        vide["reponse_html"] = " "
        contrat = {"carnet": [sans, vide, "pas un objet", self._qr(3)]}
        generate._filtrer_carnet(contrat, self.PERMIS)
        self.assertEqual([q["question"] for q in contrat["carnet"]], ["Question 3 ?"])

    def test_filtrer_carnet_absent_donne_liste_vide(self) -> None:
        contrat: dict = {}
        generate._filtrer_carnet(contrat, self.PERMIS)
        self.assertEqual(contrat["carnet"], [])

    def test_demande_carnet_cite_par_source(self) -> None:
        demande = {"consigne": "Produis le JSON."}
        generate._ajouter_carnet(demande)
        self.assertIn("carnet (3 à 5", demande["consigne"])
        self.assertIn("sources_citables", demande["consigne"])
        self.assertNotIn("oeuvres_tradition", demande)

    def test_reparer_refiltre_le_carnet(self) -> None:
        casse = ReparerTests._casser(ReparerTests(), _contrat_valide())
        fautes = valider.valider_contrat(casse)
        repare = {k: v for k, v in _contrat_valide().items() if k != "gravure_svg"}
        repare["carnet"] = [self._qr(1, "pseudo-denys"), self._qr(2)]
        with patch("lectionnaire.redaction.generate._appel", return_value=generate.json.dumps(repare, ensure_ascii=False)):
            resultat = generate._reparer(casse, fautes, permis=self.PERMIS)
        self.assertEqual([q["question"] for q in resultat["carnet"]], ["Question 2 ?"])


class RacinesSourceesGenerationTests(unittest.TestCase):
    PERMIS = {"chrysostome-Mt-L", "lewis-charite"}

    @staticmethod
    def _r(titre: str, **k) -> dict:
        return {"titre": titre, "corps_html": "<p>x</p>", "attribution": k.pop("attribution", ""), **k}

    def test_filtrer_racines(self) -> None:
        contrat = {"racines": [
            self._r("garde", source="chrysostome-Mt-L"),
            self._r("hors liste", source="augustin-Ps-1"),
            self._r("note", attribution="Note historique"),
            self._r("biblique", attribution="Rm 8, 22"),
            self._r("auteur sans source", attribution="Jean Calvin, Commentaires"),
            "pas un objet",
        ]}
        generate._filtrer_racines(contrat, self.PERMIS)
        self.assertEqual([r["titre"] for r in contrat["racines"]], ["garde", "biblique"])

    def test_passage_non_confirme_retire(self) -> None:
        """Le permis se calcule après _filtrer_passages : un passage non confirmé
        (donc oublié du corpus) ne peut plus porter une racine."""
        candidates = [{"id": "chrysostome-Mt-L", "auteur": "chrysostome"}]
        contrat = {"passages_tradition": [], "racines": [self._r("r", source="chrysostome-Mt-L")]}
        with patch("lectionnaire.redaction.composition.oublier_passage"):
            generate._filtrer_passages(contrat, candidates)
        generate._filtrer_racines(contrat, generate._permis(contrat, eclairages=[]))
        self.assertEqual(contrat["racines"], [])

    def test_ajouter_sources(self) -> None:
        demande = {"consigne": "Produis le JSON."}
        src = [{"id": "lewis-charite", "auteur": "C. S. Lewis", "titre": "Mere Christianity, III, 9",
                "resume": "r", "regime": "sous_droits"}]
        generate._ajouter_sources(demande, src)
        self.assertEqual(demande["sources_citables"], src)
        self.assertIn("source", demande["consigne"])
        self.assertIn("200 caractères", demande["consigne"])
        self.assertNotIn("Note historique", demande["consigne"])  # rien de mémoire

    def test_voix_ne_pousse_plus_calvin_sans_source(self) -> None:
        self.assertNotIn("Calvin", generate.VOIX)

    def test_citations_sourcees_est_deterministe(self) -> None:
        self.assertIn("citations", generate.CHAMPS_DETERMINISTES)


class PassagesTraditionTests(unittest.TestCase):
    CANDIDATES = [
        {"id": "chrysostome-Mt-LXXI", "auteur": "chrysostome", "titre": "Homélie LXXI sur Matthieu",
         "lemme": "LES PHARISIENS, AYANT APPRIS QUE JÉSUS AVAIT FERMÉ LA BOUCHE AUX SADDUCÉENS",
         "analyse": "1. Du premier et du second commandement.", "texte": "1. " + "Corps. " * 400},
        {"id": "augustin-Ps-17", "auteur": "augustin", "titre": "Discours sur le psaume 17",
         "lemme": "CHANT DE DÉLIVRANCE.", "analyse": "Le Christ et l’Église.", "texte": "1. Je vous aimerai."},
    ]

    def test_demande_contient_les_passages_des_deux_auteurs(self) -> None:
        demande = {"consigne": "Produis le JSON."}
        generate._ajouter_passages(demande, self.CANDIDATES)
        p = demande["passages_tradition"]
        self.assertEqual([x["id"] for x in p], ["chrysostome-Mt-LXXI", "augustin-Ps-17"])
        self.assertEqual(p[0]["titre"], "Jean Chrysostome, Homélie LXXI sur Matthieu")
        self.assertEqual(p[1]["titre"], "Augustin d’Hippone, Discours sur le psaume 17")
        self.assertIn("PHARISIENS", p[0]["verset_cite"])
        self.assertNotIn("extrait", p[0])  # il est dans sources_citables
        self.assertNotIn("oeuvre", p[0])
        self.assertNotIn("oeuvre", demande["consigne"])
        self.assertIn("passages_tradition (liste des id", demande["consigne"])

    def test_filtrer_ne_garde_que_les_candidats(self) -> None:
        contrat = {"passages_tradition": ["augustin-Ps-17", "augustin-Ps-INVENTE", 7]}
        generate._filtrer_passages(contrat, self.CANDIDATES)
        self.assertEqual(contrat["passages_tradition"], ["augustin-Ps-17"])

    def test_rien_confirme_par_defaut(self) -> None:
        contrat: dict = {}
        generate._filtrer_passages(contrat, self.CANDIDATES)
        self.assertEqual(contrat["passages_tradition"], [])

    def test_nouveaux_passages_non_confirmes_oublies(self) -> None:
        candidates = [{**self.CANDIDATES[0], "nouveau": True}, {**self.CANDIDATES[1], "nouveau": True}]
        contrat = {"passages_tradition": ["augustin-Ps-17"]}
        with patch("lectionnaire.redaction.composition.oublier_passage") as oublier:
            generate._filtrer_passages(contrat, candidates)
        oublier.assert_called_once_with("chrysostome-Mt-LXXI")



class RevueFinaleGenerateTests(unittest.TestCase):
    def test_reparer_transmet_les_sources_citables(self) -> None:
        casse = ReparerTests._casser(ReparerTests(), _contrat_valide())
        fautes = valider.valider_contrat(casse)
        vu = {}
        def appel(systeme, demande):
            vu["demande"] = generate.json.loads(demande)
            return generate.json.dumps({k: v for k, v in _contrat_valide().items() if k != "gravure_svg"})
        src = [{"id": "lewis-charite", "auteur": "C. S. Lewis", "titre": "t", "resume": "r", "regime": "sous_droits"}]
        with patch("lectionnaire.redaction.generate._appel", side_effect=appel):
            generate._reparer(casse, fautes, permis={"lewis-charite"}, sources=src)
        self.assertEqual(vu["demande"]["sources_citables"], src)

    def test_le_modele_ne_peut_pas_ecraser_la_marque(self) -> None:
        contenu = {"citations": "non", "titre": "x"}
        self.assertEqual(generate._assembler({"citations": generate.CITATIONS_SOURCEES}, contenu)["citations"],
                         generate.CITATIONS_SOURCEES)


class RienDeMemoireTests(unittest.TestCase):
    def test_la_voix_interdit_la_memoire(self) -> None:
        self.assertIn("RIEN N'EST INVENTÉ", generate.VOIX)
        self.assertNotIn("cite la réception", generate.VOIX)

    def test_texte_absent_jamais_ecrit_par_le_modele(self) -> None:
        contrat = {"lectures": [{"reference": "Tb 3, 1", "corps_html": "Texte du modèle.",
                                 "gloses": [{"id": "g"}]}]}
        generate._poser_textes(contrat)
        lec = contrat["lectures"][0]
        self.assertEqual((lec["corps_html"], lec["traduction"], lec["gloses"]), (generate.TEXTE_ABSENT, "", []))

    def test_libelles_fixes(self) -> None:
        contrat = {"titre": "Tenir", "titre_html": "Tenir selon Calvin",
                   "lectures": [{"etiquette": "x", "classe": "évangile"}]}
        generate._fixer_libelles(contrat, ["evangile"])
        self.assertEqual(contrat["titre_html"], "Tenir")
        self.assertEqual(contrat["lectures"][0], {"etiquette": "Évangile", "classe": "evangile"})

    def test_lemme_hors_du_verset_remplace_par_le_mot_pose(self) -> None:
        contrat = {"lectures": [{"corps_html": 'Je te <button class="mot" data-g="g">loue</button>',
                                 "gloses": [{"id": "g", "lemme": "magnifier"}]}]}
        generate._fixer_lemmes(contrat)
        self.assertEqual(contrat["lectures"][0]["gloses"][0]["lemme"], "loue")

    def test_veille_indisponible(self) -> None:
        with patch("lectionnaire.redaction.generate.recuperer", side_effect=OSError("réseau")):
            self.assertEqual(generate._veille("2026-12-22"), [])

    def test_repere_absent_de_la_source_efface(self) -> None:
        self.assertEqual(composition._reperage({"source": "lewis-charite", "reference": "chapitre 987"}), "")


class AelfTests(unittest.TestCase):
    """Une panne de l'API se relance sur place ; une date refusée (4xx), non."""

    def _reponse(self, statut: int) -> Mock:
        r = Mock(status_code=statut)
        r.raise_for_status.side_effect = (refs.requests.HTTPError(response=r) if statut >= 400 else None)
        r.json.return_value = {}
        return r

    def test_panne_relancee_puis_reussie(self) -> None:
        with patch("lectionnaire.bible.refs.requests.get",
                   side_effect=[refs.requests.ConnectionError("réseau"), self._reponse(200)]) as get, \
                patch("lectionnaire.bible.refs.time.sleep"), \
                patch("lectionnaire.bible.refs._parse_aelf", return_value="jour"):
            self.assertEqual(refs.recuperer("2026-12-22"), "jour")
        self.assertEqual(get.call_count, 2)

    def test_erreur_5xx_epuise_les_relances(self) -> None:
        with patch("lectionnaire.bible.refs.requests.get", return_value=self._reponse(503)) as get, \
                patch("lectionnaire.bible.refs.time.sleep"):
            with self.assertRaises(refs.requests.HTTPError):
                refs.recuperer("2026-12-22")
        self.assertEqual(get.call_count, len(refs.ATTENTES_AELF) + 1)

    def test_erreur_4xx_non_relancee(self) -> None:
        with patch("lectionnaire.bible.refs.requests.get", return_value=self._reponse(404)) as get, \
                patch("lectionnaire.bible.refs.time.sleep"):
            with self.assertRaises(refs.requests.HTTPError):
                refs.recuperer("2026-12-22")
        self.assertEqual(get.call_count, 1)


class BoucleDeLaNuitTests(unittest.TestCase):
    """Seul un brouillon rejeté est refait ; une panne ou un bug arrête tout, sans fichier."""

    def _lancer(self, construire, tester=None):
        with tempfile.TemporaryDirectory() as t, \
                patch.object(generate, "JOURS", Path(t)), \
                patch.object(generate, "construire_json", side_effect=construire) as appels, \
                patch.object(generate, "tester", side_effect=tester or (lambda _: [])):
            fichier = Path(t) / "2026-12-22.json"
            try:
                return generate.generer("2026-12-22"), appels.call_count, fichier.exists() and json.loads(
                    fichier.read_text(encoding="utf-8"))
            except RuntimeError as exc:
                return exc, appels.call_count, fichier.exists()

    def test_brouillon_rejete_puis_la_page(self) -> None:
        contrat, appels, ecrit = self._lancer([generate.BrouillonRejete("contrat invalide"), {"verification": {}}])
        self.assertEqual(appels, 2)
        self.assertEqual(contrat["verification"]["essais"]["nombre"], 2)
        self.assertIn("contrat invalide", contrat["verification"]["essais"]["echecs"][0])
        self.assertEqual(ecrit, contrat)

    def test_page_refusee_est_un_rejet(self) -> None:
        contrat, appels, _ = self._lancer([generate.PageRefusee("sans preuve"), {"verification": {}}])
        self.assertEqual(appels, 2)

    def test_json_illisible_hors_du_redacteur_arrete(self) -> None:
        # Un catalogue ou une réponse AELF illisible n'est pas la faute du brouillon.
        erreur, appels, ecrit = self._lancer(json.JSONDecodeError("illisible", "x", 0))
        self.assertIsInstance(erreur, RuntimeError)
        self.assertEqual(appels, 1)
        self.assertFalse(ecrit)

    def test_un_test_qui_plante_ne_laisse_aucun_fichier(self) -> None:
        def plante(_):
            raise KeyError("gabarit")
        with tempfile.TemporaryDirectory() as t, \
                patch.object(generate, "JOURS", Path(t)), \
                patch.object(generate, "construire_json", return_value={"verification": {}}), \
                patch.object(generate, "tester", side_effect=plante):
            with self.assertRaises(KeyError):
                generate.generer("2026-12-22")
            self.assertEqual(list(Path(t).iterdir()), [])

    def test_deux_rejets_aucune_page(self) -> None:
        erreur, appels, ecrit = self._lancer(generate.BrouillonRejete("contrat invalide"))
        self.assertIsInstance(erreur, RuntimeError)
        self.assertEqual(appels, generate.ESSAIS)
        self.assertEqual(generate.ESSAIS, 2)
        self.assertIn("contrat invalide", str(erreur))
        self.assertFalse(ecrit)

    def test_une_panne_ne_regenere_pas(self) -> None:
        erreur, appels, ecrit = self._lancer(RuntimeError("Claude en panne"))
        self.assertEqual(appels, 1)
        self.assertIn("Claude en panne", str(erreur))
        self.assertFalse(ecrit)

    def test_un_test_echoue_arrete_sans_regenerer(self) -> None:
        erreur, appels, ecrit = self._lancer(lambda _: {"verification": {}}, lambda _: ["rendu impossible"])
        self.assertEqual(appels, 1)
        self.assertIn("bug de code", str(erreur))
        self.assertFalse(ecrit)

if __name__ == "__main__":
    unittest.main()
