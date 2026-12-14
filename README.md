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
python -m podcast_engine create-user --name Tony --plan premium   # affiche le jeton d'accès
python -m podcast_engine voice-samples         # extraits « écouter » des 30 voix, une seule fois
```

| Méthode | Chemin | Rôle |
|---|---|---|
| GET | `/v1/voices`, `/v1/voices/{nom}/sample` | catalogue des voix et extrait audio de chacune |
| GET | `/v1/formats`, `/v1/plans`, `/v1/topup`, `/v1/categories` | formats, formules, recharge, catégories (avec nombre d'épisodes) |
| GET | `/v1/me` | jetons, formule, épisodes créés, temps d'écoute, historique |
| POST | `/v1/estimate` | jetons nécessaires (écran Créer) |
| POST | `/v1/classify` | catégorie détectée pendant la saisie, et épisodes existants sur le sujet |
| GET | `/v1/similar?subject=` | épisodes publics qui traitent déjà le sujet |
| GET | `/v1/suggestions` | idées pour « Surprends-moi » |
| POST | `/v1/episodes` | demander un épisode (`private: true` pour « Garder privé ») ; 409 avec `similar` si le sujet existe déjà, `force: true` pour créer quand même |
| GET, DELETE | `/v1/jobs/{id}` | état et progression ; annuler une demande en attente |
| GET | `/v1/feed?tab=feed\|abonnements\|nouveautes&category=` | feed public |
| GET | `/v1/search?q=` | recherche ; `can_generate` propose de créer le sujet s'il n'existe pas |
| GET | `/v1/library?tab=creations\|enregistres` | bibliothèque (avec les épisodes en cours) |
| GET | `/v1/episodes/{id}` | fiche, personnages, chapitres |
| GET | `/v1/episodes/{id}/audio` \| `/transcript` \| `/sources` | fichiers de l'épisode |
| PATCH, DELETE | `/v1/episodes/{id}` | rendre public ou privé ; supprimer |
| PUT, DELETE | `/v1/episodes/{id}/save` | enregistrer pour plus tard |
| PUT | `/v1/episodes/{id}/progress` | position d'écoute (compte une écoute) |
| POST | `/v1/episodes/{id}/report` | signaler un épisode |
| POST | `/v1/episodes/{id}/revoice` | mêmes textes, nouvelles voix (auteur seulement) |
| GET, PUT, DELETE | `/v1/users/{id}`, `/follow`, `/block` | profil, s'abonner, bloquer |
| POST, GET | `/v1/admin/...` | utilisateurs, crédits, formules, signalements (jeton admin) |

Toutes les routes `/v1` sauf les catalogues demandent `Authorization: Bearer <jeton>`.

**Jetons et formules** : 1 jeton = 5 minutes de podcast (3 ou 5 min = 1, 10 min = 2,
1 h = 12) ; la voix premium compte double, un changement de voix moitié prix.

| Formule | Prix | Jetons | Durée max | Voix premium |
|---|---|---|---|---|
| Gratuit | 0 € | 1 offert à l'inscription | 5 min | non |
| Plus | 12,99 €/mois | 30 par mois | 30 min | non |
| Premium | 24,99 €/mois | 60 par mois | 1 h | oui |

Recharge : 5 jetons à 2,99 €. Les jetons du mois sont remis à niveau chaque mois (sans
report) et partent en premier ; les jetons offerts ou achetés ne se périment pas. Un
épisode raté, refusé ou annulé rend ses jetons. Le coût réel en dollars reste suivi en
interne (environ 0,21 $ pour 5 min aux prix 2027).

**Sujet déjà traité** : avant de créer, le serveur cherche les épisodes publics sur le même
sujet (mots du sujet et notions détectées par l'IA, pour reconnaître « La couleur du ciel »
et « Pourquoi le ciel est bleu »). L'appli les propose : les écouter ne coûte aucun jeton.
Une actualité n'est proposée que pendant 7 jours.

**Feed** : les épisodes sont publics par défaut. Le classement mélange popularité et
fraîcheur (écoutes / âge^1,5). Les épisodes privés, masqués ou d'un auteur bloqué n'y
apparaissent jamais.

**Modération** : un épisode signalé par 3 personnes différentes est masqué
(`[moderation]` dans `server.toml`), puis rétabli ou retiré par l'administrateur.
Bloquer un utilisateur cache tous ses épisodes et retire l'abonnement (exigé par Apple et
Google pour les contenus créés par les utilisateurs).

**Réglages** : tout est dans `podcast_engine/data/server.toml`. Chaque mouvement de jetons est
inscrit dans un journal.

**File d'attente** : `workers = 1` par défaut, pour respecter la limite de 10 requêtes de voix
par minute ; le limiteur est commun à tous les épisodes. Une tâche interrompue (serveur
arrêté) repart au redémarrage et reprend grâce au cache.

**Stockage** : base SQLite et fichiers dans `--data-dir`. La base (`server/db.py`) et le
stockage (`server/storage.py`) sont isolés pour passer plus tard à Cloud SQL et Cloud Storage.

**Docker** : `docker build -t podcast-engine .` puis
`docker run -p 8000:8000 -v $PWD/server_data:/data --env-file .env podcast-engine`.

## Appli mobile (bêta)

L'appli (dossier `app/`, Expo / React Native) reprend la direction artistique « Verre fumé » :
Accueil (feed et abonnements), Recherche, Créer, Génération, Lecteur (chapitres, transcription,
sources, vitesse), Bibliothèque et Profil. Une languette à droite de l'écran note une remarque
avec l'écran, l'épisode et la minute en cours (`python -m podcast_engine feedback` pour les lire).

Bêta privée sur le Mac, téléphone sur le même Wi-Fi :

```bash
scripts/beta-mac.sh     # crée le compte, importe output/, lance le serveur et Expo
```

Sur le téléphone : installer **Expo Go**, scanner le QR code, puis saisir l'adresse du serveur
(`http://<ip-du-mac>:8000`) et le jeton (`server_data/beta_token`).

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
  cli.py                 commandes generate, revoice, voices, serve, create-user, voice-samples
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
  server/                API (app.py), base (db.py), file d'attente (worker.py), stockage, extraits de voix
  data/                  models.toml, pricing.toml, presets.toml, voices.toml, categories.toml,
                         server.toml, suggestions.toml
```

Pour changer de fournisseur (par exemple Mistral Voxtral pour la voix), il suffit
d'implémenter `TTSProvider` et de l'enregistrer dans `providers/factory.py`.

### Points importants

- **Formats** : conférence (une seule voix du début à la fin), duo, interview, débat, table
  ronde ; durées de 3, 5, 10, 20, 30 et 60 minutes. Au-delà de 3 500 mots, le script est écrit
  par lots avec un résumé de ce qui précède.
- **Chapitres** : chaque scène a un titre court ; `report.json` → `chapters` donne leur début
  et leur fin en secondes, pour la barre du lecteur.
- **Catégorie** : le plan choisit une catégorie de `categories.toml` et un mot-clé.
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
