"""Enchaînement des étapes : generate (épisode complet) et revoice (nouvelles voix)."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from podcast_engine.audio import find_jingle, master_mp3, probe_duration
from podcast_engine.cache import TTL_DAYS, JsonCache, make_key
from podcast_engine.characters import preset
from podcast_engine.config import Settings, tts_model_for
from podcast_engine.costs import CostTracker
from podcast_engine.models import Character, EpisodeParams, Script, effective_wpm
from podcast_engine.outputs import chapter_fallback, transcript_md, write_json
from podcast_engine.pipeline import dossier as dossier_step
from podcast_engine.pipeline import planner, research, script as script_step, verify, voice
from podcast_engine.progress import Progress
from podcast_engine.providers.factory import Providers
from podcast_engine.text_utils import normalize_subject, slugify

DURATION_TOLERANCE = 0.15


def _episode_dir(settings: Settings, title: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = settings.output_dir / f"{stamp}_{slugify(title, 40)}"
    d, n = base, 2
    while d.exists():
        d = base.with_name(f"{base.name}-{n}")
        n += 1
    d.mkdir(parents=True)
    return d


def _ns(settings: Settings, mock: bool, name: str) -> JsonCache:
    # Le cache du mode mock est séparé pour ne jamais polluer les vrais épisodes.
    return JsonCache(settings.cache_dir / ("mock" if mock else "live"), name)


def generate(params: EpisodeParams, providers: Providers, settings: Settings,
             progress: Progress, *, use_cache: bool = True) -> Path:
    tracker = CostTracker()
    m, th = settings.models, settings.thinking
    fmt = preset(params.format)
    cache_hits: dict[str, bool] = {}
    warnings: list[str] = []

    # 1-3. Plan d'enquête, recherches, dossier (avec cache).
    progress.step("Contrôle du sujet et plan d'enquête")
    planner.local_screen(params.subject)
    dossier_key = make_key("dossier", normalize_subject(params.subject), params.level)
    dossiers = _ns(settings, providers.mock, "dossiers")
    needed_q = planner.QUESTIONS_BY_DURATION.get(params.duration_min, 6)
    cached = dossiers.get(dossier_key) if use_cache else None
    if cached and len(cached["plan"]["questions"]) >= needed_q:
        plan = planner.InvestigationPlan(**cached["plan"])
        dossier = cached["dossier"]
        tracker.import_reused(cached.get("costs"))
        cache_hits["dossier"] = True
        progress.info("dossier de fond trouvé en cache : aucune recherche nécessaire")
    else:
        cache_hits["dossier"] = False
        plan = planner.build_plan(providers.llm, params.subject, params.duration_min, params.level,
                                  m["plan"], th.get("plan"), tracker)
        progress.info(f"« {plan.title} » : {len(plan.questions)} sous-questions "
                      f"({plan.topic_type}, {plan.domain}{', sensible' if plan.sensitive else ''})")
        progress.step(f"Recherches ({len(plan.questions)}, une par sous-question)")
        notes, sources = research.run_research(providers.search, plan.questions, plan.domain,
                                               plan.sensitive, m["research"], th.get("research"),
                                               tracker, progress)
        progress.step("Dossier de fond")
        dossier = dossier_step.compile_dossier(providers.llm, params.subject, params.level, notes,
                                               sources, m["dossier"], th.get("dossier"), tracker)
        q = dossier["quality"]
        progress.info(f"{q['sources']} sources, {q['key_facts_well_sourced']}/{q['key_facts']} "
                      f"faits clés appuyés par 3 sources ou plus")
        dossiers.set(dossier_key, {"plan": plan.to_dict(), "dossier": dossier,
                                   "costs": tracker.export({"plan", "research", "dossier"})},
                     ttl_days=TTL_DAYS[plan.topic_type],
                     meta={"subject": params.subject, "level": params.level})

    # 4-5. Script (cache séparé de l'audio) puis vérification.
    progress.step("Écriture du script")
    wpm = effective_wpm(params.characters, settings.words_per_minute)
    target_words = params.duration_min * wpm
    script_key = make_key("script", dossier_key, params.duration_min, params.format,
                          [(c.name, c.role, c.tone) for c in params.characters],
                          m["script"], wpm)
    scripts = _ns(settings, providers.mock, "scripts")
    cached_script = scripts.get(script_key) if use_cache else None
    if cached_script:
        script = Script.from_dict(cached_script["script"])
        verification = cached_script["verification"]
        tracker.import_reused(cached_script.get("costs"))
        cache_hits["script"] = True
        progress.info("script trouvé en cache")
    else:
        cache_hits["script"] = False
        skeleton = script_step.plan_scenes(params.characters, params.duration_min,
                                           wpm, bool(fmt.get("trio_scene")))
        script = script_step.write_script(
            providers.llm, subject=params.subject, title=plan.title, level=params.level,
            writing=fmt.get("writing", ""), sensitive=plan.sensitive, characters=params.characters,
            skeleton=skeleton, dossier=dossier, model=m["script"], thinking=th.get("script"),
            tracker=tracker)
        script.title = script.title or plan.title
        script = script_step.adjust_length(providers.llm, script, target_words=target_words,
                                           dossier=dossier, characters=params.characters,
                                           model=m["script"], thinking=th.get("script"),
                                           tracker=tracker, progress=progress)
        progress.info(f"{script.word_count()} mots pour {target_words} visés, "
                      f"{len(script.scenes)} scènes")
        progress.step("Vérification des faits")
        script, verification = verify.verify_script(providers.llm, script, dossier, m["verify"],
                                                    th.get("verify"), tracker)
        progress.info(f"{verification['claims_checked']} affirmations vérifiées, "
                      f"{verification['corrected']} corrigées, {verification['removed']} supprimées")
        if not verification.get("complete", True):
            progress.warn("Vérification des faits incomplète : aucune affirmation n'a pu être contrôlée.")
        warnings += script_step.enforce_voice_limits(script, [c.name for c in params.characters])
        scripts.set(script_key, {"script": script.to_dict(), "verification": verification,
                                 "costs": tracker.export({"script", "verify"})},
                    ttl_days=TTL_DAYS.get(plan.topic_type, 30))

    out_dir = _episode_dir(settings, script.title or plan.title)
    write_json(out_dir / "sources.json", {"subject": params.subject, "level": params.level,
                                          "plan": plan.to_dict(), "dossier": dossier})
    return _render(out_dir, script, params.characters, params, providers, settings, progress, tracker,
                   extra={"verification": verification, "cache_hits": cache_hits,
                          "dossier_quality": dossier.get("quality"), "warnings": warnings,
                          "sensitive": plan.sensitive, "topic_type": plan.topic_type,
                          "category": plan.category, "keyword": plan.keyword})


def revoice(episode_dir: Path, characters: list[Character], providers: Providers,
            settings: Settings, progress: Progress, voice_quality: str | None = None) -> Path:
    """Même script, nouvelles voix : aucun appel de recherche ni d'écriture."""
    episode_dir = Path(episode_dir)
    script = Script.from_dict(json.loads((episode_dir / "script.json").read_text(encoding="utf-8")))
    params_d = json.loads((episode_dir / "params.json").read_text(encoding="utf-8"))
    params = EpisodeParams(subject=params_d["subject"], duration_min=params_d["duration_min"],
                           level=params_d["level"], format=params_d["format"], characters=characters,
                           voice_quality=voice_quality or params_d.get("voice_quality", "standard"))
    n = 2
    while (out_dir := episode_dir.parent / f"{episode_dir.name}_voix{n}").exists():
        n += 1
    out_dir.mkdir(parents=True)
    if (episode_dir / "sources.json").exists():
        shutil.copy(episode_dir / "sources.json", out_dir / "sources.json")
    previous = json.loads((episode_dir / "report.json").read_text(encoding="utf-8"))
    progress.step(f"Nouvelles voix pour « {script.title} » (script réutilisé, aucune recherche)")
    return _render(out_dir, script, characters, params, providers, settings, progress, CostTracker(),
                   extra={"revoice_of": str(episode_dir), "verification": previous.get("verification"),
                          "category": previous.get("category"), "keyword": previous.get("keyword"),
                          "cache_hits": {"dossier": True, "script": True}, "warnings": []})


def _render(out_dir: Path, script: Script, characters: list[Character], params: EpisodeParams,
            providers: Providers, settings: Settings, progress: Progress, tracker: CostTracker,
            extra: dict) -> Path:
    m = dict(settings.models)
    m["tts"] = tts_model_for(settings, params.voice_quality)
    write_json(out_dir / "script.json", script.to_dict())
    write_json(out_dir / "params.json", params.to_dict())
    (out_dir / "transcript.md").write_text(transcript_md(script, characters), encoding="utf-8")

    progress.step("Synthèse vocale, scène par scène")
    work = out_dir / "work"
    scene_wavs = voice.synthesize_script(
        providers.tts, script, characters, model=m["tts"], max_words=settings.tts_max_words_per_call,
        sample_rate=settings.sample_rate,
        cache_dir=settings.cache_dir / ("mock" if providers.mock else "live") / "tts",
        scenes_dir=work / "scenes", tracker=tracker, progress=progress,
        requests_per_minute=0 if providers.mock else settings.tts_requests_per_minute)
    voice_wav = work / "voice.wav"
    bounds = voice.join_scenes(scene_wavs, voice_wav, settings.sample_rate)

    progress.step("Montage, normalisation à -16 LUFS et export MP3")
    mp3 = out_dir / "episode.mp3"
    intro = find_jingle(settings.assets_dir, "intro")
    outro = find_jingle(settings.assets_dir, "outro")
    mastering = master_mp3(voice_wav=voice_wav, out_mp3=mp3, title=script.title, intro=intro,
                           outro=outro, sample_rate=settings.sample_rate)
    duration_s = probe_duration(mp3)
    target_s = params.duration_min * 60
    offset = probe_duration(intro) if intro else 0.0
    spoken = [s for s in script.scenes if s.lines]
    chapters = []
    for n, (scene, (start, end)) in enumerate(zip(spoken, bounds), 1):
        chapters.append({"scene_id": scene.id, "kind": scene.kind,
                         "title": scene.focus if scene.focus and scene.focus != scene.kind
                         else chapter_fallback(scene.kind, n),
                         "start_s": round(start + offset, 2), "end_s": round(end + offset, 2)})
    deviation = (duration_s - target_s) / target_s

    report = {
        "title": script.title,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mock": providers.mock,
        "params": params.to_dict(),
        "models": dict(m),
        "duration": {
            "target_s": target_s,
            "actual_s": round(duration_s, 1),
            "deviation": round(deviation, 3),
            "within_tolerance": abs(deviation) <= DURATION_TOLERANCE,
        },
        "words": {"total": script.word_count(),
                  "target": params.duration_min * effective_wpm(params.characters, settings.words_per_minute)},
        "scenes": [{"id": s.id, "kind": s.kind, "tts_mode": s.tts_mode,
                    "speakers": s.distinct_speakers(), "words": s.word_count()} for s in script.scenes],
        "chapters": chapters,
        "director_notes": voice.director_notes(characters),
        "searches": tracker.total_search_queries(),
        "searches_including_cache": tracker.total_search_queries(include_reused=True),
        "cost": tracker.report(),
        "audio": {"loudness_target_lufs": mastering["target_lufs"], "bitrate": "128k",
                  "jingles": {"intro": bool(intro), "outro": bool(outro)},
                  "ai_label": "Contenu généré par intelligence artificielle"},
    }
    report.update(extra)
    write_json(out_dir / "report.json", report)
    shutil.rmtree(work / "scenes", ignore_errors=True)
    voice_wav.unlink(missing_ok=True)
    shutil.rmtree(work, ignore_errors=True)

    totals = report["cost"]["episode_totals"]
    spent = report["cost"]["totals"]["today"]["cost_usd"]
    cost_txt = f"{totals['today']['cost_usd']:.3f} $"
    if "next_pricing" in totals:
        cost_txt += f" (aux prix du {totals['next_pricing']['date']} : {totals['next_pricing']['cost_usd']:.3f} $)"
    if abs(spent - totals["today"]["cost_usd"]) > 1e-6:
        cost_txt += f", dont {spent:.3f} $ dépensés par cette exécution (le reste vient du cache)"
    progress.done(f"Épisode prêt : {mp3}")
    progress.info(f"durée {duration_s / 60:.1f} min pour {params.duration_min} visées ({deviation:+.0%}), "
                  f"{report['searches']} recherche(s), coût estimé {cost_txt}")
    if not report["duration"]["within_tolerance"]:
        progress.warn("la durée réelle s'écarte de plus de 15 % de la durée demandée")
    return out_dir
