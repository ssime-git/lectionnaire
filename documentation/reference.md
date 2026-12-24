# Référence

Le workflow et la relecture sont dans le [README](../README.md). Ici : les
réglages, les sources et le design.

## Workflows GitHub

| Fichier | Déclencheur | Rôle |
|---|---|---|
| `generer-brouillon.yml` | 02:20 UTC, ou à la demande | génère, vérifie, ouvre la PR de brouillon |
| `claude-feedback.yml` | commentaire `/claude-feedback` sur une PR de brouillon | retravaille la page, la revérifie |
| `rendre-brouillon.yml` | JSON modifié dans une PR de brouillon | revérifie le texte, refait la page |
| `reconstruire-index.yml` | fusion d'un jour | met à jour l'accueil et la liste des jours |
| `catalogue-videos.yml` | chaque lundi | propose le catalogue de vidéos à jour |

## Réglages

- **Secret GitHub** : `CLAUDE_CODE_OAUTH_TOKEN`, obtenu avec `claude setup-token`
  (abonnement Claude Pro). C'est le seul nécessaire. Ne copie jamais un jeton
  dans le dépôt ni dans un message.
- **Droits GitHub** : Settings → Actions → General, autoriser les workflows à
  écrire et à créer des PR.
- **Cloudflare Pages** : branche de production `main`, dossier de sortie `docs`.
- **Carnet de questions** (`functions/api/carnet.js`) : liaisons `AI` et
  `CARNET_KV`, variables `TURNSTILE_SITEKEY` et `TURNSTILE_SECRET`. Sans elles,
  il reste fermé. `PLAFOND_JOUR` et `PLAFOND_VISITEUR` limitent l'usage. Le quota
  gratuit de Workers AI lui est réservé.
- **Modèles** : `MODELE_REDACTEUR` (premier jet) et `MODELE_CLAUDE` (le reste), dans
  [moteurs.py](../src/lectionnaire/redaction/moteurs.py).

## Vérification, dans le code

| Étape | Fichier |
|---|---|
| dossier de preuves | [controle/dossier.py](../src/lectionnaire/controle/dossier.py) |
| rédaction | [redaction/generate.py](../src/lectionnaire/redaction/generate.py) |
| découpage de la page en blocs | [controle/blocs.py](../src/lectionnaire/controle/blocs.py) |
| contrôles du programme | [controle/preuves.py](../src/lectionnaire/controle/preuves.py), [controle/langue.py](../src/lectionnaire/controle/langue.py) |
| seconde lecture et compte rendu | [controle/verifier.py](../src/lectionnaire/controle/verifier.py) |
| boucle de réécriture, arbitre et retrait | [redaction/verification.py](../src/lectionnaire/redaction/verification.py) |
| tri des vidéos et choix de l'analogie | [redaction/choix.py](../src/lectionnaire/redaction/choix.py) |

Une page vérifiée garde ses preuves et une empreinte dans la clé `verification`
de son JSON. Si le texte change, `make validate` la refuse jusqu'au prochain
`make verifier`. Changer d'analogie ne demande pas de nouvelle vérification.

## Sources et droits

| Source | Usage | Droits | Import |
|---|---|---|---|
| [Louis Segond 1910](https://ebible.org/fraLSG/) | texte biblique | domaine public | `make segond` |
| [Crampon 1923](https://fr.wikisource.org/wiki/Bible_Crampon_1923) | deutérocanoniques | domaine public | `make crampon` |
| [STEPBible](https://github.com/STEPBible/STEPBible-Data) (Tyndale House, Cambridge) | mots hébreux et grecs, lexique abrégé | CC BY 4.0 | `make mots` |
| Jean Chrysostome, Augustin (Wikisource) | commentaires | traductions du domaine public, transcription CC BY-SA | au besoin, les homélies du jour |
| Jean Calvin (Université de Genève) | commentaires | domaine public | `make calvin` |
| `data/eclairages.json` | auteurs d'aujourd'hui | sous droits : paraphrase et lien | à la main |
| AELF | références du jour seulement | sa traduction n'est jamais reproduite | à chaque génération |

Crampon ne numérote pas toujours les versets comme l'AELF. Les chapitres
incertains (Tobie, Judith, une partie du Siracide…) ne sont pas affichés : la
page renvoie le lecteur à sa Bible. `make ecarts` compare toutes les pages au
texte du dépôt.

## Design

Direction « épurée » : beaucoup d'air, de fins filets, une seule couleur
d'accent (la couleur liturgique) ; la couleur vive vit dans les scènes. Le thème
sombre est un brun cacao chaud, jamais noir.

- **Scènes** : `src/lectionnaire/rendu/scene.py` compose, sans modèle ni réseau, des aplats
  colorés au pastel derrière le bois gravé du jour, et une scène abstraite pour
  la question finale (et la pause, si le JSON en porte une). Même date, même
  image ; couleurs en variables CSS que la météo et le thème font glisser.
- **Défilement** : ↓ les sections se révèlent, l'analogie s'éclaire mot à mot,
  les scènes de pause s'ouvrent ; → lectures et racines restent des rails.
  Tout cela ne s'applique qu'avec JavaScript (classe `js`) : sans lui, la page
  se lit d'un bloc.
- **Mots entourés** : un trait à la main se dessine à l'écran ; la glose
  s'ouvre dans le compagnon (onglet « Mot »), à côté de Voir et Demander. Les
  `details` restent dans le document pour la lecture sans JS et l'impression.
- **Champs facultatifs** du JSON : `gloses[].aujourdhui` (ce que le mot dit
  pour nous aujourd'hui) et `pauses` (au plus une `{question, suite}`). Le
  générateur les demande ; le validateur les contrôle.

La couleur d'accent vient du calendrier liturgique, jamais d'un choix esthétique.

## Éclairages contemporains

La rubrique facultative « Éclairages contemporains » est alimentée par
`data/eclairages.json`, un petit corpus éditorial relu, indépendant du modèle
qui génère les brouillons. Chaque entrée contient une œuvre, un chapitre, un
lien de vérification, la date de vérification et des versets d’ancrage précis.
Elle distingue la reformulation de l’auteur, le rapprochement éditorial avec
le texte du jour et les limites de ce rapprochement. Pas de citation longue,
pas d’attribution inventée, pas de rubrique si aucun verset ne correspond.
Le corpus réunit des voix protestantes, anglicanes, catholiques, orthodoxes
et juives (Lewis, Bonhoeffer, Barth, Stott, Keller, Wright, Ellul, Ratzinger,
Nouwen, Bloom, Schmemann, Delbrêl, Heschel…) ; un champ `echo` relie parfois
l'œuvre moderne à un classique (Luther, Augustin, Kierkegaard, Edwards…), et
`decouvrir` dit pourquoi lire le livre en entier. Le champ `preuve` garde, pour
le relecteur, ce que la page source confirme.

Pour ajouter un éclairage, vérifier la source avant d’écrire une reformulation
originale, puis renseigner les champs du corpus et ses ancrages
`[livre, chapitre, verset]` ou `[livre, chapitre, début, fin]` (psaumes en
numérotation hébraïque, celle de Segond). Au plus deux encarts par jour,
d'auteurs différents, l'évangile d'abord, et jamais une voix que les lectures
de la veille appelaient déjà. Les références multichapitres ne
déclenchent pas d’encart. Relancer le rendu des jours concernés après une
modification du corpus ; les brouillons futurs le prennent en compte au rendu.

## Ambiance météo

Le rendu peut lire `data/meteo.json` avec les champs `ville`, `latitude` et
`longitude`. Sans configuration, la palette chaleureuse reste disponible sans
appel réseau. Avec configuration, une requête Open-Meteo à l’ouverture de la
page nuance les fonds selon le temps actuel : soleil (miel), nuages (lin),
pluie (terre cuite), neige (ivoire). Le choix clair/sombre reste indépendant.
Aucune géolocalisation du lecteur. En cas d’échec, la palette par défaut et
l’intégralité de la lecture restent accessibles.

Documentation de la source : https://open-meteo.com/en/docs (vérifiée le
15 novembre 2026). La ville n’est pas encore configurée.
