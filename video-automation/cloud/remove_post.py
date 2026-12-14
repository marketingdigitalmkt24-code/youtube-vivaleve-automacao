"""Apaga UM post publicado por engano (YouTube, Facebook e/ou Instagram), só por pedido manual.

Usado pelo workflow `vivaleve-remove-post.yml` (botão manual com confirmação "APAGAR").
Confere antes que o vídeo do YouTube é do canal VivaLeve. O registro (ledger) do horário é mantido,
para o horário não ser publicado de novo automaticamente.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from publish_facebook import GRAPH_VERSION, graph, resolve_page_token  # noqa: E402

CHANNEL_ID = os.getenv("YOUTUBE_CHANNEL_ID", "UCY3xA7DHiiD-8gTeVAcWNgg")


def youtube_access_token(refresh: str, client_id: str, client_secret: str) -> str:
    response = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": client_id, "client_secret": client_secret, "refresh_token": refresh,
        "grant_type": "refresh_token"}, timeout=30)
    response.raise_for_status()
    return response.json()["access_token"]


def delete_youtube(video_id: str) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise SystemExit(f"ID do YouTube inválido: {video_id!r}")
    tokens = [(os.getenv("YOUTUBE_REFRESH_TOKEN", ""), os.getenv("YOUTUBE_CLIENT_ID", ""),
               os.getenv("YOUTUBE_CLIENT_SECRET", "")),
              (os.getenv("YOUTUBE_MANAGE_REFRESH_TOKEN", ""),
               os.getenv("YOUTUBE_MANAGE_CLIENT_ID") or os.getenv("YOUTUBE_CLIENT_ID", ""),
               os.getenv("YOUTUBE_MANAGE_CLIENT_SECRET") or os.getenv("YOUTUBE_CLIENT_SECRET", ""))]
    for refresh, client_id, secret in tokens:
        if not refresh:
            continue
        headers = {"Authorization": f"Bearer {youtube_access_token(refresh, client_id, secret)}"}
        info = requests.get("https://www.googleapis.com/youtube/v3/videos", headers=headers,
                            params={"part": "snippet", "id": video_id}, timeout=30).json()
        items = info.get("items") or []
        if not items:
            print(f"YOUTUBE_REMOVE_SKIPPED: {video_id} não encontrado (já apagado?)")
            return True
        if items[0]["snippet"].get("channelId") != CHANNEL_ID:
            raise SystemExit(f"{video_id} não é do canal VivaLeve; nada apagado")
        title = items[0]["snippet"].get("title", "")
        response = requests.delete("https://www.googleapis.com/youtube/v3/videos", headers=headers,
                                   params={"id": video_id}, timeout=30)
        if response.status_code == 204:
            print(f"YOUTUBE_REMOVED: {video_id} ({title})")
            return True
        print(f"YOUTUBE_REMOVE_ATTEMPT_FAILED: HTTP {response.status_code} {response.text[:200]}")
    print(f"YOUTUBE_REMOVE_FAILED: {video_id}")
    return False


def graph_delete(object_id: str, token: str) -> None:
    response = requests.delete(f"https://graph.facebook.com/{GRAPH_VERSION}/{object_id}",
                               params={"access_token": token}, timeout=60)
    data = response.json() if response.content else {}
    if response.status_code >= 400 or "error" in data or data.get("success") is False:
        error = data.get("error", data)
        raise RuntimeError(f"HTTP {response.status_code}: {error.get('message', error) if isinstance(error, dict) else error}")


def delete_facebook(video_id: str, page_token: str) -> bool:
    if not video_id.isdigit():
        raise SystemExit(f"ID do Facebook inválido: {video_id!r}")
    try:
        graph_delete(video_id, page_token)
        print(f"FACEBOOK_REMOVED: {video_id}")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"FACEBOOK_REMOVE_FAILED: {video_id}: {exc}")
        return False


def delete_instagram(url: str, page_id: str, page_token: str) -> bool:
    match = re.search(r"instagram\.com/(?:reel|p)/([A-Za-z0-9_-]+)", url)
    if not match:
        raise SystemExit(f"Link do Instagram inválido: {url!r}")
    code = match.group(1)
    try:
        ig = graph("GET", f"{page_id}?fields=instagram_business_account", page_token)["instagram_business_account"]["id"]
        after, media_id = "", None
        for _ in range(5):
            page = graph("GET", f"{ig}/media?fields=id,permalink&limit=50{'&after=' + after if after else ''}",
                         page_token)
            media_id = next((m["id"] for m in page.get("data", []) if f"/{code}/" in m.get("permalink", "")), None)
            after = ((page.get("paging") or {}).get("cursors") or {}).get("after", "")
            if media_id or not after:
                break
        if not media_id:
            print(f"INSTAGRAM_REMOVE_SKIPPED: {code} não encontrado (já apagado?)")
            return True
        graph_delete(media_id, page_token)
        print(f"INSTAGRAM_REMOVED: {code} (media {media_id})")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"INSTAGRAM_REMOVE_FAILED: {code}: {exc} — apague pelo app (… → Excluir)")
        return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--youtube", default="")
    parser.add_argument("--facebook", default="")
    parser.add_argument("--instagram", default="")
    args = parser.parse_args()
    ok = True
    if args.youtube.strip():
        ok &= delete_youtube(args.youtube.strip())
    if args.facebook.strip() or args.instagram.strip():
        page_id = os.environ["FACEBOOK_PAGE_ID"].strip()
        page_token = resolve_page_token(page_id, os.environ["FACEBOOK_PAGE_TOKEN"].strip())
        if args.facebook.strip():
            ok &= delete_facebook(args.facebook.strip(), page_token)
        if args.instagram.strip():
            ok &= delete_instagram(args.instagram.strip(), page_id, page_token)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
