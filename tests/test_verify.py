"""Application du rapport de vérification."""

from podcast_engine.models import Line, Scene, Script
from podcast_engine.pipeline.verify import apply_verification


def test_apply_verification_counts_and_edits():
    script = Script("t", [Scene("s02", "dialogue", ["A", "B"], 0, [
        Line("A", "La Terre a 4,5 milliards d'années."),
        Line("B", "Et la Lune est en fromage."),
        Line("A", "Le soleil est une étoile de 12 ans."),
    ])])
    claims = [
        {"line_ref": "s02:0", "claim": "âge Terre", "status": "supported"},
        {"line_ref": "s02:1", "claim": "Lune fromage", "status": "removed", "new_text": ""},
        {"line_ref": "[s02:2]", "claim": "âge soleil", "status": "corrected",
         "new_text": "Le soleil est une étoile d'environ 4,6 milliards d'années."},
        {"line_ref": "s99:0", "claim": "fantôme", "status": "removed"},
    ]
    script, report = apply_verification(script, claims)
    texts = [l.text for l in script.scenes[0].lines]
    assert texts == ["La Terre a 4,5 milliards d'années.",
                     "Le soleil est une étoile d'environ 4,6 milliards d'années."]
    assert report["claims_checked"] == 4
    assert (report["supported"], report["corrected"], report["removed"]) == (1, 1, 2)


class _EmptyLLM:
    """Un vérificateur qui ne renvoie jamais aucune affirmation."""

    def __init__(self):
        self.calls = 0

    def generate(self, req):
        from podcast_engine.costs import Usage
        from podcast_engine.providers.base import LLMResult

        self.calls += 1
        return LLMResult(text="{}", usage=Usage(), data={"claims": []})


def _verify(lines):
    from podcast_engine.costs import CostTracker
    from podcast_engine.pipeline.verify import verify_script

    llm = _EmptyLLM()
    script = Script("t", [Scene("s01", "monologue", ["A"], 0, [Line("A", t) for t in lines])])
    _, report = verify_script(llm, script, {"summary": "", "facts": [], "sources": []}, "m", None,
                              CostTracker())
    return llm.calls, report


def test_empty_verification_of_factual_script_is_retried_and_flagged():
    calls, report = _verify(["En 1453, Mehmed II prend Constantinople après 53 jours de siège."])
    assert calls == 2 and report["complete"] is False


def test_empty_verification_of_opinion_only_script_is_fine():
    calls, report = _verify(["Franchement, c'est passionnant.", "On se retrouve très vite !"])
    assert calls == 1 and report["complete"] is True
