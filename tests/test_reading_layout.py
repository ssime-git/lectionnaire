from __future__ import annotations

import json
import unittest
from html.parser import HTMLParser

from lectionnaire.rendu import render


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.readings = []
        self.notes = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'article' and a.get('id', '').startswith('lecture-'):
            self.readings.append(a['id'])
        if tag == 'details' and a.get('class') == 'glose':
            self.notes.append(a['id'])


class CompleteReadingTests(unittest.TestCase):
    def test_toutes_les_lectures_et_notes_sont_dans_le_document(self):
        d = render.charger_jour('2026-10-25')
        page = render.rendre_html(d)
        p = PageParser()
        p.feed(page)
        self.assertEqual(p.readings, [f'lecture-{i}' for i in range(len(d['lectures']))])
        self.assertEqual(p.notes, [g['id'] for l in d['lectures'] for g in l['gloses']])
        # Rien n'est replié dans le HTML : c'est le script qui dévoile pas à pas.
        self.assertNotRegex(page, r'class="[^"]*\bclos\b')

    def test_le_decoupage_en_versets_ne_perd_aucun_mot(self):
        for f in sorted(render.JOURS.glob('20*.json')):
            for lec in json.loads(f.read_text(encoding='utf-8'))['lectures']:
                vs = render.versets(lec['corps_html'])
                if vs:
                    with self.subTest(jour=f.stem, ref=lec['reference']):
                        self.assertEqual(''.join(render._texte(' '.join(vs)).split()),
                                         ''.join(render._texte(lec['corps_html']).split()))

    def test_une_genealogie_reste_entiere(self):
        d = render.charger_jour('2026-12-17')
        self.assertEqual(d['lectures'][-1]['versets'], [])
        self.assertIn('<ul class="chaine">', render.rendre_html(d))

    def test_meteo_absente_ne_fabrique_pas_de_ville(self):
        d = render.charger_jour('2026-10-25')
        d['meteo'] = {}
        page = render.rendre_html(d)
        self.assertIn('id="meteo-config" type="application/json">{}</script>', page)

    def test_configuration_meteo_echappee_pour_un_script(self):
        d = render.charger_jour('2026-10-25')
        d['meteo'] = {'ville': '</script><script>alert(1)</script>', 'latitude': 0, 'longitude': 0}
        page = render.rendre_html(d)
        self.assertNotIn('</script><script>alert(1)</script>', page)
        self.assertIn('\\u003c/script\\u003e', page)
