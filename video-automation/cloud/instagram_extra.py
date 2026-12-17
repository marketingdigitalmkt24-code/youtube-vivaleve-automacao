#!/usr/bin/env python3
"""Posts extras só do Instagram (@ebook.com.receitas): completam o dia até `daily_target` (22) posts.

Cada horário do canal já vira 1 post no Instagram (Reels, carrossel ou imagem). Os extras
ocupam os horários livres de meia em meia hora (07:00–22:30) e escolhem o formato que
equilibra o dia (≈ 1/3 Reels, 1/3 carrossel, 1/3 imagem), sem repetir o formato do post
anterior na linha do tempo.

* Receita própria por extra (rodízio separado do canal, nunca a mesma receita do dia no canal).
* Só mídia licenciada do prato/ingredientes da receita (Pixabay, mesmos filtros do canal);
  sem mídia licenciada, o extra pula para a próxima receita (nunca outro prato).
* Prévia: só nomes dos ingredientes (quantidades e preparo ficam no e-book).
* Registro próprio no ledger privado: instagram-extra-uploaded-<data>-x<NN>-<receita>.json
  (nunca publica o mesmo extra duas vezes; não mexe nos horários do YouTube/Facebook).

Uso:
  instagram_extra.py due                       → imprime `index=<n>` e `date=` do extra devido (0 = nenhum)
  instagram_extra.py run --index N [--dry-run] → gera e publica o extra N do dia
  instagram_extra.py plan --date AAAA-MM-DD    → mostra a agenda de extras do dia
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "instagram_extra.json"
TZ = ZoneInfo("America/Sao_Paulo")
REELS, CAROUSEL, IMAGE = "reels", "carousel", "image"
MARKER_PREFIX = "instagram-extra-uploaded-"
TEST_PREFIX = "instagram-extra-test-"
CATCH_UP_MINUTES = 180
FIRST, LAST = 7 * 60, 22 * 60 + 30  # 07:00–22:30


def settings(path: Path = CONFIG) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {"enabled": bool(data.get("enabled", True)), "daily_target": int(data.get("daily_target", 22)),
            "trial_reels": str(data.get("trial_reels", "alternate"))}


def channel_formats(day_schedule: dict) -> list[tuple[int, str]]:
    """(minuto do dia, formato) dos posts que os horários do canal já fazem no Instagram."""
    from instagram_content import instagram_format
    n = len(day_schedule["times"])
    vertical, opened = set(day_schedule.get("vertical", set())), set(day_schedule.get("open", set()))
    horizontal = [s for s in range(1, n + 1) if s not in vertical and s not in opened]
    out = []
    for slot, (h, m) in enumerate(day_schedule["times"], start=1):
        out.append((h * 60 + m, instagram_format(slot in vertical, slot in opened, slot, horizontal)))
    return out


def extra_times(channel_minutes: list[int], count: int) -> list[int]:
    """`count` horários livres (meia em meia hora, 07:00–22:30) espalhados pelo dia."""
    taken = set(channel_minutes)
    pool = [m for m in range(FIRST, LAST + 1, 30) if all(abs(m - t) >= 15 for t in taken)]
    if count <= 0 or not pool:
        return []
    if count >= len(pool):
        return pool
    if count == 1:
        return [pool[len(pool) // 2]]
    picks = sorted({pool[round(i * (len(pool) - 1) / (count - 1))] for i in range(count)})
    for m in pool:  # arredondamento repetido: completa com os livres que sobraram
        if len(picks) >= count:
            break
        if m not in picks:
            picks.append(m)
    return sorted(picks)


def balance_formats(channel: list[tuple[int, str]], times: list[int], target: int) -> list[str]:
    """Formato de cada extra: completa ≈ 1/3 de cada formato e nunca repete o post anterior."""
    order = [REELS, CAROUSEL, IMAGE]
    goal = {f: target // 3 + (1 if i < target % 3 else 0) for i, f in enumerate(order)}
    need = {f: goal[f] - sum(1 for _, x in channel if x == f) for f in order}
    timeline = sorted([(m, x, False) for m, x in channel] + [(m, None, True) for m in times])
    result, previous = [], None
    for index, (minute, fmt, extra) in enumerate(timeline):
        if not extra:
            previous = fmt
            continue
        following = next((x for _, x, e in timeline[index + 1:] if not e), None)
        ranked = sorted(order, key=lambda f: (f == previous, -need[f], f == following, order.index(f)))
        fmt = ranked[0]
        need[fmt] -= 1
        result.append(fmt)
        previous = fmt
    return result


def day_plan(day: date, cfg: dict | None = None) -> list[dict]:
    """Extras do dia: [{index, minute, time, format}] (vazio quando desligado ou já tem 22)."""
    from schedule_config import schedule_for
    cfg = cfg or settings()
    if not cfg["enabled"]:
        return []
    sched = schedule_for(day)
    channel = channel_formats(sched)
    times = extra_times([m for m, _ in channel], cfg["daily_target"] - len(channel))
    formats = balance_formats(channel, times, cfg["daily_target"])
    return [{"index": i, "minute": m, "time": f"{m // 60:02d}:{m % 60:02d}", "format": f}
            for i, (m, f) in enumerate(zip(times, formats), start=1)]


def trial_reel(day: date, minute: int, cfg: dict | None = None) -> bool:
    """Reels de teste intercalados: entre os Reels do dia (canal + extras), um sim, um não."""
    cfg = cfg or settings()
    if cfg.get("trial_reels") != "alternate":
        return False
    from schedule_config import schedule_for
    reels = sorted([m for m, f in channel_formats(schedule_for(day)) if f == REELS]
                   + [x["minute"] for x in day_plan(day, cfg) if x["format"] == REELS])
    if minute not in reels:
        return False
    return (reels.index(minute) + day.toordinal()) % 2 == 1


def marker_name(day: str, index: int, recipe_id: str, test: bool = False) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", str(recipe_id))
    return f"{TEST_PREFIX if test else MARKER_PREFIX}{day}-x{index:02d}-{safe}.json"


def published_indexes(names, day: str) -> set[int]:
    pattern = re.compile(rf"^{re.escape(MARKER_PREFIX)}{re.escape(day)}-x(\d+)-")
    reserved = re.compile(rf"^ig-attempt-extra-{re.escape(day)}-(\d+)\.json$")
    return {int(m.group(1)) for n in names if (m := pattern.match(n) or reserved.match(n))}


def due_extra(plan: list[dict], now_minute: int, done: set[int], window: int = CATCH_UP_MINUTES) -> int:
    """Extra mais antigo que já passou da hora (até `window` min) e ainda não foi publicado."""
    for item in plan:
        if item["index"] not in done and 0 <= now_minute - item["minute"] <= window:
            return item["index"]
    return 0


# ----------------------------------------------------------------------------- receitas

def extra_recipe_candidates(recipes: list[dict], day: date, index: int, exclude_ids: set[str]):
    """Rodízio próprio dos extras (deslocado do canal); pula receitas do canal no dia."""
    if not recipes:
        return
    start = (day.toordinal() * 37 + 617 + (index - 1) * 2) % len(recipes)
    for step in range(len(recipes)):
        recipe = recipes[(start + step) % len(recipes)]
        if recipe.get("id") not in exclude_ids:
            yield recipe


def channel_recipe_ids(recipes: list[dict], day: date) -> set[str]:
    from generate_slideshow import PAIRED_ROTATION_FROM, load_priority_terms, select_recipe_for_slot
    from schedule_config import schedule_for
    n = len(schedule_for(day)["times"])
    priority = load_priority_terms() if day.isoformat() >= PAIRED_ROTATION_FROM else None
    ids = set()
    for slot in range(1, n + 1):
        try:
            ids.add(select_recipe_for_slot(recipes, day, slot, n, priority)["id"])
        except Exception:  # noqa: BLE001
            pass
    return ids


# ----------------------------------------------------------------------------- mídia

def build_media(recipe: dict, fmt: str, work: Path, day: str, used: set[str]) -> dict:
    """Gera o Reels ou as imagens do extra só com mídia licenciada da receita."""
    import generate_slideshow as gs
    from instagram_content import teaser_images
    from sales_copy import prep_minutes
    tokens, anchor, dish_kind, _ = gs.recipe_search_terms(recipe)
    os.environ["VIVALEVE_TARGET_VERTICAL"] = "true" if fmt == REELS else "false"
    clips, credits, mode = [], [], ""
    if fmt != REELS:  # imagens: foto do prato primeiro (mais nítida que um quadro de vídeo)
        try:
            from pixabay_clips import find_pixabay_food_photos
            clips, credits = find_pixabay_food_photos(recipe, work / "photos", tokens, anchor,
                                                      dish_hint=dish_kind, limit=3, exclude=used)
            mode = "licensed_photos"
        except Exception as exc:  # noqa: BLE001
            print(f"EXTRA_PHOTOS_UNAVAILABLE: {type(exc).__name__}: {exc}", flush=True)
    if not clips:
        try:
            clips, credits = gs.find_food_videos(recipe, work / "videos", limit=3, exclude=used)
            mode = "licensed_footage"
        except Exception as exc:  # noqa: BLE001
            print(f"EXTRA_FOOTAGE_UNAVAILABLE: {type(exc).__name__}: {exc}", flush=True)
    if not clips and fmt == REELS:
        try:
            from pixabay_clips import find_pixabay_food_photos
            clips, credits = find_pixabay_food_photos(recipe, work / "photos", tokens, anchor,
                                                      dish_hint=dish_kind, limit=3, exclude=used)
            mode = "licensed_photos"
        except Exception as exc:  # noqa: BLE001
            print(f"EXTRA_PHOTOS_UNAVAILABLE: {type(exc).__name__}: {exc}", flush=True)
    if not clips:
        raise RuntimeError("sem imagem licenciada desta receita")
    try:
        from recipe_story import assemble, recipe_story_extras
        extra, dish_clip, extra_credits = recipe_story_extras(recipe, work / "story", tokens, anchor, dish_kind,
                                                              credits, exclude=used, vertical=fmt == REELS)
        clips, credits = assemble(clips, credits, extra, dish_clip, extra_credits)
    except Exception as exc:  # noqa: BLE001
        print(f"RECIPE_STORY_WARNING: {type(exc).__name__}: {exc}", flush=True)
    names = gs.ingredient_names(recipe.get("ingredients") or [], limit=7)
    result = {"visual_mode": mode, "video_credits": credits, "images": [], "reel": None}
    if fmt == REELS:
        clips, credits = gs.order_clips_for_short(clips, credits)
        music = None
        try:
            from viral_edit import fetch_music
            music = fetch_music(work / "music", f"{day}-extra-{recipe['id']}")
        except Exception as exc:  # noqa: BLE001
            print(f"MUSIC_WARNING: {type(exc).__name__}: {exc}", flush=True)
        site = os.getenv("VIVALEVE_SITE_URL", "https://viverleve.site/")
        reel = gs.render_facebook_variant(True, recipe, [], clips, work / f"extra-{recipe['id']}.mp4", work, site,
                                          credits, target="instagram", music=music)
        if reel is None:
            raise RuntimeError("falha ao montar o Reels")
        result.update(reel=reel, video_credits=credits, music_credit=music[1] if music else None)
        return result
    frames = gs.extract_clean_frames(clips, work / "frames")
    images = teaser_images(recipe["title"], names, frames, prep_minutes(recipe.get("time_and_calories")),
                           work / "instagram", fmt)
    result["images"] = images
    return result


def extra_metadata(recipe: dict, day: str, index: int, fmt: str) -> dict:
    from recipe_preview import ingredient_names
    return {"date": day, "slot": index, "recipe_id": recipe["id"], "title": recipe["title"],
            "primary_keyword": recipe["title"], "content_type": "recipe_teaser",
            "video_format": "vertical_9_16" if fmt == REELS else "landscape_16_9",
            "instagram_format": fmt, "ingredient_names": ingredient_names(recipe.get("ingredients") or []),
            "ingredients": recipe.get("ingredients") or [], "time_and_calories": recipe.get("time_and_calories", ""),
            "trend_references": []}


# ----------------------------------------------------------------------------- ledger

def ledger_state(day: str):
    """(sessão, parte do arquivo com espaço, nomes de todo o mês) no repositório privado."""
    import requests
    from archive_github_release import find_releases_by_tag, list_release_asset_names, writable_release
    repository = os.getenv("VIVALEVE_PRIVATE_REPOSITORY", "marketingdigitalmkt24-code/emagrecer-vivaleve").strip()
    token = os.getenv("VIVALEVE_SOURCE_TOKEN", "").strip()
    if not token:
        raise RuntimeError("VIVALEVE_SOURCE_TOKEN ausente: sem ledger não há proteção contra duplicados")
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                            "X-GitHub-Api-Version": "2022-11-28"})
    tag = f"vivaleve-archive-{day[:7]}"
    releases = find_releases_by_tag(session, repository, tag)
    names = list_release_asset_names(session, repository, releases) if releases else set()
    return session, repository, tag, names


def ledger_names(day: str) -> set[str]:
    try:
        return ledger_state(day)[3]
    except Exception as exc:  # noqa: BLE001
        print(f"EXTRA_LEDGER_WARNING: {type(exc).__name__}: {exc}", flush=True)
        return set()


# ----------------------------------------------------------------------------- comandos

def cmd_plan(args) -> int:
    day = date.fromisoformat(args.date) if args.date else datetime.now(TZ).date()
    plan = day_plan(day)
    print(f"INSTAGRAM_EXTRA_PLAN {day}: {len(plan)} extras")
    for item in plan:
        print(f"  x{item['index']:02d} {item['time']} {item['format']}")
    return 0


def cmd_due(args) -> int:
    now = datetime.now(TZ)
    day = now.date().isoformat()
    plan = day_plan(now.date())
    done = published_indexes(ledger_names(day), day) if plan else set()
    index = due_extra(plan, now.hour * 60 + now.minute, done)
    print(f"INSTAGRAM_EXTRA_DUE: data={day} extra={index} publicados={sorted(done)}")
    out = os.getenv("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"index={index}\ndate={day}\n")
    return 0


def cmd_run(args) -> int:
    import generate_slideshow as gs
    day = date.fromisoformat(args.date) if args.date else datetime.now(TZ).date()
    plan = {item["index"]: item for item in day_plan(day)}
    if args.index not in plan:
        print(f"INSTAGRAM_EXTRA_SKIPPED: extra {args.index} não existe na agenda de {day} ({len(plan)} extras)")
        return 0
    item = plan[args.index]
    fmt = args.format or item["format"]
    names = ledger_names(day.isoformat())
    if args.index in published_indexes(names, day.isoformat()) and not args.dry_run:
        print(f"INSTAGRAM_EXTRA_SKIP_DUPLICATE: extra {args.index} de {day} já publicado")
        return 0
    recipes = gs.load_recipes()
    exclude = channel_recipe_ids(recipes, day)
    for name in names:
        match = re.fullmatch(r"instagram-(?:extra-)?uploaded-\d{4}-\d{2}-\d{2}-(?:x\d+|slot-\d+)-(.+)\.json", name)
        if match:
            exclude.add(match.group(1).removesuffix("-landscape"))
    try:
        from recent_clips import recent_clip_urls
        used = recent_clip_urls(day.isoformat())
    except Exception:  # noqa: BLE001
        used = set()
    work_root = gs.OUT / day.isoformat() / f"extra-{args.index:02d}"
    media = recipe = None
    candidates = extra_recipe_candidates(recipes, day, args.index, exclude)
    if args.recipe_id:
        candidates = iter([r for r in recipes if r.get("id") == args.recipe_id])
    for attempt, candidate in zip(range(4), candidates):
        candidate = dict(candidate, title=gs.public_recipe_title(candidate["title"]))
        print(f"INSTAGRAM_EXTRA_RECIPE: x{args.index:02d} {item['time']} formato={fmt} "
              f"{candidate['id']} {candidate['title']!r}", flush=True)
        try:
            media = build_media(candidate, fmt, work_root / candidate["id"], day.isoformat(), used)
            recipe = candidate
            break
        except Exception as exc:  # noqa: BLE001
            print(f"INSTAGRAM_EXTRA_RECIPE_SKIPPED: {candidate['id']}: {type(exc).__name__}: {exc}", flush=True)
    if not media:
        print("::warning::INSTAGRAM_EXTRA_FAILED: nenhuma receita com mídia licenciada")
        return 1
    meta = extra_metadata(recipe, day.isoformat(), args.index, fmt)
    meta["instagram_trial"] = fmt == REELS and item["format"] == REELS and trial_reel(day, item["minute"])
    if fmt == REELS:
        print(f"INSTAGRAM_REELS_KIND: {'teste (trial)' if meta['instagram_trial'] else 'normal'}")
    from publish_instagram import build_instagram_caption
    caption = build_instagram_caption(meta)
    print(f"INSTAGRAM_EXTRA_READY: formato={fmt} imagens={len(media['images'])} "
          f"reels={media['reel'].name if media['reel'] else '-'} visual={media['visual_mode']}")
    print("INSTAGRAM_CAPTION_BEGIN\n" + caption + "\nINSTAGRAM_CAPTION_END")
    for credit in media["video_credits"]:
        print(f"EXTRA_CREDIT: {credit.get('license')} {credit.get('url')}")
    if args.dry_run:
        print("INSTAGRAM_EXTRA_DRY_RUN_OK: nada foi publicado no Instagram.")
        return 0
    return publish(meta, fmt, media, caption, args.test)


def publish(meta: dict, fmt: str, media: dict, caption: str, test: bool) -> int:
    from archive_github_release import writable_release
    from publish_facebook import graph, resolve_page_token
    from publish_instagram import instagram_account, publish_post
    page_id = os.getenv("FACEBOOK_PAGE_ID", "").strip()
    token = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    if not page_id or not token:
        print("INSTAGRAM_EXTRA_SKIPPED: configure FACEBOOK_PAGE_ID e FACEBOOK_PAGE_TOKEN nos segredos do GitHub.")
        return 0
    session, repository, tag, names = ledger_state(meta["date"])
    release = writable_release(session, repository, tag, meta["date"][:7], needed=2)
    marker = marker_name(meta["date"], int(meta["slot"]), meta["recipe_id"], test=test)
    staged = []
    try:
        token = resolve_page_token(page_id, token)
        ig = instagram_account(page_id, token)
        publish_post(meta, fmt, media["images"], media["reel"], caption, page_id, token, ig,
                     (session, release, names), test, staged, marker=marker,
                     extra={"video_credits": media["video_credits"], "extra": True})
    except Exception as exc:  # noqa: BLE001
        print(f"::warning::INSTAGRAM_EXTRA_FAILED: {type(exc).__name__}: {exc}")
        print(f"INSTAGRAM_EXTRA_FAILED: {type(exc).__name__}: {exc}")
        return 1
    finally:
        for photo_id in staged:
            try:
                graph("DELETE", f"{photo_id}?access_token={token}", token)
            except Exception:  # noqa: BLE001
                pass
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--date", default="")
    sub.add_parser("due")
    r = sub.add_parser("run")
    r.add_argument("--date", default=os.getenv("EXTRA_DATE", ""))
    r.add_argument("--index", type=int, required=True)
    r.add_argument("--format", choices=[REELS, CAROUSEL, IMAGE], default=None, help="Teste: força o formato")
    r.add_argument("--recipe-id", default="")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--test", action="store_true", help="Publicação de teste: registro instagram-extra-test-")
    args = ap.parse_args()
    return {"plan": cmd_plan, "due": cmd_due, "run": cmd_run}[args.command](args)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.path.insert(0, str(ROOT / "affiliate"))
    raise SystemExit(main())
