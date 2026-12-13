"""Prix centralisés et rapport de coût."""

from datetime import date

from podcast_engine.costs import CostTracker, Usage, model_price, next_price_change


def test_prices_double_on_january_first_2027():
    assert model_price("gemini-3.8-flash", date(2026, 12, 31)) == (0.75, 3.75)
    assert model_price("gemini-3.8-flash", date(2027, 1, 1)) == (1.50, 7.50)
    assert model_price("gemini-3.8-flash-lite-tts", date(2027, 1, 1)) == (1.00, 12.00)
    assert model_price("gemini-3.5-flash-lite", date(2030, 1, 1)) == (0.30, 2.50)
    assert next_price_change(["gemini-3.8-flash"], date(2026, 12, 12)) == date(2027, 1, 1)


def test_cost_report_per_step_and_total():
    t = CostTracker()
    t.add("tts", "gemini-3.8-flash-lite-tts", Usage(input_tokens=0, output_tokens=1_000_000))
    t.add("research", "gemini-3.5-flash-lite", Usage(search_queries=10))
    r = t.report(on=date(2026, 12, 12))
    steps = {s["step"]: s for s in r["steps"]}
    assert steps["tts"]["cost_usd"]["today"] == 6.0
    assert steps["tts"]["cost_usd"]["next_pricing"] == 12.0
    assert steps["research"]["cost_usd"]["today"] == 0.14  # 10 × 14 $ / 1000
    assert r["totals"]["today"]["cost_usd"] == 6.14
    assert t.total_search_queries() == 10


def test_reused_steps_count_in_episode_total_only():
    first = CostTracker()
    first.add("research", "gemini-3.5-flash-lite", Usage(search_queries=10))
    cached = first.export({"research"})
    second = CostTracker()
    second.import_reused(cached)
    second.add("tts", "gemini-3.8-flash-lite-tts", Usage(output_tokens=100_000))
    r = second.report(on=date(2026, 12, 12))
    assert r["totals"]["today"]["cost_usd"] == 0.6  # dépensé par cette exécution
    assert r["episode_totals"]["today"]["cost_usd"] == 0.74  # recherches du cache comprises
    assert second.total_search_queries() == 0
    assert second.total_search_queries(include_reused=True) == 10


def test_rate_limiter_spaces_calls():
    from podcast_engine.retry import RateLimiter

    t = [0.0]
    slept = []
    lim = RateLimiter(10, clock=lambda: t[0], sleep=lambda s: slept.append(s))
    for _ in range(3):
        lim.wait()
    assert slept == [6.0, 12.0]
