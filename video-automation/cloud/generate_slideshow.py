#!/usr/bin/env python3
"""Create free horizontal Portuguese recipe teaser videos for VivaLeve."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import quote

import requests
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter
import edge_tts
from video_clips import VERTICAL_SUBTITLE_STYLE, find_food_videos, recipe_search_terms, render_video_clips
from cookcut_free import write_shot_plan
from motion_scenes import make_motion_scenes
from recipe_preview import build_preview_overlays, build_vertical_overlays, ingredient_names, step_verbs
from trend_discovery import discover_trending_shorts

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data" / "recipes.json"
EXTRA_CATALOGS = ROOT / "data" / "extra"  # Coleção 1.000 Receitas, Sucos Naturais (repo privado)
MIX_SEED = 20261201
OUT = ROOT / "output" / "cloud"
W, H = 1920, 1080
BG = (13, 19, 28)
ORANGE = (255, 145, 55)
WHITE = (255, 252, 246)
MUTED = (225, 229, 224)
VOICE = os.getenv("VIVALEVE_TTS_VOICE", "pt-BR-FranciscaNeural")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "VivaLeveRecipeVideo/1.0 (recipe education; contact: site owner)"}


def font(size: int, bold: bool = False):
    path = BOLD if bold else FONT
    if not Path(path).exists():
        path = "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"
    return ImageFont.truetype(path, size=size)


def wrap(draw, text, fnt, max_width):
    words = str(text).split()
    lines, line = [], ""
    for word in words:
        candidate = f"{line} {word}".strip()
        if draw.textbbox((0, 0), candidate, font=fnt)[2] <= max_width:
            line = candidate
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def fit_slide_content(draw, heading: str, body: list[str], max_width: int, max_height: int = 1250):
    """Choose readable type sizes that keep all text clear of the fixed footer."""
    for heading_size in (62, 58, 54, 50, 46):
        heading_font = font(heading_size, True)
        heading_lines = wrap(draw, heading, heading_font, max_width)
        heading_step = int(heading_size * 1.32)
        for body_size in (39, 36, 33, 30, 27):
            body_font = font(body_size)
            prepared = [wrap(draw, str(item), body_font, max_width) for item in body]
            body_step = int(body_size * 1.34)
            paragraph_gap = max(18, int(body_size * 0.7))
            gap = max(35, int(heading_size * 0.85))
            heading_height = len(heading_lines) * heading_step
            body_height = sum(len(lines) * body_step + paragraph_gap for lines in prepared)
            content_height = heading_height + gap + body_height
            if content_height <= max_height:
                return {"heading_font": heading_font, "heading_lines": heading_lines,
                        "heading_step": heading_step, "body_font": body_font,
                        "prepared": prepared, "body_step": body_step,
                        "paragraph_gap": paragraph_gap, "gap": gap,
                        "content_height": content_height}
    raise ValueError("Slide text exceeds the safe layout area; split the content into more slides")


def find_food_photos(recipe: dict, directory: Path, limit: int = 6):
    """Find licensed food photographs and reject scans, documents and unrelated media."""
    import time

    directory.mkdir(parents=True, exist_ok=True)
    title = str(recipe.get("title", "")).strip()
    ingredients = recipe.get("ingredients") or []
    translations = {
        "lentilha": "lentil", "lentilhas": "lentils", "cenoura": "carrot",
        "salsão": "celery", "cebola": "onion", "alho": "garlic",
        "tomate": "tomato", "tomates": "tomatoes", "legumes": "vegetables",
        "frango": "chicken", "abobrinha": "zucchini", "batata": "potato",
        "arroz": "rice", "feijão": "beans", "peixe": "fish", "carne": "beef",
        "ovo": "egg", "ovos": "eggs", "banana": "banana", "maçã": "apple",
        "morango": "strawberry", "aveia": "oats", "leite": "milk",
        "brócolis": "broccoli", "espinafre": "spinach", "abóbora": "pumpkin",
        "couve": "kale", "grão-de-bico": "chickpea", "milho": "corn",
        "queijo": "cheese", "massa": "pasta", "macarrão": "pasta",
        "sopa": "soup", "creme": "creamy", "assado": "roasted"
    }
    translated_title = title.lower()
    translated_terms = " ".join(str(x).lower() for x in ingredients[:5])
    for pt, en in sorted(translations.items(), key=lambda x: len(x[0]), reverse=True):
        translated_title = re.sub(rf"\b{re.escape(pt)}\b", en, translated_title)
        translated_terms = re.sub(rf"\b{re.escape(pt)}\b", en, translated_terms)
    title_words = [word for word in re.findall(r"[a-z]+", translated_title) if word not in {"de", "do", "da", "com", "e", "the", "with", "of", "and"}]
    title_search = " ".join(title_words)
    queries = []
    if "lentil" in title_search:
        queries.extend(["lentil soup", "lentil soup food photograph", "lentils vegetables food"])
    else:
        queries.extend([f"{title_search} food photograph", f"{translated_terms} food photography", "healthy food photography"])
    queries = list(dict.fromkeys(q.strip() for q in queries if q.strip()))
    photos, credits, seen = [], [], set()
    image_hashes = []
    allowed = {"cc0", "pdm", "by", "by-sa"}
    # Require a dish-specific match in the source title/filename. License and
    # resolution alone do not make an image suitable for this recipe.
    stop_words = {"de", "do", "da", "com", "e", "the", "with", "of", "and",
                  "fresh", "healthy", "food", "photograph", "recipe"}
    # Require the defining ingredient, not generic dish words such as "soup".
    generic_food_words = {"soup", "stew", "creamy", "vegetables", "vegetable",
                          "healthy", "food", "photography"}
    anchor_terms = {word for word in title_words
                    if word not in stop_words and word not in generic_food_words}
    if not anchor_terms:
        anchor_terms = {word for word in re.findall(r"[a-z]+", translated_terms)
                        if word not in stop_words and word not in generic_food_words}
    conflicts = {
        "lentil": {"beet", "bean", "beans", "salad", "bread", "pork",
                   "meat", "beef", "chicken", "fish", "salmon"},
        "lentils": {"beet", "bean", "beans", "salad", "bread", "pork",
                    "meat", "beef", "chicken", "fish", "salmon"},
        "chicken": {"beef", "pork", "fish", "salad"},
        "salmon": {"chicken", "beef", "pork"},
    }
    active_conflicts = set().union(*(conflicts.get(term, set()) for term in anchor_terms))

    def save_image(url, label, creator, license_name, landing_url, width, height,
                   category="photograph", expected_mime=None, title_text=""):
        if not url or label in seen or int(width or 0) < 600 or int(height or 0) < 600:
            return
        source_text = " ".join((str(title_text or ""), str(label or ""), str(url or ""))).lower()
        source_words = set(re.findall(r"[a-z]+", source_text))
        matched_anchors = anchor_terms & source_words
        if anchor_terms and not matched_anchors:
            print(f"FOOD_IMAGE_REJECT_UNRELATED title={str(title_text or label)[:100]!r} required={sorted(anchor_terms)}")
            return
        if active_conflicts & source_words:
            print(f"FOOD_IMAGE_REJECT_CONFLICT title={str(title_text or label)[:100]!r} conflicts={sorted(active_conflicts & source_words)}")
            return
        if category != "photograph":
            return
        if not license_name or str(license_name).lower() not in allowed:
            return
        if expected_mime and str(expected_mime).lower() not in {"jpg", "jpeg", "png", "webp"} and not str(expected_mime).lower().startswith("image/"):
            return
        response = requests.get(url, headers=HEADERS, timeout=30)
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").split(";")[0].lower()
        if not content_type.startswith("image/") or content_type in {"image/svg+xml", "image/gif"}:
            return
        target = directory / f"food-photo-{len(photos)+1}.jpg"
        target.write_bytes(response.content)
        try:
            with Image.open(target) as im:
                if im.format not in {"JPEG", "PNG", "WEBP"} or im.width < 600 or im.height < 600:
                    target.unlink(missing_ok=True)
                    return
                # Lightweight perceptual hash: reject duplicate/near-duplicate frames.
                gray = im.convert("L").resize((8, 8))
                pixels = list(gray.getdata())
                average = sum(pixels) / len(pixels)
                phash = sum((1 << index) for index, value in enumerate(pixels) if value >= average)
                if any((phash ^ prior).bit_count() <= 7 for prior in image_hashes):
                    target.unlink(missing_ok=True)
                    print(f"FOOD_IMAGE_REJECT_DUPLICATE label={label!r}")
                    return
                im.verify()
            with Image.open(target) as im:
                im.convert("RGB").save(target, "JPEG", quality=94)
            image_hashes.append(phash)
        except Exception:
            target.unlink(missing_ok=True)
            return
        photos.append(target)
        credits.append({
            "source": label,
            "title": str(title_text or "").strip()[:240],
            "artist": re.sub("<[^>]+>", "", str(creator or "autor não identificado"))[:180],
            "license": str(license_name).upper(),
            "url": landing_url or url,
            "category": "photograph"
        })
        seen.add(label)

    # Openverse: use its photograph category and commercial-compatible licenses.
    for query in queries:
        if len(photos) >= limit:
            break
        try:
            response = requests.get("https://api.openverse.org/v1/images/", params={
                "q": query, "license": "cc0,pdm,by,by-sa", "license_type": "commercial",
                "category": "photograph", "extension": "jpg,jpeg,png", "size": "large",
                "page_size": 20
            }, headers=HEADERS, timeout=25)
            response.raise_for_status()
            for item in response.json().get("results", []):
                try:
                    save_image(
                        item.get("url") or item.get("thumbnail"),
                        item.get("id") or item.get("foreign_landing_url"),
                        item.get("creator"), item.get("license"),
                        item.get("foreign_landing_url"), item.get("width"), item.get("height"),
                        item.get("category", "photograph"), item.get("filetype"), item.get("title", "")
                    )
                except Exception as exc:
                    print(f"OPENVERSE_IMAGE_SKIPPED id={item.get('id')} reason={type(exc).__name__}: {exc}")
                if len(photos) >= limit:
                    break
        except Exception as exc:
            print(f"OPENVERSE_LOOKUP_RETRY query={query!r} reason={type(exc).__name__}: {exc}")

    # Wikimedia fallback: English food-specific terms, real raster MIME, paced requests.
    for query in queries:
        if len(photos) >= limit:
            break
        try:
            search = requests.get(COMMONS_API, params={
                "action": "query", "format": "json", "list": "search",
                "srnamespace": 6, "srsearch": query, "srlimit": 20
            }, headers=HEADERS, timeout=25)
            search.raise_for_status()
            candidates = search.json().get("query", {}).get("search", [])
            print(f"COMMONS_CANDIDATES query={query!r} count={len(candidates)}")
            checked = 0
            for item in candidates:
                title_key = item.get("title")
                if not title_key or title_key in seen:
                    continue
                lowered = title_key.lower()
                if lowered.endswith((".pdf", ".djvu", ".svg", ".tif", ".tiff")):
                    continue
                if any(term in lowered for term in ("book", "journal", "newspaper", "document", "gazette", "official journal", "cookbook")):
                    continue
                if checked >= 10:
                    break
                checked += 1
                time.sleep(1.05)
                detail = requests.get(COMMONS_API, params={
                    "action": "query", "format": "json", "titles": title_key,
                    "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 1600
                }, headers=HEADERS, timeout=25)
                if detail.status_code == 429:
                    print(f"COMMONS_RATE_LIMIT title={title_key!r}; stopping Commons fallback")
                    break
                detail.raise_for_status()
                pages = detail.json().get("query", {}).get("pages", {})
                info = next(iter(pages.values()), {}).get("imageinfo", [{}])[0]
                mime = str(info.get("mime", "")).lower()
                if mime not in {"image/jpeg", "image/png", "image/webp"}:
                    print(f"COMMONS_REJECT_NONRASTER title={title_key!r} mime={mime!r}")
                    continue
                meta = info.get("extmetadata") or {}
                license_name = meta.get("LicenseShortName", {}).get("value", "")
                if not license_name:
                    print(f"COMMONS_REJECT_NO_LICENSE title={title_key!r} mime={mime!r}")
                    continue
                normalized = str(license_name).lower().replace(" ", "")
                if not any(x in normalized for x in ("cc0", "publicdomain", "publicdomainmark", "ccby", "ccby-sa")):
                    continue
                license_code = "cc0" if "cc0" in normalized else "pdm" if "publicdomain" in normalized else "by-sa" if "ccby-sa" in normalized else "by"
                try:
                    save_image(
                        info.get("thumburl") or info.get("url"), title_key,
                        meta.get("Artist", {}).get("value", "autor não identificado"),
                        license_code, info.get("descriptionurl"),
                        info.get("width"), info.get("height"), "photograph", mime, title_key
                    )
                except Exception as exc:
                    print(f"COMMONS_IMAGE_SKIPPED title={title_key!r} reason={type(exc).__name__}: {exc}")
                if len(photos) >= limit:
                    break
        except Exception as exc:
            print(f"COMMONS_LOOKUP_RETRY query={query!r} reason={type(exc).__name__}: {exc}")

    # Rank exact dish matches first so the opening frame and thumbnail show the recipe.
    def relevance(item):
        value = (item.get("title", "") + " " + item.get("url", "")).lower()
        score = sum(points for word, points in (("lentil", 12), ("lentils", 12), ("soup", 7), ("stew", 6), ("vegetable", 3), ("food", 1), ("creamy", 4), ("white", 1)) if word in value)
        if "beet" in value:
            score -= 20
        return score
    ordered = sorted(zip(photos, credits), key=lambda pair: relevance(pair[1]), reverse=True)
    photos = [pair[0] for pair in ordered]
    credits = [pair[1] for pair in ordered]
    print("PHOTO_RELEVANCE_ORDER " + " | ".join(f"{x.get('title','')[:80]}:{relevance(x)}" for x in credits))
    print(f"PHOTO_SEARCH_SUMMARY approved={len(photos)} sources={','.join(sorted({x['license'] for x in credits}))}")
    if len(photos) < 3:
        raise RuntimeError(
            f"Only {len(photos)} licensed food photographs passed validation; at least 3 are required. "
            "Refusing to generate a slideshow with document scans or unrelated images."
        )
    return photos, credits

def photo_canvas(photo_path: Path | None, scene_index: int):
    if photo_path and photo_path.exists():
        with Image.open(photo_path) as source:
            source = source.convert("RGB")
            scale = max(W / source.width, H / source.height)
            source = source.resize((int(source.width * scale), int(source.height * scale)), Image.Resampling.LANCZOS)
            # Alternate crop positions to avoid every scene looking like the same still.
            max_x, max_y = source.width - W, source.height - H
            x = int(max_x * (0.25 if scene_index % 2 == 0 else 0.68))
            y = int(max_y * (0.35 if scene_index % 3 == 0 else 0.58))
            source = source.crop((x, y, x + W, y + H))
            source = ImageEnhance.Color(source).enhance(1.12)
            source = ImageEnhance.Contrast(source).enhance(1.05)
            return source.filter(ImageFilter.GaussianBlur(1.2))
    # Elegant fallback that does not depend on external image availability.
    base = Image.new("RGB", (W, H), (22, 39, 31))
    draw = ImageDraw.Draw(base)
    for y in range(H):
        t = y / H
        color = (int(20 + 14*t), int(48 - 12*t), int(37 - 10*t))
        draw.line((0, y, W, y), fill=color)
    return base


def make_slide(path: Path, eyebrow: str, heading: str, body: list[str], index: int,
               total: int, photo_path: Path | None = None):
    """Editorial food-photo layout with varied framing, strong contrast and readable copy."""
    im = photo_canvas(photo_path, index)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    # Deep gradient improves legibility while retaining the food photograph.
    for y in range(H):
        alpha = int(95 + 125 * (y / H))
        od.line((0, y, W, y), fill=(5, 13, 10, alpha))
    im = Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")
    d = ImageDraw.Draw(im)

    d.rounded_rectangle((62, 78, 390, 158), radius=28, fill=(14, 65, 43))
    d.text((92, 98), "VIVALEVE  •  RECEITAS", font=font(29, True), fill=(255, 224, 176))
    d.rounded_rectangle((62, 210, 420, 274), radius=22, fill=ORANGE)
    d.text((88, 222), eyebrow.upper(), font=font(25, True), fill=(30, 28, 22))

    # Compact lower-third: preserve most of the food photograph on screen.
    d.rounded_rectangle((42, 1040, W-42, 1685), radius=38, fill=(5, 14, 10, 218), outline=(255, 255, 255), width=2)
    max_width = W - 190
    layout = fit_slide_content(d, heading, body, max_width, max_height=500)
    y = 1110
    for line in layout["heading_lines"]:
        d.text((100, y), line, font=layout["heading_font"], fill=WHITE,
               stroke_width=1, stroke_fill=(0, 0, 0))
        y += layout["heading_step"]
    y += 24
    for lines in layout["prepared"]:
        d.rounded_rectangle((100, y+8, 124, y+32), radius=9, fill=ORANGE)
        for line in lines:
            d.text((155, y-2), line, font=layout["body_font"], fill=(246, 244, 236))
            y += layout["body_step"]
        y += layout["paragraph_gap"]
    d.line((100, 1740, W-100, 1740), fill=(255, 255, 255), width=2)
    d.text((100, 1780), "Receitas práticas para o dia a dia", font=font(25), fill=MUTED)
    d.text((W-190, 1780), f"{index}/{total}", font=font(25, True), fill=ORANGE)
    im.save(path, quality=94)


def split_text(text: str, max_chars: int = 150):
    sentences = re.split(r"(?<=[.!?])\s+", str(text).strip())
    chunks, current = [], ""
    for sentence in sentences:
        if current and len(current) + len(sentence) > max_chars:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks or ["Consulte a receita completa no ebook VivaLeve."]


def _restore_boundary_punctuation(text: str, boundaries: list[dict]) -> list[dict]:
    """Restore punctuation from the original script onto Edge TTS word timestamps."""
    source_words = text.split()
    if len(source_words) == len(boundaries):
        for item, source_word in zip(boundaries, source_words):
            item["text"] = source_word
        return boundaries
    def normalize(value):
        value = unicodedata.normalize("NFKD", str(value).lower())
        value = "".join(char for char in value if not unicodedata.combining(char))
        return re.sub(r"[^a-z0-9]", "", value)
    cursor = 0
    for item in boundaries:
        target = normalize(item.get("text", ""))
        while cursor < len(source_words):
            source_word = source_words[cursor]
            cursor += 1
            if normalize(source_word) == target:
                item["text"] = source_word
                break
    return boundaries


def _srt_timestamp(seconds: float) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


async def synthesize(text: str, path: Path, subtitle_path: Path):
    """Synthesize Brazilian Portuguese speech and capture Edge TTS word timestamps."""
    print("TTS_SYNTHESIS_BEGIN", flush=True)
    communicate = edge_tts.Communicate(text, VOICE, rate="-5%", volume="-1%", pitch="+1Hz", boundary="WordBoundary", receive_timeout=45)
    boundaries = []
    sentence_boundaries = []
    with path.open("wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                item = {
                    "text": str(chunk.get("text", "")).strip(),
                    "start": int(chunk.get("offset", 0)) / 10_000_000,
                    "duration": int(chunk.get("duration", 0)) / 10_000_000,
                }
                if chunk["type"] == "WordBoundary":
                    boundaries.append(item)
                else:
                    sentence_boundaries.append(item)
    if not path.exists() or path.stat().st_size < 1000:
        raise RuntimeError("Edge TTS did not produce a valid narration audio file")
    captions, current = [], []
    sync_level = "word"
    source_boundaries = _restore_boundary_punctuation(text, boundaries) if boundaries else boundaries
    if not source_boundaries and sentence_boundaries:
        source_boundaries = sentence_boundaries
        sync_level = "sentence"
    if not source_boundaries:
        raise RuntimeError("Edge TTS returned no word or sentence timestamps; refusing unsynchronized subtitles")
    if sync_level == "sentence":
        captions = [[item] for item in source_boundaries if item["text"]]
    else:
        for item in source_boundaries:
            if not item["text"]:
                continue
            current.append(item)
            phrase_end = bool(re.search(r"[.!?;:,]$", item["text"]))
            if len(current) >= 5 or phrase_end:
                captions.append(current)
                current = []
        if current:
            captions.append(current)
    lines = []
    for index, group in enumerate(captions, start=1):
        caption = " ".join(x["text"] for x in group).strip()
        start = group[0]["start"]
        end = max(start + 0.25, group[-1]["start"] + group[-1]["duration"])
        lines.extend([str(index), f"{_srt_timestamp(start)} --> {_srt_timestamp(end)}", caption, ""])
    subtitle_path.write_text("\n".join(lines), encoding="utf-8")
    if sync_level == "word":  # tempos palavra por palavra para a legenda viral (viral_edit.karaoke_ass)
        subtitle_path.with_suffix(".words.json").write_text(json.dumps(
            [{"text": x["text"], "start": x["start"], "duration": x["duration"]} for x in source_boundaries],
            ensure_ascii=False), encoding="utf-8")
    if not lines:
        raise RuntimeError("No subtitle cues were generated")
    print(f"SYNCED_CAPTIONS_OK level={sync_level} cues={len(captions)}", flush=True)
    return sync_level


def ffmpeg_video(frames: list[Path], audio: Path, out: Path, duration: float):
    """Render every still for its allotted time; narration controls final duration."""
    if not frames:
        raise ValueError("No slide frames supplied")
    per = max(1.0, duration / len(frames))
    concat = out.with_suffix(".txt")
    try:
        with concat.open("w", encoding="utf-8") as f:
            for frame in frames:
                safe_path = str(frame.resolve()).replace("'", "'\\''")
                f.write(f"file '{safe_path}'\n")
                f.write(f"duration {per:.6f}\n")
            safe_path = str(frames[-1].resolve()).replace("'", "'\\''")
            f.write(f"file '{safe_path}'\n")
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-safe", "0", "-f", "concat", "-i", str(concat),
            "-i", str(audio),
            "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30,zoompan=z='min(zoom+0.00018,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1920x1080:fps=30,format=yuv420p",
            "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out)
        ], check=True)
    finally:
        concat.unlink(missing_ok=True)
    check = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
        "-of", "json", str(out)
    ], capture_output=True, text=True, check=True)
    probe = json.loads(check.stdout)
    types = {stream.get("codec_type") for stream in probe.get("streams", [])}
    rendered = float(probe.get("format", {}).get("duration", 0))
    if rendered <= 0 or "video" not in types or "audio" not in types:
        raise RuntimeError(f"Rendered MP4 is invalid: duration={rendered}, streams={types}")
    if rendered < duration * 0.90:
        raise RuntimeError(
            f"Rendered MP4 was cut short: video={rendered:.2f}s, narration={duration:.2f}s"
        )
    print(f"VIDEO_TIMING_OK video={rendered:.2f}s narration={duration:.2f}s")


def load_open_recipes() -> list[dict]:
    """Receitas completas gratuitas, originais e fora dos e-books (config/open_recipes.json)."""
    path = ROOT / "config" / "open_recipes.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("recipes", [])
    except (OSError, ValueError):
        return []


def short_style() -> str:
    """Formato dos Shorts: 'relampago' (modelo do Short que mais performou) ou 'classico'."""
    try:
        return json.loads((ROOT / "config" / "schedule.json").read_text(encoding="utf-8")).get("short_style", "classico")
    except (OSError, ValueError):
        return "classico"


FINISHED_WORDS = ("plate", "plated", "bowl", "served", "serving", "dish", "meal", "finished", "ready",
                  "breakfast", "lunch", "dinner", "dessert", "table", "eating", "delicious", "tasty")


def order_clips_for_short(clips: list, credits: list[dict]) -> tuple[list, list[dict]]:
    """Começa na ação (cortando, mexendo) e termina no prato pronto, como o Short do açaí."""
    def finished(credit):
        if credit.get("story_role")=="finished_dish":
            return 1000
        if credit.get("story_role")=="ingredient":
            return -1
        text = " ".join(str(credit.get(k, "")) for k in ("title", "search_query", "matched_preparation_actions")).lower()
        return sum(word in text for word in FINISHED_WORDS)
    if len(clips)!=len(credits):
        return clips, credits
    pairs = sorted(zip(clips, credits), key=lambda pair: finished(pair[1]))
    return [c for c, _ in pairs], [k for _, k in pairs]


def viral_render_options(clips, duration, vertical, subtitles, work, size, music=None, tag="main") -> dict:
    """Cortes rápidos com zoom, legenda palavra por palavra e música (viral_edit). Falha → edição antiga."""
    try:
        from viral_edit import cut_plan, karaoke_ass, load_words
        lengths = []
        for clip in clips:
            probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                    "-of", "default=noprint_wrappers=1:nokey=1", str(clip)],
                                   capture_output=True, text=True)
            lengths.append(float(probe.stdout.strip() or 0) if probe.returncode == 0 else 0.0)
        options = {"cuts": cut_plan(lengths, duration, vertical), "zoom": True,
                   "music": str(music[0]) if music else None}
        words = load_words(Path(subtitles).with_suffix(".words.json"))
        if words:
            options["ass"] = str(karaoke_ass(words, work / f"captions-{tag}.ass", size))
        print(f"VIRAL_EDIT: cortes={len(options['cuts'])} zoom=sim legenda={'palavra a palavra' if words else 'srt'}"
              f" música={'sim' if music else 'não'}", flush=True)
        return options
    except Exception as exc:  # noqa: BLE001
        print(f"VIRAL_EDIT_WARNING: {type(exc).__name__}: {exc}", flush=True)
        return {}


def render_facebook_variant(vertical, recipe, trend_references, clips, video, work, site, credits=None,
                            target="facebook", music=None):
    """Versão do Short para outra rede: a chamada final muda conforme o destino.

    Facebook: "clique no link da descrição". Instagram (Reels): "link na bio".
    O vídeo horizontal já diz "toque no link da descrição" e serve para o Facebook.
    Falha aqui nunca impede o vídeo do YouTube.
    """
    if not vertical:
        return None
    label = target.upper()
    try:
        out = video.with_name(f"{video.stem}-{target}.mp4")
        audio = work / f"narration-{target}.mp3"
        subtitles = out.with_suffix(".srt")
        lightning = short_style() == "relampago" and not any(
            c.get("kind") == "original_motion_scene" for c in (credits or []))
        if lightning:
            from sales_copy import lightning_narration
            text = lightning_narration(recipe, target)
        else:
            text = build_short_narration(recipe, trend_references, target)
        asyncio.run(synthesize(text, audio, subtitles))
        duration = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(audio)],
            capture_output=True, text=True, check=True).stdout.strip())
        if lightning:
            from sales_copy import prep_minutes
            from viral_edit import viral_overlays, load_words
            cta = {"facebook": "LINK NA DESCRIÇÃO", "instagram": "LINK NA BIO"}.get(target, "LINK NO CANAL")
            overlays = viral_overlays(recipe, duration, work / f"viral-{target}", (1080, 1920), recipe["id"],
                                      prep_minutes(recipe.get("time_and_calories")), cta, load_words(subtitles.with_suffix(".words.json")))
        else:
            overlays = build_vertical_overlays(recipe, duration, work / f"preview-{target}", site=site, target=target)
        render_video_clips(clips, audio, out, duration, subtitles, overlays=overlays, size=(1080, 1920),
                           subtitle_style=VERTICAL_SUBTITLE_STYLE,
                           **viral_render_options(clips, duration, True, subtitles, work, (1080, 1920),
                                                  music, tag=target))
        print(f"{label}_VARIANT_CREATED: {out.name} ({duration:.1f}s)", flush=True)
        return out
    except Exception as exc:
        print(f"{label}_VARIANT_WARNING: {type(exc).__name__}: {exc}", flush=True)
        return None


def instagram_story(slot, day_schedule, recipe, reel, clean_frames, folder, day_dir) -> dict | None:
    """Story do horário (4–5 por dia, ver instagram_content.story_plan). Nunca derruba o vídeo."""
    try:
        from instagram_content import STORY_EBOOK, STORY_REEL, story_image, story_plan
        kind = story_plan(len(day_schedule["times"]), set(day_schedule.get("vertical", set())),
                          set(day_schedule.get("open", set()))).get(slot)
        if not kind:
            return None
        if kind == STORY_REEL and reel is not None:
            print(f"INSTAGRAM_STORY_PLANNED: tipo=reel vídeo={reel.name}", flush=True)
            return {"kind": kind, "video": reel.name, "image": None}
        if kind == STORY_REEL:
            kind = STORY_EBOOK
        folder.mkdir(parents=True, exist_ok=True)
        frame = clean_frames[-1] if clean_frames else None
        image = story_image(kind, recipe["title"], frame, folder / f"story-{kind}.jpg")
        print(f"INSTAGRAM_STORY_PLANNED: tipo={kind} imagem={image.name}", flush=True)
        return {"kind": kind, "video": None, "image": str(image.relative_to(day_dir))}
    except Exception as exc:  # noqa: BLE001
        print(f"INSTAGRAM_STORY_WARNING: {type(exc).__name__}: {exc}", flush=True)
        return None


def instagram_handle() -> str:
    from sales_copy import INSTAGRAM_HANDLE
    return INSTAGRAM_HANDLE


def build_instagram_content(vertical, open_recipe, slot, day_schedule, recipe, trend_references, clips, video,
                            work, site, credits, clean_frames, ingredients, day_dir, music=None) -> dict:
    """Post do Instagram do horário: Reels, carrossel ou imagem única (intercalados). Nunca derruba o vídeo."""
    try:
        from instagram_content import CAROUSEL, REELS, instagram_format, teaser_images
        from sales_copy import prep_minutes
        horizontal = [n for n in range(1, len(day_schedule["times"]) + 1)
                      if n not in day_schedule.get("vertical", set()) and n not in day_schedule.get("open", set())]
        fmt = instagram_format(vertical, open_recipe, slot, horizontal)
        folder = day_dir / f"{slot:02d}-{recipe['id']}-instagram"
        images, reel = [], None
        if fmt == REELS:
            reel = render_facebook_variant(vertical, recipe, trend_references, clips, video, work, site, credits,
                                           target="instagram", music=music)
            if reel is None:
                fmt = "image"
        if open_recipe:
            from open_recipe_cards import facebook_images as build_open_images
            images = build_open_images(recipe, clean_frames[-1] if clean_frames else None, folder, site,
                                       cta_line=f"Link na bio: {instagram_handle()}", prefix="ig")
        elif fmt != REELS:
            images = teaser_images(recipe["title"], ingredient_names(ingredients, limit=7), clean_frames,
                                   prep_minutes(recipe.get("time_and_calories")), folder, fmt)
        print(f"INSTAGRAM_CONTENT_CREATED: formato={fmt} imagens={len(images)}"
              f" reels={reel.name if reel else '-'}", flush=True)
        story = instagram_story(slot, day_schedule, recipe, reel, clean_frames, folder, day_dir)
        return {"instagram_format": fmt,
                "instagram_video": reel.name if reel else None,
                "instagram_images": [str(f.relative_to(day_dir)) for f in images],
                "instagram_story": story}
    except Exception as exc:  # noqa: BLE001 - o Instagram nunca impede o YouTube
        print(f"INSTAGRAM_CONTENT_WARNING: {type(exc).__name__}: {exc}", flush=True)
        return {}


def extract_clean_frames(clips: list[Path], directory: Path, per_clip: int = 3) -> list[Path]:
    """Frames straight from the footage (no captions/cards) for the thumbnail."""
    directory.mkdir(parents=True, exist_ok=True)
    frames = []
    for c, clip in enumerate(clips):
        try:
            length = float(subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", str(clip)],
                capture_output=True, text=True, check=True).stdout.strip() or 0)
        except (subprocess.CalledProcessError, ValueError):
            continue
        for k in range(per_clip):
            at = max(0.1, length * (k + 1) / (per_clip + 1))
            target = directory / f"clip{c + 1}-{k + 1}.jpg"
            result = subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.2f}", "-i", str(clip), "-frames:v", "1",
                 "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080", "-q:v", "2", str(target)],
                capture_output=True, text=True)
            if result.returncode == 0 and target.is_file() and target.stat().st_size > 0:
                frames.append(target)
    print(f"THUMBNAIL_CLEAN_FRAMES: {len(frames)}", flush=True)
    return frames


def load_recipes(catalog: Path = CATALOG, extra_dir: Path = EXTRA_CATALOGS) -> list[dict]:
    """Todas as receitas dos e-books num único rodízio, misturadas de forma estável.

    Base (71 receitas) + cada catálogo extra em data/extra/*.json. A ordem é um
    embaralhamento determinístico (mesma data+horário => mesma receita em
    qualquer execução), para alternar pratos, sucos e capítulos ao longo do dia.
    """
    import random
    base = json.loads(catalog.read_text(encoding="utf-8"))
    recipes = sorted(base["recipes"], key=lambda r: r["global_position"])
    for path in sorted(extra_dir.glob("*.json")) if extra_dir.is_dir() else []:
        data = json.loads(path.read_text(encoding="utf-8"))
        extra = sorted(data.get("recipes", []), key=lambda r: (r.get("ebook_number", 0), r["id"]))
        recipes.extend(r for r in extra if r.get("title") and r.get("ingredients") and r.get("preparation"))
    ids = [r["id"] for r in recipes]
    if len(ids) != len(set(ids)):
        raise ValueError("IDs de receita duplicados entre catálogos")
    if len(recipes) == len(base["recipes"]):
        return recipes  # sem extras: rodízio original, inalterado
    mixed = sorted(recipes, key=lambda r: r["id"])
    random.Random(MIX_SEED).shuffle(mixed)
    return mixed


PAIRED_ROTATION_FROM = "2026-12-06"  # início da escalada: escolha guiada por desempenho/virais


def _fold_terms(text: str) -> set[str]:
    norm = unicodedata.normalize("NFKD", str(text).lower()).encode("ascii", "ignore").decode()
    return set(re.findall(r"[a-z]{3,}", norm))


def load_priority_terms() -> dict[str, float]:
    """Termos que puxam audiência: desempenho do próprio canal (boost_terms) + virais da semana."""
    path = ROOT / "seo" / "learnings-vivaleve.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    terms = {str(k): float(v) for k, v in (data.get("boost_terms") or {}).items()}
    for term, weight in (data.get("viral_terms") or {}).items():
        terms[str(term)] = terms.get(str(term), 0.0) + float(weight)
    return terms


def recipe_score(recipe: dict, priority_terms: dict[str, float]) -> float:
    words = _fold_terms(recipe.get("title", ""))
    return sum(weight for term, weight in priority_terms.items() if term in words)


def select_recipe_for_slot(recipes: list[dict], local_date, slot: int, n_slots: int = 6,
                           priority_terms: dict[str, float] | None = None) -> dict:
    """Rotate deterministically across the full calendar, including year boundaries.

    Com ``priority_terms`` (a partir de PAIRED_ROTATION_FROM), cada horário recebe um par
    exclusivo de candidatas do rodízio e fica com a de maior pontuação (termos que puxam
    audiência no canal + virais). Pares nunca se sobrepõem, então não há receita repetida
    no mesmo dia, mesmo que os aprendizados mudem durante o dia.
    """
    if not recipes:
        raise ValueError("Recipe catalog is empty")
    if not 1 <= int(slot) <= max(n_slots, 1) or not 1 <= int(slot) <= 20:
        raise ValueError(f"Slot must be between 1 and {n_slots}")
    if priority_terms is None:
        index = (local_date.toordinal() * n_slots + slot - 1) % len(recipes)
        return recipes[index]
    base = local_date.toordinal() * n_slots * 2 + 2 * (slot - 1)
    pair = [recipes[base % len(recipes)], recipes[(base + 1) % len(recipes)]]
    return max(pair, key=lambda r: recipe_score(r, priority_terms))  # empate: a primeira


def public_recipe_title(title: str) -> str:
    """Nome mostrado/falado no vídeo, sem promessa de saúde (ex.: 'Emagrecedor')."""
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "affiliate"))
    from youtube_agent_research import remove_banned_words
    return remove_banned_words(str(title), "vivaleve")


def build_narration(recipe: dict, trend_references: list[dict] | None = None) -> str:
    """Teaser persuasivo: nome da receita falado no início, benefício, e-book e chamada."""
    from sales_copy import horizontal_narration
    hook_types = [item.get("hook_type") for item in (trend_references or [])]
    if "curiosity" in hook_types:
        hook = "Você já experimentou uma combinação assim?"
    elif "transformation" in hook_types:
        hook = "Olha o resultado dessa ideia deliciosa."
    elif "speed" in hook_types:
        hook = "Uma ideia rápida para variar o cardápio."
    else:
        hook = "Uma receita que todo mundo quer repetir."
    return horizontal_narration(recipe, hook)


def vertical_slots(day=None) -> set[int]:
    """Horários publicados como Short em tela cheia na data (config/schedule.json)."""
    from schedule_config import schedule_for
    return schedule_for(day or datetime.now(ZoneInfo("America/Sao_Paulo")).date())["vertical"]


def build_short_narration(recipe: dict, trend_references: list[dict] | None = None,
                          platform: str = "youtube") -> str:
    """Narração curta e persuasiva do Short: nome, gancho viral, tempo, e-book e canal."""
    from sales_copy import short_narration
    from title_style import viral_hook
    hook = {
        "Você Precisa Provar": "Você precisa provar essa combinação!",
        "Fica Perfeito": "Olha como fica perfeito!",
        "Fácil e Rápida": "Fica pronto rapidinho!",
        "Todo Mundo Ama": "Todo mundo ama essa receita!",
        "Vale a Pena Testar": "Vale muito a pena testar!",
        "Desse Jeito": "Faz desse jeito que fica uma delícia!",
    }.get(viral_hook(trend_references) or "", "Você vai querer fazer hoje mesmo!")
    return short_narration(recipe, hook, platform)


def normalize_recipe_id_env(value: str | None) -> str:
    value = (value or "").strip()
    return "" if value.lower() in {"false", "none", "null"} else value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=None, help="Local Sao Paulo date YYYY-MM-DD")
    parser.add_argument("--slot", type=int, default=None, help="Horário do dia (1..N, ver config/schedule.json)")
    recipe_id_env = normalize_recipe_id_env(os.getenv("VIDEO_RECIPE_ID", ""))
    parser.add_argument("--recipe-id", default=recipe_id_env, help="Optional exact recipe ID")
    args = parser.parse_args()
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    local_date = datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else now.date()
    from schedule_config import due_slot, schedule_for
    day_schedule = schedule_for(local_date)
    n_slots = len(day_schedule["times"])
    slot = args.slot or due_slot()[1] or 1
    if slot != 20 or n_slots >= 20 or local_date.isoformat() != "2026-12-17":
        raise ValueError("Teste requer horário extra livre")
    day_schedule["vertical"]=set(day_schedule["vertical"])|{20}
    print("EXTRA_SLOT_20: agenda regular preservada",n_slots)
    if not 1 <= slot <= 20:
        raise ValueError(f"Horário {slot} não existe na agenda de {local_date} ({n_slots} horários)")
    recipes = load_recipes()
    print(f"RECIPE_CATALOG_LOADED: {len(recipes)} receitas no rodízio", flush=True)
    priority = load_priority_terms() if local_date.isoformat() >= PAIRED_ROTATION_FROM else None
    reserved=set()
    for delta in [-1,0,1]:
        day=local_date.fromordinal(local_date.toordinal()+delta)
        count=len(schedule_for(day)["times"])
        for j in range(2*count):
            reserved.add(public_recipe_title(recipes[(day.toordinal()*count*2+j)%len(recipes)]["title"]).casefold())
            reserved.add(public_recipe_title(recipes[(day.toordinal()*count+j)%len(recipes)]["title"]).casefold())
    options=[r for r in recipes if public_recipe_title(r["title"]).casefold() not in reserved]
    from recipe_preview import preview_actions
    requested_recipe=max(options,key=lambda r:(len(preview_actions(r)),recipe_score(r,priority or {})))
    if priority is not None:
        print(f"RECIPE_PRIORITY: {requested_recipe['title']!r} score={recipe_score(requested_recipe, priority):.2f}", flush=True)
    open_slot = slot in day_schedule.get("open", set())
    open_recipes = load_open_recipes()
    if open_slot and open_recipes:
        requested_recipe = open_recipes[local_date.toordinal() % len(open_recipes)]
        print(f"OPEN_RECIPE_SLOT: receita completa gratuita {requested_recipe['id']} {requested_recipe['title']!r}", flush=True)
    if args.recipe_id:
        matches = [item for item in recipes + open_recipes if item.get("id") == args.recipe_id]
        if len(matches) != 1:
            raise ValueError(f"Recipe ID not found or ambiguous: {args.recipe_id}")
        requested_recipe = matches[0]
    open_recipe = str(requested_recipe.get("id", "")).startswith("open-")
    clean_title = public_recipe_title(requested_recipe["title"])
    if clean_title != requested_recipe["title"]:
        print(f"TITLE_SANITIZED: {requested_recipe['title']!r} -> {clean_title!r}", flush=True)
        requested_recipe = dict(requested_recipe, title=clean_title)
    recipe = requested_recipe
    day_dir = OUT / local_date.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)

    # Discover current high-performing Shorts BEFORE footage lookup. This stage is
    # independent: a footage-provider outage must never prevent trend analysis.
    trend_references = discover_trending_shorts(requested_recipe)
    trend_report = day_dir / f"{slot:02d}-{requested_recipe['id']}-trend-references.json"
    trend_report.write_text(json.dumps({
        "requested_recipe": requested_recipe["title"],
        "generated_at": datetime.now().astimezone().isoformat(),
        "discovery_source": "YouTube Data API v3 public metadata",
        "discovery_completed_before_footage_search": True,
        "references": trend_references,
        "status": "references_found" if trend_references else "no_references_or_discovery_unavailable",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"TREND_DISCOVERY_STAGE_COMPLETE references={len(trend_references)} "
        f"report={trend_report.name}",
        flush=True,
    )

    # Fail closed: never silently replace the scheduled recipe with another dish.
    # A missing footage match must stop this run instead of producing a misleading video.
    recipe = requested_recipe
    work = day_dir / f"{slot:02d}-{recipe['id']}"
    work.mkdir(parents=True, exist_ok=True)
    site = os.getenv("VIVALEVE_SITE_URL", "https://viverleve.site/")
    visual_mode = "licensed_footage"
    # Short/Reels: a busca de filmagem dá preferência a vídeos gravados em pé (pixabay_clips.clip_score).
    os.environ["VIVALEVE_TARGET_VERTICAL"] = "true" if slot in day_schedule["vertical"] else "false"
    try:
        from recent_clips import recent_clip_urls
        used_recently = recent_clip_urls(local_date.isoformat())
        clips, video_credits = find_food_videos(
            recipe, work / "videos", limit=3, exclude=used_recently
        )
        print(f"MOVING_VIDEO_ASSETS_APPROVED: {len(clips)} clipes licenciados")
    except RuntimeError as exc:
        # Never another dish: without licensed footage of THIS recipe, use original
        # animated scenes built from the recipe text (ingredientes → preparo → pronto).
        print(f"FOOTAGE_UNAVAILABLE: {recipe['id']} ({recipe['title']!r}): {exc}", flush=True)
        try:
            # Real photos of the dish/ingredients (Pixabay), animated with a slow zoom.
            from pixabay_clips import find_pixabay_food_photos
            tokens, anchor, dish_kind, _ = recipe_search_terms(recipe)
            clips, video_credits = find_pixabay_food_photos(
                recipe, work / "photos", tokens, anchor, dish_hint=dish_kind, limit=3, exclude=used_recently)
            visual_mode = "licensed_photos"
            real, real_credits = getattr(exc, "approved_footage", ([], []))
            if real and real_credits:
                clips = list(real) + list(clips)
                video_credits = list(real_credits) + list(video_credits)
                print("PREPARO_REAL: filmagem aprovada combinada com fotos licenciadas", flush=True)
            print(f"PHOTO_ASSETS_APPROVED: {len(clips)} fotos licenciadas (Pixabay)", flush=True)
        except Exception as photo_exc:
            print(f"PIXABAY_PHOTO_PROVIDER_UNAVAILABLE: {type(photo_exc).__name__}: {photo_exc}", flush=True)
            clips, video_credits = make_motion_scenes(recipe, work / "scenes", site=site)
            visual_mode = "original_motion_scenes"
    if visual_mode != "original_motion_scenes":
        # Receita "completa": outros ingredientes da receita + prato pronto no fim (recipe_story).
        try:
            from recipe_story import assemble, recipe_story_extras
            tokens, anchor, dish_kind, _ = recipe_search_terms(recipe)
            extra, dish_clip, extra_credits = recipe_story_extras(
                recipe, work / "story", tokens, anchor, dish_kind, video_credits, exclude=used_recently,
                vertical=slot in day_schedule["vertical"])
            clips, video_credits = assemble(clips, video_credits, extra, dish_clip, extra_credits)
            print(f"RECIPE_STORY: {len(extra)} ingrediente(s) extra, prato pronto={'sim' if dish_clip else 'não'}, "
                  f"total={len(clips)} cenas", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"RECIPE_STORY_WARNING: {type(exc).__name__}: {exc}", flush=True)
    shot_plan = day_dir / f"{slot:02d}-{recipe['id']}-cookcut-shot-plan.json"
    write_shot_plan(recipe, video_credits, shot_plan)
    print(f"COOKCUT_FREE_SHOT_PLAN_CREATED: {shot_plan.name}")
    ingredients = recipe.get("ingredients") or []
    prep_chunks = split_text(recipe.get("preparation", ""), max_chars=115)
    slides = [
        ("Receita do dia", recipe["title"], [recipe.get("time_and_calories", "")]),
    ]
    ingredient_groups = [ingredients[i:i+3] for i in range(0, len(ingredients), 3)]
    for group_index, group in enumerate(ingredient_groups, start=1):
        label = "Ingredientes" if len(ingredient_groups) == 1 else f"Ingredientes • parte {group_index}"
        slides.append((label, "Separe os ingredientes", group))
    for i, chunk in enumerate(prep_chunks, start=1):
        slides.append((f"Preparo • etapa {i}", "Agora é só preparar", [chunk]))
    slides.append(("VivaLeve", "Gostou da receita?", ["Salve para fazer depois.", "Compartilhe com quem vai gostar."]))

    vertical = slot in day_schedule["vertical"]
    # Sem imagem real do prato (cenas animadas), o Short mantém as cartelas para não ficar só fundo.
    lightning = vertical and short_style() == "relampago" and visual_mode != "original_motion_scenes"
    if not vertical and visual_mode != "original_motion_scenes":
        clips, video_credits = order_clips_for_short(clips, video_credits)
    if lightning:
        from sales_copy import lightning_narration
        narration = lightning_narration(recipe)
        clips, video_credits = order_clips_for_short(clips, video_credits)
        print("SHORT_STYLE: relampago (7–10 s, sem cartelas, termina no prato pronto)", flush=True)
    elif open_recipe and not vertical:
        from sales_copy import open_recipe_narration
        narration = open_recipe_narration(recipe)
    else:
        narration = (build_short_narration if vertical else build_narration)(recipe, trend_references)
    video = day_dir / f"{slot:02d}-{recipe['id']}.mp4"
    audio = work / "narration.mp3"
    # Keep the SRT beside the MP4 so the artifact and quality gate share one stable path.
    subtitles = video.with_suffix(".srt")
    caption_sync_level = asyncio.run(synthesize(narration, audio, subtitles))
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(audio)
    ], capture_output=True, text=True, check=True)
    duration = float(probe.stdout.strip())
    if vertical:
        if lightning:
            from sales_copy import prep_minutes
            from viral_edit import viral_overlays, load_words
            overlays = viral_overlays(recipe, duration, work / "viral", (1080, 1920), recipe["id"],
                                      prep_minutes(recipe.get("time_and_calories")), "LINK NO CANAL", load_words(subtitles.with_suffix(".words.json")))
        else:
            overlays = build_vertical_overlays(recipe, duration, work / "preview-vertical", site=site)
        size = (1080, 1920)
    elif open_recipe:
        from open_recipe_cards import build_open_recipe_overlays
        overlays = build_open_recipe_overlays(recipe, duration, work / "preview-open", site=site)
        size = (1920, 1080)
    else:
        overlays = build_preview_overlays(recipe, duration, work / "preview", site=site)
        size = (1920, 1080)
    print(f"RECIPE_PREVIEW_OVERLAYS: {len(overlays)} cartelas (abertura, ingredientes, preparo, e-book)"
          f" formato={'short_9_16' if vertical else 'horizontal_16_9'}", flush=True)
    music = None
    try:
        from viral_edit import fetch_music
        music = fetch_music(work / "music", f"{local_date.isoformat()}-{slot}")
    except Exception as exc:  # noqa: BLE001
        print(f"MUSIC_WARNING: {type(exc).__name__}: {exc}", flush=True)
    render_video_clips(clips, audio, video, duration, subtitles, overlays=overlays, size=size,
                       subtitle_style=VERTICAL_SUBTITLE_STYLE if vertical else None,
                       **viral_render_options(clips, duration, vertical, subtitles, work, size, music))
    clean_frames = extract_clean_frames(clips, day_dir / f"{slot:02d}-{recipe['id']}-frames")
    facebook_images = []
    if open_recipe:
        from open_recipe_cards import facebook_images as build_facebook_images
        fb_site = os.getenv("FACEBOOK_SITE_URL", "https://viverleve.site/")
        facebook_images = build_facebook_images(recipe, clean_frames[-1] if clean_frames else None,
                                                day_dir / f"{slot:02d}-{recipe['id']}-facebook", fb_site)
        print(f"FACEBOOK_IMAGES_CREATED: {len(facebook_images)} imagens (carrossel da receita completa)", flush=True)
    facebook_video = render_facebook_variant(vertical, recipe, trend_references, clips, video, work, site,
                                             video_credits, music=music) \
        if os.getenv("FACEBOOK_VARIANT", "").lower() == "true" else None
    instagram = build_instagram_content(vertical, open_recipe, slot, day_schedule, recipe, trend_references,
                                        clips, video, work, site, video_credits, clean_frames, ingredients,
                                        day_dir, music=music) if os.getenv("INSTAGRAM_VARIANT", "").lower() == "true" else {}
    (day_dir / f"{slot:02d}-{recipe['id']}.json").write_text(
        json.dumps({"date": local_date.isoformat(), "slot": slot, "recipe_id": recipe["id"],
                    "title": recipe["title"], "primary_keyword": recipe["title"], "spoken_keyword": recipe["title"], "voice": VOICE, "video": video.name,
                    "video_format": "vertical_9_16" if vertical else "landscape_16_9",
                    "video_width": size[0], "video_height": size[1],
                    "content_type": "open_recipe" if open_recipe else "recipe_teaser", "ebook_cta": True,
                    "full_recipe_disclosed": open_recipe,
                    "steps": recipe.get("steps") if open_recipe else None, "yield": recipe.get("yield"),
                    "facebook_images": [str(f.relative_to(day_dir)) for f in facebook_images],
                    "visual_style": {"licensed_footage": "Licensed cooking footage", "licensed_photos": "Licensed dish photos with slow zoom"}.get(visual_mode, "Original VivaLeve animated scenes")
                                    + " with VivaLeve creation-preview cards, landscape 16:9 and original teaser narration",
                    "visual_mode": visual_mode,
                    "preview_cards": [{"card": Path(o["path"]).stem, "start": o["start"], "end": o["end"]} for o in overlays],
                    "ingredient_names": ingredient_names(ingredients),
                    "step_verbs": step_verbs(recipe.get("preparation", "")),
                    "thumbnail_frames": [str(f.relative_to(day_dir)) for f in clean_frames],
                    "facebook_video": facebook_video.name if facebook_video else video.name,
                    "music_credit": music[1] if music else None,
                    **instagram,
                    "video_credits": video_credits,
                    "captions": subtitles.name,
                    "captions_synced": True,
                    "captions_word_synced": caption_sync_level == "word",
                    "captions_sync_level": caption_sync_level,
                    "trend_references": trend_references,
                    "trend_report": trend_report.name,
                    "cookcut_shot_plan": shot_plan.name,
                    "creative_strategy": {"rule": "original hook adapted from aggregated public performance patterns; no source script or footage reused"},
                    "time_and_calories": recipe.get("time_and_calories", ""),
                    "ingredients": ingredients, "preparation": recipe.get("preparation", ""),
                    "source_page": recipe.get("recipe_source_page"),
                    "source_ebook": recipe.get("ebook", "vivaleve-original"),
                    "editorial_status": recipe.get("status", "pending_editorial_review"),
                    "requested_recipe_id": requested_recipe["id"],
                    "footage_recipe_fallback_used": recipe["id"] != requested_recipe["id"]}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(f"CREATED {video}")
    print(f"MOVING_VIDEO_CLIPS_USED {len(clips)}")
    if len(video_credits) != len(clips) or len(video_credits) < 2:
        raise RuntimeError("QUALITY_GATE_FAILED: vídeos sem créditos/licença completos")


if __name__ == "__main__":
    main()
