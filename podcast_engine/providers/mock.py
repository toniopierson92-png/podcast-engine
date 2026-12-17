"""Fournisseurs factices pour --mock : tout le pipeline tourne sans clé ni réseau.

Les jetons sont estimés (≈ 4 caractères par jeton) pour que le rapport de coût reste parlant.
"""

from __future__ import annotations

import math
import struct

from podcast_engine.costs import Usage
from podcast_engine.models import Scene, Source
from podcast_engine.providers.base import (
    LLMProvider,
    LLMRequest,
    LLMResult,
    SearchProvider,
    SearchResult,
    TTSProvider,
    TTSResult,
    TTSTurn,
)
from podcast_engine.text_utils import count_words, strip_tags

FILLER = [
    "Alors, ce qui est fascinant, c'est que tout part d'une idée assez simple.",
    "Attends, tu veux dire que ça se passe vraiment comme ça, tous les jours ?",
    "Exactement, et les chiffres du dossier le confirment assez clairement.",
    "Ah oui ! Je ne l'avais jamais vu sous cet angle, c'est étonnant.",
    "Concrètement, pour quelqu'un qui nous écoute, qu'est-ce que ça change ?",
    "Il faut quand même nuancer, parce que les spécialistes ne sont pas tous d'accord.",
    "Et c'est là qu'on tombe sur une idée reçue très répandue.",
    "Prenons un exemple du quotidien pour que ce soit plus parlant.",
]


def _tokens(text: str) -> int:
    return max(1, len(text) // 4)


def mock_lines_for_scene(scene: Scene, title: str, offset: int = 0) -> list[dict]:
    lines: list[dict] = []
    words = 0
    i = offset
    speakers = scene.speakers
    if scene.kind == "intro":
        first = (f"Bonjour et bienvenue ! Aujourd'hui : {title}. Petite précision : ce podcast est "
                 f"entièrement généré par intelligence artificielle.")
        lines.append({"speaker": speakers[0], "text": first})
        words += count_words(first)
    turn = 0
    while words < scene.target_words:
        speaker = speakers[turn % len(speakers)]
        text = FILLER[i % len(FILLER)]
        if i % 7 == 3:
            text = "[rire] " + text
        lines.append({"speaker": speaker, "text": text, "jeu": "naturel, posé"})
        words += count_words(text)
        i += 1
        turn += 1
    return lines


class MockLLM(LLMProvider):
    def generate(self, req: LLMRequest) -> LLMResult:
        data = getattr(self, f"_{req.task}")(req)
        import json
        text = json.dumps(data, ensure_ascii=False)
        usage = Usage(input_tokens=_tokens(req.system + req.prompt), output_tokens=_tokens(text))
        return LLMResult(text=text, usage=usage, data=data)

    def _plan(self, req: LLMRequest) -> dict:
        subject = req.hints.get("subject", "")
        n = req.hints.get("n_questions", 4)
        angles = ["Définition", "Origines", "Fonctionnement", "Chiffres clés", "Idées reçues",
                  "Controverses", "Anecdotes", "Perspectives", "Comparaisons", "Futur"]
        return {
            "allowed": "MOCK_REFUSE" not in subject,
            "refusal_reason": "Sujet refusé (test)." if "MOCK_REFUSE" in subject else "",
            "sensitive": False,
            "topic_type": "actualite" if "actualité" in subject.lower() else "intemporel",
            "domain": "sciences_sante",
            "title": subject[:60],
            "category": "sciences",
            "keyword": subject.split()[-1][:20] if subject.split() else "Sujet",
            "questions": [f"{angles[i % len(angles)]} : {subject} ?" for i in range(n)],
        }

    def _dossier(self, req: LLMRequest) -> dict:
        ids = req.hints.get("source_ids", [])[:3]
        return {
            "summary": f"Dossier factice sur « {req.hints.get('subject', '')} ».",
            "facts": [{"statement": "Fait clé factice.", "importance": "cle", "source_ids": ids},
                      {"statement": "Fait secondaire factice.", "importance": "secondaire", "source_ids": ids[:1]}],
            "figures": [{"label": "Chiffre factice", "value": "42", "date": "2026", "source_ids": ids[:1]}],
            "anecdotes": [{"text": "Anecdote factice.", "source_ids": ids[:1]}],
            "viewpoints": [{"position": "Pour", "argument": "Argument factice.", "source_ids": ids[:1]}],
            "misconceptions": [{"myth": "Idée reçue.", "correction": "Correction.", "source_ids": ids[:1]}],
            "vocabulary": [{"term": "Terme", "definition": "Définition simple."}],
        }

    def _script(self, req: LLMRequest) -> dict:
        skeleton: list[Scene] = req.hints["skeleton"]
        title = req.hints.get("title", "")
        scenes = []
        offset = 0
        for s in skeleton:
            lines = mock_lines_for_scene(s, title, offset)
            offset += len(lines)
            scenes.append({"id": s.id, "focus": s.kind, "lines": lines})
        return {"title": title, "scenes": scenes}

    _adjust = _script

    def _classify(self, req: LLMRequest) -> dict:
        subject = req.hints.get("subject", "")
        words = subject.split()
        from podcast_engine.text_utils import topic_words

        # Imite un vrai modèle : « ciel » fait penser à « couleur », « bleu » et « lumière ».
        concepts = sorted(topic_words(subject))
        if "ciel" in concepts:
            concepts = sorted(set(concepts) | {"couleur", "bleu", "lumiere"})
        return {"category": "histoire" if "histoire" in subject.lower() else "autres",
                "keyword": words[-1][:20] if words else "", "concepts": concepts,
                "news": "actualite" in subject.lower()}

    def _verify(self, req: LLMRequest) -> dict:
        script = req.hints["script"]
        claims = []
        for scene in script.scenes:
            for i, line in enumerate(scene.lines):
                if "chiffres du dossier" in line.text:
                    claims.append({"line_ref": f"{scene.id}:{i}", "claim": line.text, "status": "supported"})
        if claims:
            claims[-1]["status"] = "corrected"
            claims[-1]["new_text"] = "Exactement, et les données du dossier vont dans ce sens."
        return {"claims": claims}


class MockSearch(SearchProvider):
    def search(self, question: str, guidance: str, model: str, thinking: str | None = None) -> SearchResult:
        h = abs(hash(question)) % 1000
        sources = [Source(id="", title=f"Source factice {h}-{k}", url=f"https://example.org/{h}/{k}")
                   for k in range(3)]
        sources.append(Source(id="", title="forum-exemple", url="https://www.reddit.com/r/exemple"))
        answer = f"Réponse factice à : {question}"
        return SearchResult(answer=answer, sources=sources, queries=[question, question + " chiffres"],
                            usage=Usage(input_tokens=_tokens(guidance + question) + 400,
                                        output_tokens=_tokens(answer) + 300, search_queries=2))


class MockTTS(TTSProvider):
    """Produit un son doux (bip) dont la durée suit le nombre de mots (≈150 mots/min)."""

    is_mock = True

    def __init__(self, sample_rate: int = 24000, words_per_minute: int = 150, tokens_per_second: int = 25):
        self.sample_rate = sample_rate
        self.wpm = words_per_minute
        self.tps = tokens_per_second
        self.calls: list[list[TTSTurn]] = []

    def synthesize(self, turns: list[TTSTurn], voices: dict[str, str], model: str) -> TTSResult:
        if len({t.speaker for t in turns}) > self.max_speakers_per_call:
            raise ValueError("plus de 2 voix dans un appel TTS")
        self.calls.append(turns)
        pcm = bytearray()
        for t in turns:
            factor = 0.9 if "lent" in t.style else 1.1 if "vif" in t.style else 1.0
            seconds = count_words(strip_tags(t.text)) * 60.0 / (self.wpm * factor)
            freq = (160, 200, 240, 300, 400)[sum(map(ord, voices[t.speaker])) % 5]
            period = self.sample_rate // freq
            cycle = b"".join(struct.pack("<h", int(1200 * math.sin(2 * math.pi * k / period)))
                             for k in range(period))
            n = int(seconds * self.sample_rate)
            pcm += (cycle * (n // period + 1))[: n * 2]
        seconds = len(pcm) / 2 / self.sample_rate
        text = " ".join(t.text for t in turns)
        return TTSResult(pcm=bytes(pcm), sample_rate=self.sample_rate,
                         usage=Usage(input_tokens=_tokens(text), output_tokens=int(seconds * self.tps)))
