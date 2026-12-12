"""Outils texte : comptage de mots, normalisation, balises de jeu."""

from __future__ import annotations

import re
import unicodedata

# Balises de jeu neutres utilisées dans le script (en français, entre crochets),
# converties au moment de la synthèse vers la syntaxe Gemini TTS (anglais, chevrons).
STAGE_TAGS = {
    "rire": "<laugh>",
    "petit rire": "<chuckle>",
    "soupir": "<sigh>",
    "pause": "<short pause>",
    "longue pause": "<long pause>",
    "hésitation": "<short pause>",
    "surprise": "<gasp>",
}
_TAG_RE = re.compile(r"\[([^\[\]]{1,30})\]")
_WORD_RE = re.compile(r"[\wÀ-ÿ'’-]+", re.UNICODE)


def strip_tags(text: str) -> str:
    return re.sub(r"\s{2,}", " ", _TAG_RE.sub("", text)).strip()


def count_words(text: str) -> int:
    return len(_WORD_RE.findall(strip_tags(text)))


def tags_to_tts(text: str) -> str:
    """Convertit [rire] → <laugh>. Les balises inconnues sont retirées (elles seraient lues)."""

    def repl(m: re.Match) -> str:
        key = m.group(1).strip().lower()
        return STAGE_TAGS.get(key, "")

    return re.sub(r"\s{2,}", " ", _TAG_RE.sub(repl, text)).strip()


def tags_to_transcript(text: str) -> str:
    return _TAG_RE.sub(lambda m: f"*({m.group(1).strip()})*", text)


def normalize_subject(subject: str) -> str:
    s = unicodedata.normalize("NFKD", subject.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def slugify(text: str, max_len: int = 50) -> str:
    return normalize_subject(text).replace(" ", "-")[:max_len].strip("-") or "episode"
