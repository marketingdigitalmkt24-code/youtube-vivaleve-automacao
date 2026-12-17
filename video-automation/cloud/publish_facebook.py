#!/usr/bin/env python3
"""Publica o vídeo do horário na Página do Facebook do VivaLeve (Graph API).

* Vídeo da Página com texto de post (o link da descrição é clicável).
* Short (vertical): usa a versão "-facebook.mp4" que termina com "clique no link da
  descrição"; o vídeo horizontal já pede isso e serve para as duas redes.
* Link com rastreio: utm_source=facebook (o YouTube continua com utm_source=youtube).
* Registro próprio no ledger privado (facebook-uploaded-...): nunca publica duas vezes o
  mesmo horário; testes usam facebook-test-... e não ocupam horário.
* Falha no Facebook nunca derruba o YouTube (o workflow roda este passo depois).

Segredos: FACEBOOK_PAGE_ID e FACEBOOK_PAGE_TOKEN (token da Página com pages_manage_posts).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "affiliate"))
from publish_youtube_private import (build_seo_title, recipe_search_name, sanitize_public_description,  # noqa: E402
                                     youtube_marker_name, youtube_release_state)
from archive_github_release import request as github_request  # noqa: E402
from sales_copy import instagram_follow_line, selling_points  # noqa: E402
from youtube_agent_research import hashtag, hashtags_line  # noqa: E402

GRAPH_VERSION = os.getenv("FACEBOOK_GRAPH_VERSION", "v23.0").strip() or "v23.0"
FACEBOOK_SITE_URL = os.getenv(
    "FACEBOOK_SITE_URL",
    "https://viverleve.site/?utm_source=facebook&utm_medium=video&utm_campaign=vivaleve_facebook",
).strip()


def facebook_marker_name(metadata: dict, test: bool = False) -> str:
    name = youtube_marker_name(metadata).replace("youtube-uploaded-", "facebook-uploaded-", 1)
    return name.replace("facebook-uploaded-", "facebook-test-", 1) if test else name


def build_facebook_description(metadata: dict) -> str:
    from sales_copy import recipe_question
    name = recipe_search_name(metadata)
    parts = [
        f"{build_seo_title(metadata).replace(' | VivaLeve', '')}",
        "",
        f"👉 Receita completa de {name} no e-book VivaLeve: {FACEBOOK_SITE_URL}",
        "",
        *selling_points(metadata),
        "",
        f"Como fazer {name.lower()}? Veja a prévia em vídeo. O e-book traz as quantidades e o modo de preparo. "
        "Clique no link e conheça o e-book VivaLeve agora mesmo. 👇",
        FACEBOOK_SITE_URL,
        "",
        recipe_question(name),
        "Salve esta ideia para o próximo cardápio.",
        "",
        instagram_follow_line(),
        "",
        hashtags_line([hashtag(name), "#ReceitasFaceis", "#VivaLeve", "#ReceitaCaseira"], limit=4),
    ]
    return sanitize_public_description("\n".join(parts))


def build_facebook_open_post(metadata: dict) -> str:
    """Receita completa gratuita (post com imagens): receita escrita + link clicável do e-book."""
    from sales_copy import open_recipe_text
    name = recipe_search_name(metadata)
    parts = [
        f"{build_seo_title(metadata).replace(' | VivaLeve', '')}",
        "",
        f"📘 Mais de 1.000 receitas como esta no e-book VivaLeve: {FACEBOOK_SITE_URL}",
        "",
        *open_recipe_text(metadata),
        "",
        "Gostou? Clique no link e conheça o e-book VivaLeve, com mais de 1.000 receitas. 👇",
        FACEBOOK_SITE_URL,
        "",
        "Salve este post e siga a página VivaLeve para receber uma receita nova todos os dias.",
        "",
        instagram_follow_line(),
        "",
        hashtags_line([hashtag(name), "#ReceitasFaceis", "#VivaLeve", "#ReceitaCompleta"], limit=4),
    ]
    return sanitize_public_description("\n".join(parts))


def find_video(root: Path, day: str, slot: str) -> tuple[Path, dict]:
    found = []
    for video in sorted((root / day).glob("*.mp4")):
        sidecar = video.with_suffix(".json")
        if not sidecar.is_file():
            continue
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        if not slot or str(meta.get("slot")) == str(slot):
            found.append((video, meta))
    if len(found) != 1:
        raise SystemExit(f"Esperado 1 vídeo para data={day} slot={slot}; encontrados {len(found)}")
    video, meta = found[0]
    fb = video.parent / str(meta.get("facebook_video") or video.name)
    return (fb if fb.is_file() else video), meta


def graph(method: str, path: str, token: str, video_host: bool = False, **kwargs) -> dict:
    host = "graph-video.facebook.com" if video_host else "graph.facebook.com"
    response = requests.request(method, f"https://{host}/{GRAPH_VERSION}/{path}",
                                params={"access_token": token} if method == "GET" else None,
                                timeout=(30, 600), **kwargs)
    try:
        data = response.json()
    except ValueError:
        data = {"raw": response.text[:300]}
    if response.status_code >= 400 or "error" in data:
        error = data.get("error", data)
        if isinstance(error, dict):
            detail = (f"{error.get('message', '')} (code={error.get('code')}, subcode={error.get('error_subcode')}, "
                      f"type={error.get('type')})").replace("\n", " ")
        else:
            detail = str(error)
        raise RuntimeError(f"Facebook API {response.status_code}: {detail}")
    return data


def resolve_page_token(page_id: str, token: str) -> str:
    """Aceita token da Página ou de usuário: com token de usuário, busca o token da Página em /me/accounts.

    O token de Página obtido de um token de usuário de longa duração (60 dias) não expira.
    """
    me = graph("GET", "me?fields=id,name", token)
    if str(me.get("id")) == str(page_id):
        print("FACEBOOK_TOKEN_TYPE: token da Página")
        return token
    print("FACEBOOK_TOKEN_TYPE: token de usuário — buscando o token da Página em /me/accounts")
    accounts = graph("GET", "me/accounts?fields=id,name,access_token&limit=100", token)
    for page in accounts.get("data", []):
        if str(page.get("id")) == str(page_id) and page.get("access_token"):
            print(f"FACEBOOK_TOKEN_RESOLVED: token da Página '{page.get('name')}' obtido do token de usuário")
            return page["access_token"]
    raise RuntimeError("O token salvo não é da Página e o usuário não administra a Página configurada "
                       "(ou falta a permissão pages_show_list/pages_manage_posts).")


INSTAGRAM_PERMISSIONS = ("instagram_basic", "instagram_content_publish")


def check_instagram(page_id: str, page_token: str, user_token: str) -> dict | None:
    """Só leitura: Instagram profissional vinculado à Página e permissões do token."""
    page = graph("GET", f"{page_id}?fields=instagram_business_account{{id,username,name}},"
                         "connected_instagram_account{id,username}", page_token)
    account = page.get("instagram_business_account") or page.get("connected_instagram_account")
    try:
        granted = sorted(p["permission"] for p in graph("GET", "me/permissions", user_token).get("data", [])
                         if p.get("status") == "granted")
        print("TOKEN_PERMISSIONS: " + ", ".join(granted))
    except Exception as exc:
        print(f"TOKEN_PERMISSIONS_UNKNOWN: {exc}")
    if not account:
        print("INSTAGRAM_NOT_LINKED: nenhuma conta profissional do Instagram vinculada à Página "
              "(converta para Criador/Empresa e vincule em Página → Configurações → Contas vinculadas).")
        return None
    print(f"INSTAGRAM_LINKED: @{account.get('username')} (id {account.get('id')})")
    try:
        granted = {p["permission"] for p in graph("GET", "me/permissions", user_token).get("data", [])
                   if p.get("status") == "granted"}
        missing = [p for p in INSTAGRAM_PERMISSIONS if p not in granted]
        if missing:
            print("INSTAGRAM_PERMISSIONS_MISSING: " + ", ".join(missing))
        else:
            print("INSTAGRAM_PERMISSIONS_OK: " + ", ".join(INSTAGRAM_PERMISSIONS))
    except Exception as exc:  # token de Página não lista permissões
        print(f"INSTAGRAM_PERMISSIONS_UNKNOWN: {exc}")
    try:
        limit = graph("GET", f"{account['id']}/content_publishing_limit?fields=quota_usage,config", page_token)
        print(f"INSTAGRAM_PUBLISH_ACCESS_OK: {limit.get('data')}")
    except Exception as exc:
        print(f"INSTAGRAM_PUBLISH_ACCESS_FAILED: {exc}")
    return account


def record(session, release, marker: str, payload: dict) -> None:
    upload_base = release["upload_url"].split("{", 1)[0]
    github_request(session, "POST", f"{upload_base}?name={quote(marker, safe='')}",
                   headers={"Content-Type": "application/json"},
                   data=json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--directory", type=Path, required=True)
    ap.add_argument("--date", default=os.getenv("VIDEO_DATE", "") or datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat())
    ap.add_argument("--slot", default=os.getenv("VIDEO_SLOT", ""))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test", action="store_true", help="Publicação de teste: registro facebook-test-, não ocupa horário")
    args = ap.parse_args()

    video, meta = find_video(args.directory, args.date, args.slot)
    images = [video.parent / str(x) for x in meta.get("facebook_images") or []]
    images = [x for x in images if x.is_file()]
    as_images = meta.get("content_type") == "open_recipe" and len(images) >= 2
    description = build_facebook_open_post(meta) if as_images else build_facebook_description(meta)
    if as_images:
        print(f"FACEBOOK_IMAGE_POST: {len(images)} imagens (receita completa)")
    title = build_seo_title(meta)[:250]
    print(f"FACEBOOK_READY: {video.name} | {title} | {video.stat().st_size} bytes")
    print("FACEBOOK_DESCRIPTION_BEGIN\n" + description + "\nFACEBOOK_DESCRIPTION_END")
    page_id = os.getenv("FACEBOOK_PAGE_ID", "").strip()
    token = os.getenv("FACEBOOK_PAGE_TOKEN", "").strip()
    if args.dry_run:
        if page_id and token:
            # Só leitura: confere o token sem publicar nada.
            try:
                page_token = resolve_page_token(page_id, token)
                page = graph("GET", f"{page_id}?fields=name", page_token)
                print(f"FACEBOOK_TOKEN_OK: Página '{page.get('name')}' acessível para publicar.")
                try:
                    check_instagram(page_id, page_token, token)
                except Exception as exc:
                    print(f"INSTAGRAM_CHECK_FAILED: {exc}")
            except Exception as exc:
                print(f"::warning::FACEBOOK_TOKEN_INVALID: {exc}")
                print(f"FACEBOOK_TOKEN_INVALID: {exc}")
        print("FACEBOOK_DRY_RUN_OK: nada foi publicado no Facebook.")
        return 0

    if not page_id or not token:
        print("FACEBOOK_SKIPPED: configure FACEBOOK_PAGE_ID e FACEBOOK_PAGE_TOKEN nos segredos do GitHub.")
        return 0
    try:
        token = resolve_page_token(page_id, token)
        page = graph("GET", f"{page_id}?fields=name", token)
        print(f"FACEBOOK_PAGE_OK: {page.get('name')}")
        marker = facebook_marker_name(meta, test=args.test)
        session, release, existing = youtube_release_state(meta)
        if marker in existing:
            print(f"FACEBOOK_SKIP_DUPLICATE: {marker}")
            return 0
        if as_images:
            media = []
            for image in images:
                with image.open("rb") as handle:
                    photo = graph("POST", f"{page_id}/photos", token,
                                  data={"access_token": token, "published": "false"},
                                  files={"source": (image.name, handle, "image/jpeg")})
                media.append(photo["id"])
            data = {"access_token": token, "message": description}
            for i, media_id in enumerate(media):
                data[f"attached_media[{i}]"] = json.dumps({"media_fbid": media_id})
            result = graph("POST", f"{page_id}/feed", token, data=data)
            video_id = result.get("id")
            link = f"https://www.facebook.com/{video_id}"
        else:
            with video.open("rb") as handle:
                result = graph("POST", f"{page_id}/videos", token, video_host=True,
                               data={"access_token": token, "title": title, "description": description,
                                     "published": "true"},
                               files={"source": (video.name, handle, "video/mp4")})
            video_id = result.get("id")
            link = f"https://www.facebook.com/{page_id}/videos/{video_id}"
        if not video_id:
            raise RuntimeError(f"Facebook não retornou o ID da publicação: {result}")
        try:
            fields = "permalink_url"
            link = graph("GET", f"{video_id}?fields={fields}", token).get("permalink_url") or link
            if link.startswith("/"):
                link = "https://www.facebook.com" + link
        except Exception as exc:
            print(f"FACEBOOK_PERMALINK_WARNING: {exc}")
        record(session, release, marker, {
            "date": meta["date"], "slot": int(meta["slot"]), "recipe_id": meta["recipe_id"],
            "page_id": page_id, "video_id": video_id, "url": link, "test": args.test,
            "uploaded_at": datetime.now(timezone.utc).isoformat(), "github_run": os.getenv("GITHUB_RUN_ID", ""),
        })
        print(f"FACEBOOK_UPLOAD_OK: {link} ; ledger={marker}")
    except Exception as exc:
        # Nunca derruba o YouTube; o próximo horário tenta de novo.
        print(f"::warning::FACEBOOK_UPLOAD_FAILED: {type(exc).__name__}: {exc}")
        print(f"FACEBOOK_UPLOAD_FAILED: {type(exc).__name__}: {exc}")
        return 1 if args.test else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
