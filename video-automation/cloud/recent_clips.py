"""Clipes/fotos já usados nos últimos dias (para não repetir o mesmo visual em vídeos seguidos).

Lê os metadados arquivados no ledger privado (release `vivaleve-archive-AAAA-MM`, arquivos
`<data>-slot-<n>-<NN>-<receita>.json`) e devolve as URLs de origem de `video_credits`.
Sem token ou com erro de rede, devolve vazio: nunca impede a geração do vídeo.
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta

import requests

from archive_github_release import tag_matches

API = "https://api.github.com"
SIDECAR = re.compile(r"^(\d{4}-\d{2}-\d{2})-slot-\d+-\d+-[A-Za-z0-9_-]+?(-landscape)?\.json$")
SKIP = ("cookcut-shot-plan", "trend-references")


def clip_key(url: str) -> str:
    """Chave estável de um clipe: a URL da página, sem barra final/parâmetros."""
    return str(url or "").split("?", 1)[0].rstrip("/").lower()


def recent_clip_urls(day: str, days: int = 3) -> set[str]:
    token = (os.getenv("VIVALEVE_SOURCE_TOKEN") or os.getenv("GITHUB_TOKEN") or "").strip()
    repository = os.getenv("VIVALEVE_PRIVATE_REPOSITORY", "marketingdigitalmkt24-code/emagrecer-vivaleve").strip()
    if not token or not repository:
        return set()
    try:
        end = date.fromisoformat(day)
    except ValueError:
        return set()
    wanted = {(end - timedelta(days=k)).isoformat() for k in range(days + 1)}
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                            "X-GitHub-Api-Version": "2022-11-28"})
    used: set[str] = set()
    try:
        tags = sorted({f"vivaleve-archive-{d[:7]}" for d in wanted})
        releases, page = [], 1
        while True:
            batch = session.get(f"{API}/repos/{repository}/releases?per_page=100&page={page}", timeout=30)
            batch.raise_for_status()
            items = batch.json()
            releases += [r for r in items if any(tag_matches(r.get("tag_name"), t) for t in tags)]
            if len(items) < 100:
                break
            page += 1
        for release in releases:
            page = 1
            while True:
                response = session.get(f"{API}/repos/{repository}/releases/{release['id']}/assets"
                                       f"?per_page=100&page={page}", timeout=30)
                response.raise_for_status()
                assets = response.json()
                for asset in assets:
                    name = asset.get("name", "")
                    match = SIDECAR.match(name)
                    if not match or match.group(1) not in wanted or any(s in name for s in SKIP):
                        continue
                    raw = session.get(asset["url"], headers={"Accept": "application/octet-stream"}, timeout=60)
                    raw.raise_for_status()
                    for credit in json.loads(raw.content.decode("utf-8")).get("video_credits") or []:
                        if credit.get("kind") != "original_motion_scene" and credit.get("url"):
                            used.add(clip_key(credit["url"]))
                if len(assets) < 100:
                    break
                page += 1
    except Exception as exc:
        print(f"RECENT_CLIPS_UNAVAILABLE: {type(exc).__name__}: {exc}", flush=True)
        return used
    print(f"RECENT_CLIPS_LOADED: {len(used)} clipes usados nos últimos {days} dias", flush=True)
    return used
