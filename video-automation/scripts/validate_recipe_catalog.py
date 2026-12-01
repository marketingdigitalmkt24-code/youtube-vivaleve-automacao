#!/usr/bin/env python3
"""Validate the VivaLeve ebook recipe catalog and required source fields."""
import json
import re
from datetime import date
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "data" / "recipes.json"

def main() -> int:
    data = json.loads(CATALOG.read_text(encoding="utf-8"))
    chapters = data["chapters"]
    recipes = data["recipes"]
    errors = []

    if len(chapters) != 8:
        errors.append(f"expected 8 chapters, found {len(chapters)}")
    if len(recipes) != 71:
        errors.append(f"expected 71 recipes, found {len(recipes)}")

    ids = [recipe["id"] for recipe in recipes]
    if len(ids) != len(set(ids)):
        errors.append("duplicate recipe IDs")

    expected_global = list(range(1, len(recipes) + 1))
    actual_global = [recipe["global_position"] for recipe in recipes]
    if actual_global != expected_global:
        errors.append("global_position must be contiguous from 1")

    for chapter in chapters:
        items = [r for r in recipes if r["chapter"] == chapter["number"]]
        if len(items) != chapter["recipe_count"]:
            errors.append(
                f"chapter {chapter['number']}: expected {chapter['recipe_count']}, found {len(items)}"
            )
        positions = [r["chapter_position"] for r in items]
        if positions != list(range(1, len(items) + 1)):
            errors.append(f"chapter {chapter['number']}: non-contiguous recipe positions")

    for recipe in recipes:
        required = ("title", "time_and_calories", "preparation", "recipe_source_page")
        for field in required:
            if not recipe.get(field):
                errors.append(f"{recipe.get('id', '<unknown>')}: missing {field}")
        if not recipe.get("ingredients"):
            errors.append(f"{recipe.get('id', '<unknown>')}: ingredients must not be empty")
        if recipe.get("details_status") != "transcribed_from_ebook":
            errors.append(f"{recipe.get('id', '<unknown>')}: details not marked as source-transcribed")

        status = recipe.get("status")
        if status not in ("details_transcribed_pending_editorial_review", "approved"):
            errors.append(f"{recipe.get('id', '<unknown>')}: invalid editorial status {status!r}")
        if status == "approved":
            review = recipe.get("editorial_review")
            required_review = (
                "reviewer", "reviewed_at", "source_page_verified",
                "ingredients_verified", "preparation_verified",
            )
            if not isinstance(review, dict):
                errors.append(f"{recipe.get('id', '<unknown>')}: approved recipe missing editorial_review")
            else:
                for field in required_review:
                    if field not in review or review.get(field) in (None, ""):
                        errors.append(f"{recipe.get('id', '<unknown>')}: approved recipe missing review field {field}")
                reviewed_at = str(review.get("reviewed_at", ""))
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", reviewed_at):
                    errors.append(f"{recipe.get('id', '<unknown>')}: reviewed_at must use YYYY-MM-DD")
                else:
                    try:
                        date.fromisoformat(reviewed_at)
                    except ValueError:
                        errors.append(f"{recipe.get('id', '<unknown>')}: reviewed_at is not a valid date")
                if not str(review.get("reviewer", "")).strip():
                    errors.append(f"{recipe.get('id', '<unknown>')}: reviewer must not be blank")
                if review.get("source_page_verified") is not True:
                    errors.append(f"{recipe.get('id', '<unknown>')}: source page not verified")
                if review.get("ingredients_verified") is not True:
                    errors.append(f"{recipe.get('id', '<unknown')}: ingredients not verified")
                if review.get("preparation_verified") is not True:
                    errors.append(f"{recipe.get('id', '<unknown')}: preparation not verified")

    # Catálogos extras (Coleção 1.000 Receitas, Sucos Naturais) vindos do repo privado.
    extra_dir = CATALOG.parent / "extra"
    seen = set(ids)
    for path in sorted(extra_dir.glob("*.json")) if extra_dir.is_dir() else []:
        extra = json.loads(path.read_text(encoding="utf-8"))
        items = extra.get("recipes", [])
        if not items:
            errors.append(f"{path.name}: no recipes")
        if extra.get("source", {}).get("recipe_count") != len(items):
            errors.append(f"{path.name}: recipe_count does not match")
        for recipe in items:
            rid = recipe.get("id", "<unknown>")
            if rid in seen:
                errors.append(f"{path.name}: duplicate recipe ID {rid}")
            seen.add(rid)
            for field in ("title", "preparation", "time_and_calories", "recipe_source_page", "ebook"):
                if not recipe.get(field):
                    errors.append(f"{path.name}:{rid}: missing {field}")
            if not recipe.get("ingredients"):
                errors.append(f"{path.name}:{rid}: ingredients must not be empty")
            if recipe.get("details_status") != "transcribed_from_ebook":
                errors.append(f"{path.name}:{rid}: details not marked as source-transcribed")
        print(f"OK extra: {path.name} — {len(items)} receitas")

    if errors:
        print("Recipe catalog validation FAILED:")
        for error in errors:
            print(f"- {error}")
        return 1

    print(f"OK: {len(recipes)} complete recipe records across {len(chapters)} chapters.")
    print("IDs, chapter order, global order, ingredients and preparation fields validated.")
    print("Source transcription is not a substitute for editorial review before publishing.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
