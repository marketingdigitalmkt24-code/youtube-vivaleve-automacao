#!/usr/bin/env python3
"""Validate and publish VivaLeve landscape recipe teasers after automated quality gates.

Scheduled releases publish publicly; validation pushes remain private.
Use --dry-run to validate the batch without OAuth credentials or API calls.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from urllib.parse import quote
from pathlib import Path

import requests
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "affiliate"))
from youtube_agent_research import (build_tags, choose_variant, hashtag, hashtags_line, load_learnings,
                                    log_seo, relevant_suggestions, remove_banned_words,
                                    research_keyword, seo_audit, trim_words)
from sales_copy import instagram_follow_line, selling_points
from archive_github_release import find_release_by_tag, find_releases_by_tag, list_release_asset_names, request as github_request


def validate_spoken_keyword(video: Path, metadata: dict) -> None:
    keyword = str(metadata.get("primary_keyword") or "").strip()
    spoken = str(metadata.get("spoken_keyword") or "").strip()
    subtitles = video.with_suffix(".srt")
    if not keyword or spoken.casefold() != keyword.casefold():
        raise RuntimeError("Palavra-chave principal ausente ou diferente da palavra-chave planejada para a narração.")
    if not subtitles.is_file():
        raise RuntimeError("Legenda sincronizada ausente para validar a palavra-chave falada.")
    # SRT cue numbers and timestamps may split a phrase across subtitle blocks.
    # Validate the spoken text after removing timing markup and normalizing punctuation.
    import re
    subtitle_lines = [
        line.strip() for line in subtitles.read_text(encoding="utf-8").splitlines()
        if line.strip() and "-->" not in line and not line.strip().isdigit()
    ]
    spoken_text = " ".join(subtitle_lines)
    normalize = lambda value: re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", value.casefold())).strip()
    if normalize(keyword) not in normalize(spoken_text):
        raise RuntimeError(f"A palavra-chave principal não aparece na legenda/narração: {keyword}")


def load_batch(root: Path, date_filter: str = "", slot_filter: str = "") -> list[tuple[Path, dict]]:
    """Select only this run's generated date/slot, not historical MP4s."""
    date_filter = date_filter or datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    batch = []
    for video in sorted(root.rglob("*.mp4")):
        metadata_path = video.with_suffix(".json")
        if not metadata_path.is_file():
            continue
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if date_filter and str(metadata.get("date", "")) != date_filter:
            continue
        if slot_filter and str(metadata.get("slot", "")) != slot_filter:
            continue
        if not metadata.get("title") or not metadata.get("recipe_id"):
            raise ValueError(f"Invalid metadata: {metadata_path}")
        if video.stat().st_size < 100_000:
            raise ValueError(f"Video is unexpectedly small: {video}")
        validate_spoken_keyword(video, metadata)
        batch.append((video, metadata))
    if not slot_filter and batch:
        batch.sort(key=lambda item: item[0].stat().st_mtime, reverse=True)
        batch = batch[:1]
    if len(batch) != 1:
        raise ValueError(f"Expected exactly 1 MP4 for date={date_filter or 'any'} slot={slot_filter or 'any'} in {root}; found {len(batch)}")
    return batch


def select_target_channel(channels: list[dict], expected_channel_id: str) -> dict:
    """Return only the configured channel; never fall back to the first OAuth result."""
    if not expected_channel_id:
        raise ValueError("YOUTUBE_CHANNEL_ID is required for real uploads")
    matches = [item for item in channels if item.get("id") == expected_channel_id]
    if len(matches) != 1:
        available = [item.get("id", "<missing-id>") for item in channels]
        raise RuntimeError(
            f"OAuth did not return configured channel {expected_channel_id}; "
            f"available channel IDs: {available}. No video was uploaded."
        )
    return matches[0]


def youtube_marker_name(metadata: dict) -> str:
    date = str(metadata.get("date", ""))
    slot = int(metadata.get("slot", 0))
    recipe_id = str(metadata.get("recipe_id", ""))
    if len(date) != 10 or not 1 <= slot <= 20 or not recipe_id:
        raise ValueError("YouTube idempotency requires ISO date, slot 1-20 and recipe_id")
    safe_recipe_id = re.sub(r"[^A-Za-z0-9_-]", "-", recipe_id)
    format_suffix = "-landscape" if metadata.get("video_format") == "landscape_16_9" else ""
    return f"youtube-uploaded-{date}-slot-{slot}-{safe_recipe_id}{format_suffix}.json"


def short_marker_name(metadata: dict) -> str:
    """Registro próprio do Short: não ocupa o horário do vídeo principal no monitor."""
    return youtube_marker_name(metadata).replace("youtube-uploaded-", "youtube-short-uploaded-", 1)


def build_short_title(metadata: dict) -> str:
    name = recipe_search_name(metadata)
    for candidate in (f"{name}: receita fácil #Shorts | VivaLeve", f"{name} #Shorts | VivaLeve"):
        if len(candidate) <= 100:
            return candidate
    return f"{trim_words(name, 100 - len(' #Shorts'))} #Shorts"


SHORT_CHANNEL_CTA = ("👉 Visite o nosso canal VivaLeve e acesse o link do site (no perfil do canal) "
                     "para conhecer o e-book com ingredientes, quantidades e passo a passo.")


def build_short_description(metadata: dict, main_video_id: str = "", research: dict | None = None) -> str:
    """Descrição de Short: chamada para visitar o canal e acessar o link do site (link não é clicável no Shorts)."""
    name = recipe_search_name(metadata)
    from sales_copy import recipe_question
    lower = name.lower()
    modifier = recipe_modifier(metadata, research)
    parts = [
        f"📘 Conheça o e-book VivaLeve com a receita completa de {name} 👉 {PUBLIC_SITE_URL}",
        f"Como fazer {lower}: veja a prévia desta receita {modifier} e confira os ingredientes em destaque.",
        recipe_question(name),
        "",
        *selling_points(metadata),
        "",
        SHORT_CHANNEL_CTA,
        "",
        "📘 E-BOOK VIVALEVE:",
        PUBLIC_SITE_URL,
        "",
        f"Gostou de {name}? Salve este Short, compartilhe com quem cozinha com você e inscreva-se no "
        "canal VivaLeve para receber novas receitas caseiras todos os dias.",
        "",
        instagram_follow_line(),
        "",
        hashtags_line(["#Shorts", hashtag(name), "#VivaLeve", "#ReceitasFaceis"], limit=4),
    ]
    return sanitize_public_description("\n".join(parts))


def upload_short(youtube, session, release, existing_names, metadata, video: Path,
                 main_video_id: str, channel_id: str, tags: list[str]) -> str | None:
    """Envia o Short derivado do horário (se gerado), com chamada para o canal e o link do site."""
    from make_short import short_path_for, shorts_slots
    short = short_path_for(video)
    from datetime import date as _date
    if int(metadata["slot"]) not in shorts_slots(_date.fromisoformat(str(metadata["date"]))) or not short.is_file():
        return None
    marker = short_marker_name(metadata)
    if marker in existing_names:
        print(f"YOUTUBE_SHORT_SKIP_DUPLICATE: {marker}")
        return None
    from googleapiclient.http import MediaFileUpload
    try:
        response = youtube.videos().insert(
            part="snippet,status",
            body={
                "snippet": {
                    "title": build_short_title(metadata)[:100],
                    "description": build_short_description(metadata, main_video_id)[:5000],
                    "categoryId": "26",
                    "tags": (["Shorts"] + tags)[:20],
                    "defaultLanguage": "pt-BR",
                    "defaultAudioLanguage": "pt-BR",
                },
                "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
            },
            media_body=MediaFileUpload(str(short), mimetype="video/mp4", resumable=True),
            notifySubscribers=False,
        ).execute()
        short_id = response.get("id")
        if not short_id:
            raise RuntimeError("YouTube não retornou ID do Short")
        record_youtube_upload(session, release, marker, metadata, short_id, channel_id, "public")
        print(f"YOUTUBE_SHORT_UPLOAD_OK: https://www.youtube.com/shorts/{short_id} -> principal {main_video_id}; ledger={marker}")
        return short_id
    except Exception as exc:
        # O Short nunca derruba o vídeo principal (ex.: cota diária esgotada).
        print(f"YOUTUBE_SHORT_WARNING: Short não enviado: {type(exc).__name__}: {exc}")
        return None


def has_youtube_marker(existing_names: set[str], marker_name: str) -> bool:
    return marker_name in existing_names


PRIVATE_TEST_PREFIX = "youtube-private-test-"


def ledger_marker_name(metadata: dict, privacy_status: str) -> str:
    """Testes privados ficam com prefixo próprio e nunca ocupam um horário de produção."""
    name = youtube_marker_name(metadata)
    if privacy_status != "public":
        return PRIVATE_TEST_PREFIX + name[len("youtube-uploaded-"):]
    return name


def slot_already_published(existing_names: set[str], metadata: dict) -> str | None:
    """Retorna o marcador público já existente para a mesma data/horário (qualquer receita)."""
    prefix = f"youtube-uploaded-{metadata['date']}-slot-{int(metadata['slot'])}-"
    matches = sorted(name for name in existing_names if name.startswith(prefix))
    return matches[0] if matches else None


def youtube_release_state(metadata: dict):
    repository = os.getenv("VIVALEVE_PRIVATE_REPOSITORY", "marketingdigitalmkt24-code/emagrecer-vivaleve").strip()
    token = os.getenv("VIVALEVE_SOURCE_TOKEN", "").strip() or os.getenv("GITHUB_TOKEN", "").strip()
    if not repository or not token:
        raise RuntimeError("GITHUB_REPOSITORY and GITHUB_TOKEN are required for YouTube duplicate protection")
    month_tag = f"vivaleve-archive-{str(metadata['date'])[:7]}"
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    releases = find_releases_by_tag(session, repository, month_tag)
    drafts = [item for item in releases if item.get("draft")]
    if not drafts:
        raise RuntimeError(f"Private draft archive {month_tag} not found; refusing YouTube upload")
    # Parte mais nova do arquivo do mês (o passo de arquivar abre a próxima quando enche).
    release = find_release_by_tag(session, repository, month_tag)
    # Preserve the duplicate-upload ledger across all releases sharing this tag.
    names = list_release_asset_names(session, repository, releases)
    return session, release, names


def record_youtube_upload(session, release: dict, marker_name: str, metadata: dict, video_id: str, channel_id: str, privacy_status: str):
    payload = {
        "date": metadata["date"],
        "slot": int(metadata["slot"]),
        "recipe_id": metadata["recipe_id"],
        "channel_id": channel_id,
        "video_id": video_id,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "privacy_status": privacy_status,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
        "github_run": os.getenv("GITHUB_RUN_ID", ""),
    }
    upload_base = release["upload_url"].split("{", 1)[0]
    upload_url = f"{upload_base}?name={quote(marker_name, safe='')}"
    for attempt in range(3):
        try:
            github_request(
                session, "POST", upload_url,
                headers={"Content-Type": "application/json"},
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            )
            return
        except Exception:
            # O vídeo já está no YouTube: insistir no ledger evita um reenvio duplicado.
            if attempt == 2:
                print(f"YOUTUBE_LEDGER_WRITE_FAILED: vídeo {video_id} publicado mas não registrado ({marker_name})")
                raise
            time.sleep(5 * (attempt + 1))


def find_uploaded_marker(youtube, uploads_playlist: str, marker: str) -> str | None:
    page_token = None
    while True:
        response = youtube.playlistItems().list(
            part="snippet", playlistId=uploads_playlist, maxResults=50, pageToken=page_token
        ).execute()
        for item in response.get("items", []):
            snippet = item.get("snippet", {})
            if marker in snippet.get("description", ""):
                resource = snippet.get("resourceId", {})
                return resource.get("videoId")
        page_token = response.get("nextPageToken")
        if not page_token:
            return None


def verify_uploaded_video(youtube, video_id: str, expected_channel_id: str, expected_privacy: str = "public") -> None:
    """Confirm YouTube persisted the upload on the intended channel with the requested visibility."""
    for attempt in range(5):
        response = youtube.videos().list(part="snippet,status", id=video_id).execute()
        items = response.get("items", [])
        if items:
            item = items[0]
            actual_channel = item.get("snippet", {}).get("channelId", "")
            actual_privacy = item.get("status", {}).get("privacyStatus", "")
            if actual_channel != expected_channel_id:
                raise RuntimeError(f"Upload verification failed: video {video_id} belongs to channel {actual_channel}, expected {expected_channel_id}.")
            if actual_privacy != expected_privacy:
                raise RuntimeError(f"Upload verification failed: video {video_id} privacy is {actual_privacy}, expected {expected_privacy}.")
            print(f"YOUTUBE_UPLOAD_VERIFIED: https://www.youtube.com/watch?v={video_id} | channel={actual_channel} | privacy={actual_privacy}", flush=True)
            return
        if attempt < 4:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"YouTube upload {video_id} was accepted but could not be read back for verification.")


PUBLIC_SITE_URL = "https://viverleve.site/?utm_source=youtube"


def sanitize_public_description(description: str) -> str:
    """Remove internal upload/ledger identifiers from any public-facing description."""
    forbidden = re.compile(
        r"VIVALEVE_UPLOAD_ID|UPLOAD_ID|Código interno|youtube-uploaded-",
        flags=re.IGNORECASE,
    )
    return "\n".join(
        line for line in str(description).splitlines()
        if not forbidden.search(line)
    ).strip()


def recipe_search_name(metadata: dict) -> str:
    """Nome da receita como as pessoas buscam, sem promessas de saúde (ex.: 'Emagrecedor')."""
    raw = str(metadata.get("primary_keyword") or metadata.get("title") or "receita prática")
    raw = re.sub(r"\s+", " ", raw.splitlines()[0] if raw.strip() else "receita prática").strip()
    return remove_banned_words(raw, "vivaleve")


def recipe_modifier(metadata: dict, research: dict | None = None) -> str:
    """'fácil', 'simples'... escolhido pelas buscas reais e pelo desempenho do canal."""
    options = ["fácil", "simples", "caseira", "prática"]
    found = [o for o in options
             if any(o.replace("á", "a") in str(sug).lower().replace("á", "a")
                    for sug in (research or {}).get("suggestions", []))]
    if found:
        return found[0]
    seed = sum(ord(c) for c in str(metadata.get("recipe_id") or metadata.get("title") or ""))
    seed += int(metadata.get("slot") or 0)
    return choose_variant("vivaleve", options, seed)


def build_seo_title(metadata: dict, research: dict | None = None) -> str:
    """Estilo dos vídeos que mais performam: nome em Title Case + emoji + gancho + marca.

    Horizontal: '... 🍳 Com Ovos e Cebola | VivaLeve' (senão '... 🍳 Receita Fácil | VivaLeve').
    Short: '... 🍳 Com Ovos e Cebola | VivaLeve' (ingredientes que não estão no nome).
    """
    from title_style import catchy_title, same_dish_is_trending, viral_hook
    name = recipe_search_name(metadata)
    names = metadata.get("ingredient_names") or metadata.get("ingredients") or []
    refs = metadata.get("trend_references") or []
    # Virais do mesmo prato em alta: o gancho deles vem primeiro; senão, os ingredientes.
    if metadata.get("content_type") == "open_recipe":
        from title_style import dish_emoji, title_case
        clean = title_case(name)
        for middle in (f" {dish_emoji(clean)} Receita Completa e Fácil", f" {dish_emoji(clean)} Receita Completa", ""):
            if len(clean + middle) <= 70:
                return f"{clean}{middle} | VivaLeve"
    title = catchy_title(name, names, vertical=metadata.get("video_format") == "vertical_9_16",
                         hook=viral_hook(refs), hook_first=same_dish_is_trending(refs))
    return remove_banned_words(title, "vivaleve") if has_banned_title(title) else title


def has_banned_title(title: str) -> bool:
    from youtube_agent_research import has_banned
    return has_banned(title, "vivaleve")


def build_seo_tags(metadata: dict, suggestions: list[str] | None = None) -> list[str]:
    """Tags da própria receita + buscas reais relacionadas; nunca termos de promessa de saúde."""
    name = recipe_search_name(metadata)
    lower = name.lower()
    ingredients = [str(item).strip() for item in (metadata.get("ingredients") or [])[:8]]
    return build_tags([
        name, f"receita de {lower}", f"como fazer {lower}", f"{lower} fácil",
        *(suggestions or [])[:8],
        "receita fácil", "receita caseira", "receitas caseiras", "VivaLeve",
        *ingredients, "receitas saudáveis", "alimentação equilibrada",
    ], max_tags=20, channel="vivaleve")


def build_open_recipe_description(metadata: dict, research: dict | None = None) -> str:
    """Receita completa gratuita: link do e-book no topo, receita escrita e chamada no fim."""
    from sales_copy import open_recipe_text
    name = recipe_search_name(metadata)
    link = description_link(metadata)
    parts = [
        f"📘 Mais de 1.000 receitas como esta no e-book VivaLeve 👉 {link}",
        f"Como fazer {name.lower()}: receita completa, com ingredientes e modo de preparo.",
        "",
        *open_recipe_text(metadata),
        "",
        "Gostou? No e-book VivaLeve você encontra mais de 1.000 receitas com passo a passo e dicas.",
        "📘 CONHEÇA O E-BOOK:",
        link,
        "",
        "Salve o vídeo, compartilhe com quem cozinha com você e inscreva-se no canal VivaLeve.",
        "",
        instagram_follow_line(),
        "",
        hashtags_line([hashtag(name), "#ReceitasFaceis", "#VivaLeve", "#ReceitaCompleta"], limit=4),
    ]
    return sanitize_public_description("\n".join(parts))


def description_link(metadata: dict) -> str:
    """Vídeo normal: página do e-book da receita; receita completa grátis: a Coleção 1.000 Receitas."""
    from sales_copy import ebook_link
    if metadata.get("content_type") == "open_recipe":
        return ebook_link("colecao-1000-receitas", fallback=PUBLIC_SITE_URL)
    return ebook_link(metadata.get("source_ebook") or metadata.get("ebook"), fallback=PUBLIC_SITE_URL)


def build_description(metadata: dict, research: dict | None = None) -> str:
    """Descrição de prévia: link do e-book no topo, busca 'como fazer' visível e sem spoilers."""
    if metadata.get("content_type") == "open_recipe":
        return build_open_recipe_description(metadata, research)
    link = description_link(metadata)
    name = recipe_search_name(metadata)
    from sales_copy import recipe_question
    lower = name.lower()
    modifier = recipe_modifier(metadata, research)
    parts = [
        f"📘 Receita completa de {name} no e-book VivaLeve 👉 {link}",
        f"Como fazer {lower}: veja a prévia desta receita {modifier} e confira os ingredientes em destaque.",
        recipe_question(name),
        "",
        *selling_points(metadata),
        "",
        "Este vídeo é uma prévia. A receita completa, com ingredientes, quantidades e modo de preparo "
        "detalhado, está no e-book VivaLeve. Abra o link para conferir o conteúdo e o preço do "
        "e-book.",
        "",
        "📘 ACESSE O E-BOOK E VEJA A RECEITA COMPLETA:",
        link,
        "",
        f"Gostou de {name}? Salve o vídeo, compartilhe com quem cozinha com você e inscreva-se no "
        "canal VivaLeve para receber uma receita nova todos os dias.",
        "",
        instagram_follow_line(),
        "",
        hashtags_line([hashtag(name), "#ReceitasFaceis", "#VivaLeve", "#ReceitaCaseira"], limit=4),
    ]
    return sanitize_public_description("\n".join(parts))

def resolve_privacy_status(publish_public: bool, explicit_approval: bool) -> str:
    if publish_public and not explicit_approval:
        raise PermissionError("Publicação pública exige autorização explícita nesta execução.")
    return "public" if publish_public else "private"


def require_real_uploads_enabled() -> None:
    """Fail closed unless both independent upload gates are explicitly enabled."""
    required_gates = ("YOUTUBE_UPLOAD_ENABLED", "YOUTUBE_REAL_UPLOADS_ALLOWED")
    disabled = [name for name in required_gates if os.getenv(name, "").strip().lower() != "true"]
    if disabled:
        raise PermissionError(
            "Uploads reais do YouTube estão desativados; habilite explicitamente os gates: "
            + ", ".join(disabled)
            + ". Mantenha o dry-run até a autorização humana."
        )


def is_publication_eligible(metadata: dict) -> bool:
    """Only a validated, captioned landscape teaser with an ebook CTA can publish automatically."""
    return (
        (
            (metadata.get("content_type") == "recipe_teaser" and metadata.get("full_recipe_disclosed") is False)
            # Receita completa só se for do catálogo aberto (nunca uma receita paga dos e-books).
            or (metadata.get("content_type") == "open_recipe"
                and str(metadata.get("recipe_id", "")).startswith("open-"))
        )
        and metadata.get("ebook_cta") is True
        and (metadata.get("video_format"), metadata.get("video_width"), metadata.get("video_height"))
        in (("landscape_16_9", 1920, 1080), ("vertical_9_16", 1080, 1920))
        and metadata.get("captions_synced") is True
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--date", default=os.getenv("VIDEO_DATE", ""))
    parser.add_argument("--slot", default=os.getenv("VIDEO_SLOT", ""))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--publish-public", action="store_true", help="Publicar publicamente; exige autorização explícita do workflow_dispatch.")
    args = parser.parse_args()
    if not args.dry_run:
        try:
            require_real_uploads_enabled()
        except PermissionError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
    try:
        privacy_status = resolve_privacy_status(args.publish_public, os.getenv("YOUTUBE_PUBLIC_PUBLISH_APPROVED", "").strip().lower() == "true")
    except PermissionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    try:
        batch = load_batch(args.directory, args.date, args.slot)
        # Public auto-publishing is allowed only for validated teaser assets.
        # Full recipes, missing ebook CTAs, wrong format, or unsynchronized captions fail closed.
        if not args.dry_run and privacy_status == "public":
            ineligible = [
                str(metadata.get("recipe_id") or video.name)
                for video, metadata in batch
                if not is_publication_eligible(metadata)
            ]
            if ineligible:
                raise PermissionError(
                    "Publicação automática bloqueada: vídeos fora dos critérios de teaser validado: "
                    + ", ".join(ineligible)
                )
        youtube = None
        if not args.dry_run:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build

            credentials = Credentials(
                token=None,
                refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
                token_uri="https://oauth2.googleapis.com/token",
                client_id=os.environ["YOUTUBE_CLIENT_ID"],
                client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
                scopes=[
                    "https://www.googleapis.com/auth/youtube.upload",
                    "https://www.googleapis.com/auth/youtube.readonly",
                ],
            )
            youtube = build("youtube", "v3", credentials=credentials, cache_discovery=False)
            expected_channel_id = os.environ.get("YOUTUBE_CHANNEL_ID", "").strip()
            channels = youtube.channels().list(part="id,contentDetails", mine=True).execute()
            channel = select_target_channel(channels.get("items", []), expected_channel_id)
            uploads_playlist = channel["contentDetails"]["relatedPlaylists"]["uploads"]
            print(f"YOUTUBE_TARGET_CHANNEL_OK: {expected_channel_id}")
            channel_id = channel["id"]

        for video, metadata in batch:
            # YouTube Agent Skill: buscas reais da receita, filtradas sem promessas de saúde.
            search_name = recipe_search_name(metadata)
            research = research_keyword(search_name, "vivaleve",
                                        extra_seeds=[f"receita de {search_name}", f"como fazer {search_name}"])
            suggestions = relevant_suggestions(research, search_name, "vivaleve", load_learnings("vivaleve"))
            title = build_seo_title(metadata, research)
            if metadata.get("video_format") == "vertical_9_16":
                # Link da descrição não é clicável no Shorts: chama para o canal e o link do site.
                description = build_short_description(metadata, research=research)
            else:
                description = build_description(metadata, research)
            thumbnail = video.with_suffix(".jpg")
            if not thumbnail.is_file():
                raise FileNotFoundError(f"Missing YouTube thumbnail: {thumbnail}")
            tags = build_seo_tags(metadata, suggestions)
            audit_link = PUBLIC_SITE_URL if metadata.get("video_format") == "vertical_9_16" else description_link(metadata)
            try:  # confere se a página do e-book abre (só registra; nunca impede o upload)
                status = requests.get(audit_link, timeout=20, allow_redirects=True).status_code
            except Exception as exc:  # noqa: BLE001
                status = type(exc).__name__
            print(f"DESCRIPTION_LINK: {audit_link} status={status}")
            log_seo(seo_audit(title, description, tags, search_name, link=audit_link,
                              channel="vivaleve", suffix=" | VivaLeve"), research)
            print(f"READY: {video.name} | {title} | thumbnail={thumbnail.name} | {video.stat().st_size} bytes")
            from make_short import short_path_for, shorts_slots
            if int(metadata["slot"]) in shorts_slots(datetime.fromisoformat(str(metadata["date"])).date()) and short_path_for(video).is_file():
                print(f"SHORT_READY: {short_path_for(video).name} | {build_short_title(metadata)}")
            if args.dry_run:
                continue

            marker_name = ledger_marker_name(metadata, privacy_status)
            marker = f"VIVALEVE_UPLOAD_ID:{metadata['date']}:{int(metadata['slot'])}:{metadata['recipe_id']}"
            if metadata.get("video_format") == "landscape_16_9":
                marker += ":landscape"
            session, release, existing_names = youtube_release_state(metadata)
            if has_youtube_marker(existing_names, marker_name):
                print(f"YOUTUBE_SKIP_DUPLICATE: {marker_name}")
                continue
            if privacy_status == "public":
                occupied = slot_already_published(existing_names, metadata)
                if occupied:
                    print(f"YOUTUBE_SKIP_SLOT_ALREADY_PUBLISHED: {occupied}")
                    continue

            existing_video_id = find_uploaded_marker(youtube, uploads_playlist, marker)
            if existing_video_id:
                record_youtube_upload(session, release, marker_name, metadata, existing_video_id, channel_id, privacy_status)
                print(f"YOUTUBE_LEDGER_REPAIRED: {existing_video_id} ({marker_name})")
                if privacy_status == "public":
                    upload_short(youtube, session, release, existing_names, metadata, video,
                                 existing_video_id, channel_id, tags)
                continue

            from googleapiclient.http import MediaFileUpload

            # The upload ID stays only in the private GitHub Release ledger.
            # Sanitize again at the final boundary before sending data to YouTube.
            description = sanitize_public_description(description)[:5000]
            upload_request = youtube.videos().insert(
                part="snippet,status",
                body={
                    "snippet": {
                        "title": title[:100],
                        "description": description[:5000],
                        "categoryId": "26",
                        "tags": tags[:20],
                        "defaultLanguage": "pt-BR",
                        "defaultAudioLanguage": "pt-BR",
                    },
                    "status": {
                        "privacyStatus": privacy_status,
                        "selfDeclaredMadeForKids": False,
                    },
                },
                media_body=MediaFileUpload(str(video), mimetype="video/mp4", resumable=True),
                # Público: avisa os inscritos (primeiras visualizações ajudam a busca orgânica).
                notifySubscribers=privacy_status == "public",
            )
            response = upload_request.execute()
            video_id = response.get("id")
            if not video_id:
                raise RuntimeError(f"YouTube did not return a video ID for {video.name}")
            try:
                youtube.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(str(thumbnail), mimetype="image/jpeg"),
                ).execute()
                print(f"YOUTUBE_THUMBNAIL_SET: {video_id}")
            except Exception as exc:
                # Antes uma recusa da thumbnail abortava sem registrar o ledger e o próximo
                # disparo reenviava o mesmo vídeo. Agora o vídeo é registrado e só alertamos.
                print(f"YOUTUBE_THUMBNAIL_WARNING: vídeo {video_id} enviado sem thumbnail personalizada: {exc}")
            # Registrar antes de verificar: se a verificação falhar, um novo disparo não reenvia o vídeo.
            record_youtube_upload(session, release, marker_name, metadata, video_id, channel_id, privacy_status)
            verify_uploaded_video(youtube, video_id, channel_id, privacy_status)
            print(f"YOUTUBE_{privacy_status.upper()}_UPLOAD_OK: {video_id}; ledger={marker_name}")
            if privacy_status == "public":
                # Playlist temática + legenda pesquisável (opcional, nunca derruba o upload).
                from youtube_extras import apply_extras
                apply_extras(video_id, video, metadata, search_name)
                upload_short(youtube, session, release, existing_names, metadata, video,
                             video_id, channel_id, tags)

        if args.dry_run:
            print("DRY RUN OK: 1 video and metadata validated; no OAuth or upload performed.")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
