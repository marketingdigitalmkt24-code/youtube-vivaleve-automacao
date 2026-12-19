"""Pixabay provider for VivaLeve (videos and photos).

Keys (GitHub Actions secrets; Pixabay usually gives ONE key that works for both):
  PIXABAY_VIDEO_API_KEY  – video search (falls back to PIXABAY_API_KEY)
  PIXABAY_IMAGE_API_KEY  – photo search (falls back to PIXABAY_API_KEY)

Rules kept from the other providers:
  * only results whose Pixabay tags contain the recipe's defining ingredient
    (``primary_anchor``) are accepted – never a photo/clip of another dish;
  * every video still passes the OCR/branding gate (``has_baked_in_text``);
  * media are downloaded for the render (no hotlinking) and credited with the
    Pixabay page URL and the Pixabay Content License.
The API key is sent as a query parameter, so request URLs are never logged.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path

import requests

VIDEO_API = "https://pixabay.com/api/videos/"
IMAGE_API = "https://pixabay.com/api/"
LICENSE = "Pixabay Content License"
LICENSE_URL = "https://pixabay.com/service/license-summary/"
ACTIONS = ("cutting", "chopping", "cooking", "preparing", "slicing", "frying", "baking", "mixing",
           "pouring", "blending", "blender", "stirring", "hands", "kitchen", "chef", "plating", "serving",
           "grilling", "juicing", "squeezing", "whisking", "pan", "making", "recipe")
# Tags de cena parada (textura/paisagem): rendem pouco em Reels/Shorts.
STATIC = ("texture", "background", "pattern", "closeup", "macro", "market", "tree", "field", "farm",
          "plantation", "harvest", "wallpaper", "isolated")


def clip_score(hit: dict, chosen: dict, vertical: bool = False, recipe_tokens=None) -> float:
    """Prioriza ação (mãos, despejar, mexer), mais ingredientes da receita na cena e, no Short,
    vídeo gravado em pé; pune cena parada."""
    tags = _tags(hit)
    score = 3 * sum(a in tags for a in ACTIONS) - 2 * sum(s in tags for s in STATIC)
    score += 4 * len(tags & recipe_ingredient_words(recipe_tokens))
    width, height = int(chosen.get("width") or 0), int(chosen.get("height") or 0)
    if vertical and height > width:
        score += 4
    return score
HEADERS = {"User-Agent": "VivaLeveRecipeVideo/1.0"}


def _key(kind: str) -> str:
    specific = "PIXABAY_VIDEO_API_KEY" if kind == "video" else "PIXABAY_IMAGE_API_KEY"
    return (os.environ.get(specific) or os.environ.get("PIXABAY_API_KEY") or "").strip()


def _tags(hit: dict) -> set[str]:
    words = set()
    for tag in str(hit.get("tags", "")).lower().split(","):
        tag = tag.strip()
        if tag:
            words.add(tag)
            words.update(re.findall(r"[a-z]+", tag))
    return words


def _anchor_variants(anchor: str) -> set[str]:
    anchor = anchor.lower()
    variants = {anchor}
    if anchor.endswith("ies"):
        variants.add(anchor[:-3] + "y")
    elif anchor.endswith("s"):
        variants.add(anchor[:-1])
    elif anchor.endswith("y"):
        variants.add(anchor[:-1] + "ies")
    else:
        variants.add(anchor + "s")
    if anchor.endswith("o"):
        variants.add(anchor + "es")  # potato → potatoes
    if " " in anchor:  # "sweet potato" também aparece como "sweet-potato"/"sweetpotato"
        variants |= {v.replace(" ", "-") for v in variants} | {v.replace(" ", "") for v in variants}
    return variants


# Contexto obrigatório de comida/cozinha: uma etiqueta "papaya" sozinha pode ser um pássaro
# comendo mamão no pé. Etiquetas de animal/natureza recusam o resultado na hora.
FOOD_CONTEXT = {
    "food", "foods", "cooking", "cook", "cooked", "kitchen", "recipe", "meal", "dish", "plate", "bowl",
    "breakfast", "lunch", "dinner", "dessert", "snack", "cutting", "chopping", "chopped", "slicing", "sliced",
    "knife", "preparing", "preparation", "chef", "baking", "bake", "baked", "fry", "frying", "fried", "grill",
    "grilled", "roasted", "juice", "smoothie", "drink", "glass", "salad", "soup", "cuisine", "gastronomy",
    "delicious", "tasty", "dining", "table", "cutting board", "homemade", "vegetarian", "vegan", "pan", "pot",
    "tea", "coffee", "beverage", "ingredient", "ingredients", "spice", "spices", "porridge", "oatmeal",
}
MIN_PHOTO_LIKES = 15

REJECT_CONTEXT = {
    "bird", "birds", "animal", "animals", "wildlife", "parrot", "toucan", "monkey", "squirrel", "insect",
    "insects", "bee", "butterfly", "ant", "fly", "dog", "cat", "horse", "cow", "goat", "pig", "rooster", "hen",
    "duck", "nature", "tree", "trees", "forest", "jungle", "plantation", "farm", "farming", "field", "garden",
    "orchard", "harvest", "agriculture", "market", "landscape", "sky", "rain", "zoo", "wild", "beak", "feather",
    "feathers", "hummingbird", "pet", "pets",
    # objetos (ex.: foto "key brass bowl" que entrou num bowl mexicano)
    "key", "keys", "brass", "lock", "coin", "coins",
    "dumbbell", "dumbbells", "gym", "workout", "weights", "barbell", "kettlebell",
    # brinde/festa/bebida alcoólica: "toast" (torrada) também é "brinde" em inglês
    "alcohol", "alcoholic", "champagne", "cheers", "celebration", "celebrate", "party", "bar", "pub", "wedding",
    "bubbles", "cocktail", "liquor", "whiskey", "whisky", "vodka", "gin", "prosecco", "wine", "beer", "toasting",
    "anniversary", "nightlife",
    # oficina/serralheria/gravura antiga (19/12/2026: foto com cara de serralheria no fim de um Reels)
    "tool", "tools", "metal", "steel", "welding", "welder", "workshop", "hardware", "industrial", "industry",
    "machine", "machinery", "construction", "rust", "rusty", "screw", "screws", "nail", "nails", "wire",
    "factory", "engraving", "illustration", "drawing", "sketch", "painting", "vintage", "retro", "clipart",
    "harvesting", "crops", "crop", "warehouse", "sack", "sacks",
}
# Palavras com dois sentidos: a cena só vale com uma etiqueta do sentido culinário.
AMBIGUOUS_ANCHORS = {
    "toast": {"bread", "toasted", "slice", "slices", "sandwich", "breakfast", "butter", "avocado", "bruschetta",
              "crostini", "jam", "snack", "wholemeal", "rye"},
    "date": {"dates", "dried", "fruit", "fruits", "palm"},
    "jam": {"jar", "fruit", "bread", "spread", "strawberry", "breakfast"},
}


# Pratos prontos: só valem se forem o prato da receita (ex.: "papaya salad" ≠ fruta assada).
OTHER_DISHES = {
    "salad", "soup", "pizza", "burger", "hamburger", "sandwich", "cake", "pie", "curry", "sushi", "pasta",
    "spaghetti", "noodles", "noodle", "taco", "tacos", "burrito", "somtam", "smoothie", "juice", "icecream",
    "pancake", "pancakes", "bread", "stew", "omelette", "omelet", "risotto", "lasagna", "pudding", "cookie",
    "cookies", "muffin", "donut", "dessert", "cocktail", "wine", "beer", "steak", "barbecue", "bbq", "kebab",
    "skewer", "dumpling", "dumplings", "ramen", "fries", "french fry", "french fries", "chips", "crisps",
    "fast food", "fastfood", "nuggets", "porridge", "oatmeal", "granola", "yogurt", "milkshake",
    "lemonade", "tea", "coffee", "sauce", "jam", "chutney", "thai", "mexican", "indian", "chinese", "japanese",
}


# Ingredientes que "mudam o prato": se aparecem nas etiquetas e não estão na receita, a cena é de outra
# comida (ex.: ovo frito com presunto numa salada de ovos; cereal com chocolate num mingau de aveia).
FOREIGN_INGREDIENTS = {
    "ham", "bacon", "sausage", "sausages", "salami", "pepperoni", "meat", "beef", "pork", "chicken", "turkey",
    "steak", "fish", "salmon", "tuna", "shrimp", "prawn", "seafood", "sardine", "chocolate", "cocoa", "cornflake",
    "cornflakes", "candy", "caramel", "cream", "whipped", "cheese", "mozzarella", "parmesan", "butter",
    "strawberry", "strawberries", "raspberry", "blueberry", "blueberries", "orange", "lemon", "lime", "apple",
    "banana", "pineapple", "mango", "watermelon", "grape", "grapes", "kiwi", "papaya", "avocado", "coconut",
    "tomato", "tomatoes", "potato", "potatoes", "carrot", "carrots", "broccoli", "mushroom", "mushrooms",
    "onion", "garlic", "rice", "beans", "corn", "cucumber", "spinach", "kale", "lettuce",
    "raisin", "raisins", "nuts", "peanut", "almond", "almonds", "walnut", "honey", "sugar", "ketchup",
    "mayonnaise", "egg", "eggs", "milk", "yogurt", "oat", "oats", "cereal", "muesli", "granola", "ginger",
    "mint", "cinnamon", "beet", "beetroot", "pumpkin", "zucchini", "eggplant", "cabbage", "celery", "chia",
}
# Mesmo ingrediente com outro nome nas etiquetas.
SYNONYMS = {"cocoa": {"chocolate", "cacao"}, "cacao": {"chocolate", "cocoa"}, "oats": {"oat", "oatmeal", "oat-flake", "cereal", "porridge"},
            "oat": {"oats", "oatmeal", "cereal", "porridge"}, "lime": {"lemon"}, "lemon": {"lime"}, "yogurt": {"yoghurt"},
            "beet": {"beetroot"}, "beetroot": {"beet"}}


def recipe_ingredient_words(tokens) -> set[str]:
    words = set()
    for token in tokens or ():
        token = str(token).lower()
        words |= _anchor_variants(token) | SYNONYMS.get(token, set())
        for part in token.split()[1:] if " " in token else ():  # "sweet potato" leva "potato"
            words |= _anchor_variants(part)
    return words


def foreign_ingredients(hit: dict, recipe_tokens) -> set[str]:
    """Ingredientes da cena que não estão na receita (vazio = a cena só mostra o que a receita leva)."""
    if not recipe_tokens:
        return set()
    return (_tags(hit) & FOREIGN_INGREDIENTS) - recipe_ingredient_words(recipe_tokens)


def matches_recipe(hit: dict, primary_anchor: str, allowed_dishes: set[str] | None = None,
                   recipe_tokens=None) -> bool:
    """Ingrediente principal + contexto de comida; sem animal/natureza, sem outro prato pronto e
    sem ingrediente que a receita não leva."""
    tags = _tags(hit)
    if not tags & _anchor_variants(primary_anchor):
        return False
    if tags & REJECT_CONTEXT:
        return False
    sense = AMBIGUOUS_ANCHORS.get(primary_anchor.lower()) or AMBIGUOUS_ANCHORS.get(primary_anchor.lower().rstrip("s"))
    if sense and not tags & sense:
        return False
    allowed = set(allowed_dishes or set())
    if (tags & OTHER_DISHES) - allowed - _anchor_variants(primary_anchor):
        return False
    if recipe_tokens and foreign_ingredients(hit, set(recipe_tokens) | {primary_anchor}) - allowed:
        return False
    return bool(tags & FOOD_CONTEXT)


def recipe_dishes(recipe: dict) -> set[str]:
    """Pratos que a própria receita é (ex.: suco, panqueca), em inglês, para o filtro acima."""
    try:
        from video_clips import dish_focus_terms
        terms = set(dish_focus_terms(recipe))
    except Exception:
        terms = set()
    words = set()
    for term in terms:
        words.update(term.split())
    extra = {"juice": {"smoothie", "drink"}, "smoothie": {"juice", "drink"}, "pancake": {"pancakes"},
             "porridge": {"oatmeal"}, "oats": {"oatmeal", "porridge"}, "tea": {"drink"}, "ice": {"icecream", "dessert"},
             "toast": {"bread"}, "cake": {"dessert"}, "pudding": {"dessert"}, "mousse": {"dessert"}, "soup": {"stew"}}
    for word in list(words):
        words |= extra.get(word, set())
    return words


RATE_LIMIT_WAITS = (20, 45)  # segundos entre novas tentativas quando o Pixabay responde 429


def _search(session, url, key, params):
    for wait in RATE_LIMIT_WAITS + (None,):
        response = session.get(url, params={"key": key, "safesearch": "true", **params},
                               headers=HEADERS, timeout=(20, 60))
        if response.status_code != 429 or wait is None:
            break
        print(f"PIXABAY_RATE_LIMIT: aguardando {wait}s", flush=True)
        time.sleep(wait)
    if response.status_code == 429:
        raise RuntimeError("Pixabay rate limit reached")
    if response.status_code in (400, 401, 403):
        raise RuntimeError(f"Pixabay refused the request (HTTP {response.status_code}); check the API key")
    response.raise_for_status()
    return response.json().get("hits", [])


def _download(session, url, path: Path, max_bytes=100_000_000) -> Path:
    for wait in RATE_LIMIT_WAITS:
        try:
            status = session.head(url, headers=HEADERS, timeout=(20, 60), allow_redirects=True).status_code
        except Exception:  # noqa: BLE001  (sessões de teste/servidores sem HEAD)
            break
        if status != 429:
            break
        print(f"PIXABAY_RATE_LIMIT: download aguardando {wait}s", flush=True)
        time.sleep(wait)
    with session.get(url, stream=True, headers=HEADERS, timeout=(20, 120)) as response:
        response.raise_for_status()
        total = 0
        with path.open("wb") as out:
            for chunk in response.iter_content(1024 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError("Pixabay file too large")
                out.write(chunk)
    return path


def _queries(primary_anchor, ingredient_tokens, dish_hint=""):
    lead = [f"{primary_anchor} {dish_hint}".strip()] if dish_hint else []
    queries = lead + [f"{primary_anchor} {a}" for a in ("cooking", "cutting", "preparing", "pouring")] + [primary_anchor]
    for token in ingredient_tokens:
        if token != primary_anchor and len(queries) < 9:
            queries.append(f"{primary_anchor} {token}")
    return list(dict.fromkeys(queries))


def find_pixabay_food_videos(recipe, directory, ingredient_tokens, primary_anchor,
                             limit=3, has_baked_in_text=None, session=None, dish_hint="", exclude=None):
    key = _key("video")
    if not key:
        raise RuntimeError("PIXABAY_VIDEO_API_KEY/PIXABAY_API_KEY is not configured in GitHub Actions secrets")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    session = session or requests.Session()
    allowed = recipe_dishes(recipe)
    used = {str(u).split("?", 1)[0].rstrip("/").lower() for u in (exclude or set())}
    seen, candidates = set(), []
    for query in _queries(primary_anchor, ingredient_tokens, dish_hint):
        for hit in _search(session, VIDEO_API, key, {"q": query, "per_page": 20, "video_type": "film"}):
            if hit.get("id") in seen or not matches_recipe(hit, primary_anchor, allowed, ingredient_tokens) \
                    or str(hit.get("pageURL", "")).split("?", 1)[0].rstrip("/").lower() in used:
                continue
            seen.add(hit.get("id"))
            files = hit.get("videos") or {}
            chosen = next((files[s] for s in ("large", "medium", "small")
                           if (files.get(s) or {}).get("url")
                           and max(int(files[s].get("width") or 0), int(files[s].get("height") or 0)) >= 1280), None)
            if chosen and float(hit.get("duration") or 0) >= 3:
                vertical = os.getenv("VIVALEVE_TARGET_VERTICAL", "").lower() == "true"
                candidates.append((clip_score(hit, chosen, vertical), query, hit, chosen))
        if len(candidates) >= limit * 4:
            break
        time.sleep(0.2)
    candidates.sort(key=lambda c: c[0], reverse=True)

    clips, credits = [], []
    for _, query, hit, chosen in candidates:
        if len(clips) >= limit:
            break
        clip_id = str(hit["id"])
        path = directory / f"pixabay-{clip_id}.mp4"
        try:
            _download(session, chosen["url"], path)
            probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                    "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                                   capture_output=True, text=True)
            seconds = float(probe.stdout.strip() or 0) if probe.returncode == 0 else 0
            if seconds < 2:
                raise ValueError("clip too short or unreadable")
            if has_baked_in_text and has_baked_in_text(path):
                raise ValueError("text or branding burned into the clip")
            credits.append({
                "source": "Pixabay", "title": f"Pixabay video: {hit.get('tags', '')}",
                "artist": hit.get("user", "Pixabay contributor"), "license": LICENSE,
                "license_code": "pixabay", "license_url": LICENSE_URL,
                "url": hit.get("pageURL") or f"https://pixabay.com/videos/id-{clip_id}/",
                "duration": seconds, "mime": "video/mp4", "search_query": query,
                "matched_recipe_ingredients": [primary_anchor],
                "matched_preparation_actions": sorted(set(ACTIONS) & _tags(hit)),
            })
            clips.append(path)
            print(f"PIXABAY_VIDEO_APPROVED id={clip_id} query={query!r} duration={seconds:.1f}s "
                  f"tags={hit.get('tags', '')!r}", flush=True)
        except Exception as exc:
            path.unlink(missing_ok=True)
            print(f"PIXABAY_VIDEO_REJECTED id={clip_id}: {type(exc).__name__}: {exc}", flush=True)
    if len(clips) == 1:
        # Conservar apenas material já aprovado, para combinar com outra fonte.
        error = RuntimeError("Um clipe aprovado, falta uma segunda cena")
        error.approved_footage = (clips, credits)
        raise error
    if len(clips) < 2:
        raise RuntimeError(f"Pixabay returned only {len(clips)} approved clips for anchor={primary_anchor!r}")
    return clips, credits


def photo_to_clip(photo: Path, clip: Path, seconds: float, index: int) -> Path:
    """Slow Ken Burns zoom over a still photo (1920x1080, 30 fps)."""
    frames = int(seconds * 30)
    x = ["iw/2-(iw/zoom/2)", "0", "iw-iw/zoom"][index % 3]
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-i", str(photo),
        "-vf", "scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,"
               f"zoompan=z='min(zoom+0.0008,1.18)':x='{x}':y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps=30,format=yuv420p",
        "-t", f"{seconds:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(clip),
    ], check=True)
    return clip


def find_pixabay_food_photos(recipe, directory, ingredient_tokens, primary_anchor, dish_hint="",
                             limit=3, seconds=14.0, session=None, exclude=None):
    """Photos of the dish/ingredients turned into moving clips (used when no video exists)."""
    key = _key("image")
    if not key:
        raise RuntimeError("PIXABAY_IMAGE_API_KEY/PIXABAY_API_KEY is not configured in GitHub Actions secrets")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    session = session or requests.Session()
    allowed = recipe_dishes(recipe)
    used = {str(u).split("?", 1)[0].rstrip("/").lower() for u in (exclude or set())}
    seen, hits = set(), []
    for query in _queries(primary_anchor, ingredient_tokens, dish_hint):
        for hit in _search(session, IMAGE_API, key, {"q": query, "per_page": 20, "image_type": "photo",
                                                     "orientation": "horizontal", "category": "food",
                                                     "min_width": 1920}):
            if hit.get("id") in seen or not matches_recipe(hit, primary_anchor, allowed, ingredient_tokens) \
                    or str(hit.get("pageURL", "")).split("?", 1)[0].rstrip("/").lower() in used:
                continue
            seen.add(hit.get("id"))
            hits.append((query, hit))
        if len(hits) >= limit * 3:
            break
        time.sleep(0.2)
    hits.sort(key=lambda item: int(item[1].get("likes") or 0), reverse=True)
    # Qualidade: fotos pouco curtidas no Pixabay costumam ser amadoras/genéricas; só entram se faltar opção.
    liked = [h for h in hits if int(h[1].get("likes") or 0) >= MIN_PHOTO_LIKES]
    if len(liked) >= limit:
        hits = liked

    clips, credits = [], []
    for query, hit in hits:
        if len(clips) >= limit:
            break
        photo_id = str(hit["id"])
        url = hit.get("largeImageURL") or hit.get("webformatURL")
        photo = directory / f"pixabay-photo-{photo_id}.jpg"
        try:
            _download(session, url, photo, max_bytes=40_000_000)
            clip = photo_to_clip(photo, directory / f"pixabay-photo-{photo_id}.mp4", seconds, len(clips))
            credits.append({
                "source": "Pixabay", "title": f"Pixabay photo: {hit.get('tags', '')}",
                "artist": hit.get("user", "Pixabay contributor"), "license": LICENSE,
                "license_code": "pixabay", "license_url": LICENSE_URL,
                "url": hit.get("pageURL") or f"https://pixabay.com/photos/id-{photo_id}/",
                "mime": "image/jpeg", "kind": "photo_ken_burns", "search_query": query,
                "matched_recipe_ingredients": [primary_anchor],
            })
            clips.append(clip)
            print(f"PIXABAY_PHOTO_APPROVED id={photo_id} query={query!r} tags={hit.get('tags', '')!r}", flush=True)
        except Exception as exc:
            print(f"PIXABAY_PHOTO_REJECTED id={photo_id}: {type(exc).__name__}: {exc}", flush=True)
    if len(clips) < 2:
        raise RuntimeError(f"Pixabay returned only {len(clips)} approved photos for anchor={primary_anchor!r}")
    return clips, credits
