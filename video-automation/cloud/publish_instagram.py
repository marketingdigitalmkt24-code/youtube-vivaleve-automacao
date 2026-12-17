#!/usr/bin/env python3
"""Publica o post do horário no Instagram @ebook.com.receitas (Instagram Graph API, conta profissional).

* Formato intercalado (decidido em instagram_content.instagram_format): Reels nos Shorts,
  carrossel na receita completa e, nos vídeos normais, carrossel ou imagem única alternados.
* Reels: envio direto do arquivo (upload resumível em rupload.facebook.com), sem URL pública.
* Imagens: cada JPG sobe como foto não publicada da Página e a URL da CDN do Facebook é
  entregue ao Instagram; a foto auxiliar é apagada depois.
* Legenda com SEO (palavra-chave no começo, "receita de…/como fazer…", 5 hashtags) e venda
  ("link na bio": o Instagram não deixa link clicável na legenda).
* Registro próprio no ledger privado (instagram-uploaded-...): nunca publica duas vezes o
  mesmo horário; testes usam instagram-test-... e não ocupam horário.
* Falha no Instagram nunca derruba o YouTube nem o Facebook (roda por último).

Segredos: FACEBOOK_PAGE_ID e FACEBOOK_PAGE_TOKEN (com instagram_basic e instagram_content_publish).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "affiliate"))
from publish_facebook import GRAPH_VERSION, check_instagram, graph, record, resolve_page_token  # noqa: E402
from publish_youtube_private import (build_seo_title, recipe_search_name, sanitize_public_description,  # noqa: E402
                                     youtube_marker_name, youtube_release_state)
from sales_copy import prep_minutes, selling_points  # noqa: E402
from youtube_agent_research import hashtag  # noqa: E402

from sales_copy import INSTAGRAM_HANDLE as HANDLE  # noqa: E402
CAPTION_LIMIT = 2200


def instagram_marker_name(metadata: dict, test: bool = False) -> str:
    name = youtube_marker_name(metadata).replace("youtube-uploaded-", "instagram-uploaded-", 1)
    return name.replace("instagram-uploaded-", "instagram-test-", 1) if test else name


def dish_hashtag(name: str) -> str:
    """Hashtag curta do prato (núcleo do nome, até 3 palavras), nunca cortada no meio."""
    head = re.split(r"\s+(?:com|rechead[ao]s?|de forma|no|na|ao|à)\s+|[+,(]", name.strip(), maxsplit=1,
                    flags=re.IGNORECASE)[0]
    words = head.split()[:3]
    while words and words[-1].lower() in {"de", "da", "do", "e"}:
        words.pop()
    tag = hashtag(" ".join(words)) if words else ""
    return tag if 2 < len(tag) <= 26 else ""


def _hashtags(name: str, open_recipe: bool) -> str:
    tags = [dish_hashtag(name), "#ReceitasFaceis", "#ReceitaCaseira",
            "#ReceitaCompleta" if open_recipe else "#ReceitaRapida", "#VivaLeve"]
    seen, out = set(), []
    for tag in tags:
        if tag and tag.lower() not in seen and len(tag) > 1:
            seen.add(tag.lower())
            out.append(tag)
    return " ".join(out[:5])


def build_instagram_caption(metadata: dict) -> str:
    """Legenda com SEO do Instagram (busca por palavra-chave) e chamada de venda para a bio."""
    name = recipe_search_name(metadata)
    title = build_seo_title(metadata).replace(" | VivaLeve", "")
    fmt = metadata.get("instagram_format")
    open_recipe = metadata.get("content_type") == "open_recipe"
    minutes = prep_minutes(metadata.get("time_and_calories"))
    swipe = " Arraste para o lado ➡️" if fmt == "carousel" else ""
    from sales_copy import recipe_question
    parts = [title, ""]
    if open_recipe:
        from sales_copy import open_recipe_text
        parts += [f"Receita de {name.lower()} completinha, de graça, pra você fazer hoje!{swipe}", "",
                  *open_recipe_text(metadata), "",
                  f"📘 Gostou? No e-book VivaLeve tem mais de 1.000 receitas como esta. Link na bio {HANDLE} 🔗"]
    else:
        when = f" em cerca de {minutes} minutos" if minutes else ""
        points = selling_points(metadata)
        parts += [f"Como fazer {name.lower()}{when}? Veja a prévia.{swipe}", points[0], "",
                  *points[1:], "",
                  f"🔗 Receita completa de {name.lower()}, com quantidades e passo a passo, no e-book VivaLeve:"
                  f" link na bio {HANDLE}"]
    parts += ["",
              recipe_question(name),
              "💾 Salve para fazer depois e envie para quem ama cozinhar!",
              f"👉 Siga {HANDLE} para uma receita nova todos os dias.",
              "",
              _hashtags(name, open_recipe)]
    caption = sanitize_public_description("\n".join(parts))
    caption = re.sub(r"https?://\S+", "", caption)  # link não é clicável no Instagram: vai na bio
    return caption[:CAPTION_LIMIT]


def alt_text(metadata: dict, index: int) -> str:
    name = recipe_search_name(metadata)
    return (f"Foto da receita de {name.lower()} do VivaLeve" if index == 0
            else f"Receita de {name.lower()}: cartela {index + 1} do carrossel VivaLeve")[:1000]


def find_post(root: Path, day: str, slot: str) -> tuple[Path, dict]:
    found = []
    for sidecar in sorted((root / day).glob("*.json")):
        try:
            meta = json.loads(sidecar.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if not isinstance(meta, dict) or meta.get("video") != sidecar.with_suffix(".mp4").name:
            continue  # só o metadado principal do vídeo (não relatórios de virais/plano de cenas)
        if not slot or str(meta.get("slot")) == str(slot):
            found.append((sidecar, meta))
    if len(found) != 1:
        raise SystemExit(f"Esperado 1 conteúdo para data={day} slot={slot}; encontrados {len(found)}")
    return found[0][0].parent, found[0][1]


def instagram_account(page_id: str, token: str) -> str:
    page = graph("GET", f"{page_id}?fields=instagram_business_account{{id,username}}", token)
    account = page.get("instagram_business_account") or {}
    if not account.get("id"):
        raise RuntimeError("Nenhuma conta profissional do Instagram vinculada à Página (ou falta instagram_basic).")
    print(f"INSTAGRAM_ACCOUNT: @{account.get('username')}")
    return account["id"]


POLL_FIRST, POLL_MAX = 5, 60  # espera crescente: menos chamadas à API enquanto o Instagram processa
RATE_LIMIT_WAITS = (120, 360)  # bloqueio temporário ("request limit"): tenta de novo depois


def wait_container(container: str, token: str, timeout: int = 600) -> None:
    deadline = time.time() + timeout
    delay = POLL_FIRST
    while True:
        time.sleep(delay)
        state = graph("GET", f"{container}?fields=status_code,status", token)
        code = state.get("status_code")
        if code == "FINISHED":
            return
        if code in {"ERROR", "EXPIRED"}:
            raise RuntimeError(f"Instagram recusou a mídia: {state}")
        if time.time() > deadline:
            raise RuntimeError(f"Instagram não terminou de processar a mídia em {timeout}s: {state}")
        delay = min(POLL_MAX, round(delay * 1.6))


def is_rate_limited(exc: Exception) -> bool:
    """Limite temporário da API/anti-spam (não é erro da mídia): vale esperar e tentar de novo."""
    text = str(exc).lower()
    return any(k in text for k in ("code=4,", "code=17,", "code=32,", "code=613,", "subcode=2207051",
                                   "request limit", "rate limit"))


def with_rate_limit_retry(action, label: str, waits=None):
    """Roda `action`; se o Instagram barrar por limite temporário, espera e tenta de novo."""
    waits = RATE_LIMIT_WAITS if waits is None else waits
    for attempt, wait in enumerate((*waits, None), start=1):
        try:
            return action()
        except Exception as exc:  # noqa: BLE001
            if wait is None or not is_rate_limited(exc):
                raise
            print(f"{label}_RATE_LIMITED: tentativa {attempt}; nova tentativa em {wait}s ({exc})", flush=True)
            time.sleep(wait)


def publishing_quota(ig: str, token: str) -> tuple[int, int] | None:
    """(publicações nas últimas 24 h, limite) do Instagram; None se a API não informar."""
    try:
        data = graph("GET", f"{ig}/content_publishing_limit?fields=config,quota_usage", token).get("data") or []
    except Exception as exc:  # noqa: BLE001
        print(f"INSTAGRAM_QUOTA_WARNING: {exc}")
        return None
    if not data:
        return None
    used = int(data[0].get("quota_usage") or 0)
    total = int((data[0].get("config") or {}).get("quota_total") or 100)
    print(f"INSTAGRAM_QUOTA: {used} de {total} publicações usadas nas últimas 24 h")
    return used, total


def staged_image_url(page_id: str, token: str, image: Path) -> tuple[str, str]:
    """Foto não publicada da Página → URL pública da CDN para o Instagram buscar."""
    with image.open("rb") as handle:
        photo = graph("POST", f"{page_id}/photos", token, data={"access_token": token, "published": "false"},
                      files={"source": (image.name, handle, "image/jpeg")})
    images = graph("GET", f"{photo['id']}?fields=images", token).get("images") or []
    if not images:
        raise RuntimeError(f"Facebook não devolveu a URL da imagem {image.name}")
    best = max(images, key=lambda item: int(item.get("width", 0)))
    return photo["id"], best["source"]


def image_container(ig: str, token: str, url: str, alt: str, **extra) -> str:
    data = {"access_token": token, "image_url": url, "alt_text": alt, **extra}
    try:
        return graph("POST", f"{ig}/media", token, data=data)["id"]
    except RuntimeError as exc:
        if "alt_text" not in str(exc):
            raise
        data.pop("alt_text")  # versões antigas da API não aceitam alt_text
        return graph("POST", f"{ig}/media", token, data=data)["id"]


def reels_container(ig: str, token: str, video: Path, caption: str, story: bool = False, trial: bool = False) -> str:
    """Reels (ou Story em vídeo) com envio direto do arquivo, sem URL pública.

    trial=True: Reels de teste (mostrado primeiro só a quem não segue; o Instagram promove
    sozinho para os seguidores se for bem — graduation_strategy SS_PERFORMANCE).
    """
    data = {"access_token": token, "media_type": "STORIES", "upload_type": "resumable"} if story else {
        "access_token": token, "media_type": "REELS", "upload_type": "resumable",
        "caption": caption, "share_to_feed": "true", "thumb_offset": "1500"}
    if trial and not story:
        data["trial_params"] = json.dumps({"graduation_strategy": "SS_PERFORMANCE"})
    created = graph("POST", f"{ig}/media", token, data=data)
    container = created["id"]
    upload_url = created.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{GRAPH_VERSION}/{container}"
    size = video.stat().st_size
    with video.open("rb") as handle:
        response = requests.post(upload_url, data=handle, timeout=(30, 600), headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    if response.status_code >= 400:
        raise RuntimeError(f"Envio do Reels falhou: HTTP {response.status_code} {response.text[:300]}")
    return container


def story_marker_name(metadata: dict, test: bool = False) -> str:
    name = instagram_marker_name(metadata, test=test)
    return name.replace("instagram-test-", "instagram-story-test-", 1).replace(
        "instagram-uploaded-", "instagram-story-uploaded-", 1)


def _prepare_container(meta, fmt, images, reel, caption, page_id, token, ig, staged) -> str:
    if fmt == "reels":
        trial = bool(meta.get("instagram_trial"))
        try:
            container = reels_container(ig, token, reel, caption, trial=trial)
        except Exception as exc:  # noqa: BLE001
            if not trial or is_rate_limited(exc):
                raise
            # Conta sem Reels de teste liberado (ou API recusou): publica como Reels normal.
            print(f"INSTAGRAM_TRIAL_UNAVAILABLE: {exc}; publicando como Reels normal", flush=True)
            meta["instagram_trial"] = False
            container = reels_container(ig, token, reel, caption)
    else:
        urls = []
        for image in images[:10]:  # carrossel aceita até 10
            photo_id, url = staged_image_url(page_id, token, image)
            staged.append(photo_id)
            urls.append(url)
        if fmt == "carousel":
            children = [image_container(ig, token, url, alt_text(meta, i), is_carousel_item="true")
                        for i, url in enumerate(urls)]
            for child in children:
                wait_container(child, token, timeout=180)
            container = graph("POST", f"{ig}/media", token, data={
                "access_token": token, "media_type": "CAROUSEL", "children": ",".join(children),
                "caption": caption})["id"]
        else:
            container = image_container(ig, token, urls[0], alt_text(meta, 0), caption=caption)
    wait_container(container, token)
    return container


def _reservation(marker, meta):
    group = "story" if "story-" in marker else "extra" if "extra-" in marker else "feed"
    mode = "test-" if "-test-" in marker else ""
    return f"ig-attempt-{mode}{group}-{meta['date']}-{int(meta['slot']):02d}.json"


def _send_once(state, marker, meta, ig, token, container, caption=None):
    """Reserva persistente antes do único POST. Resposta incerta permite apenas leitura."""
    session, release, existing = state
    key = _reservation(marker, meta)
    if key in existing:
        raise RuntimeError("Envio já reservado. Conferir o Instagram antes de qualquer reenvio.")
    payload = {"date": meta["date"], "slot": meta["slot"], "recipe_id": meta["recipe_id"],
               "container": container, "github_run": os.getenv("GITHUB_RUN_ID", "")}
    record(session, release, key, payload)
    existing.add(key)
    try:
        return graph("POST", f"{ig}/media_publish", token,
                     data={"access_token": token, "creation_id": container})["id"]
    except Exception as exc:
        print(f"::warning::Instagram retornou {type(exc).__name__}. Reenvio bloqueado.")
        if caption:
            for delay in (12, 35):
                time.sleep(delay)
                try:
                    rows = graph("GET", f"{ig}/media?fields=id,caption,timestamp&limit=25", token)["data"]
                    for row in rows:
                        stamp = datetime.fromisoformat(row["timestamp"]).astimezone(ZoneInfo("America/Sao_Paulo"))
                        if str(stamp.date()) == str(meta["date"]) and row.get("caption", "").strip() == caption.strip():
                            print("INSTAGRAM_RECONCILED: publicação confirmada no perfil")
                            return row["id"]
                except Exception:
                    continue
        raise RuntimeError("Instagram sem confirmação. Reserva mantida para impedir duplicação.") from exc



def caption_experiment(text, day, slot):
    """Alterna pares de horários para incluir testes e Reels normais nos dois grupos."""
    import re
    from datetime import date
    without = (date.fromisoformat(str(day)).toordinal() + (int(slot) - 1) // 2) % 2 == 0
    if without:
        text = re.sub(r"(?<!\S)#[\w]+", "", text).strip()
    print("IG_CAPTION_GROUP:", "com_hashtags" if re.search(r"(?<!\S)#\w+", text) else "sem_hashtags")
    return text


def publish_post(meta, fmt, images, reel, caption, page_id, token, ig, state, test, staged,
                 marker=None, extra=None) -> None:
    session, release, existing = state
    caption = caption_experiment(caption, meta["date"], meta["slot"])
    marker = marker or instagram_marker_name(meta, test=test)
    if marker in existing or _reservation(marker, meta) in existing:
        print(f"INSTAGRAM_SKIP_DUPLICATE: {marker}")
        return
    quota = publishing_quota(ig, token)
    if quota and quota[0] >= quota[1]:
        raise RuntimeError(f"limite diário do Instagram atingido ({quota[0]}/{quota[1]}); tenta no próximo horário")
    container = with_rate_limit_retry(
        lambda: _prepare_container(meta, fmt, images, reel, caption, page_id, token, ig, staged), "INSTAGRAM_PREPARE")
    media_id = _send_once(state, marker, meta, ig, token, container, caption)
    link = f"https://www.instagram.com/{HANDLE.lstrip('@')}/"
    try:
        link = graph("GET", f"{media_id}?fields=permalink", token).get("permalink") or link
    except Exception as exc:
        print(f"INSTAGRAM_PERMALINK_WARNING: {exc}")
    record(session, release, marker, {
        "date": meta["date"], "slot": int(meta["slot"]), "recipe_id": meta["recipe_id"],
        "instagram_id": ig, "media_id": media_id, "format": fmt, "url": link, "test": test,
        "trial_reel": bool(meta.get("instagram_trial")) if fmt == "reels" else None,
        "uploaded_at": datetime.now(timezone.utc).isoformat(), "github_run": os.getenv("GITHUB_RUN_ID", ""),
        **(extra or {}),
    })
    kind = (" (teste)" if meta.get("instagram_trial") else " (normal)") if fmt == "reels" else ""
    print(f"INSTAGRAM_UPLOAD_OK: {link} ; formato={fmt}{kind} ; ledger={marker}")


def story_media(folder: Path, meta: dict) -> tuple[str, Path] | None:
    """Story deste horário (só 4–5 horários por dia têm): vídeo do Reels ou arte 9:16."""
    story = meta.get("instagram_story") or {}
    video = folder / str(story.get("video") or "")
    if story.get("video") and video.is_file():
        return "video", video
    image = folder / str(story.get("image") or "")
    if story.get("image") and image.is_file():
        return "image", image
    return None


def publish_story(meta, media, page_id, token, ig, state, test, staged) -> None:
    session, release, existing = state
    marker = story_marker_name(meta, test=test)
    if marker in existing or _reservation(marker, meta) in existing:
        print(f"INSTAGRAM_STORY_SKIP_DUPLICATE: {marker}")
        return
    kind, path = media

    def prepare_story() -> str:
        if kind == "video":
            container = reels_container(ig, token, path, "", story=True)
        else:
            photo_id, url = staged_image_url(page_id, token, path)
            staged.append(photo_id)
            container = graph("POST", f"{ig}/media", token, data={
                "access_token": token, "media_type": "STORIES", "image_url": url})["id"]
        wait_container(container, token)
        return container

    container = with_rate_limit_retry(prepare_story, "INSTAGRAM_STORY_PREPARE")
    media_id = _send_once(state, marker, meta, ig, token, container)
    record(session, release, marker, {
        "date": meta["date"], "slot": int(meta["slot"]), "recipe_id": meta["recipe_id"],
        "instagram_id": ig, "media_id": media_id, "story": (meta.get("instagram_story") or {}).get("kind"),
        "media": kind, "test": test, "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "github_run": os.getenv("GITHUB_RUN_ID", ""),
    })
    print(f"INSTAGRAM_STORY_OK: {media_id} ; tipo={(meta.get('instagram_story') or {}).get('kind')} ; "
          f"mídia={kind} ; ledger={marker}")


def channel_trial_reel(meta: dict) -> bool:
    """Reels do horário do canal: teste ou normal, intercalado com os extras (instagram_extra.trial_reel)."""
    try:
        from datetime import date as _date
        from instagram_extra import trial_reel
        from schedule_config import schedule_for
        day = _date.fromisoformat(str(meta["date"]))
        h, m = schedule_for(day)["times"][int(meta["slot"]) - 1]
        return trial_reel(day, h * 60 + m)
    except Exception as exc:  # noqa: BLE001
        print(f"INSTAGRAM_TRIAL_WARNING: {type(exc).__name__}: {exc}")
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--directory", type=Path, required=True)
    ap.add_argument("--date", default=os.getenv("VIDEO_DATE", "") or datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat())
    ap.add_argument("--slot", default=os.getenv("VIDEO_SLOT", ""))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true", help="Publicação de teste: registro instagram-test-, não ocupa horário")
    ap.add_argument("--story-only", action="store_true", help="Teste: publica só o Story do horário")
    args = ap.parse_args()

    folder, meta = find_post(args.directory, args.date, args.slot)
    fmt = meta.get("instagram_format")
    images = [folder / str(x) for x in meta.get("instagram_images") or []]
    images = [x for x in images if x.is_file()]
    reel = folder / str(meta.get("instagram_video") or "")
    if fmt == "reels" and not reel.is_file():
        fmt = "image" if images else None
    if fmt == "carousel" and len(images) < 2:
        fmt = "image" if images else None
    story = None
    if fmt!="reels":
        raise RuntimeError("Teste requer Reel")
    if args.story_only:
        fmt = None
    if not fmt and not story:
        print("INSTAGRAM_SKIPPED: nenhum conteúdo do Instagram gerado para este horário.")
        return 0
    meta = dict(meta, instagram_format=fmt)
    if fmt == "reels":
        meta["instagram_trial"] = channel_trial_reel(meta)
        print(f"INSTAGRAM_REELS_KIND: {'teste (trial)' if meta['instagram_trial'] else 'normal'}")
    caption = build_instagram_caption(meta) if fmt else ""
    if fmt:
        print(f"INSTAGRAM_READY: formato={fmt} imagens={len(images)} reels={reel.name if fmt == 'reels' else '-'}")
        print("INSTAGRAM_CAPTION_BEGIN\n" + caption + "\nINSTAGRAM_CAPTION_END")
    if story:
        print(f"INSTAGRAM_STORY_READY: tipo={(meta.get('instagram_story') or {}).get('kind')} "
              f"mídia={story[0]} arquivo={story[1].name}")
    page_id = os.getenv("FACEBOOK_PAGE_ID", "").strip()
    token = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    if args.dry_run:
        if page_id and token:
            try:
                page_token = resolve_page_token(page_id, token)
                check_instagram(page_id, page_token, token)
                publishing_quota(instagram_account(page_id, page_token), page_token)
            except Exception as exc:
                print(f"INSTAGRAM_CHECK_FAILED: {exc}")
        print("INSTAGRAM_DRY_RUN_OK: nada foi publicado no Instagram.")
        return 0
    if not page_id or not token:
        print("INSTAGRAM_SKIPPED: configure FACEBOOK_PAGE_ID e FACEBOOK_PAGE_TOKEN nos segredos do GitHub.")
        return 0

    staged, failed = [], False
    try:
        token = resolve_page_token(page_id, token)
        ig = instagram_account(page_id, token)
        state = youtube_release_state(meta)
        # Post e Story são independentes: um falhar nunca impede o outro (nem YouTube/Facebook).
        if fmt:
            try:
                publish_post(meta, fmt, images, reel, caption, page_id, token, ig, state, args.test, staged)
            except Exception as exc:
                failed = True
                print(f"::warning::INSTAGRAM_UPLOAD_FAILED: {type(exc).__name__}: {exc}")
                print(f"INSTAGRAM_UPLOAD_FAILED: {type(exc).__name__}: {exc}")
        if story:
            try:
                publish_story(meta, story, page_id, token, ig, state, args.test, staged)
            except Exception as exc:
                failed = True
                print(f"::warning::INSTAGRAM_STORY_FAILED: {type(exc).__name__}: {exc}")
                print(f"INSTAGRAM_STORY_FAILED: {type(exc).__name__}: {exc}")
    except Exception as exc:
        failed = True
        print(f"::warning::INSTAGRAM_UPLOAD_FAILED: {type(exc).__name__}: {exc}")
        print(f"INSTAGRAM_UPLOAD_FAILED: {type(exc).__name__}: {exc}")
    finally:
        for photo_id in staged:  # fotos auxiliares (não publicadas) da Página
            try:
                graph("DELETE", f"{photo_id}?access_token={token}", token)
            except Exception:
                pass
    return 1 if (failed and args.test) else 0


if __name__ == "__main__":
    raise SystemExit(main())
