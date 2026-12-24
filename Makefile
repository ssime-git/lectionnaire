.DEFAULT_GOAL := help

PYTHON := uv run python
DEMO_DAYS := 2026-07-08 2026-12-17 2026-02-21
# Moteur de rédaction : claude (abonnement Pro) ; MOTEUR=workers-ai pour Workers AI.
MOTEUR ?= claude

.PHONY: help setup lint test check validate render parcours pages index catalogue calvin segond crampon ecarts mots generate dossier verifier stabilite rapport serve

help:
	@echo "make setup | lint | test | check | validate DATE=AAAA-MM-JJ | render DATE=AAAA-MM-JJ | parcours DATE=AAAA-MM-JJ | pages | index | catalogue | calvin | segond | crampon | mots | ecarts [DATE=AAAA-MM-JJ] | generate DATE=AAAA-MM-JJ | dossier DATE=AAAA-MM-JJ | verifier DATE=AAAA-MM-JJ [REECRIRE=1] | stabilite DATE=AAAA-MM-JJ | rapport DATE=AAAA-MM-JJ | serve"

setup:
	uv sync

lint:
	uv run ruff check src tests

test:
	$(PYTHON) -m unittest discover -s tests -v
	node --test 'tests/js/*.test.mjs'

check: test
	@for day in $(DEMO_DAYS); do $(PYTHON) -m lectionnaire.controle.valider data/jours/$$day.json; done

validate:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	$(PYTHON) -m lectionnaire.controle.valider data/jours/$(DATE).json

render:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	$(PYTHON) -m lectionnaire.rendu.render $(DATE)

# Suit la page rendue comme un lecteur, dans un vrai navigateur (Chrome ou Chromium).
parcours:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	node tests/js/parcours.mjs docs/$(DATE).html

# Guide, année liturgique, approche (template/pages/).
pages:
	$(PYTHON) -m lectionnaire.rendu.render pages

index:
	$(PYTHON) -c "from lectionnaire.rendu.render import reconstruire_index; reconstruire_index()"

# Importe une fois les Commentaires de Calvin (4 PDF, cache .cache/calvin, jamais commités).
calvin:
	$(PYTHON) -m lectionnaire.tradition.calvin

catalogue:
	$(PYTHON) -m lectionnaire.videos

segond:
	$(PYTHON) -m lectionnaire.bible.importer_segond

# Importe les deutérocanoniques de la Crampon 1923 (Wikisource, domaine public).
crampon:
	$(PYTHON) -m lectionnaire.bible.importer_crampon

# Importe les mots hébreux et grecs et leur lexique (STEPBible, CC BY 4.0).
mots:
	$(PYTHON) -m lectionnaire.bible.importer_mots

ecarts:
	$(PYTHON) -m lectionnaire.bible.ecriture $(DATE)

generate:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	LECTIONNAIRE_MOTEUR=$(MOTEUR) $(PYTHON) -m lectionnaire.redaction.generate $(DATE)

# Le dossier de preuves d'une page : tout ce qu'elle a le droit d'affirmer.
dossier:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	@$(PYTHON) -m lectionnaire.controle.dossier $(DATE)

# Revérifie une page retouchée. REECRIRE=1 laisse le modèle corriger les blocs refusés.
verifier:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	LECTIONNAIRE_MOTEUR=$(MOTEUR) $(PYTHON) -m lectionnaire.redaction.verification $(DATE) $(if $(REECRIRE),--reecrire)

# Mesure : trois vérifications à froid, combien de blocs changent de verdict ? (appelle le modèle, rien n'est écrit)
stabilite:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	LECTIONNAIRE_MOTEUR=$(MOTEUR) $(PYTHON) -m lectionnaire.redaction.verification $(DATE) --stabilite

# Compte rendu de la vérification (joint à la pull request).
rapport:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	@$(PYTHON) -m lectionnaire.controle.verifier data/jours/$(DATE).json

serve:
	$(PYTHON) -m http.server --directory docs 8000
