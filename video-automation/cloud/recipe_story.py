"""Vídeo da receita "completa" com material gratuito e licenciado.

Os bancos gratuitos quase nunca têm um vídeo do prato inteiro sendo feito, e a busca principal
traz só o ingrediente que define a receita (ex.: só ovo numa salada de ovos). Aqui completamos a
história com o que existe de graça, sem nunca mostrar outro prato:

1. outros ingredientes da receita sendo preparados (vídeo do Pixabay; sem vídeo, foto do Pixabay);
2. o prato pronto no fim (foto do Pixabay; sem ela, foto em domínio público/CC0 do Openverse).

Cada cena passa pelo mesmo filtro da busca principal (`pixabay_clips.matches_recipe`): precisa ter o
ingrediente, contexto de comida e nenhum ingrediente ou prato que a receita não tem.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import requests

from pixabay_clips import (
    IMAGE_API, LICENSE, LICENSE_URL, VIDEO_API, _anchor_variants, _download, _key, _search, _tags,
    clip_score, foreign_ingredients, matches_recipe, photo_to_clip, recipe_dishes,
)

OPENVERSE_API = "https://api.openverse.org/v1/images/"
OPENVERSE_LICENSES = "cc0,pdm"  # domínio público: sem exigência de crédito
MAX_EXTRA_INGREDIENTS = 2
REJECTS: list[str] = []  # motivos de recusa do prato pronto (aparecem no log)


def _norm_url(url) -> str:
    return str(url or "").split("?", 1)[0].rstrip("/").lower()


def _video_file(hit: dict):
    files = hit.get("videos") or {}
    return next((files[s] for s in ("large", "medium", "small")
                 if (files.get(s) or {}).get("url")
                 and max(int(files[s].get("width") or 0), int(files[s].get("height") or 0)) >= 1280), None)


def known_foods() -> set[str]:
    """Vocabulário de ingredientes em inglês (palavras em português sem tradução ficam de fora)."""
    from pixabay_clips import FOREIGN_INGREDIENTS
    from video_clips import COMPOUNDS, PT_EN, compound_term
    words = set(FOREIGN_INGREDIENTS) | {compound_term(v) for v in COMPOUNDS.values()}
    for value in PT_EN.values():
        words.update(value.split())
    return words - {"salad", "soup", "juice", "broth", "tea", "bag", "porridge", "pancake", "omelette", "burger",
                    "quiche", "lemonade", "curry", "bread", "pasta", "hummus"}


def dish_of(recipe: dict, dish_kind: str, anchor: str) -> str:
    """Tipo de prato em inglês (ex.: 'salad'), mesmo quando a âncora também é palavra do título."""
    from pixabay_clips import OTHER_DISHES
    try:
        from video_clips import dish_focus_terms
        terms = dish_focus_terms(recipe)
    except Exception:  # noqa: BLE001
        terms = []
    for term in ([dish_kind] if dish_kind else []) + list(terms):
        for word in str(term).split():
            if word in OTHER_DISHES and word not in _anchor_variants(anchor):
                return word
    return ""


def extra_ingredients(tokens: list[str], anchor: str, limit: int = MAX_EXTRA_INGREDIENTS) -> list[str]:
    """Outros ingredientes da receita (na ordem da lista), sem repetir o principal."""
    skip = _anchor_variants(anchor)
    foods = known_foods()
    picked = []
    for token in tokens:
        if token not in foods or token in skip or any(token in _anchor_variants(p) for p in picked):
            continue
        picked.append(token)
        if len(picked) == limit:
            break
    return picked


def _ingredient_video(session, key, token, tokens, allowed, used, directory, vertical):
    best = None
    for query in (f"{token} cutting", f"{token} preparing", token):
        for hit in _search(session, VIDEO_API, key, {"q": query, "per_page": 20, "video_type": "film"}):
            chosen = _video_file(hit)
            if not chosen or float(hit.get("duration") or 0) < 3 or _norm_url(hit.get("pageURL")) in used \
                    or not matches_recipe(hit, token, allowed, tokens):
                continue
            score = clip_score(hit, chosen, vertical, tokens)
            if not best or score > best[0]:
                best = (score, query, hit, chosen)
        if best:
            break
        time.sleep(0.2)
    if not best:
        return None
    _, query, hit, chosen = best
    path = directory / f"pixabay-{hit['id']}.mp4"
    _download(session, chosen["url"], path)
    return path, {
        "source": "Pixabay", "title": f"Pixabay video: {hit.get('tags', '')}",
        "artist": hit.get("user", "Pixabay contributor"), "license": LICENSE, "license_code": "pixabay",
        "license_url": LICENSE_URL, "url": hit.get("pageURL") or f"https://pixabay.com/videos/id-{hit['id']}/",
        "mime": "video/mp4", "search_query": query, "matched_recipe_ingredients": [token], "story_role": "ingredient",
    }


def _pixabay_photo(session, key, query, must, tokens, allowed, used, directory, index, role, extra_check=None):
    for hit in _search(session, IMAGE_API, key, {"q": query, "per_page": 30, "image_type": "photo",
                                                 "category": "food", "min_width": 1600}):
        if _norm_url(hit.get("pageURL")) in used:
            continue
        if not matches_recipe(hit, must, allowed, tokens) or (extra_check and not extra_check(_tags(hit))):
            if role == "finished_dish" and len(REJECTS) < 6:
                REJECTS.append(f"{hit.get('id')}: fora={sorted(foreign_ingredients(hit, set(tokens) | {must}))} "
                               f"tags={str(hit.get('tags', ''))[:90]!r}")
            continue
        photo = directory / f"pixabay-photo-{hit['id']}.jpg"
        _download(session, hit.get("largeImageURL") or hit.get("webformatURL"), photo, max_bytes=40_000_000)
        clip = photo_to_clip(photo, directory / f"pixabay-photo-{hit['id']}.mp4", 8.0, index)
        return clip, {
            "source": "Pixabay", "title": f"Pixabay photo: {hit.get('tags', '')}",
            "artist": hit.get("user", "Pixabay contributor"), "license": LICENSE, "license_code": "pixabay",
            "license_url": LICENSE_URL, "url": hit.get("pageURL") or f"https://pixabay.com/photos/id-{hit['id']}/",
            "mime": "image/jpeg", "kind": "photo_ken_burns", "search_query": query,
            "matched_recipe_ingredients": [must], "story_role": role,
        }
    return None


def openverse_tags(item: dict) -> set[str]:
    text = " ".join([str(item.get("title", ""))] + [str(t.get("name", "")) for t in item.get("tags") or []])
    return _tags({"tags": text.lower().replace(" ", ",")})


def _openverse_dish(session, query, anchor, dish, tokens, allowed, used, directory, index):
    resp = session.get(OPENVERSE_API, params={"q": query, "license": OPENVERSE_LICENSES, "page_size": 20,
                                              "mature": "false", "category": "photograph",
                                              "excluded_source": "rawpixel"}, timeout=30)
    resp.raise_for_status()
    for item in resp.json().get("results") or []:
        tags = openverse_tags(item)
        fake = {"tags": ",".join(sorted(tags))}
        if _norm_url(item.get("foreign_landing_url")) in used or not matches_recipe(fake, anchor, allowed, tokens) \
                or dish not in tags or int(item.get("width") or 0) < 1200:
            continue
        photo = directory / f"openverse-{item['id']}.jpg"
        _download(session, item["url"], photo, max_bytes=40_000_000)
        clip = photo_to_clip(photo, directory / f"openverse-{item['id']}.mp4", 8.0, index)
        return clip, {
            "source": f"Openverse ({item.get('source', '')})", "title": f"Openverse photo: {item.get('title', '')} served dish",
            "artist": item.get("creator") or "unknown", "license": f"{str(item.get('license', '')).upper()} (domínio público)",
            "license_code": str(item.get("license", "")), "license_url": item.get("license_url") or "",
            "url": item.get("foreign_landing_url") or item.get("url"), "mime": "image/jpeg",
            "kind": "photo_ken_burns", "search_query": query, "matched_recipe_ingredients": [anchor],
            "story_role": "finished_dish",
        }
    return None


def dish_queries(anchor: str, dish_kind: str) -> list[str]:
    """'eggs' + 'salad' → ['egg salad', 'eggs salad', 'salad eggs']."""
    singular = sorted(_anchor_variants(anchor), key=len)[0]
    return list(dict.fromkeys([f"{singular} {dish_kind}", f"{anchor} {dish_kind}", f"{dish_kind} {anchor}"]))


def recipe_story_extras(recipe, directory, tokens, anchor, dish_kind, existing_credits, exclude=None,
                        vertical=False, session=None):
    """(clipes de outros ingredientes, clipe do prato pronto ou None, créditos) para completar o vídeo."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    session = session or requests.Session()
    allowed = recipe_dishes(recipe)
    used = {_norm_url(u) for u in (exclude or set())} | {_norm_url(c.get("url")) for c in existing_credits}
    clips, credits = [], []
    video_key, image_key = _key("video"), _key("image")

    for token in extra_ingredients(tokens, anchor):
        found = None
        try:
            if video_key:
                found = _ingredient_video(session, video_key, token, tokens, allowed, used, directory, vertical)
            if not found and image_key:
                found = _pixabay_photo(session, image_key, f"{token} food", token, tokens, allowed, used,
                                       directory, len(clips), "ingredient")
        except Exception as exc:  # noqa: BLE001
            print(f"RECIPE_STORY_INGREDIENT_SKIPPED {token}: {type(exc).__name__}: {exc}", flush=True)
        if not found:
            print(f"RECIPE_STORY_INGREDIENT_NOT_FOUND {token}", flush=True)
        if found:
            clips.append(found[0])
            credits.append(found[1])
            used.add(_norm_url(found[1]["url"]))
            print(f"RECIPE_STORY_INGREDIENT_APPROVED {token}: {found[1]['url']}", flush=True)

    dish_clip = None
    found = None
    dish_kind = dish_of(recipe, dish_kind, anchor)
    if dish_kind:
        has_dish = lambda tags: dish_kind in tags  # noqa: E731
        REJECTS.clear()
        for query in dish_queries(anchor, dish_kind):
            try:
                if image_key:
                    found = _pixabay_photo(session, image_key, query, anchor, tokens, allowed, used, directory, 2,
                                           "finished_dish", has_dish)
                # Openverse desligado por padrão (19/12/2026): o domínio público trazia gravuras e fotos
                # antigas (rawpixel) com cara de oficina/serralheria no fim do Reels.
                if not found and os.getenv("VIVALEVE_OPENVERSE_DISH", "").lower() == "true":
                    found = _openverse_dish(session, query, anchor, dish_kind, tokens, allowed, used, directory, 2)
            except Exception as exc:  # noqa: BLE001
                print(f"RECIPE_STORY_DISH_SKIPPED {query!r}: {type(exc).__name__}: {exc}", flush=True)
            if found:
                break
        if not found:
            print(f"RECIPE_STORY_DISH_NOT_FOUND {anchor} {dish_kind}: {' | '.join(REJECTS) or 'nenhum resultado'}",
                  flush=True)
        if found:
            dish_clip = found[0]
            found[1]["title"] += " (prato pronto, served dish)"
            credits.append(found[1])
            print(f"RECIPE_STORY_DISH_APPROVED {query!r}: {found[1]['source']} {found[1]['url']}", flush=True)
    return clips, dish_clip, credits


def assemble(clips, credits, extra_clips, dish_clip, extra_credits):
    """Ordem: preparo (principal + outros ingredientes intercalados) → prato pronto por último."""
    dish_credit = extra_credits[-1] if dish_clip is not None else None
    ingredient_credits = extra_credits[:-1] if dish_clip is not None else extra_credits
    out_clips, out_credits = [], []
    pairs = list(zip(clips, credits))
    extras = list(zip(extra_clips, ingredient_credits))
    while pairs or extras:
        if pairs:
            c, k = pairs.pop(0); out_clips.append(c); out_credits.append(k)  # noqa: E702
        if extras:
            c, k = extras.pop(0); out_clips.append(c); out_credits.append(k)  # noqa: E702
    if dish_clip is not None:
        out_clips.append(dish_clip)
        out_credits.append(dish_credit)
    return out_clips, out_credits


__all__ = ["recipe_story_extras", "assemble", "extra_ingredients", "openverse_tags", "foreign_ingredients"]
