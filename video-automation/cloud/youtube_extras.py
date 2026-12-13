"""Extras de SEO depois do upload: playlist temática e legenda (.srt) como faixa de legenda.

Por que ajuda:
  * Playlists com nome de busca ("Receitas de Salada Fácil") aparecem na busca do YouTube e do
    Google e fazem o espectador assistir o próximo vídeo do canal (sessão mais longa).
  * A legenda enviada como faixa (e não só gravada na imagem) é texto que o YouTube e o Google
    leem: o nome do prato falado vira palavra-chave indexada.

Exige um token com o escopo ``youtube.force-ssl``: o segredo YOUTUBE_MANAGE_REFRESH_TOKEN (gerado só pelo
navegador, ver docs/youtube-playlists-legendas.md) ou o próprio YOUTUBE_REFRESH_TOKEN, se já tiver o escopo
(verificado na hora pela resposta do Google). Sem nenhum dos dois, fica desligado.
Qualquer falha só gera aviso: nunca derruba o upload.
"""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

MANAGE_SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"

# (regex no nome do prato, título da playlist, descrição) — primeira que casar vence.
PLAYLISTS = [
    (r"suco|vitamina|smoothie|shake|limonada|detox|ch[aá]\b|shot",
     "Sucos, Vitaminas e Smoothies Fáceis | VivaLeve",
     "Receitas de sucos naturais, vitaminas e smoothies fáceis de fazer em casa."),
    (r"salada", "Receitas de Salada Fácil | VivaLeve",
     "Saladas fáceis e coloridas para o almoço e o jantar: receitas caseiras do canal VivaLeve."),
    (r"sopa|caldo|creme de", "Sopas e Caldos Caseiros | VivaLeve",
     "Receitas de sopas e caldos caseiros fáceis para o dia a dia."),
    (r"panqueca|tapioca|crepioca|omelete|ovos?\b|mingau|aveia|overnight|granola|bowl|p[aã]o|torrada|caf[eé]",
     "Receitas para o Café da Manhã | VivaLeve",
     "Ideias de café da manhã fáceis e rápidas: panquecas, tapiocas, omeletes, bowls e mais."),
    (r"mousse|sorvete|pudim|doce|brigadeiro|bolo|cookie|biscoito|torta doce|sobremesa",
     "Sobremesas Fáceis | VivaLeve",
     "Receitas de sobremesas e doces caseiros fáceis de fazer."),
    (r"wrap|sandu[ií]che|lanche|hamb[uú]rguer|espetinho|petisco|chips|snack",
     "Lanches Fáceis e Rápidos | VivaLeve",
     "Receitas de lanches caseiros fáceis e rápidos."),
]
DEFAULT_PLAYLIST = ("Almoço e Jantar Fácil | VivaLeve",
                    "Receitas caseiras fáceis para o almoço e o jantar do dia a dia.")
OPEN_RECIPE_PLAYLIST = ("Receitas Completas Grátis | VivaLeve",
                        "Receitas completas com ingredientes e modo de preparo, de graça, no canal VivaLeve.")


# Escopos que permitem criar playlists e enviar legendas.
MANAGE_SCOPES_OK = {MANAGE_SCOPE, "https://www.googleapis.com/auth/youtube",
                    "https://www.googleapis.com/auth/youtubepartner"}


def granted_scopes(refresh_token: str, client_id: str, client_secret: str) -> set[str]:
    """Escopos que um refresh token realmente tem (a resposta do Google traz 'scope')."""
    import requests
    response = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": client_id, "client_secret": client_secret,
        "refresh_token": refresh_token, "grant_type": "refresh_token"}, timeout=20)
    response.raise_for_status()
    return set(str(response.json().get("scope", "")).split())


def manage_credentials() -> tuple[str, str, str] | None:
    """(refresh_token, client_id, client_secret) com permissão de playlists/legendas, ou None.

    Usa o segredo próprio YOUTUBE_MANAGE_REFRESH_TOKEN; sem ele, verifica se o token do upload
    (YOUTUBE_REFRESH_TOKEN) já tem um escopo que permite (assim nada precisa ser configurado).
    """
    manage = os.getenv("YOUTUBE_MANAGE_REFRESH_TOKEN", "").strip()
    if manage:
        return (manage, os.getenv("YOUTUBE_MANAGE_CLIENT_ID") or os.environ["YOUTUBE_CLIENT_ID"],
                os.getenv("YOUTUBE_MANAGE_CLIENT_SECRET") or os.environ["YOUTUBE_CLIENT_SECRET"])
    main = (os.getenv("YOUTUBE_REFRESH_TOKEN", "").strip(), os.getenv("YOUTUBE_CLIENT_ID", ""),
            os.getenv("YOUTUBE_CLIENT_SECRET", ""))
    if not all(main):
        return None
    scopes = granted_scopes(*main)
    print("YOUTUBE_UPLOAD_TOKEN_SCOPES: " + " ".join(sorted(s.rsplit("/", 1)[-1] for s in scopes)))
    return main if scopes & MANAGE_SCOPES_OK else None


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()


def playlists_for(metadata: dict, recipe_name: str) -> list[tuple[str, str]]:
    """Playlists do vídeo: a do tipo de prato e, para receita completa, a de receitas grátis."""
    head = re.split(r"\s(?:com|de)\s", _fold(recipe_name), maxsplit=1)[0]
    chosen = DEFAULT_PLAYLIST
    for text in (head, _fold(recipe_name)):
        match = next(((title, desc) for pattern, title, desc in PLAYLISTS if re.search(_fold(pattern), text)), None)
        if match:
            chosen = match
            break
    result = [chosen]
    if metadata.get("content_type") == "open_recipe":
        result.insert(0, OPEN_RECIPE_PLAYLIST)
    return result


def find_or_create_playlist(youtube, title: str, description: str) -> str:
    page_token = None
    while True:
        response = youtube.playlists().list(part="snippet", mine=True, maxResults=50,
                                            pageToken=page_token).execute()
        for item in response.get("items", []):
            if item.get("snippet", {}).get("title", "").strip() == title:
                return item["id"]
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    created = youtube.playlists().insert(part="snippet,status", body={
        "snippet": {"title": title, "description": description, "defaultLanguage": "pt-BR"},
        "status": {"privacyStatus": "public"},
    }).execute()
    print(f"YOUTUBE_PLAYLIST_CREATED: {created['id']} | {title}")
    return created["id"]


def add_to_playlists(youtube, video_id: str, metadata: dict, recipe_name: str) -> None:
    for title, description in playlists_for(metadata, recipe_name):
        try:
            playlist_id = find_or_create_playlist(youtube, title, description)
            youtube.playlistItems().insert(part="snippet", body={"snippet": {
                "playlistId": playlist_id,
                "resourceId": {"kind": "youtube#video", "videoId": video_id},
                "position": 0,  # vídeo novo no topo da playlist
            }}).execute()
            print(f"YOUTUBE_PLAYLIST_ADDED: {video_id} -> {title}")
        except Exception as exc:  # noqa: BLE001 - extra opcional
            print(f"YOUTUBE_PLAYLIST_WARNING: {title}: {exc}")


def upload_captions(youtube, video_id: str, srt: Path) -> None:
    if not srt.is_file() or srt.stat().st_size == 0:
        print(f"YOUTUBE_CAPTIONS_SKIPPED: {srt.name} não encontrado")
        return
    from googleapiclient.http import MediaFileUpload
    try:
        youtube.captions().insert(
            part="snippet",
            body={"snippet": {"videoId": video_id, "language": "pt-BR", "name": "Português",
                              "isDraft": False}},
            media_body=MediaFileUpload(str(srt), mimetype="application/octet-stream"),
        ).execute()
        print(f"YOUTUBE_CAPTIONS_SET: {video_id}")
    except Exception as exc:  # noqa: BLE001 - extra opcional
        print(f"YOUTUBE_CAPTIONS_WARNING: {video_id}: {exc}")


def manage_client():
    """Cliente com permissão de playlists/legendas, ou None se nenhum token tiver o escopo."""
    found = manage_credentials()
    if not found:
        return None
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    refresh_token, client_id, client_secret = found
    credentials = Credentials(token=None, refresh_token=refresh_token,
                              token_uri="https://oauth2.googleapis.com/token",
                              client_id=client_id, client_secret=client_secret)
    return build("youtube", "v3", credentials=credentials, cache_discovery=False)


def apply_extras(video_id: str, video: Path, metadata: dict, recipe_name: str) -> None:
    """Playlist + legenda depois de um upload público. Nunca levanta exceção."""
    try:
        youtube = manage_client()
    except Exception as exc:  # noqa: BLE001
        print(f"YOUTUBE_EXTRAS_WARNING: cliente indisponível: {exc}")
        return
    if youtube is None:
        print("YOUTUBE_EXTRAS_SKIPPED: nenhum token com escopo youtube.force-ssl (ver docs/youtube-playlists-legendas.md)")
        return
    add_to_playlists(youtube, video_id, metadata, recipe_name)
    # A faixa de legenda custa 400 unidades da cota diária (10.000) do YouTube. Com 12–15
    # vídeos/dia ela esgotava a cota antes dos últimos horários (12/12/2026), então vai só nos
    # vídeos normais, que dependem de busca; os Shorts relâmpago já têm a legenda no vídeo.
    if captions_worth_quota(metadata):
        upload_captions(youtube, video_id, video.with_suffix(".srt"))
    else:
        print(f"YOUTUBE_CAPTIONS_SKIPPED: {video_id} é Short (legenda já no vídeo; poupa 400 unidades de cota)")


def captions_worth_quota(metadata: dict) -> bool:
    return metadata.get("video_format") != "vertical_9_16"


def check_access() -> int:
    """Teste do workflow: lista playlists com o token novo (não cria nem altera nada)."""
    youtube = manage_client()
    if youtube is None:
        print("YOUTUBE_MANAGE_CHECK_FAILED: o token atual não tem permissão de playlists/legendas; "
              "siga docs/youtube-playlists-legendas.md para criar YOUTUBE_MANAGE_REFRESH_TOKEN")
        return 1
    channel = youtube.channels().list(part="snippet", mine=True).execute().get("items", [])
    playlists = youtube.playlists().list(part="snippet", mine=True, maxResults=50).execute().get("items", [])
    name = channel[0]["snippet"]["title"] if channel else "?"
    channel_id = channel[0]["id"] if channel else "?"
    print(f"YOUTUBE_MANAGE_CHECK_OK: canal {name} ({channel_id}) | {len(playlists)} playlists")
    expected = os.getenv("YOUTUBE_CHANNEL_ID", "").strip()
    if expected and channel_id != expected:
        print(f"YOUTUBE_MANAGE_CHECK_FAILED: o token é de outro canal (esperado {expected})")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(check_access())
