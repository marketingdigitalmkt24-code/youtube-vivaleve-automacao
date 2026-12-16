"""No-key Mixkit provider for commercially licensed cooking footage.

Mixkit exposes stock video through public category/detail pages and schema.org
VideoObject metadata. Every candidate is checked on its own detail page for the
explicit Stock Video Free License before download; Restricted License items are
never accepted. Downloads still pass the project's OCR/branding gate.
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

BASE = "https://mixkit.co"
LICENSE_URL = "https://mixkit.co/license/modal/videoFree/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; VivaLeveRecipeVideo/1.0; licensed stock footage)",
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
}
JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.I | re.S,
)
DETAIL_RE = re.compile(
    r'''href=["'](https?://mixkit\.co)?(/free-stock-video/[^"'?#]+-\d+/?)["']''',
    re.I,
)
ACTION_WORDS = {
    "cut", "cuts", "cutting", "slice", "slices", "slicing", "chop", "chopping",
    "chopped", "wash", "washing", "rinse", "rinsing", "prepare", "preparing",
    "preparation", "cook", "cooking", "fry", "frying", "saute", "sauteing",
    "roast", "roasting", "stir", "stirring", "mix", "mixing", "pour", "pouring",
    "serve", "serving", "add", "adding", "place", "placing", "peel", "peeling",
    "dice", "dicing", "grill", "grilling", "bake", "baking", "toss", "tossing",
    "fall", "falling", "blend", "blending", "boil", "boiling",
}
FINISHED_WORDS = {
    "salad", "plated", "plate", "bowl", "serving", "served", "finished",
    "detailed", "close", "dish", "meal",
}
DISH_TERMS = {
    "salad": {"salad", "vegetable", "vegetables"},
    "soup": {"soup"},
    "smoothie": {"smoothie", "juice", "fruit"},
    "juice": {"juice", "fruit"},
    "pasta": {"pasta", "spaghetti", "noodles"},
    "rice": {"rice"},
    "cake": {"cake"},
    "bread": {"bread", "dough"},
}


def _walk_video_objects(value):
    """Yield VideoObject nodes from nested JSON-LD graph/list structures."""
    if isinstance(value, list):
        for item in value:
            yield from _walk_video_objects(item)
    elif isinstance(value, dict):
        node_type = value.get("@type", [])
        if isinstance(node_type, str):
            node_type = [node_type]
        if "VideoObject" in node_type:
            yield value
        for key, child in value.items():
            if key in {"@graph", "mainEntity", "itemListElement", "subjectOf"} or isinstance(child, (dict, list)):
                yield from _walk_video_objects(child)


def _video_objects(page_html):
    found = []
    seen = set()
    for block in JSON_LD_RE.findall(page_html or ""):
        try:
            payload = json.loads(html.unescape(block))
        except (ValueError, TypeError):
            continue
        for node in _walk_video_objects(payload):
            identity = node.get("@id") or node.get("url") or node.get("contentUrl")
            if identity and identity not in seen:
                seen.add(identity)
                found.append(node)
    return found


def _detail_urls(page_html):
    urls = []
    for host, path in DETAIL_RE.findall(page_html or ""):
        url = (host or BASE) + path
        if url not in urls:
            urls.append(url)
    return urls


def _tokens(value):
    return set(re.findall(r"[a-z]+", html.unescape(str(value or "")).lower()))


def _singular(token):
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def _candidate_score(text, recipe, ingredient_tokens):
    tokens = _tokens(text)
    normalized = tokens | {_singular(x) for x in tokens}
    ingredients = {_singular(str(x).lower()) for x in ingredient_tokens}
    matched = sorted(normalized & ingredients)
    title = str(recipe.get("title", "")).lower()
    title = title.replace("salada", "salad").replace("legumes", "vegetables")
    title = title.replace("sopa", "soup").replace("suco", "juice")
    title = title.replace("vitamina", "smoothie").replace("macarrao", "pasta")
    dish_kind = next((kind for kind in DISH_TERMS if kind in title), "")
    dish_match = bool(dish_kind and (normalized & DISH_TERMS[dish_kind]))
    actions = sorted(normalized & ACTION_WORDS)
    finished = dish_match and bool(normalized & FINISHED_WORDS)
    if not matched and not dish_match:
        return 0, [], []
    if not actions and not finished:
        return 0, matched, []
    if not actions and finished:
        actions = ["finished_dish"]
    return len(matched) * 10 + (20 if dish_match else 0) + len(actions) * 3, matched, actions


def _extract_content_url(page_html, nodes):
    for node in nodes:
        url = node.get("contentUrl")
        if isinstance(url, list):
            url = next((x for x in url if isinstance(x, str) and ".mp4" in x.lower()), "")
        if isinstance(url, str) and ".mp4" in url.lower():
            return url
    for match in re.findall(r'''["'](https?://[^"']+\.mp4(?:\?[^"']*)?)["']''', page_html or "", re.I):
        if "assets.mixkit.co" in match:
            return html.unescape(match.replace("\\/", "/"))
    return ""


def _has_commercial_free_license(page_html):
    """Check the per-item Free License link; reject Restricted License items."""
    source = str(page_html or "").lower()
    plain = html.unescape(re.sub(r"<[^>]+>", " ", source))
    plain = re.sub(r"\s+", " ", plain)
    free_link = bool(re.search(r"/license/modal/videofree/?", source))
    restricted_link = bool(re.search(r"/license/modal/videorestricted/?", source))
    free_text = "mixkit stock video free license" in plain
    restricted_text = "mixkit stock video restricted license" in plain
    return (free_link or free_text) and not (restricted_link or restricted_text)


def find_mixkit_food_videos(recipe, directory, ingredient_tokens, primary_anchor,
                            limit=5, has_baked_in_text=None, required_terms=None, exclude=None):
    """Find, license-check, download and OCR-check real Mixkit cooking clips."""
    directory.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update(HEADERS)

    title = str(recipe.get("title", "")).lower()
    categories = ["food-preparation", "cooking", "food", "kitchen"]
    if "salad" in title or "legumes" in title:
        categories = ["salad", "vegetable", "food-preparation", "healthy-food", "cooking"]
    elif "soup" in title:
        categories = ["soup", "food-preparation", "cooking", "food"]
    elif "smoothie" in title or "juice" in title:
        categories = ["juice", "fruit", "healthy-food", "food"]
    candidates = {}

    for category in categories:
        url = f"{BASE}/free-stock-video/{category}/"
        try:
            response = session.get(url, timeout=(15, 45))
            response.raise_for_status()
            page = response.text
            for node in _video_objects(page):
                page_url = node.get("url") or node.get("@id") or ""
                if isinstance(page_url, str):
                    page_url = page_url.split("#", 1)[0]
                media = node.get("contentUrl") or ""
                if page_url.startswith(BASE + "/free-stock-video/"):
                    candidates[page_url] = {
                        "name": node.get("name", ""),
                        "description": node.get("description", ""),
                        "content_url": media,
                    }
            for detail in _detail_urls(page):
                candidates.setdefault(detail, {"name": "", "description": "", "content_url": ""})
            print(f"MIXKIT_CATEGORY_OK category={category} candidates={len(candidates)}", flush=True)
        except Exception as exc:
            print(f"MIXKIT_CATEGORY_FAILED category={category}: {type(exc).__name__}: {exc}", flush=True)
        time.sleep(0.4)

    ranked = []
    used = {str(u).split("?", 1)[0].rstrip("/").lower() for u in (exclude or set())}
    for page_url, seed in candidates.items():
        if page_url.split("?", 1)[0].rstrip("/").lower() in used:
            continue  # já usado nos últimos dias: evita vídeos repetidos
        seed_text = f"{seed.get('name', '')} {seed.get('description', '')} {page_url}"
        score, matched, actions = _candidate_score(seed_text, recipe, ingredient_tokens)
        if score and required_terms:
            words = _tokens(seed_text)
            words |= {_singular(x) for x in words}
            # O clipe precisa mostrar o prato/ingrediente principal, não só um tempero (ex.: tomate).
            if not words & {_singular(str(t).lower()) for t in required_terms for t in str(t).split()}:
                continue
        if score:
            ranked.append((score, page_url, matched, actions, seed))
    ranked.sort(key=lambda row: row[0], reverse=True)
    print(f"MIXKIT_RELEVANT_CANDIDATES={len(ranked)}", flush=True)

    clips, credits = [], []
    for score, page_url, matched, actions, seed in ranked:
        if len(clips) >= limit:
            break
        path = None
        try:
            detail = session.get(page_url, timeout=(15, 45))
            detail.raise_for_status()
            page_html = detail.text
            # The per-item license link identifies whether this clip is Free or
            # Restricted. Only the explicit commercial Free License is accepted.
            if not _has_commercial_free_license(page_html):
                free_link = bool(re.search(r"/license/modal/videofree/?", page_html, re.I))
                restricted_link = bool(re.search(r"/license/modal/videorestricted/?", page_html, re.I))
                print(
                    f"MIXKIT_REJECT_NOT_FREE_COMMERCIAL_LICENSE url={page_url} "
                    f"free_link={free_link} restricted_link={restricted_link}",
                    flush=True,
                )
                continue
            nodes = _video_objects(page_html)
            media_url = _extract_content_url(page_html, nodes) or seed.get("content_url", "")
            if not isinstance(media_url, str) or not media_url.startswith("https://"):
                print(f"MIXKIT_REJECT_NO_CONTENT_URL url={page_url}", flush=True)
                continue
            media_response = session.get(media_url, stream=True, timeout=(20, 120))
            media_response.raise_for_status()
            clip_id = re.search(r"-(\d+)/?$", urlparse(page_url).path)
            clip_name = clip_id.group(1) if clip_id else str(len(clips) + 1)
            path = directory / f"mixkit-{clip_name}.mp4"
            total = 0
            with path.open("wb") as out:
                for chunk in media_response.iter_content(1024 * 1024):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > 120_000_000:
                        raise ValueError("Mixkit clip exceeds 120 MB")
                    out.write(chunk)
            media_response.close()
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                capture_output=True, text=True, timeout=30,
            )
            seconds = float(probe.stdout.strip() or 0) if probe.returncode == 0 else 0
            if seconds < 2 or path.stat().st_size < 100_000:
                path.unlink(missing_ok=True)
                continue
            if has_baked_in_text and has_baked_in_text(path):
                print(f"MIXKIT_REJECT_TEXT_OR_BRANDING url={page_url}", flush=True)
                path.unlink(missing_ok=True)
                continue
            credits.append({
                "source": "Mixkit", "title": seed.get("name") or page_url.rstrip("/").split("/")[-1],
                "artist": "Mixkit contributor", "license": "Mixkit Stock Video Free License",
                "license_code": "mixkit-free-commercial", "license_url": LICENSE_URL,
                "url": page_url, "duration": seconds, "mime": "video/mp4",
                "matched_recipe_ingredients": matched or ["recipe-category match"],
                "matched_preparation_actions": actions, "search_provider": "Mixkit public catalog",
            })
            clips.append(path)
            print(f"MIXKIT_VIDEO_APPROVED id={clip_name} score={score} duration={seconds:.1f}s", flush=True)
        except Exception as exc:
            if path is not None:
                path.unlink(missing_ok=True)
            print(f"MIXKIT_VIDEO_REJECTED url={page_url}: {type(exc).__name__}: {exc}", flush=True)

    if len(clips) == 1:
        # Conservar apenas material já aprovado, para combinar com outra fonte.
        error = RuntimeError("Um clipe aprovado, falta uma segunda cena")
        error.approved_footage = (clips, credits)
        raise error
    if len(clips) < 2:
        raise RuntimeError(
            f"Mixkit supplied only {len(clips)} verified commercial-license clips for recipe {recipe.get('title')!r}"
        )
    return clips, credits
