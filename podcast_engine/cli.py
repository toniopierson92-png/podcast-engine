"""Interface en ligne de commande : generate, revoice, voices."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from podcast_engine.characters import (
    CharacterError,
    apply_revoice,
    load_characters_file,
    resolve_characters,
    voice_catalog,
)
from podcast_engine.config import Settings, load_toml, redact
from podcast_engine.models import (
    DURATIONS,
    FORMATS,
    LEVELS,
    PACES,
    TONES,
    VOICE_QUALITIES,
    Character,
    EpisodeParams,
)
from podcast_engine.pipeline.planner import SubjectRefused
from podcast_engine.pipeline.voice import SceneSynthesisError
from podcast_engine.progress import Progress


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m podcast_engine",
                                description="Moteur de génération de podcasts IA (phase 1).")
    sub = p.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="générer un épisode complet")
    g.add_argument("--subject", required=True, help="sujet de l'épisode (texte libre)")
    g.add_argument("--duration", type=int, choices=DURATIONS, default=5, help="durée en minutes")
    g.add_argument("--level", choices=LEVELS, default="debutant")
    g.add_argument("--format", choices=FORMATS, default="duo_complice",
                   help="forme de l'épisode (voir : python -m podcast_engine formats)")
    g.add_argument("--characters", type=Path, help="fichier JSON de personnages personnalisés")
    _add_voice_options(g)
    g.add_argument("--mock", action="store_true", help="tout le pipeline sans appel API (faux audio)")
    g.add_argument("--no-cache", action="store_true", help="ignorer le cache (dossier et script)")
    g.add_argument("--quiet", action="store_true")

    r = sub.add_parser("revoice", help="regénérer l'audio d'un épisode avec d'autres voix")
    r.add_argument("episode_dir", type=Path)
    r.add_argument("--characters", type=Path,
                   help="fichier JSON : name + voice/tone/pace à changer (facultatif)")
    _add_voice_options(r)
    r.add_argument("--mock", action="store_true")
    r.add_argument("--quiet", action="store_true")

    v = sub.add_parser("voices", help="lister les voix disponibles")
    v.add_argument("--json", action="store_true")

    sub.add_parser("formats", help="lister les formats (discussion, interview, débat...)")

    sv = sub.add_parser("serve", help="lancer le serveur HTTP (phase 2)")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--data-dir", type=Path, default=Path("server_data"),
                    help="base de données, épisodes et cache du serveur")
    sv.add_argument("--workers", type=int, help="épisodes générés en parallèle")
    sv.add_argument("--mock", action="store_true", help="serveur sans appel API (faux audio)")

    cu = sub.add_parser("create-user", help="créer un utilisateur du serveur et afficher son jeton")
    cu.add_argument("--name", required=True)
    cu.add_argument("--tokens", type=int, help="jetons durables offerts (1 jeton = 5 min de podcast)")
    cu.add_argument("--plan", choices=("gratuit", "plus", "premium"), help="formule d'abonnement")
    cu.add_argument("--data-dir", type=Path, default=Path("server_data"))

    ie = sub.add_parser("import-episodes", help="ajouter au serveur des épisodes déjà générés (dossiers output/)")
    ie.add_argument("episode_dirs", nargs="+", type=Path)
    ie.add_argument("--user-id", required=True, help="auteur des épisodes (identifiant usr_...)")
    ie.add_argument("--data-dir", type=Path, default=Path("server_data"))
    ie.add_argument("--include-mock", action="store_true", help="importer aussi les épisodes simulés (--mock)")

    fb = sub.add_parser("feedback", help="lire les remarques notées dans l'appli bêta")
    fb.add_argument("--data-dir", type=Path, default=Path("server_data"))

    vs = sub.add_parser("voice-samples", help="générer les extraits « écouter » de chaque voix (une fois)")
    vs.add_argument("--voice-quality", choices=VOICE_QUALITIES, default="standard")
    vs.add_argument("--data-dir", type=Path, default=Path("server_data"))
    vs.add_argument("--all", action="store_true", help="regénérer aussi les extraits existants")
    vs.add_argument("--mock", action="store_true", help="faux audio, sans appel API")

    vt = sub.add_parser("voice-test", help="extraits d'1 min à comparer à l'aveugle (plusieurs réglages de voix)")
    vt.add_argument("--out", type=Path, default=Path("test_voix"), help="dossier des extraits")
    vt.add_argument("--only", type=int, nargs="+", help="seulement ces réglages (1 à 4)")
    vt.add_argument("--mock", action="store_true", help="faux audio, sans appel API")
    return p


def cmd_serve(args, settings: Settings) -> int:
    try:
        import uvicorn
    except ImportError:
        raise RuntimeError("Le serveur nécessite : pip install -e \".[server]\"")
    from podcast_engine.server.app import create_app

    if not args.mock and settings.backend != "vertex" and not settings.api_key:
        raise RuntimeError("GEMINI_API_KEY est absente (ou lancez le serveur avec --mock).")
    app = create_app(settings, data_dir=args.data_dir, mock=args.mock, workers=args.workers)
    print(f"Serveur sur http://{args.host}:{args.port} (documentation : /docs)"
          + (" — mode mock" if args.mock else ""), file=sys.stderr)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def cmd_create_user(args) -> int:
    from podcast_engine.server.db import Database

    cfg = load_toml("server.toml")
    credits = args.tokens if args.tokens is not None else cfg["tokens"]["welcome_tokens"]
    plan = args.plan or cfg["default"]["plan"]
    db = Database(args.data_dir / "podcast.db")
    user, token = db.create_user(args.name, credits, plan)
    user = db.refresh_monthly(user["id"], cfg["plans"][plan]["monthly_tokens"])
    print(f"Utilisateur {user['name']} ({user['id']}) créé, formule {plan} : "
          f"{user['monthly_tokens']} jeton(s) du mois et {user['credits']} jeton(s) offert(s).")
    print(f"Jeton d'accès (à conserver, il ne sera plus affiché) : {token}")
    return 0


def cmd_import_episodes(args) -> int:
    import json
    import uuid

    from podcast_engine.server.db import Database
    from podcast_engine.server.storage import LocalStorage
    from podcast_engine.server.worker import episode_from_report

    db = Database(args.data_dir / "podcast.db")
    if not db.get_user(args.user_id):
        raise RuntimeError(f"Utilisateur inconnu : {args.user_id}")
    storage = LocalStorage(args.data_dir / "episodes")
    n = 0
    for d in args.episode_dirs:
        if not (d / "report.json").exists() or not (d / "episode.mp3").exists():
            print(f"ignoré (pas d'épisode complet) : {d}")
            continue
        report = json.loads((d / "report.json").read_text(encoding="utf-8"))
        if report.get("mock") and not args.include_mock:
            print(f"ignoré (épisode simulé, sans vraie voix) : {d}")
            continue
        if not report.get("title") or "params" not in report:
            print(f"ignoré (pas un épisode) : {d}")
            continue
        eid = "ep_" + uuid.uuid4().hex[:16]
        storage.put_episode(eid, d)
        db.import_episode(args.user_id, {**episode_from_report(eid, report, {}),
                                         "created_at": (d / "episode.mp3").stat().st_mtime})
        n += 1
        print(f"importé : {report.get('title')} ({eid})")
    print(f"{n} épisode(s) importé(s).")
    return 0


def cmd_feedback(args) -> int:
    import time

    from podcast_engine.server.db import Database

    rows = Database(args.data_dir / "podcast.db").list_feedback()
    if not rows:
        print("Aucune remarque pour l'instant.")
    for r in reversed(rows):
        when = time.strftime("%d/%m %H:%M", time.localtime(r["created_at"]))
        where = r["screen"]
        if r["episode_title"]:
            pos = f" à {int(r['position_s'] // 60)}:{int(r['position_s'] % 60):02d}" if r["position_s"] else ""
            where += f" · « {r['episode_title']} »{pos}"
        print(f"[{when}] {where}\n  {r['text']}\n")
    return 0


def cmd_voice_samples(args, settings: Settings) -> int:
    from podcast_engine.providers.factory import build_providers
    from podcast_engine.server.samples import generate_samples

    if not args.mock and settings.backend != "vertex" and not settings.api_key:
        raise RuntimeError("GEMINI_API_KEY est absente (ou utilisez --mock).")
    tts = build_providers(settings, mock=args.mock).tts
    done = generate_samples(tts, settings, args.data_dir / "voice_samples", args.voice_quality,
                            only_missing=not args.all)
    print(f"{len(done)} extrait(s) généré(s) dans {args.data_dir / 'voice_samples' / args.voice_quality}.")
    return 0


def cmd_voice_test(args, settings: Settings) -> int:
    from podcast_engine.providers.factory import build_providers
    from podcast_engine.voice_test import run_voice_test

    if not args.mock and settings.backend != "vertex" and not settings.api_key:
        raise RuntimeError("GEMINI_API_KEY est absente (ou utilisez --mock).")
    run_voice_test(build_providers(settings, mock=args.mock).tts, settings, args.out, only=args.only)
    return 0


def _add_voice_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--pace", choices=PACES,
                   help="rythme de parole de tous les personnages (la longueur du script s'adapte)")
    p.add_argument("--tone", choices=TONES, help="ton de tous les personnages")
    p.add_argument("--voice-quality", choices=VOICE_QUALITIES,
                   help="standard (par défaut) ou premium (modèle haut de gamme, plus cher)")


def _apply_global(characters: list[Character], args) -> list[Character]:
    for c in characters:
        if args.pace:
            c.pace = args.pace
        if args.tone:
            c.tone = args.tone
    return characters


def cmd_formats(_args) -> int:
    presets = load_toml("presets.toml")
    print("Formats disponibles (--format) :\n")
    for key, p in presets.items():
        who = ", ".join(f"{c['name']} ({c['role']})" for c in p["characters"])
        print(f"  {key:<17} {p['label']} : {p['writing']}\n  {'':<17} personnages par défaut : {who}\n")
    return 0


def cmd_voices(args) -> int:
    voices = list(voice_catalog().values())
    if args.json:
        print(json.dumps(voices, ensure_ascii=False, indent=2))
        return 0
    print(f"{len(voices)} voix prédéfinies Gemini TTS (le timbre est indicatif) :\n")
    for v in voices:
        print(f"  {v['name']:<15} {v['style']:<14} {v['timbre']}")
    return 0


def cmd_generate(args, settings: Settings) -> int:
    from podcast_engine.pipeline.orchestrator import generate
    from podcast_engine.providers.factory import build_providers

    overrides = load_characters_file(args.characters) if args.characters else None
    characters = _apply_global(resolve_characters(args.format, overrides), args)
    params = EpisodeParams(subject=args.subject.strip(), duration_min=args.duration, level=args.level,
                           format=args.format, characters=characters,
                           voice_quality=args.voice_quality or settings.default_voice_quality)
    progress = Progress(quiet=args.quiet)
    progress.step(f"Épisode « {params.subject} » : {params.duration_min} min, {params.level}, "
                  f"{params.format}, voix {params.voice_quality}" + (" (mode mock)" if args.mock else ""))
    progress.info("personnages : " + ", ".join(f"{c.name} ({c.role}, {c.voice})" for c in characters))
    providers = build_providers(settings, mock=args.mock)
    out = generate(params, providers, settings, progress, use_cache=not args.no_cache)
    print(out)
    return 0


def cmd_revoice(args, settings: Settings) -> int:
    from podcast_engine.pipeline.orchestrator import revoice
    from podcast_engine.providers.factory import build_providers

    ep = args.episode_dir
    if not (ep / "script.json").exists():
        raise CharacterError(f"{ep} ne contient pas de script.json : est-ce bien un dossier d'épisode ?")
    params = json.loads((ep / "params.json").read_text(encoding="utf-8"))
    current = [Character.from_dict(c) for c in params["characters"]]
    overrides = load_characters_file(args.characters) if args.characters else []
    characters = _apply_global(apply_revoice(current, overrides), args)
    progress = Progress(quiet=args.quiet)
    providers = build_providers(settings, mock=args.mock)
    out = revoice(ep, characters, providers, settings, progress, voice_quality=args.voice_quality)
    print(out)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s : %(message)s")
    settings = Settings.from_env()
    try:
        if args.command == "voices":
            return cmd_voices(args)
        if args.command == "formats":
            return cmd_formats(args)
        if args.command == "serve":
            return cmd_serve(args, settings)
        if args.command == "create-user":
            return cmd_create_user(args)
        if args.command == "import-episodes":
            return cmd_import_episodes(args)
        if args.command == "feedback":
            return cmd_feedback(args)
        if args.command == "voice-samples":
            return cmd_voice_samples(args, settings)
        if args.command == "voice-test":
            return cmd_voice_test(args, settings)
        if args.command == "generate":
            return cmd_generate(args, settings)
        if args.command == "revoice":
            return cmd_revoice(args, settings)
    except SubjectRefused as exc:
        print(f"Sujet refusé : {exc}", file=sys.stderr)
        return 3
    except CharacterError as exc:
        print(f"Erreur de personnages : {exc}", file=sys.stderr)
        return 2
    except SceneSynthesisError as exc:
        print("La synthèse vocale a échoué pour : " + ", ".join(exc.failed) + ".\n"
              "Les scènes réussies sont en cache : relancez la même commande pour ne régénérer "
              "que celles-ci.", file=sys.stderr)
        for sid, err in exc.failed.items():
            print(f"  {sid} : {redact(err, settings)}", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        print("Interrompu.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"Erreur : {redact(str(exc), settings)}", file=sys.stderr)
        return 1
    return 0
