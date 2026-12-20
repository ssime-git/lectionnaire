.DEFAULT_GOAL := help

PYTHON := uv run python
DEMO_DAYS := 2026-07-08 2026-12-17 2026-02-21
# Moteur de rédaction : claude (abonnement Pro) ; MOTEUR=workers-ai pour Workers AI.
MOTEUR ?= claude

.PHONY: help setup test check validate render index catalogue calvin segond crampon ecarts generate rapport serve

help:
	@echo "make setup | test | check | validate DATE=AAAA-MM-JJ | render DATE=AAAA-MM-JJ | index | catalogue | calvin | segond | crampon | ecarts [DATE=AAAA-MM-JJ] | generate DATE=AAAA-MM-JJ | rapport DATE=AAAA-MM-JJ | serve"

setup:
	uv sync

test:
	$(PYTHON) -m unittest discover -s tests -v
	node --test 'tests/js/*.test.mjs'

check: test
	@for day in $(DEMO_DAYS); do $(PYTHON) src/valider.py data/jours/$$day.json; done

validate:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	$(PYTHON) src/valider.py data/jours/$(DATE).json

render:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	$(PYTHON) src/render.py $(DATE)

index:
	$(PYTHON) -c "import sys; sys.path.insert(0, 'src'); import render; render.reconstruire_index()"

# Importe une fois les Commentaires de Calvin (4 PDF, cache .cache/calvin, jamais commités).
calvin:
	$(PYTHON) src/calvin.py

catalogue:
	$(PYTHON) src/videos.py

segond:
	$(PYTHON) src/importer_segond.py

# Importe les deutérocanoniques de la Crampon 1923 (Wikisource, domaine public).
crampon:
	$(PYTHON) src/importer_crampon.py

ecarts:
	$(PYTHON) src/ecriture.py $(DATE)

generate:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	LECTIONNAIRE_MOTEUR=$(MOTEUR) $(PYTHON) src/generate.py $(DATE)

# Compte rendu de la vérification des citations (joint à la pull request).
rapport:
	@test -n "$(DATE)" || (echo "DATE=AAAA-MM-JJ requis"; exit 2)
	@$(PYTHON) src/verifier.py data/jours/$(DATE).json

serve:
	$(PYTHON) -m http.server --directory docs 8000
