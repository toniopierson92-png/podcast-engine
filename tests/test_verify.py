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
