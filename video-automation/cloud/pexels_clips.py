"""Pexels stock-video provider for VivaLeve.

Requires the free Pexels API key in PEXELS_API_KEY. Every downloaded clip is
still passed through the existing OCR/branding gate in video_clips.py.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

import requests

API = "https://api.pexels.com/v1/videos/search"
LICENSE_URL = "https://www.pexels.com/license/"


def find_pexels_food_videos(recipe, directory, ingredient_tokens, primary_anchor,
                           limit=5, has_baked_in_text=None):
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        raise RuntimeError("PEXELS_API_KEY is not configured in GitHub Actions secrets")

    directory.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": key, "User-Agent": "VivaLeveRecipeVideo/1.0"}
    session = requests.Session()
    queries = []
    for ingredient in [primary_anchor] + [x for x in ingredient_tokens if x != primary_anchor]:
        queries.extend((f"{ingredient} chopping", f"{ingredient} cooking", f"{ingredient} food preparation"))
        if len(queries) >= 9:
            break

    seen = set()
    candidates = []
    for query in queries:
        response = session.get(API, headers=headers,
            params={"query": query, "per_page": 12, "orientation": "portrait"},
            timeout=(20, 60))
        if response.status_code == 429:
            print("PEXELS_RATE_LIMITED stop_search_batch=true", flush=True)
            break
        response.raise_for_status()
        for item in response.json().get("videos", []):
            video_id = item.get("id")
            if not video_id or video_id in seen:
                continue
            seen.add(video_id)
            files = [f for f in item.get("video_files", [])
                     if f.get("link") and f.get("file_type") in ("video/mp4", "video/webm")]
            if not files:
                continue
            # Prefer a vertical/high-resolution MP4, but accept landscape stock
            # because the renderer safely crops it to 9:16.
            files.sort(key=lambda f: (
                f.get("file_type") == "video/mp4",
                min(int(f.get("width") or 0), int(f.get("height") or 0)),
                int(f.get("width") or 0) * int(f.get("height") or 0)
            ), reverse=True)
            candidates.append((query, item, files[0]))
        time.sleep(0.25)

    clips, credits = [], []
    for query, item, chosen in candidates:
        if len(clips) >= limit:
            break
        clip_id = str(item["id"])
        path = directory / f"pexels-{clip_id}.mp4"
        try:
            with session.get(chosen["link"], stream=True, timeout=(20, 120)) as response:
                response.raise_for_status()
                total = 0
                with path.open("wb") as out:
                    for chunk in response.iter_content(1024 * 1024):
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > 100_000_000:
                            raise ValueError("Pexels clip exceeds 100 MB")
                        out.write(chunk)
            probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
                str(path)], capture_output=True, text=True)
            seconds = float(probe.stdout.strip() or 0) if probe.returncode == 0 else 0
            if seconds < 2:
                path.unlink(missing_ok=True)
                continue
            if has_baked_in_text and has_baked_in_text(path):
                print(f"PEXELS_REJECT_TEXT_OR_BRANDING id={clip_id}", flush=True)
                path.unlink(missing_ok=True)
                continue
            page_url = item.get("url") or f"https://www.pexels.com/video/{clip_id}/"
            user = (item.get("user") or {}).get("name", "Pexels contributor")
            credits.append({
                "source": "Pexels", "title": f"Stock video found for query: {query}",
                "artist": user, "license": "Pexels License",
                "license_code": "pexels", "license_url": LICENSE_URL,
                "url": page_url, "duration": seconds, "mime": "video/mp4",
                "matched_recipe_ingredients": [primary_anchor] if primary_anchor in query else [],
                "matched_preparation_actions": [a for a in ("chopping", "cooking", "food preparation") if a in query],
                "search_query": query
            })
            clips.append(path)
            print(f"PEXELS_VIDEO_APPROVED id={clip_id} query={query!r} duration={seconds:.1f}s", flush=True)
        except Exception as exc:
            path.unlink(missing_ok=True)
            print(f"PEXELS_VIDEO_REJECTED id={clip_id}: {type(exc).__name__}: {exc}", flush=True)

    if len(clips) < 2:
        raise RuntimeError(f"Pexels returned only {len(clips)} OCR-approved clips for anchor={primary_anchor!r}")
    return clips, credits
