# podcast-engine

Moteur de génération de podcasts IA en français (phase 1, ligne de commande).

À partir d'un sujet, d'une durée, d'un niveau et d'un format, le moteur fait les recherches,
compile un dossier de fond sourcé, écrit un dialogue entre un présentateur et un ou deux
intervenants, le vérifie, puis produit un MP3 prêt à écouter.

```
paramètres → plan d'enquête → recherches → dossier de fond → script en scènes
           → vérification → voix (scène par scène) → montage → MP3 + fichiers annexes
```

## Installation

Python 3.11+ et ffmpeg sont nécessaires.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # puis renseigner GEMINI_API_KEY
```

La clé n'apparaît jamais dans le code, les logs ni les sorties. `.env` est ignoré par git.

## Utilisation

```bash
# Épisode de 5 minutes à 2 voix
python -m podcast_engine generate --subject "Pourquoi le ciel est bleu" --duration 5 --level debutant --format duo_complice

# Personnages personnalisés (voir examples/characters.json)
python -m podcast_engine generate --subject "La fusion nucléaire" --duration 20 --format table_ronde --characters examples/characters.json

# Même script, nouvelles voix : aucune recherche ni écriture
python -m podcast_engine revoice output/<episode> --characters examples/autres_voix.json

# Voix disponibles
python -m podcast_engine voices

# Tout le pipeline sans clé ni réseau (faux audio), pour les tests
python -m podcast_engine generate --subject "Les volcans" --mock
```

Options de personnalisation :

| Option | Valeurs | Effet |
|---|---|---|
| `--duration` | 5, 10, 20, 30 | durée visée en minutes |
| `--level` | debutant, intermediaire, expert | niveau de vulgarisation |
| `--format` | duo_complice, interview_expert, debat, table_ronde | forme : discussion à deux, interview d'un intervenant, débat, table ronde (`python -m podcast_engine formats`) |
| `--pace` | pose, normal, dynamique | rythme de tous les personnages ; la longueur du script s'adapte pour garder la durée |
| `--tone` | serieux, complice, humoristique, chaleureux, neutre, passionne | ton de tous les personnages |
| `--voice-quality` | standard (défaut), premium | premium = modèle haut de gamme, plus cher (pas de différence nette à l'écoute) |
| `--characters` | fichier JSON | noms, rôles, voix, ton et rythme de chaque personnage |
| `--no-cache` | | refait recherches et script |

`revoice` accepte aussi `--pace`, `--tone` et `--voice-quality`. Changer le rythme en revoice
modifie la durée, puisque le script ne change pas.

Chaque épisode est écrit dans `output/<date>_<titre>/` :

| Fichier | Contenu |
|---|---|
| `episode.mp3` | MP3 128 kbps, -16 LUFS, ID3 avec la mention « Contenu généré par intelligence artificielle » |
| `transcript.md` | transcription lisible, avec les noms des personnages |
| `sources.json` | plan d'enquête, dossier de fond et sources (titres et URL) |
| `report.json` | durée réelle, recherches, jetons et coût estimé par étape et au total, rapport de vérification |
| `script.json`, `params.json` | script et paramètres, réutilisés par `revoice` |

## Serveur (phase 2)

Le serveur expose le moteur par une API web, pour l'application mobile. Un épisode prend
plusieurs minutes : l'appli reçoit tout de suite un numéro de tâche et suit sa progression.

```bash
pip install -e ".[server]"
# Dans .env : GEMINI_API_KEY=... et PODCAST_ADMIN_TOKEN=<un long secret>
python -m podcast_engine serve                 # http://127.0.0.1:8000, documentation sur /docs
python -m podcast_engine serve --mock          # sans clé ni dépense, pour tester
python -m podcast_engine create-user --name Tony --credits 500   # affiche le jeton d'accès
```

| Méthode | Chemin | Rôle |
|---|---|---|
| GET | `/v1/voices`, `/v1/formats` | catalogue des voix et des formats |
| GET | `/v1/me` | crédits et historique |
| POST | `/v1/episodes` | demander un épisode (mêmes options que la ligne de commande) |
| GET | `/v1/jobs/{id}` | état, place dans la file, progression, coût |
| DELETE | `/v1/jobs/{id}` | annuler une demande encore en attente |
| GET | `/v1/episodes`, `/v1/episodes/{id}` | épisodes de l'utilisateur |
| GET | `/v1/episodes/{id}/audio` \| `/transcript` \| `/sources` | fichiers de l'épisode |
| POST | `/v1/episodes/{id}/revoice` | mêmes textes, nouvelles voix |
| POST | `/v1/admin/users`, `/v1/admin/users/{id}/credits` | administration (jeton admin) |

Toutes les routes `/v1` sauf les catalogues demandent `Authorization: Bearer <jeton>`.

**Crédits** : 1 crédit = 0,01 $ de coût API (`podcast_engine/data/server.toml`). Une estimation
prudente est réservée au lancement, puis le coût réel est facturé et le reste rendu. En cas
d'échec ou de refus du sujet, tout est rendu. Chaque mouvement est inscrit dans un journal.

**File d'attente** : `workers = 1` par défaut, pour respecter la limite de 10 requêtes de voix
par minute ; le limiteur est commun à tous les épisodes. Une tâche interrompue (serveur
arrêté) repart au redémarrage et reprend grâce au cache.

**Stockage** : base SQLite et fichiers dans `--data-dir`. La base (`server/db.py`) et le
stockage (`server/storage.py`) sont isolés pour passer plus tard à Cloud SQL et Cloud Storage.

**Docker** : `docker build -t podcast-engine .` puis
`docker run -p 8000:8000 -v $PWD/server_data:/data --env-file .env podcast-engine`.

## Choix des modèles et coût

Les modèles sont définis dans `podcast_engine/data/models.toml` (surchargeables par
`PODCAST_MODEL_<ETAPE>` dans `.env`) :

| Étape | Modèle par défaut |
|---|---|
| Plan, recherches, dossier, vérification | `gemini-3.5-flash-lite` |
| Écriture du script | `gemini-3.8-flash` |
| Voix | `gemini-3.8-flash-lite-tts` (standard) ou `gemini-3.8-flash-tts` (premium) |

Les prix sont centralisés dans `podcast_engine/data/pricing.toml`, avec leurs périodes.
Le rapport donne le coût aux prix du jour **et** aux prix de la prochaine période
(hausse du 1er janvier 2027). Les recherches Google sont comptées à 14 $ / 1000 par
prudence, même si les 5 000 premières du mois sont gratuites (`assume_free_quota`).

## Architecture

```
podcast_engine/
  cli.py                 commandes generate, revoice, voices
  config.py              .env, modèles, chemins ; passage à Vertex AI par GEMINI_BACKEND=vertex
  characters.py          préréglages, surcharges, validation (voix du catalogue uniquement)
  costs.py               prix par date, suivi des jetons, rapport de coût
  cache.py               cache disque avec durée de validité
  audio.py               WAV, ffmpeg (loudnorm 2 passes, MP3, ID3)
  providers/
    base.py              interfaces LLMProvider, SearchProvider, TTSProvider
    gemini.py            implémentation Gemini (SDK google-genai)
    mock.py              implémentation factice pour --mock
    factory.py           choix du fournisseur
  pipeline/
    planner.py           contrôle du sujet, sous-questions
    research.py          une recherche par sous-question, consignes de sources
    dossier.py           dossier de fond JSON
    script.py            scènes de 2 voix max, contrôle de longueur (±10 %)
    verify.py            vérification des faits contre le dossier
    voice.py             synthèse scène par scène, consignes de style, reprise
    orchestrator.py      enchaînement generate / revoice
  data/                  models.toml, pricing.toml, presets.toml, voices.toml
```

Pour changer de fournisseur (par exemple Mistral Voxtral pour la voix), il suffit
d'implémenter `TTSProvider` et de l'enregistrer dans `providers/factory.py`.

### Points importants

- **2 voix maximum par appel TTS.** Le script est découpé en scènes : intro (présentateur
  seul), présentateur + intervenant, conclusion. Un échange à trois (formats débat et table
  ronde, à partir de 10 minutes) est une courte scène générée réplique par réplique.
- **Consignes de style** : construites à partir du rôle, du ton et du débit de chaque
  personnage, identiques dans toutes les scènes (`report.json` → `director_notes`).
- **Français imposé** : chaque appel de voix précise `fr-FR`, et les consignes de style sont
  rédigées en français, pour éviter les glissements d'accent.
- **Indications de jeu** : le script utilise `[rire]`, `[soupir]`, `[pause]`…, converties
  au moment de la synthèse dans la syntaxe Gemini (`<laugh>`, `<sigh>`, `<short pause>`).
- **Cache** : le dossier de fond est indexé par sujet normalisé et niveau (180 jours pour un
  sujet intemporel, 30 jours par défaut, 2 jours pour l'actualité). Le script est mis en cache
  séparément, et chaque morceau audio aussi : si une scène échoue, relancer la même commande
  ne régénère qu'elle.
- **Sujets sensibles** : ton neutre et sources institutionnelles ; les sujets dangereux ou
  haineux sont refusés.
- **Pas de clonage de voix** : seules les 30 voix prédéfinies sont acceptées.

## Tests

```bash
pytest
```

Les tests tournent sans clé ni réseau (ffmpeg requis pour les tests de montage).
