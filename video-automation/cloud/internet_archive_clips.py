"""Internet Archive fallback for verified, openly licensed cooking footage.

Only CC0, public-domain/mark, and CC BY files are accepted. Search metadata is
not treated as proof by itself: each candidate is checked against the recipe
anchor, preparation action, item license, downloadable video file and duration.
"""
from __future__ import annotations

import html
import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

import requests

SEARCH_API = "https://archive.org/advancedsearch.php"
METADATA_API = "https://archive.org/metadata/"
DOWNLOAD_API = "https://archive.org/download/"
HEADERS = {"User-Agent": "VivaLeveRecipeVideo/2.2 (licensed recipe footage; contact via project repository)"}
SESSION = requests.Session()
SESSION.headers.update(HEADERS)

ACTIONS = {
    "cook", "cooks", "cooking", "chop", "chops", "chopping", "chopped",
    "cut", "cuts", "cutting", "fry", "frying", "fried", "boil", "boiling",
    "boiled", "stir", "stirring", "stirred", "mix", "mixing", "mixed",
    "bake", "baked", "baking", "saute", "sauteed", "roast", "roasted",
    "roasting", "grill", "grilled", "grilling", "slice", "sliced",
    "slicing", "peel", "peeled", "peeling", "dice", "diced", "steamed",
    "steam", "simmer", "simmering", "simmered", "whisk", "whisking",
    "blend", "blending", "blended", "pour", "pouring",
    "steep", "steeping", "steeped", "brew", "brewing", "brewed",
    "infuse", "infusing", "infused", "squeeze", "squeezing", "squeezed",
}


def license_code(value):
    text = html.unescape(str(value or "")).lower()
    if "by-sa" in text or "by/sa" in text:
        return ""
    if "by-nc" in text or "by-nd" in text or "by/nc" in text or "by/nd" in text:
        return ""
    normalized = re.sub(r"[^a-z0-9]+", "", text)
    # Internet Archive may store the generic Creative Commons public-domain URI.
    if "publicdomainzero" in normalized or "cc0" in normalized:
        return "cc0"
    if "publicdomainmark" in normalized or "creativecommonsorglicensespublicdomain" in normalized or "public domain" in text:
        return "pdm"
    if "creativecommons.org/licenses/by/" in text or re.search(r"\\bcc by\\b", text):
        return "by"
    return ""



def _tokens(value):
    return set(re.findall(r"[a-z]+", html.unescape(str(value or "")).lower()))


def _recipe_footage_compatible(title, description, recipe_title, ingredients):
    """Require real food-preparation context; licenses and loose word matches are insufficient."""
    source = str(title) + " " + str(description)
    tokens = _tokens(source)
    suspicious = {
        "aumsum", "zoo", "shorts", "short", "animation", "animated", "cartoon",
        "illustration", "hermaphrodite", "gameplay", "toy", "kids", "children",
        "commercial", "advert", "music", "musical", "song", "songs", "sing",
        "singing", "singer", "soundtrack", "concert", "radio", "television",
        "movie", "movies", "film", "vhs", "ragtime", "cowboy", "chipmunks",
        "instrument", "instrumental", "band", "album", "performance", "theatre",
        "theater", "sports", "football", "basketball", "baseball", "wrestling",
        "wildlife", "animal", "animals", "bird", "birds", "tiger", "lion",
    }
    if tokens & suspicious:
        return False

    recipe_tokens = _tokens(recipe_title)
    translated = {
        "sopa": "soup", "sopas": "soup", "ensopado": "stew",
        "salada": "salad", "saladas": "salad", "vitamina": "smoothie",
        "suco": "juice", "macarrao": "pasta", "arroz": "rice",
        "pa": "bread", "bolo": "cake", "cha": "tea", "cafe": "coffee",
    }
    recipe_tokens |= {translated[token] for token in list(recipe_tokens) if token in translated}
    dish_terms = {
        "soup", "stew", "salad", "smoothie", "juice", "pasta", "rice",
        "curry", "bread", "cake", "tea", "coffee", "infusion", "drink",
    }
    dish = next((term for term in recipe_tokens if term in dish_terms), "")

    incompatible = {
        "soup": {"salad", "fries", "burger", "pizza", "sandwich", "picadillo", "giniling", "casserole"},
        "stew": {"salad", "fries", "burger", "pizza", "sandwich", "smoothie", "juice"},
        "salad": {"soup", "stew", "fries", "burger", "pizza", "casserole"},
        "smoothie": {"soup", "stew", "salad", "fries", "roast", "grilled"},
        "juice": {"soup", "stew", "salad", "fries", "roast", "grilled"},
        "pasta": {"salad", "smoothie", "juice", "fries"},
        "rice": {"salad", "smoothie", "juice", "fries", "cake"},
        "tea": {"soup", "stew", "salad", "burger", "pizza", "fries", "pasta", "cake"},
        "coffee": {"soup", "stew", "salad", "burger", "pizza", "fries", "pasta"},
    }
    if dish and tokens & incompatible.get(dish, set()):
        return False

    # A source must describe food, a kitchen, a recipe ingredient, or a cooking action.
    # A random occurrence of "cut" in a movie/children's program is not cooking evidence.
    food_context = {
        "food", "foods", "recipe", "recipes", "kitchen", "cooking", "cook",
        "cooked", "cooks", "ingredient", "ingredients", "meal", "meals",
        "dish", "dishes", "tea", "coffee", "cinnamon", "lemon", "kettle",
        "water", "infusion", "steep", "steeping", "brew", "brewing",
        "boil", "boiling", "pour", "pouring", "chop", "chopping", "fry",
        "frying", "stir", "stirring", "bake", "baking", "simmer", "simmering",
        "vegetable", "vegetables", "fruit", "fruits", "meat", "fish",
        "carrot", "carrots", "onion", "onions", "garlic", "tomato", "tomatoes",
        "zucchini", "potato", "potatoes", "celery", "lentil", "lentils",
        "broccoli", "spinach", "pumpkin", "ginger", "cucumber", "corn",
        "mushroom", "mushrooms", "chicken", "beef", "salmon", "shrimp",
        "cinnamon", "apple", "banana", "strawberry", "lemon", "lime",
    }
    if not (tokens & food_context):
        return False

    aliases = {
        "pork": {"pork", "pig", "ham", "bacon", "sausage", "giniling"},
        "beef": {"beef", "steak", "cow", "veal"},
        "chicken": {"chicken", "poultry"}, "turkey": {"turkey"},
        "fish": {"fish", "salmon", "tuna", "cod"},
        "shrimp": {"shrimp", "prawn"}, "lamb": {"lamb", "mutton"},
    }
    declared = set(ingredients)
    for protein, words in aliases.items():
        if tokens & words and not (declared & words) and protein not in declared:
            return False
    return True


def _candidate_match(title, description, ingredients, anchor, require_anchor=True):
    tokens = _tokens(str(title) + " " + str(description))
    for token in list(tokens):
        if len(token) > 4 and token.endswith("ies"):
            tokens.add(token[:-3] + "y")
        elif len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
            tokens.add(token[:-1])
    matched = sorted(tokens & set(ingredients))
    actions = sorted(tokens & ACTIONS)
    forbidden = {"animation", "animated", "cartoon", "illustration", "time", "lapse"}
    if tokens & forbidden:
        return [], []
    if require_anchor and anchor not in matched:
        return matched, []
    return matched, actions


def _search_documents(ingredients):
    terms = list(dict.fromkeys([*ingredients]))[:8]
    if not terms:
        return []
    ingredient_clause = " OR ".join(f'"{term}"' for term in terms)
    action_terms = ("cook", "cooking", "chop", "cut", "prepare", "bake",
                    "roast", "fry", "boil", "mix", "slice", "peel", "stir")
    action_clause = " OR ".join(f'"{term}"' for term in action_terms)
    # Search only items whose indexed license URL is compatible with remixing.
    # Metadata is still fetched and revalidated below before any download.
    allowed_license_urls = (
        "http://creativecommons.org/licenses/by/4.0/",
        "https://creativecommons.org/licenses/by/4.0/",
        "http://creativecommons.org/publicdomain/zero/1.0/",
        "https://creativecommons.org/publicdomain/zero/1.0/",
        "http://creativecommons.org/publicdomain/mark/1.0/",
        "https://creativecommons.org/publicdomain/mark/1.0/",
    )
    license_clause = " OR ".join(f'licenseurl:"{url}"' for url in allowed_license_urls)
    params = {
        "q": f"mediatype:movies AND ({ingredient_clause}) AND ({action_clause}) AND ({license_clause})",
        "fl[]": ["identifier", "title", "description", "licenseurl"],
        "rows": 100,
        "page": 1,
        "output": "json",
        "sort[]": "downloads desc",
    }
    response = SESSION.get(SEARCH_API, params=params, timeout=(20, 60))
    response.raise_for_status()
    data = response.json()
    return data.get("response", {}).get("docs", [])


def _item_metadata(identifier):
    response = SESSION.get(METADATA_API + quote(str(identifier), safe=""), timeout=(20, 60))
    response.raise_for_status()
    return response.json()


def _video_files(files):
    allowed = (".mp4", ".webm", ".ogv", ".mov", ".m4v")
    found = []
    for item in files or []:
        name = str(item.get("name", ""))
        fmt = str(item.get("format", "")).lower()
        if not name.lower().endswith(allowed):
            continue
        if item.get("source") not in (None, "original"):
            continue
        try:
            size = int(item.get("size", 0))
        except (TypeError, ValueError):
            continue
        if size <= 100_000 or size > 80_000_000:
            continue
        if fmt and not any(word in fmt for word in ("mpeg4", "matroska", "ogg video", "quicktime", "webm")):
            continue
        found.append(item)
    return found


def find_internet_archive_food_videos(
    recipe, directory, ingredients, anchor, limit=3, used_actions=None,
    require_anchor=True, has_baked_in_text=None,
):
    """Return (local video paths, credits) or raise if two usable shots are unavailable."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    used_actions = set(used_actions or ())
    try:
        docs = _search_documents(ingredients)
    except Exception as exc:
        raise RuntimeError(f"Internet Archive search failed: {type(exc).__name__}: {exc}") from exc

    print(f"INTERNET_ARCHIVE_SEARCH_DONE candidates={len(docs)}", flush=True)
    ranked = []
    seen = set()
    for doc in docs:
        identifier = str(doc.get("identifier", ""))
        if not identifier or identifier in seen:
            continue
        seen.add(identifier)
        title = str(doc.get("title", ""))
        description = str(doc.get("description", ""))
        # Supporting ingredients can supply authentic prep shots too. The
        # defining title ingredient is required on at least one approved clip,
        # not on every supporting shot.
        matched, actions = _candidate_match(title, description, ingredients, anchor, False)
        if not _recipe_footage_compatible(title,description,recipe.get("title",""),ingredients):
            continue
        if not matched or not actions:
            continue
        anchor_bonus = 100 if anchor in matched else 0
        ranked.append((anchor_bonus + len(matched) * 10 + len(actions) * 2, doc, matched, actions))
    ranked.sort(key=lambda row: row[0], reverse=True)
    print(f"IA_RELEVANT_COOKING_CANDIDATES={len(ranked)} anchor={anchor!r}", flush=True)

    clips, credits = [], []
    anchor_seen = False
    for _, doc, matched, actions in ranked[:12]:
        if len(clips) >= limit:
            break
        identifier = str(doc["identifier"])
        try:
            metadata = _item_metadata(identifier)
            meta = metadata.get("metadata", {})
            license_url = str(meta.get("licenseurl", doc.get("licenseurl", "")))
            code = license_code(license_url)
            if code not in {"cc0", "pdm", "by"}:
                print(f"IA_REJECT_LICENSE id={identifier} license={license_url!r}", flush=True)
                continue
            # Recheck the actual item metadata, not only the search-index snippet.
            actual_title = str(meta.get("title", doc.get("title", "")))
            actual_description = str(meta.get("description", doc.get("description", "")))
            actual_matched, actual_actions = _candidate_match(
                actual_title, actual_description, ingredients, anchor, False
            )
            if not _recipe_footage_compatible(actual_title,actual_description,recipe.get("title",""),ingredients):
                print(f"IA_REJECT_INCOMPATIBLE_DISH id={identifier}", flush=True)
                continue
            if not actual_matched or not actual_actions:
                continue
            if not anchor_seen and anchor not in actual_matched:
                print(f"IA_SKIP_UNTIL_ANCHOR id={identifier} matched={actual_matched}", flush=True)
                continue
            fresh_actions = sorted(set(actual_actions) - used_actions)
            if not fresh_actions:
                continue
            files = _video_files(metadata.get("files", []))
            if not files:
                continue
            # Prefer MP4 originals with a larger file size, while keeping the
            # download cap strict. IA item metadata provides the exact filename.
            files.sort(key=lambda f: (f["name"].lower().endswith(".mp4"), int(f.get("size", 0))), reverse=True)
            selected = files[0]
            filename = str(selected["name"])
            url = DOWNLOAD_API + quote(identifier, safe="") + "/" + quote(filename, safe="/")
            response = SESSION.get(url, stream=True, timeout=(20, 90))
            response.raise_for_status()
            path = directory / f"internet-archive-{len(clips) + 1:02d}{Path(filename).suffix.lower()}"
            total = 0
            with path.open("wb") as output:
                for chunk in response.iter_content(1024 * 1024):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > 80_000_000:
                        raise ValueError("download exceeds 80 MB")
                    output.write(chunk)
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                capture_output=True, text=True,
            )
            seconds = float(probe.stdout.strip() or 0) if probe.returncode == 0 else 0
            if seconds < 2:
                path.unlink(missing_ok=True)
                continue
            if has_baked_in_text and has_baked_in_text(path):
                print(f"IA_REJECT_TEXT_OR_BRANDING id={identifier}", flush=True)
                path.unlink(missing_ok=True)
                continue
            creator = html.unescape(str(meta.get("creator", "Unknown author")))
            page_url = f"https://archive.org/details/{identifier}"
            credits.append({
                "source": "Internet Archive", "title": actual_title,
                "artist": creator[:240], "license": code.upper(),
                "license_code": code, "license_url": license_url,
                "url": page_url, "download_url": url, "duration": seconds,
                "mime": str(selected.get("format", "video")),
                "matched_recipe_ingredients": actual_matched,
                "matched_preparation_actions": fresh_actions,
            })
            clips.append(path)
            anchor_seen = anchor_seen or anchor in actual_matched
            used_actions.update(fresh_actions)
            print(
                f"IA_VIDEO_APPROVED id={identifier} title={actual_title!r} "
                f"license={code} ingredients={actual_matched} actions={fresh_actions} "
                f"duration={seconds:.1f}s",
                flush=True,
            )
            time.sleep(0.25)
        except Exception as exc:
            print(f"IA_VIDEO_REJECTED id={identifier}: {type(exc).__name__}: {exc}", flush=True)

    if len(clips) < min(limit, 2) or not anchor_seen:
        raise RuntimeError(
            f"Internet Archive supplied only {len(clips)} verified licensed cooking clips "
            f"for anchor={anchor!r}; refusing unrelated footage."
        )
    return clips, credits
