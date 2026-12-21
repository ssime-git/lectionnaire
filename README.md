# Lectionnaire

Une page d'étude biblique par jour, sur les lectures du lectionnaire romain,
dans la tradition protestante (ÉPUdF) : **<https://lectionnaire.pages.dev/>**

Claude rédige un brouillon à partir de sources réunies d'avance, un programme
vérifie chaque affirmation, une personne relit. **Rien n'est inventé, et seule
la fusion d'une PR publie.**

## Le workflow

```mermaid
flowchart TD
    A["Chaque nuit, pour le lendemain<br/>ou à la demande"] --> B["Références du jour (AELF)"]
    B --> C["Dossier de preuves<br/>lectures, mots hébreux et grecs, lexique,<br/>versets voisins, extraits des auteurs"]
    C --> D["Rédaction par Claude,<br/>à partir du seul dossier"]
    D --> E["Contrôles du programme,<br/>puis seconde lecture phrase par phrase"]
    E -->|bloc refusé| F["Réécriture, puis retrait<br/>si la preuve manque toujours"]
    F --> E
    E -->|vérification impossible| X["Arrêt : ni page, ni PR"]
    E -->|tout est prouvé| G["PR de brouillon, avec les preuves<br/>et un aperçu Cloudflare"]
    G --> H{"Relecture humaine"}
    H -->|"/claude-feedback ou retouche du JSON"| E
    H -->|fusion| I["Page publiée"]
```

- **Dossier de preuves** : le programme le monte, jamais le modèle. Le texte
  biblique vient du dépôt, mot pour mot.
- **Contrôles du programme** : citations, mots originaux, références, auteurs
  nommés, dates.
- **Seconde lecture** : un autre appel à Claude juge chaque phrase et recopie
  l'extrait qui prouve chaque affirmation. Le programme vérifie que cet extrait
  est bien dans le dossier.
- **Trois tours au plus.** Un bloc toujours refusé est retiré. S'il est
  indispensable (la question finale, par exemple), tout s'arrête.
- **Deux brouillons au plus.** Un brouillon rejeté (contrat invalide, page
  refusée, JSON illisible) est refait de zéro, une fois. Une panne de Claude ou
  de l'API AELF est relancée sur place, sans régénérer ; un échec du rendu est
  un bug de code et arrête tout. Sans page, rien n'est écrit et une issue
  « Génération du … échouée » s'ouvre avec le lien du journal.

La seconde lecture reste une IA : elle aide la relecture humaine, elle ne la
remplace pas. Les pages générées avant la fin décembre 2026 n'ont pas suivi ce
workflow.

## Relire et publier

1. Ouvre la PR `draft/AAAA-MM-JJ` et son lien « Relire la page du jour ».
2. Lis le compte rendu. « Vérifié par la machine » n'est pas à refaire.
   « Tranché par la machine » dit ce que la génération a décidé seule : blocs
   retirés, refus contestés et interprétations jugés par un arbitre, vidéos
   écartées, variante d'analogie choisie. « À trancher par toi » ne garde que
   ce qu'elle n'a pas pu décider (alertes, texte absent du dépôt, retouches
   humaines). Jette un œil à la gravure et au ton dans l'aperçu.
3. Pour changer l'analogie : `analogie.choisi` (0, 1 ou 2) dans
   `data/jours/AAAA-MM-JJ.json`.
4. Pour corriger, au choix :
   - commente **`/claude-feedback <consignes>`** : Claude retravaille la page,
     puis elle repasse par la vérification ;
   - modifie le JSON dans la PR : ton texte est vérifié, jamais réécrit. Une
     affirmation sans preuve fait échouer le contrôle, qui en donne la liste.
5. Fusionne : Cloudflare Pages publie le site.

Pour une autre date : **Actions → Générer un brouillon du lectionnaire → Run
workflow**. Un jour déjà publié n'est pas régénéré.
Coche « Test à blanc » pour essayer le code d'une branche : la page est
générée et testée, laissée en artefact du run, sans PR ni issue.

## En local

Il faut [uv](https://docs.astral.sh/uv/getting-started/installation/), Node pour
les tests JS, et la CLI `claude` connectée pour générer ou vérifier.

```bash
make setup                       # installe l'environnement
make generate DATE=2026-12-24    # rédige et vérifie un brouillon
make dossier  DATE=2026-12-24    # affiche ses preuves (page déjà générée)
make verifier DATE=2026-12-24    # revérifie après une retouche
make validate DATE=2026-12-24    # contrôle le JSON
make render   DATE=2026-12-24    # produit la page HTML
make serve                       # aperçu sur http://localhost:8000
make lint check                  # avant de proposer un changement de code
```

`make` seul liste toutes les commandes.

## Où est quoi

| Dossier | Contenu |
|---|---|
| `data/jours/` | un JSON par jour : c'est lui qu'on corrige |
| `data/` (le reste) | Bible, mots originaux, Pères et Réformateurs, éclairages, vidéos |
| `src/lectionnaire/` | le code : `bible`, `tradition`, `redaction`, `controle`, `rendu` |
| `template/` | le modèle de page, commun à tous les jours |
| `docs/` | le site publié ; les pages datées sont produites par `make render` |
| `functions/` | le carnet de questions libres (Cloudflare) |

Pour aller plus loin : [documentation/reference.md](documentation/reference.md)
(réglages, sources et droits, design) et [AGENTS.md](AGENTS.md) (règles pour les
agents de code).
