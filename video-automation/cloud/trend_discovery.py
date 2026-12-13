"""Find high-performing public recipe Shorts with the channel's read-only YouTube OAuth.

The module only reads public metadata. It never downloads or republishes other creators' videos.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import unicodedata

import requests

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
STOP = {"receita", "receitas", "facil", "faceis", "saudavel", "saudaveis", "viral",
        "como", "fazer", "com", "para", "uma", "the", "and", "with", "easy", "food",
        "recipe", "recipes", "shorts", "short", "delicioso", "deliciosa"}


def _norm(value):
    value = unicodedata.normalize("NFKD", str(value or "").lower())
    return "".join(c for c in value if not unicodedata.combining(c))


def _duration_seconds(value):
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", str(value or ""))
    return (int(match.group(1) or 0) * 3600 + int(match.group(2) or 0) * 60 +
            int(match.group(3) or 0)) if match else 99999


def _hook_type(title):
    text = _norm(title)
    patterns = [
        ("curiosity", r"segredo|truque|ningu[eé]m|surpreend|descobri|incr[ií]vel|genial"),
        ("social_proof", r"todo mundo|todos pedem|viral|mais famoso|sucesso"),
        ("challenge", r"testei|experimentei|desafio|ser[aá] que"),
        ("speed", r"em \d+ minutos|rapido|f[aá]cil|sem forno|sem frit"),
        ("transformation", r"antes e depois|olha o resultado|fica assim|crocante|cremos"),
    ]
    for label, pattern in patterns:
        if re.search(pattern, text):
            return label
    return "direct_recipe"


def _request(session, url, **kwargs):
    response = session.get(url, timeout=30, **kwargs)
    response.raise_for_status()
    return response.json()


BROAD_QUERIES = ["receitas faceis", "receitas saudaveis", "receita viral"]


LEARNINGS = Path(__file__).resolve().parents[1] / "seo" / "learnings-vivaleve.json"
SAVED_POOL_MAX_AGE_HOURS = 36


def saved_viral_references(recipe, ingredients, now=None, path=LEARNINGS):
    """Virais gravados pela revisão diária de SEO (seo-review.yml), sem gastar cota.

    Cada busca ao vivo custa ~200 unidades por vídeo; com 12–15 vídeos/dia isso esgotava a cota
    diária do YouTube antes dos últimos horários. A revisão de SEO já pesquisa os termos amplos
    uma vez por dia, então os vídeos reaproveitam essa lista enquanto ela tiver menos de 36 h.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        generated = datetime.fromisoformat(str(data["generated_at"]).replace("Z", "+00:00"))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    now = now or datetime.now(timezone.utc)
    if generated.tzinfo is None:
        generated = generated.replace(tzinfo=timezone.utc)
    if (now - generated) > timedelta(hours=SAVED_POOL_MAX_AGE_HOURS):
        return None
    references = []
    for ref in data.get("viral_references") or []:
        if not isinstance(ref, dict) or not ref.get("title"):
            continue
        title_terms = set(re.findall(r"[a-z]+", _norm(ref["title"])))
        row = dict(ref)
        row["matched_recipe_terms"] = sorted(term for term in set(ingredients) if term in title_terms)
        row.setdefault("hook_type", _hook_type(ref["title"]))
        row["source"] = "seo_review_daily_pool"
        references.append(row)
    return references or None


def discover_trending_shorts(recipe, max_results=12, all_broad=False, use_saved=True):
    """Return a cross-channel sample of proven Shorts, including outlier and velocity signals."""
    client_id = os.getenv("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.getenv("YOUTUBE_CLIENT_SECRET", "").strip()
    refresh = os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not all((client_id, client_secret, refresh)):
        print("TREND_DISCOVERY_SKIPPED: YouTube read-only OAuth secrets unavailable", flush=True)
        return []

    translations = {
        "lentilha": "lentil", "lentilhas": "lentils", "cenoura": "carrot", "cebola": "onion",
        "alho": "garlic", "tomate": "tomato", "frango": "chicken", "abobrinha": "zucchini",
        "batata": "potato", "arroz": "rice", "feijao": "beans", "peixe": "fish", "carne": "beef",
        "ovo": "egg", "ovos": "eggs", "brocolis": "broccoli", "espinafre": "spinach",
        "abobora": "pumpkin", "grao de bico": "chickpea", "queijo": "cheese",
        "macarrao": "pasta", "sopa": "soup", "salsao": "celery", "aipo": "celery",
    }
    ingredients = []
    for raw in recipe.get("ingredients", []):
        value = _norm(raw)
        for pt, en in sorted(translations.items(), key=lambda item: len(item[0]), reverse=True):
            value = re.sub(r"\b" + re.escape(pt) + r"\b", en, value)
        ingredients.extend(word for word in re.findall(r"[a-z]+", value)
                           if len(word) > 3 and word not in STOP)
    ingredients = list(dict.fromkeys(ingredients))
    recipe_title = str(recipe.get("title", ""))
    if use_saved and not all_broad:
        saved = saved_viral_references(recipe, ingredients)
        if saved:
            print(f"TREND_DISCOVERY_SAVED_POOL: {len(saved)} virais da revisão de SEO do dia "
                  "(sem busca ao vivo; poupa cota do YouTube)", flush=True)
            return saved[:max_results]

    # Broad discovery prevents a narrow recipe query from missing breakout formats in food.
    # Cada busca custa 100 unidades da cota do YouTube: por vídeo, 1 termo amplo (alternando
    # pela hora) + 1 do ingrediente; o relatório semanal de SEO usa os 3 termos amplos.
    queries = list(BROAD_QUERIES) if all_broad else [BROAD_QUERIES[datetime.now().hour % len(BROAD_QUERIES)]]
    if ingredients:
        queries.append(ingredients[0] + " receita")
    try:
        token_response = requests.post(TOKEN_URL, data={
            "client_id": client_id, "client_secret": client_secret,
            "refresh_token": refresh, "grant_type": "refresh_token",
        }, timeout=25)
        token_response.raise_for_status()
        session = requests.Session()
        session.headers.update({"Authorization": "Bearer " + token_response.json()["access_token"]})
        after = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat(
            timespec="seconds").replace("+00:00", "Z")
        video_ids = set()
        for query in queries:
            payload = _request(session, API + "/search", params={
                "part": "snippet", "type": "video", "videoDuration": "short",
                "order": "viewCount", "publishedAfter": after, "maxResults": 25,
                "q": query, "regionCode": "BR", "relevanceLanguage": "pt",
            })
            video_ids.update(item["id"]["videoId"] for item in payload.get("items", [])
                             if item.get("id", {}).get("videoId"))
        if not video_ids:
            print("TREND_DISCOVERY_EMPTY: YouTube returned no recent recipe Shorts", flush=True)
            return []

        video_items = []
        ids = sorted(video_ids)
        for start in range(0, len(ids), 50):
            payload = _request(session, API + "/videos", params={
                "part": "snippet,statistics,contentDetails", "id": ",".join(ids[start:start + 50])
            })
            video_items.extend(payload.get("items", []))

        channel_ids = sorted({item.get("snippet", {}).get("channelId", "") for item in video_items
                              if item.get("snippet", {}).get("channelId")})
        channel_stats = {}
        for start in range(0, len(channel_ids), 50):
            payload = _request(session, API + "/channels", params={
                "part": "statistics", "id": ",".join(channel_ids[start:start + 50])
            })
            for item in payload.get("items", []):
                channel_stats[item["id"]] = int(item.get("statistics", {}).get("subscriberCount", 0))

        now = datetime.now(timezone.utc)
        ranked = []
        for item in video_items:
            snippet = item.get("snippet", {})
            published = snippet.get("publishedAt")
            if not published:
                continue
            age_days = max(1.0, (now - datetime.fromisoformat(
                published.replace("Z", "+00:00"))).total_seconds() / 86400)
            stats = item.get("statistics", {})
            views = int(stats.get("viewCount", 0))
            likes = int(stats.get("likeCount", 0))
            comments = int(stats.get("commentCount", 0))
            duration = _duration_seconds(item.get("contentDetails", {}).get("duration"))
            if duration > 180 or views < 5000:
                continue
            channel_id = snippet.get("channelId", "")
            subscribers = channel_stats.get(channel_id, 0)
            vpd = round(views / age_days)
            outlier = round(views / max(subscribers, 1), 2) if subscribers else None
            engagement = round((likes + comments) / max(views, 1) * 100, 2)
            title = snippet.get("title", "")
            title_terms = set(re.findall(r"[a-z]+", _norm(title)))
            ingredient_match = sorted(term for term in set(ingredients)
                                      if term in title_terms or term in _norm(snippet.get("description", "")))
            viral_score = (min(vpd / 1000, 30) * 0.45 +
                           min((outlier or 0) * 4, 30) * 0.35 +
                           min(engagement * 3, 30) * 0.20)
            ranked.append({
                "video_id": item["id"], "title": title,
                "channel": snippet.get("channelTitle", ""), "channel_id": channel_id,
                "published_at": published, "duration_seconds": duration,
                "views": views, "views_per_day": vpd, "channel_subscribers": subscribers or None,
                "views_to_subscribers": outlier, "engagement_rate_pct": engagement,
                "viral_score": round(viral_score, 2), "hook_type": _hook_type(title),
                "matched_recipe_terms": ingredient_match,
                "url": "https://www.youtube.com/shorts/" + item["id"],
            })
        ranked.sort(key=lambda row: (row["viral_score"], row["views_per_day"], row["views"]), reverse=True)
        results = ranked[:max_results]
        print(f"TREND_DISCOVERY_OK queries={len(queries)} candidates={len(ranked)} references={len(results)}", flush=True)
        for row in results[:8]:
            print(f"TREND_REFERENCE {row['views']:,} views | {row['views_per_day']:,}/day | "
                  f"{row['hook_type']} | {row['title'][:90]} | {row['url']}", flush=True)
        return results
    except Exception as exc:
        print(f"TREND_DISCOVERY_FAILED: {type(exc).__name__}: {exc}", flush=True)
        return []
