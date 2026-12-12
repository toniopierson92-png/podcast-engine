"""Étape 3 : dossier de fond structuré (JSON), compilé à partir des recherches."""

from __future__ import annotations

import copy
import json

from podcast_engine.models import ResearchNote, Source
from podcast_engine.providers.base import LLMProvider, LLMRequest

MIN_SOURCES_KEY_FACT = 3

_SRC = {"type": "array", "items": {"type": "string"}}
DOSSIER_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "facts": {"type": "array", "items": {"type": "object", "properties": {
            "statement": {"type": "string"}, "importance": {"type": "string", "enum": ["cle", "secondaire"]},
            "source_ids": _SRC}, "required": ["statement", "importance", "source_ids"]}},
        "figures": {"type": "array", "items": {"type": "object", "properties": {
            "label": {"type": "string"}, "value": {"type": "string"}, "date": {"type": "string"},
            "source_ids": _SRC}, "required": ["label", "value", "source_ids"]}},
        "anecdotes": {"type": "array", "items": {"type": "object", "properties": {
            "text": {"type": "string"}, "source_ids": _SRC}, "required": ["text", "source_ids"]}},
        "viewpoints": {"type": "array", "items": {"type": "object", "properties": {
            "position": {"type": "string"}, "argument": {"type": "string"}, "source_ids": _SRC},
            "required": ["position", "argument", "source_ids"]}},
        "misconceptions": {"type": "array", "items": {"type": "object", "properties": {
            "myth": {"type": "string"}, "correction": {"type": "string"}, "source_ids": _SRC},
            "required": ["myth", "correction", "source_ids"]}},
        "vocabulary": {"type": "array", "items": {"type": "object", "properties": {
            "term": {"type": "string"}, "definition": {"type": "string"}},
            "required": ["term", "definition"]}},
    },
    "required": ["summary", "facts", "figures", "anecdotes", "viewpoints", "misconceptions", "vocabulary"],
}

SYSTEM = (
    "Tu es documentaliste. Tu compiles un dossier de fond fiable, uniquement à partir des notes "
    "de recherche fournies. Tu n'inventes rien. Chaque élément cite les identifiants de sources "
    "(S1, S2...) qui l'appuient. Un fait « clé » doit idéalement s'appuyer sur au moins 3 sources "
    "indépendantes ; sinon, garde-le en « secondaire »."
)


def _notes_text(notes: list[ResearchNote]) -> str:
    blocks = []
    for i, n in enumerate(notes, 1):
        srcs = "\n".join(f"  [{s.id}] {s.title} — {s.url}" for s in n.sources) or "  (aucune source)"
        blocks.append(f"## Question {i} : {n.question}\n{n.answer}\nSources :\n{srcs}")
    return "\n\n".join(blocks)


def compile_dossier(llm: LLMProvider, subject: str, level: str, notes: list[ResearchNote],
                    sources: list[Source], model: str, thinking: str | None, tracker) -> dict:
    prompt = (
        f"Sujet : « {subject} » — niveau de l'auditoire : {level}.\n\n"
        "Compile le dossier : résumé, faits essentiels, chiffres (avec date), anecdotes, points de "
        "vue opposés, idées reçues à corriger, vocabulaire à expliquer pour ce niveau.\n\n"
        f"Notes de recherche :\n\n{_notes_text(notes)}"
    )
    res = llm.generate(LLMRequest(task="dossier", prompt=prompt, system=SYSTEM, model=model,
                                  json_schema=DOSSIER_SCHEMA, thinking=thinking,
                                  hints={"subject": subject, "source_ids": [s.id for s in sources]}))
    tracker.add("dossier", model, res.usage)
    return finalize_dossier(res.data, sources, notes)


def finalize_dossier(data: dict, sources: list[Source], notes: list[ResearchNote]) -> dict:
    """Nettoie les références de sources et signale les faits clés trop peu sourcés."""
    valid = {s.id for s in sources}
    for section in ("facts", "figures", "anecdotes", "viewpoints", "misconceptions"):
        for item in data.get(section, []):
            item["source_ids"] = [sid for sid in item.get("source_ids", []) if sid in valid]
    for fact in data.get("facts", []):
        fact["source_count"] = len(set(fact["source_ids"]))
        fact["well_sourced"] = fact["source_count"] >= MIN_SOURCES_KEY_FACT
    data["sources"] = [s.to_dict() for s in sources]
    data["research"] = [{"question": n.question, "queries": n.queries,
                         "source_ids": [s.id for s in n.sources]} for n in notes]
    key = [f for f in data.get("facts", []) if f.get("importance") == "cle"]
    data["quality"] = {
        "key_facts": len(key),
        "key_facts_well_sourced": sum(1 for f in key if f["well_sourced"]),
        "sources": len(sources),
    }
    return data


def dossier_for_prompt(dossier: dict) -> str:
    """Version compacte du dossier pour les prompts (sans URL, pour économiser des jetons)."""
    keep = copy.deepcopy({k: dossier.get(k) for k in
                          ("summary", "facts", "figures", "anecdotes", "viewpoints", "misconceptions",
                           "vocabulary")})
    for fact in keep.get("facts") or []:
        fact.pop("well_sourced", None)
    return json.dumps(keep, ensure_ascii=False, indent=0)
