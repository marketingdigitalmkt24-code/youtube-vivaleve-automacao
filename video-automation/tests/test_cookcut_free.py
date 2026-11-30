import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from cookcut_free import build_shot_plan


def test_builds_five_recipe_specific_shots_without_paid_api():
    recipe = {
        "title": "Sopa de lentilha",
        "ingredients": ["lentilha", "cenoura", "cebola", "alho"],
        "preparation": "Pique a cebola e o alho. Refogue os ingredientes. Cozinhe a lentilha até ficar macia.",
    }
    credits = [
        {"title": "Lentils cooking", "license": "CC0", "url": "https://example.org/1"},
        {"title": "Lentil soup simmering", "license": "Public domain", "url": "https://example.org/2"},
    ]
    plan = build_shot_plan(recipe, credits)
    assert len(plan["target_shots"]) == 5
    assert plan["paid_video_api_used"] is False
    assert plan["recipe"] == "Sopa de lentilha"
    assert plan["generation_mode"] == "licensed_existing_video_only"


def test_rejects_fewer_than_two_licensed_clips():
    recipe = {"title": "Sopa de lentilha", "ingredients": ["lentilha"], "preparation": "Cozinhe."}
    try:
        build_shot_plan(recipe, [{"license": "CC0"}])
    except ValueError as exc:
        assert "At least two" in str(exc)
    else:
        raise AssertionError("Expected strict footage gate")
