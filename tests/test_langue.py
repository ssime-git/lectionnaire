"""Une page se lit en français d'aujourd'hui (controle/langue.py)."""

from __future__ import annotations

import json
import unittest

from lectionnaire.chemins import DATA
from lectionnaire.controle.langue import fautes_de_langue


class LangueTests(unittest.TestCase):
    def test_calvin_recopie_refuse_meme_sans_guillemets(self) -> None:
        for texte in ("« les gens se sont contentez des noms anciens, el qui estoyent desjà usitez »",
                      "ils ont nommé les enfans par le nom de leurs prédécesseurs", "ce qui dépendoit de lui"):
            self.assertIn("ancien français", " ".join(fautes_de_langue(texte)), texte)

    def test_terme_de_grammaire_refuse(self) -> None:
        for terme in ("piel", "pi'el", "hiphil", "hithpael", "aoriste"):
            self.assertIn("grammaire", " ".join(fautes_de_langue(f"Le verbe, au {terme}, veut dire enseigner.")), terme)

    def test_anglais_refuse(self) -> None:
        self.assertIn("anglais", " ".join(fautes_de_langue("Il signifie the messenger.")))

    def test_francais_moderne_accepte(self) -> None:
        self.assertEqual(fautes_de_langue(
            'Benoît croit, voit et reçoit : tout droit, à cet endroit étroit. <span class="gr">el</span>, go\'el, '
            "l'inceste, un exploit, même toujours, la foi, le thé."), [])

    def test_la_segond_et_la_crampon_sont_du_francais_moderne(self) -> None:
        for dossier in ("segond1910", "crampon1923"):
            for f in sorted((DATA / dossier).glob("*.json")):
                contenu = json.dumps(json.loads(f.read_text(encoding="utf-8")), ensure_ascii=False)
                with self.subTest(livre=f.stem):
                    self.assertEqual([x for x in fautes_de_langue(contenu) if "ancien" in x], [])
