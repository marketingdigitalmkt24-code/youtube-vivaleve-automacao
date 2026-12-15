#!/usr/bin/env python3
"""Archive one VivaLeve MP4 and its JSON sidecar in a private monthly GitHub Release; regression-tested.

Uses the workflow-provided GITHUB_TOKEN; no extra credential is required.
The release remains a draft in this private repository.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import quote

import requests

API = "https://api.github.com"
USER_SUPPLIED_AI_SOURCE = "taaft_ai_generated_user_supplied"  # bypasses only the inapplicable footage-plan requirement


def request(session: requests.Session, method: str, url: str, **kwargs):
    response = session.request(method, url, timeout=90, **kwargs)
    if not response.ok:
        detail = response.text[:1000]
        raise RuntimeError(f"GitHub API {method} {url} failed ({response.status_code}): {detail}")
    return response


# O GitHub aceita no máximo 1.000 arquivos por release: o arquivo do mês continua em
# "<tag>-p2", "<tag>-p3"... e quem lê o ledger junta todas as partes.
MAX_RELEASE_ASSETS = 1000
ROLLOVER_MARGIN = 40  # vídeo + sidecars + marcadores de YouTube/Facebook/Instagram/Story do horário


def tag_matches(tag_name: str, tag: str) -> bool:
    """O tag do mês ou uma de suas partes (vivaleve-archive-2026-12, vivaleve-archive-2026-12-p2...)."""
    return tag_name == tag or bool(re.fullmatch(re.escape(tag) + r"-p\d+", str(tag_name or "")))


def find_releases_by_tag(session: requests.Session, repository: str, tag: str):
    """Return every release matching a tag (and its -pN parts), including drafts, across all API pages."""
    page = 1
    matches = []
    while True:
        releases = request(
            session, "GET",
            f"{API}/repos/{repository}/releases?per_page=100&page={page}",
        ).json()
        matches.extend(release for release in releases if tag_matches(release.get("tag_name"), tag))
        if len(releases) < 100:
            break
        page += 1
    return matches


def find_release_by_tag(session: requests.Session, repository: str, tag: str):
    """Choose the newest draft deterministically, falling back to newest matching release."""
    matches = find_releases_by_tag(session, repository, tag)
    if not matches:
        return None
    drafts = [release for release in matches if release.get("draft")]
    candidates = drafts or matches
    return max(candidates, key=lambda release: (part_number(release.get("tag_name", "")), release.get("created_at", "")))


def part_number(tag_name: str) -> int:
    match = re.search(r"-p(\d+)$", str(tag_name or ""))
    return int(match.group(1)) if match else 1


def asset_count(release: dict) -> int:
    return len(release.get("assets") or [])


def writable_release(session: requests.Session, repository: str, tag: str, month: str, needed: int = ROLLOVER_MARGIN):
    """Parte mais recente do arquivo do mês; abre a próxima parte quando ela está quase cheia."""
    release = find_release_by_tag(session, repository, tag)
    if release is not None:  # conta pelos arquivos de verdade (a listagem de releases pode vir resumida)
        release["assets"] = [{"name": n} for n in list_release_asset_names(session, repository, [release])]
    if release is not None and release.get("draft") and asset_count(release) + needed <= MAX_RELEASE_ASSETS:
        return release
    if release is not None and not release.get("draft"):
        return release
    number = part_number(release["tag_name"]) + 1 if release is not None else 1
    new_tag = tag if number == 1 else f"{tag}-p{number}"
    created = request(
        session, "POST", f"{API}/repos/{repository}/releases",
        json={
            "tag_name": new_tag, "target_commitish": "main",
            "name": f"VivaLeve — arquivo {month}" + (f" (parte {number})" if number > 1 else ""),
            "body": f"Arquivo mensal privado dos vídeos VivaLeve gerados automaticamente em {month}."
                    + (f" Parte {number}: a anterior chegou perto do limite de {MAX_RELEASE_ASSETS} arquivos." if number > 1 else ""),
            "draft": True, "prerelease": True,
        },
    ).json()
    created.setdefault("assets", [])
    print(f"PRIVATE_RELEASE_CREATED: {new_tag}")
    return created


def list_release_asset_names(session: requests.Session, repository: str, releases: list[dict]) -> set[str]:
    """Collect asset names across every matching release to preserve idempotency ledgers."""
    names = set()
    for release in releases:
        page = 1
        while True:
            assets = request(
                session, "GET",
                f"{API}/repos/{repository}/releases/{release['id']}/assets?per_page=100&page={page}",
            ).json()
            names.update(asset["name"] for asset in assets)
            if len(assets) < 100:
                break
            page += 1
    return names


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--date", default=os.getenv("VIDEO_DATE", ""))
    parser.add_argument("--slot", default=os.getenv("VIDEO_SLOT", ""))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    args.date = args.date or datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    try:
        videos = []
        for candidate in sorted(args.directory.rglob("*.mp4")):
            candidate_sidecar = candidate.with_suffix(".json")
            if not candidate_sidecar.is_file():
                continue
            candidate_metadata = json.loads(candidate_sidecar.read_text(encoding="utf-8"))
            if args.date and str(candidate_metadata.get("date", "")) != args.date:
                continue
            if args.slot and str(candidate_metadata.get("slot", "")) != args.slot:
                continue
            videos.append((candidate, candidate_metadata))
        if not args.slot and videos:
            videos.sort(key=lambda item: item[0].stat().st_mtime, reverse=True)
            videos = videos[:1]
        if len(videos) != 1:
            raise ValueError(f"Expected exactly one MP4 for date={args.date or 'any'} slot={args.slot or 'any'}; found {len(videos)}")
        video, metadata = videos[0]
        sidecar = video.with_suffix(".json")
        date = str(metadata.get("date", ""))
        slot = int(metadata.get("slot", 0))
        if len(date) != 10 or not 1 <= slot <= 20:
            raise ValueError("Metadata must contain an ISO date and slot 1 through 6")
        month = date[:7]
        tag = f"vivaleve-archive-{month}"
        thumbnail = video.with_suffix(".jpg")
        subtitles = video.with_suffix(".srt")
        if not thumbnail.is_file():
            raise FileNotFoundError(f"Missing thumbnail sidecar: {thumbnail}")
        if not subtitles.is_file() or subtitles.stat().st_size < 20:
            raise FileNotFoundError(f"Missing synchronized SRT sidecar: {subtitles}")
        trend_report_name = metadata.get("trend_report")
        trend_report = video.parent / trend_report_name if trend_report_name else None
        if trend_report is None or not trend_report.is_file():
            raise FileNotFoundError(f"Missing automatic trend-discovery report: {trend_report}")

        source_type = metadata.get("source_type", "licensed_footage")
        assets = [video, sidecar, thumbnail, subtitles, trend_report]
        if source_type == USER_SUPPLIED_AI_SOURCE:
            print("SOURCE_VALIDATION_OK: user-supplied AI-generated video; CookCut footage plan not applicable")
        else:
            shot_plan_name = metadata.get("cookcut_shot_plan")
            shot_plan = video.parent / shot_plan_name if shot_plan_name else None
            if shot_plan is None or not shot_plan.is_file():
                raise FileNotFoundError(f"Missing CookCut-inspired shot plan: {shot_plan}")
            shot_data = json.loads(shot_plan.read_text(encoding="utf-8"))
            if shot_data.get("paid_video_api_used") is not False or len(shot_data.get("target_shots", [])) < 3:
                raise ValueError("CookCut shot plan is invalid or unexpectedly uses a paid video API")
            assets.append(shot_plan)

        if args.dry_run:
            for asset in assets:
                print(f"READY_FOR_PRIVATE_GITHUB_RELEASE: {asset.name} ({asset.stat().st_size} bytes)")
            print(f"DRY RUN OK: release tag {tag}; no release or asset was created.")
            return 0

        repository = os.getenv("VIVALEVE_PRIVATE_REPOSITORY", "marketingdigitalmkt24-code/emagrecer-vivaleve").strip()
        token = os.getenv("VIVALEVE_SOURCE_TOKEN", "").strip() or os.getenv("GITHUB_TOKEN", "").strip()
        if not repository or not token:
            raise RuntimeError("GITHUB_REPOSITORY and GITHUB_TOKEN are required")
        session = requests.Session()
        session.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        release = writable_release(session, repository, tag, month, needed=len(assets) + ROLLOVER_MARGIN)
        if not release.get("draft"):
            raise RuntimeError(
                f"Release {release.get('tag_name')} already exists but is not a draft; refusing to upload into a public release"
            )
        print(f"PRIVATE_RELEASE_REUSED: {release.get('tag_name')} (release {release['id']}, {asset_count(release)} arquivos)")
        # Idempotência em todas as partes do mês.
        existing_names = list_release_asset_names(session, repository, find_releases_by_tag(session, repository, tag))
        upload_base = release["upload_url"].split("{", 1)[0]
        format_suffix = "-landscape" if metadata.get("video_format") == "landscape_16_9" else ""
        for asset in assets:
            asset_base = asset.stem + format_suffix + asset.suffix
            asset_name = f"{date}-slot-{slot}-{asset_base}"
            if asset_name in existing_names:
                print(f"GITHUB_RELEASE_SKIP_EXISTING: {asset_name}")
                continue
            upload_url = f"{upload_base}?name={quote(asset_name, safe='')}"
            with asset.open("rb") as stream:
                response = request(
                    session, "POST", upload_url,
                    headers={"Content-Type": {
                        ".json": "application/json",
                        ".jpg": "image/jpeg",
                        ".srt": "application/x-subrip",
                        ".mp4": "video/mp4",
                    }.get(asset.suffix.lower(), "application/octet-stream")},
                    data=stream,
                )
            print(f"GITHUB_RELEASE_ARCHIVED: {asset_name} ({response.status_code})")
        print(f"PRIVATE_RELEASE_ARCHIVE_OK: {tag}")
        return 0
    except (requests.RequestException, RuntimeError, ValueError, FileNotFoundError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
