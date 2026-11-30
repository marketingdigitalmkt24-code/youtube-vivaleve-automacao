"""CookCut-inspired free shot planner for recipe Shorts.

This module plans shots only. It deliberately does not call paid video-generation APIs.
Actual footage must be independently licensed and pass the strict recipe-specific filter.
"""
from __future__ import annotations

import json
import re
from pathlib import Path


def build_shot_plan(recipe: dict, video_credits: list[dict]) -> dict:
    title = str(recipe.get("title", "")).strip()
    ingredients = [str(x).strip() for x in (recipe.get("ingredients") or []) if str(x).strip()]
    preparation = str(recipe.get("preparation", "")).strip()
    if not title or not ingredients or not preparation:
        raise ValueError("Recipe title, ingredients and preparation are required for shot planning")
    if len(video_credits) < 2:
        raise ValueError("At least two licensed, recipe-specific moving clips are required")

    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+", preparation) if x.strip()]
    if not sentences:
        sentences = [preparation]
    beats = [
        ("ingredient_detail", "Close-up of the defining ingredients arranged on the counter", "ingredients"),
        ("prep_action", "Hands preparing the recipe; show the actual cutting or mixing action", "preparation"),
        ("cooking_action", "Close-up of the food cooking, bubbling or browning in the pan", "preparation"),
        ("stir_and_texture", "Show the real texture changing while the food is stirred", "preparation"),
        ("final_dish", "Hero close-up of the finished dish, matching the recipe title", "finished_dish"),
    ]
    shots = []
    for index, (kind, visual, source) in enumerate(beats, start=1):
        step = sentences[min(index - 1, len(sentences) - 1)]
        shots.append({
            "shot": index,
            "kind": kind,
            "visual_direction": visual,
            "recipe_step": step if source == "preparation" else (
                "Ingredients: " + ", ".join(ingredients[:6]) if source == "ingredients" else title
            ),
            "continuity": {
                "dish": title,
                "ingredients": ingredients[:8],
                "style": "real kitchen, warm natural light, close-up food photography, vertical 9:16",
                "avoid": ["unrelated food", "logos", "slideshows", "generic stock scenes", "on-screen text baked into source footage"],
            },
        })
    return {
        "planner": "CookCut-inspired VivaLeve free shot planner",
        "version": 1,
        "generation_mode": "licensed_existing_video_only",
        "paid_video_api_used": False,
        "recipe": title,
        "aspect_ratio": "9:16",
        "target_shots": shots,
        "source_clips": video_credits,
        "quality_policy": "Reject the whole video if footage does not identify the defining recipe ingredient and a real preparation action.",
        "limitations": "This free workflow plans and edits existing licensed footage; it does not synthesize photorealistic new cooking footage.",
    }


def write_shot_plan(recipe: dict, video_credits: list[dict], destination: Path) -> dict:
    plan = build_shot_plan(recipe, video_credits)
    destination.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan
