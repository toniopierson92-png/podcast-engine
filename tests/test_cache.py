"""Cache des dossiers et scripts."""

from podcast_engine.cache import JsonCache, make_key
from podcast_engine.text_utils import normalize_subject


def test_set_get_and_expiry(tmp_path):
    now = [1000.0]
    cache = JsonCache(tmp_path, "dossiers", now=lambda: now[0])
    cache.set("k", {"a": 1}, ttl_days=2)
    assert cache.get("k") == {"a": 1}
    now[0] += 86400 * 1.9
    assert cache.get("k") == {"a": 1}
    now[0] += 86400 * 0.2
    assert cache.get("k") is None


def test_no_ttl_never_expires(tmp_path):
    now = [0.0]
    cache = JsonCache(tmp_path, "x", now=lambda: now[0])
    cache.set("k", [1], ttl_days=None)
    now[0] = 1e12
    assert cache.get("k") == [1]


def test_missing_or_corrupt_entry(tmp_path):
    cache = JsonCache(tmp_path, "x")
    assert cache.get("absent") is None
    cache.dir.mkdir(parents=True)
    (cache.dir / "bad.json").write_text("{pas du json")
    assert cache.get("bad") is None


def test_subject_normalization_gives_same_key():
    a = make_key("dossier", normalize_subject("Pourquoi le ciel est BLEU ?"), "debutant")
    b = make_key("dossier", normalize_subject("  pourquoi le ciel est bleu"), "debutant")
    c = make_key("dossier", normalize_subject("pourquoi le ciel est bleu"), "expert")
    assert a == b != c
    assert normalize_subject("Énergie & Écologie") == "energie ecologie"
