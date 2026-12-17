#!/usr/bin/env python3
"""Site de receitas do VivaLeve no GitHub Pages (mais visitas no Google → canal e e-book).

Gera páginas estáticas a partir das receitas completas e públicas (config/open_recipes.json):
  * uma página por receita, com dados estruturados schema.org Recipe (+ VideoObject quando o
    vídeo do canal existe) para aparecer nos resultados de receita do Google;
  * o vídeo do YouTube embutido (views para o canal) e botões para o e-book (viverleve.site,
    com utm_source=github_pages para medir as vendas vindas daqui);
  * página inicial com categorias e os vídeos mais recentes do canal, sitemap.xml e robots.txt.

Uso: python video-automation/site/build_site.py --out _site [--base-url https://.../]
Com YOUTUBE_REFRESH_TOKEN/CLIENT_ID/CLIENT_SECRET no ambiente, busca os vídeos do canal para
embutir; sem eles, o site sai sem vídeos (nunca falha por isso).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
from title_style import dish_emoji, title_case  # noqa: E402
from youtube_extras import playlists_for  # noqa: E402

SITE_NAME = "VivaLeve Receitas"
EBOOK_URL = "https://viverleve.site/"
CHANNEL_URL = "https://www.youtube.com/channel/UCY3xA7DHiiD-8gTeVAcWNgg?sub_confirmation=1"
CHANNEL_ID = "UCY3xA7DHiiD-8gTeVAcWNgg"
DEFAULT_BASE = "https://receitas.viverleve.site/"
# Verificação do Google Search Console (propriedade https://receitas.viverleve.site).
GOOGLE_SITE_VERIFICATION = "beT1ZbbRm_t2OeN6bof-4y6w-l4RurKpFu8fMcUfpTE"


def fold(text: str) -> str:
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", fold(text)).strip("-")


def ebook_link(campaign: str, content: str = "botao") -> str:
    return (f"{EBOOK_URL}?utm_source=github_pages&utm_medium=receita"
            f"&utm_campaign={quote(campaign)}&utm_content={quote(content)}")


def iso_minutes(text: str) -> str | None:
    match = re.search(r"(\d+)\s*min", str(text))
    hours = re.search(r"(\d+)\s*h", str(text))
    minutes = (int(hours.group(1)) * 60 if hours else 0) + (int(match.group(1)) if match else 0)
    return f"PT{minutes}M" if minutes else None


def category(recipe: dict) -> str:
    title, _ = playlists_for({}, recipe["title"])[0]
    return title.split(" | ")[0]


# --------------------------------------------------------------------------- vídeos do canal
def fetch_channel_videos(limit: int = 500) -> list[dict]:
    """Vídeos públicos do canal (id, título, data). Sem credenciais ou com erro: lista vazia."""
    needed = ("YOUTUBE_REFRESH_TOKEN", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET")
    if not all(os.getenv(n) for n in needed):
        print("SITE_VIDEOS_SKIPPED: sem credenciais do YouTube")
        return []
    try:
        import requests
        token = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": os.environ["YOUTUBE_CLIENT_ID"], "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
            "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"], "grant_type": "refresh_token"},
            timeout=20).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        api = "https://www.googleapis.com/youtube/v3"
        uploads = "UU" + CHANNEL_ID[2:]
        videos, page = [], None
        while len(videos) < limit:
            params = {"part": "snippet,status", "playlistId": uploads, "maxResults": 50}
            if page:
                params["pageToken"] = page
            data = requests.get(f"{api}/playlistItems", params=params, headers=headers, timeout=20).json()
            for item in data.get("items", []):
                if item.get("status", {}).get("privacyStatus") != "public":
                    continue
                snippet = item["snippet"]
                videos.append({"id": snippet["resourceId"]["videoId"], "title": snippet["title"],
                               "published": snippet.get("publishedAt", "")})
            page = data.get("nextPageToken")
            if not page:
                break
        print(f"SITE_VIDEOS_OK: {len(videos)} vídeos públicos")
        return videos
    except Exception as error:  # noqa: BLE001 - site sai sem vídeos
        print(f"SITE_VIDEOS_WARNING: {type(error).__name__}: {error}")
        return []


def match_video(recipe: dict, videos: list[dict]) -> dict | None:
    """Vídeo do canal cujo título começa com o nome da receita (o mais recente)."""
    name = fold(recipe["title"]).strip()
    hits = [v for v in videos if fold(v["title"]).startswith(name)]
    return max(hits, key=lambda v: v["published"]) if hits else None


# --------------------------------------------------------------------------- HTML
CSS = """
:root{--g:#2f6b3a;--g2:#e9f3ea;--gold:#c8962b;--ink:#1f2a22;--mut:#5b6b5f}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);background:#fbfaf6;line-height:1.6}
a{color:var(--g)}header{background:var(--g);color:#fff}header .in{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
header a{color:#fff;text-decoration:none;font-weight:700}.in{max-width:960px;margin:0 auto;padding:14px 18px}
h1{font-size:2rem;line-height:1.2;margin:.4em 0}h2{color:var(--g);margin-top:1.6em}
.btn{display:inline-block;background:var(--gold);color:#fff!important;font-weight:800;padding:14px 22px;border-radius:999px;text-decoration:none;box-shadow:0 3px 0 #9c7420}
.btn.sec{background:#c4302b;box-shadow:0 3px 0 #8e211d}.cta{background:var(--g2);border:2px solid var(--g);border-radius:16px;padding:18px;margin:24px 0;text-align:center}
.video{position:relative;padding-top:56.25%;border-radius:14px;overflow:hidden;background:#000}.video iframe{position:absolute;inset:0;width:100%;height:100%;border:0}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px}.card{background:#fff;border:1px solid #e3e6df;border-radius:14px;padding:14px;text-decoration:none;color:var(--ink)}
.card img{width:100%;border-radius:10px;aspect-ratio:16/9;object-fit:cover}.card b{display:block;margin-top:6px}.meta{color:var(--mut);font-size:.95rem}
ul.ing li,ol.steps li{margin:.35em 0}footer{color:var(--mut);font-size:.9rem;margin:40px 0 20px;text-align:center}
"""


def page(title: str, description: str, body: str, canonical: str, jsonld: list[dict] | None = None,
         image: str | None = None) -> str:
    e = html.escape
    ld = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>'
                 for x in (jsonld or []))
    og_image = f'<meta property="og:image" content="{e(image)}">' if image else ""
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="google-site-verification" content="{GOOGLE_SITE_VERIFICATION}">
<title>{e(title)}</title><meta name="description" content="{e(description)}">
<meta name="robots" content="max-image-preview:large,max-video-preview:-1,max-snippet:-1">
<link rel="canonical" href="{e(canonical)}">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(description)}">
<meta property="og:type" content="website"><meta property="og:url" content="{e(canonical)}">{og_image}
<style>{CSS}</style>{ld}</head><body>
<header><div class="in"><a href="{e(canonical.split('receitas/')[0])}">🌿 VivaLeve Receitas</a>
<a href="{e(CHANNEL_URL)}" rel="noopener">▶ Canal no YouTube</a></div></header>
<main class="in">{body}</main>
<footer class="in">VivaLeve — receitas caseiras do dia a dia. ·
<a href="{e(ebook_link('rodape', 'rodape'))}">E-book com mais de 1.000 receitas</a></footer>
</body></html>
"""


def recipe_page(recipe: dict, video: dict | None, related: list[dict], base: str) -> tuple[str, str]:
    e = html.escape
    slug = slugify(recipe["title"])
    name = title_case(recipe["title"])
    url = f"{base}receitas/{slug}.html"
    emoji = dish_emoji(name)
    description = (f"Como fazer {recipe['title'].lower()}: receita completa com ingredientes e modo de preparo"
                   f" passo a passo. Pronta em {recipe.get('time_and_calories', '')}, rende {recipe.get('yield', '')}.")
    thumb = f"https://i.ytimg.com/vi/{video['id']}/hqdefault.jpg" if video else None
    ld: dict = {
        "@context": "https://schema.org", "@type": "Recipe", "name": name, "description": description,
        "author": {"@type": "Organization", "name": "VivaLeve"},
        "recipeCategory": category(recipe), "recipeCuisine": "Brasileira",
        "recipeIngredient": recipe["ingredients"],
        "recipeInstructions": [{"@type": "HowToStep", "text": s} for s in recipe["steps"]],
        "recipeYield": recipe.get("yield", ""), "keywords": f"{recipe['title']}, receita fácil, receita caseira",
    }
    if iso_minutes(recipe.get("time_and_calories", "")):
        ld["totalTime"] = iso_minutes(recipe["time_and_calories"])
    if video:
        ld["image"] = [thumb]
        ld["video"] = {"@type": "VideoObject", "name": video["title"], "description": description,
                       "thumbnailUrl": [thumb], "uploadDate": video["published"],
                       "url": url,
                       "embedUrl": f"https://www.youtube.com/embed/{video['id']}"}
    breadcrumb = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Receitas", "item": base},
        {"@type": "ListItem", "position": 2, "name": name, "item": url}]}
    video_html = (f'<div class="video"><iframe src="https://www.youtube-nocookie.com/embed/{e(video["id"])}" '
                  f'title="{e(video["title"])}" loading="lazy" allowfullscreen '
                  f'allow="accelerometer; encrypted-media; gyroscope; picture-in-picture"></iframe></div>'
                  if video else "")
    def cta(pos: str) -> str:
        return (f'<div class="cta"><b>Gostou? No e-book VivaLeve tem mais de 1.000 receitas como esta,'
                f' com passo a passo.</b><br><br><a class="btn" href="{e(ebook_link(slug, pos))}">'
                f'📘 Quero o e-book de receitas</a></div>')
    related_html = "".join(f'<a class="card" href="{slugify(r["title"])}.html"><b>{dish_emoji(r["title"])} '
                           f'{e(title_case(r["title"]))}</b><span class="meta">{e(r.get("time_and_calories", ""))}'
                           f'</span></a>' for r in related)
    body = f"""
<p class="meta"><a href="../index.html">Receitas</a> › {e(category(recipe))}</p>
<h1>{e(name)} {emoji}</h1>
<p class="meta">⏱ {e(recipe.get('time_and_calories', ''))} · 🍽 Rende {e(recipe.get('yield', ''))}</p>
{video_html}
{cta('topo')}
<h2>Ingredientes</h2><ul class="ing">{''.join(f'<li>{e(i)}</li>' for i in recipe['ingredients'])}</ul>
<h2>Modo de preparo</h2><ol class="steps">{''.join(f'<li>{e(s)}</li>' for s in recipe['steps'])}</ol>
<p><a class="btn sec" href="{e(CHANNEL_URL)}" rel="noopener">▶ Inscreva-se no canal VivaLeve</a></p>
{cta('fim')}
<h2>Veja também</h2><div class="grid">{related_html}</div>
"""
    title = f"{name}: Receita Fácil {emoji} | VivaLeve"
    return f"receitas/{slug}.html", page(title, description, body, url, [ld, breadcrumb], thumb)


def index_page(recipes: list[dict], latest: list[dict], base: str) -> str:
    e = html.escape
    groups: dict[str, list[dict]] = {}
    for recipe in recipes:
        groups.setdefault(category(recipe), []).append(recipe)
    sections = ""
    for name, items in sorted(groups.items()):
        cards = "".join(f'<a class="card" href="receitas/{slugify(r["title"])}.html"><b>{dish_emoji(r["title"])} '
                        f'{e(title_case(r["title"]))}</b><span class="meta">⏱ {e(r.get("time_and_calories", ""))}'
                        f'</span></a>' for r in items)
        sections += f'<h2>{e(name)}</h2><div class="grid">{cards}</div>'
    videos = "".join(f'<a class="card" href="https://www.youtube.com/watch?v={e(v["id"])}" rel="noopener">'
                     f'<img src="https://i.ytimg.com/vi/{e(v["id"])}/hqdefault.jpg" alt="{e(v["title"])}" loading="lazy">'
                     f'<b>{e(v["title"].split(" | ")[0])}</b></a>' for v in latest)
    latest_html = f'<h2>Vídeos novos do canal</h2><div class="grid">{videos}</div>' if videos else ""
    body = f"""
<h1>Receitas fáceis e caseiras 🌿</h1>
<p>Receitas completas, com ingredientes e modo de preparo, do canal <b>VivaLeve</b> no YouTube.
Todo dia tem receita nova em vídeo.</p>
<div class="cta"><b>Quer mais de 1.000 receitas com passo a passo?</b><br><br>
<a class="btn" href="{e(ebook_link('home', 'topo'))}">📘 Conheça o e-book VivaLeve</a>
&nbsp; <a class="btn sec" href="{e(CHANNEL_URL)}" rel="noopener">▶ Inscreva-se no canal</a></div>
{latest_html}
{sections}
"""
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": SITE_NAME, "url": base}
    return page("Receitas Fáceis e Caseiras | VivaLeve",
                "Receitas completas, fáceis e caseiras, com vídeo, ingredientes e modo de preparo. "
                "Novas receitas todo dia no canal VivaLeve.", body, base, [ld])


def video_xml(vid, title, description):
    from html import escape
    return ("<video:video><video:thumbnail_loc>https://i.ytimg.com/vi/" + escape(vid) +
            "/hqdefault.jpg</video:thumbnail_loc><video:title>" + escape(title[:100]) +
            "</video:title><video:description>" + escape(description[:2048]) +
            "</video:description><video:player_loc>https://www.youtube.com/embed/" +
            escape(vid) + "</video:player_loc></video:video>")


def build(out: Path, base: str, videos: list[dict] | None = None) -> list[str]:
    data = json.loads((ROOT / "config" / "open_recipes.json").read_text(encoding="utf-8"))
    recipes = [r for r in data["recipes"] if str(r.get("id", "")).startswith("open-")]
    videos = videos or []
    (out / "receitas").mkdir(parents=True, exist_ok=True)
    urls = [base]
    media = {}
    for i, recipe in enumerate(recipes):
        same = [r for r in recipes if r is not recipe and category(r) == category(recipe)]
        others = [recipes[(i + k) % len(recipes)] for k in range(1, 7)]
        related = (same + [r for r in others if r not in same])[:6]
        video = match_video(recipe, videos)
        path, content = recipe_page(recipe, video, related, base)
        if video:
            media[base + path] = video_xml(video["id"], video["title"], "Como fazer " + recipe["title"].lower() + " com ingredientes e modo de preparo passo a passo.")
        (out / path).write_text(content, encoding="utf-8")
        urls.append(base + path)
    latest = sorted(videos, key=lambda v: v["published"], reverse=True)[:12]
    (out / "index.html").write_text(index_page(recipes, latest, base), encoding="utf-8")
    (out / "404.html").write_text(page("Página não encontrada | VivaLeve", "Página não encontrada.",
                                       '<h1>Ops! Página não encontrada.</h1><p><a href="'
                                       f'{base}">Ver todas as receitas</a></p>', base), encoding="utf-8")
    today = datetime.now(timezone.utc).date().isoformat()
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:video="http://www.google.com/schemas/sitemap-video/1.1">\n'
        + "".join(f"  <url><loc>{html.escape(u)}</loc>{media.get(u, '')}</url>\n" for u in urls)
        + "</urlset>\n", encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n", encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return urls


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("_site"))
    parser.add_argument("--base-url", default=os.getenv("SITE_BASE_URL") or DEFAULT_BASE)
    args = parser.parse_args()
    # Links oficiais (canonical/sitemap) sempre em https, mesmo antes do "Enforce HTTPS" do Pages.
    base = re.sub(r"^http://", "https://", args.base_url.strip()).rstrip("/") + "/"
    urls = build(args.out, base, fetch_channel_videos())
    print(f"SITE_BUILD_OK: {len(urls)} páginas em {args.out} ({base})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
