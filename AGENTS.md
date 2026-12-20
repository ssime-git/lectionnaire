# Lectionnaire — guide pour les agents

Site statique : une page d'étude biblique par jour, en français. Un modèle
rédige un brouillon, un humain le relit, la fusion de la PR le publie sur
Cloudflare Pages (dossier `docs/`, branche `main`).

## Commandes

`uv` gère Python ; le `Makefile` est le seul point d'entrée, en local comme en CI.

| Commande | Rôle |
|---|---|
| `make setup` | installe l'environnement |
| `make check` | tests Python et JS, puis validation des jours de démonstration |
| `make lint` | imports et erreurs évidentes (ruff) |
| `make generate DATE=AAAA-MM-JJ` | rédige un brouillon et le vérifie |
| `make dossier DATE=AAAA-MM-JJ` | affiche le dossier de preuves d'une page |
| `make verifier DATE=AAAA-MM-JJ` | revérifie une page retouchée |
| `make validate DATE=AAAA-MM-JJ` | contrôle un jour |
| `make render DATE=AAAA-MM-JJ` | produit la page HTML |
| `make ecarts` | compare les pages au texte biblique du dépôt |
| `make serve` | aperçu sur http://localhost:8000 |

Avant de dire qu'un changement est fini : `make lint` et `make check`.

## Organisation

```
src/lectionnaire/
  chemins.py     emplacements du dépôt
  bible/         références, numérotation, texte Segond et Crampon, imports
  tradition/     Pères et Réformateurs, registre des sources
  redaction/     appels aux modèles, rédaction, boucle de vérification
  controle/      contrat du jour, dossier de preuves, seconde lecture
  rendu/         page HTML, gravure, scènes
  liturgie.py    couleur du jour
  videos.py      catalogue de vidéos
data/jours/      un JSON par jour : c'est lui qu'on corrige
docs/            site publié ; les pages datées sont produites par `make render`
```

## Génération et vérification

RIEN n'est inventé. Chaque page marquée `preuves: "strictes"` suit ce déroulé :

1. références du jour (AELF) ;
2. dossier de preuves monté par le programme (`controle/dossier.py`) : lectures,
   mots hébreux et grecs, lexique, versets voisins, veille, extraits des auteurs ;
3. rédaction à partir de ce seul dossier (`redaction/generate.py`) ;
4. contrôles du programme (`controle/preuves.py`) : citations, mots originaux,
   références, autorités nommées, dates ;
5. seconde lecture phrase par phrase (`controle/verifier.py`) : chaque affirmation
   a un extrait, que le programme retrouve dans le dossier ;
6. réécriture des blocs refusés, puis retrait (`redaction/verification.py`).

Sans vérification aboutie, aucune page n'est écrite. Un texte modifié ensuite
change d'empreinte et `make validate` le refuse jusqu'au prochain `make verifier`.
Tout nouveau champ rédigé par le modèle s'ajoute à `controle/blocs.py`, sinon il
échappe au contrôle.

## Règles

- **La fusion publie.** Ne fusionne jamais une PR ; l'utilisateur le fait après relecture.
- **Le texte biblique vient du dépôt**, jamais du modèle. Ne retouche pas à la main
  une lecture marquée `texte_biblique: "depot"`.
- Une glose qui dit « Segond traduit… » cite les mots exacts de la lecture.
- **Pas de lien, pas de citation** : un auteur n'est cité que depuis le registre
  `src/lectionnaire/tradition/sources.py`. Un auteur sous droits est paraphrasé, ou
  cité sur 200 caractères au plus.
- La traduction liturgique de l'AELF est sous droits : l'API ne sert qu'aux références.
- Corrige `data/jours/*.json`, puis relance `make render` ; pas de retouche directe
  d'une page datée dans `docs/`.
- Aucun secret dans le dépôt. Ne lance pas Wrangler : les réglages Cloudflare sont
  faits par l'utilisateur.
- Le quota Workers AI (10 000 neurones par jour) est réservé au carnet ; la rédaction
  passe par Claude.
