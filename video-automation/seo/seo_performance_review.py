#!/usr/bin/env python3
"""Revisão semanal de SEO (YouTube Agent Skill): aprende com o desempenho real do canal.

Lê os vídeos públicos do próprio canal (escopo youtube.readonly já autorizado),
calcula visualizações por dia, descobre quais termos e ganchos de título performam
melhor e grava:
  video-automation/seo/learnings-<canal>.json   (usado pelos geradores)
  video-automation/seo/RELATORIO-SEO-<canal>.md (leitura humana)

Uso: python video-automation/seo/seo_performance_review.py --channel shopee
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import re

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "affiliate"))
from youtube_agent_research import TITLE_VISIBLE, profile, terms  # noqa: E402

sys.path.insert(0, str(ROOT / "cloud"))
from youtube_extras import playlists_for  # noqa: E402

API = "https://www.googleapis.com/youtube/v3"
MIN_AGE_DAYS = 1.0


def access_token(refresh_env: str) -> str:
    response = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["YOUTUBE_CLIENT_ID"],
        "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
        "refresh_token": os.environ[refresh_env],
        "grant_type": "refresh_token",
    }, timeout=20)
    response.raise_for_status()
    return response.json()["access_token"]


def fetch_videos(token: str, channel_id: str, limit: int = 500) -> list[dict]:
    headers = {"Authorization": f"Bearer {token}"}
    channel = requests.get(f"{API}/channels", params={"part": "contentDetails", "id": channel_id},
                           headers=headers, timeout=20)
    channel.raise_for_status()
    items = channel.json().get("items", [])
    if not items:
        raise RuntimeError(f"Canal {channel_id} não encontrado com esta credencial.")
    uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, page = [], None
    while len(ids) < limit:
        params = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
        if page:
            params["pageToken"] = page
        response = requests.get(f"{API}/playlistItems", params=params, headers=headers, timeout=20)
        response.raise_for_status()
        data = response.json()
        ids += [i["contentDetails"]["videoId"] for i in data.get("items", [])]
        page = data.get("nextPageToken")
        if not page:
            break
    videos = []
    for start in range(0, len(ids), 50):
        response = requests.get(f"{API}/videos", params={
            "part": "snippet,statistics,status,contentDetails", "id": ",".join(ids[start:start + 50])},
            headers=headers, timeout=20)
        response.raise_for_status()
        videos += response.json().get("items", [])
    return videos


def summarize(videos: list[dict], channel: str, now: datetime | None = None) -> dict:
    """Função pura (testável): transforma estatísticas em aprendizados."""
    now = now or datetime.now(timezone.utc)
    rows = []
    for video in videos:
        if video.get("status", {}).get("privacyStatus") != "public":
            continue
        snippet, stats = video.get("snippet", {}), video.get("statistics", {})
        try:
            published = datetime.fromisoformat(snippet["publishedAt"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        age = (now - published).total_seconds() / 86400
        if age < MIN_AGE_DAYS:
            continue
        views = int(stats.get("viewCount", 0) or 0)
        likes = int(stats.get("likeCount", 0) or 0)
        comments = int(stats.get("commentCount", 0) or 0)
        rows.append({
            "id": video.get("id"), "title": snippet.get("title", ""),
            "tags": snippet.get("tags", []) or [], "views": views,
            "views_per_day": round(views / max(age, 1.0), 3),
            "engagement": round((likes + comments) / max(views, 1), 4),
            "age_days": round(age, 1),
            "format": video_format(snippet),
            "category": video_category(snippet.get("title", "")),
        })
    result = {"channel": channel, "generated_at": now.isoformat(timespec="seconds"),
              "videos_analyzed": len(rows), "boost_terms": {}, "weak_terms": {},
              "hook_scores": {}, "top_videos": [], "low_videos": [], "recommendations": []}
    if not rows:
        result["recommendations"].append("Ainda não há vídeos públicos com mais de 1 dia para analisar.")
        return result

    vpd = [r["views_per_day"] for r in rows]
    baseline = max(statistics.mean(vpd), 0.01)
    result["median_views_per_day"] = round(statistics.median(vpd), 3)
    result["mean_views_per_day"] = round(baseline, 3)

    by_term: dict[str, list[float]] = {}
    for r in rows:
        for t in set(terms(r["title"] + " " + " ".join(r["tags"]))):
            by_term.setdefault(t, []).append(r["views_per_day"])
    min_videos = 2 if len(rows) < 20 else 3
    lifts = {}
    for t, values in by_term.items():
        if len(values) < min_videos or len(values) == len(rows):
            continue
        lift = math.log2(max(statistics.mean(values), 0.01) / baseline)
        # Peso conservador: amostras pequenas puxam o peso para zero.
        lifts[t] = round(max(-1.0, min(1.5, lift)) * min(1.0, len(values) / 6), 3)
    result["boost_terms"] = dict(sorted(((t, w) for t, w in lifts.items() if w >= 0.15),
                                        key=lambda kv: -kv[1])[:40])
    result["weak_terms"] = dict(sorted(((t, w) for t, w in lifts.items() if w <= -0.3),
                                       key=lambda kv: kv[1])[:20])

    for hook in profile(channel)["hooks"]:
        hits = [r["views_per_day"] for r in rows if hook.lower() in r["title"].lower()]
        if hits:
            result["hook_scores"][hook] = {"videos": len(hits),
                                           "views_per_day": round(statistics.mean(hits), 3)}

    ordered = sorted(rows, key=lambda r: -r["views_per_day"])
    keep = ("id", "title", "views", "views_per_day", "engagement")
    result["top_videos"] = [{k: r[k] for k in keep} for r in ordered[:10]]
    result["low_videos"] = [{k: r[k] for k in keep} for r in ordered[-10:][::-1]]

    result["format_scores"] = group_scores(rows, "format")
    result["category_scores"] = group_scores(rows, "category")
    result["outliers"] = detect_outliers(rows, result["median_views_per_day"])

    short = [r["views_per_day"] for r in rows if len(r["title"]) <= TITLE_VISIBLE]
    long_ = [r["views_per_day"] for r in rows if len(r["title"]) > TITLE_VISIBLE]
    recs = result["recommendations"]
    if short and long_ and len(short) >= 3 and len(long_) >= 3:
        better = "curtos (≤70)" if statistics.mean(short) >= statistics.mean(long_) else "longos (>70)"
        recs.append(f"Títulos {better} estão trazendo mais visualizações por dia.")
    if result["boost_terms"]:
        recs.append("Termos que puxam audiência (priorizados nas tags e na escolha de buscas): "
                    + ", ".join(list(result["boost_terms"])[:10]) + ".")
    if result["weak_terms"]:
        recs.append("Termos abaixo da média (perdem prioridade): "
                    + ", ".join(list(result["weak_terms"])[:8]) + ".")
    scored_hooks = {h: s for h, s in result["hook_scores"].items() if s["videos"] >= 3}
    if scored_hooks:
        best = max(scored_hooks, key=lambda h: scored_hooks[h]["views_per_day"])
        recs.append(f"Gancho de título com melhor resultado: “{best}”.")
    formats = {k: v for k, v in result["format_scores"].items() if v["videos"] >= 3}
    if len(formats) == 2:
        best = max(formats, key=lambda k: formats[k]["median_views_per_day"])
        other = min(formats, key=lambda k: formats[k]["median_views_per_day"])
        recs.append(f"Formato com mais alcance (mediana de views/dia): {FORMAT_LABEL[best]} "
                    f"{formats[best]['median_views_per_day']} × {FORMAT_LABEL[other]} "
                    f"{formats[other]['median_views_per_day']}.")
    categories = {k: v for k, v in result["category_scores"].items() if v["videos"] >= 3}
    if categories:
        best = max(categories, key=lambda k: categories[k]["median_views_per_day"])
        recs.append(f"Tipo de prato com mais alcance: {best} "
                    f"(mediana {categories[best]['median_views_per_day']} views/dia, "
                    f"{categories[best]['videos']} vídeos).")
    if result["outliers"]:
        top = result["outliers"][0]
        recs.append(f"{len(result['outliers'])} vídeos acima de {OUTLIER_RATIO:g}× a mediana do canal "
                    f"(melhor: “{top['title']}”, {top['ratio']}×). Repetir tema/formato com receita nova.")
    zero = sum(1 for r in rows if r["views"] == 0)
    if zero >= max(3, len(rows) // 3):
        recs.append(f"{zero} vídeos estão sem visualizações: revise se as palavras-chave têm busca "
                    "real e se as thumbnails estão chamativas.")
    return result


FORMAT_LABEL = {"short": "Shorts", "horizontal": "vídeos horizontais"}
OUTLIER_RATIO = 2.0      # candidato a alto desempenho (calibrar com os dados)
PRIORITY_RATIO = 5.0     # análise prioritária


def video_format(snippet: dict) -> str:
    """Short ou horizontal: os Shorts do canal levam #Shorts no título ou na descrição."""
    text = " ".join([snippet.get("title", ""), snippet.get("description", "")]
                    + list(snippet.get("tags") or [])).lower()
    return "short" if "#shorts" in text or re.search(r"(^|\s)shorts(\s|$)", text) else "horizontal"


def video_category(title: str) -> str:
    """Tipo de prato pela mesma regra das playlists (nome antes do emoji/“|”)."""
    name = re.split(r"\s[|:#]|\s[^\w\s,()'-]", str(title), maxsplit=1)[0]
    playlist = playlists_for({}, name)[0][0]
    return playlist.split("|")[0].strip()


def group_scores(rows: list[dict], key: str) -> dict:
    groups: dict[str, list[float]] = {}
    for r in rows:
        groups.setdefault(r[key], []).append(r["views_per_day"])
    return {name: {"videos": len(v), "median_views_per_day": round(statistics.median(v), 3),
                   "mean_views_per_day": round(statistics.mean(v), 3)}
            for name, v in sorted(groups.items(), key=lambda kv: -statistics.median(kv[1]))}


def detect_outliers(rows: list[dict], median: float, limit: int = 15) -> list[dict]:
    """Vídeos com ≥2× a mediana de views/dia do canal (≥5× = prioridade de análise)."""
    floor = max(median, 1.0)  # mediana ~0 faria qualquer visualização parecer viral
    found = []
    for r in rows:
        ratio = r["views_per_day"] / floor
        if ratio >= OUTLIER_RATIO and r["views"] >= 20:
            found.append({"id": r["id"], "title": r["title"], "views": r["views"],
                          "views_per_day": r["views_per_day"], "ratio": round(ratio, 1),
                          "format": r["format"], "category": r["category"],
                          "level": "prioritario" if ratio >= PRIORITY_RATIO else "candidato"})
    return sorted(found, key=lambda o: -o["ratio"])[:limit]


VIRAL_GENERIC = {"receita", "receitas", "facil", "faceis", "rapida", "rapido", "viral", "shorts",
                 "como", "fazer", "voce", "nunca", "assim", "jeito", "desse", "esse", "essa", "isso",
                 "muito", "mais", "melhor", "simples", "pratica", "pratico", "caseira", "caseiro",
                 "delicia", "deliciosa", "delicioso", "minutos", "perfeito", "perfeita", "todo", "mundo",
                 "dica", "dicas", "hoje", "aqui", "para", "com", "sem", "uma", "seu", "sua", "pra"}


def viral_terms_from(references: list[dict], channel: str = "vivaleve", limit: int = 15) -> dict[str, float]:
    """Termos que se repetem nos Shorts virais de canais diferentes, sem termos proibidos.

    Hashtags e menções (#canal, @perfil) ficam de fora: costumam ser nome de criador, não de
    comida. Cada canal conta uma vez por termo, para uma série de um só criador (ex.: "Manual
    básico do jovem de 18 anos") não virar tendência sozinha.
    """
    banned = set(profile(channel).get("banned", set()))
    best: dict[tuple[str, str], float] = {}
    for index, ref in enumerate(references or []):
        weight = 1.0 + math.log10(max(int(ref.get("views") or 0), 10)) / 10
        source = str(ref.get("channel_id") or ref.get("channel") or f"ref-{index}")
        title = re.sub(r"[#@]\S+", " ", str(ref.get("title", "")))
        for term in set(terms(title)):
            if len(term) < 4 or term in VIRAL_GENERIC or term in banned or term.isdigit():
                continue
            best[(term, source)] = max(best.get((term, source), 0.0), weight)
    counts: dict[str, float] = {}
    for (term, _source), weight in best.items():
        counts[term] = counts.get(term, 0.0) + weight
    frequent = {t: c for t, c in counts.items() if c >= 2.0}
    top = sorted(frequent.items(), key=lambda kv: -kv[1])[:limit]
    return {t: round(min(1.0, 0.25 * c), 3) for t, c in top}


def report_markdown(data: dict) -> str:
    lines = [f"# Relatório de SEO — {data['channel']}", "",
             f"Gerado em {data['generated_at']} · {data['videos_analyzed']} vídeos públicos analisados", ""]
    if data.get("mean_views_per_day") is not None:
        lines += [f"- Média: {data['mean_views_per_day']} visualizações/dia por vídeo "
                  f"(mediana {data.get('median_views_per_day')})", ""]
    lines += ["## Recomendações aplicadas automaticamente", ""]
    lines += [f"- {r}" for r in data["recommendations"]] or ["- Nenhuma ainda."]
    for key, label in (("format_scores", "Desempenho por formato"), ("category_scores", "Desempenho por tipo de prato")):
        if data.get(key):
            lines += ["", f"## {label}", "", "| Grupo | Vídeos | Mediana views/dia | Média views/dia |", "|---|---|---|---|"]
            lines += [f"| {FORMAT_LABEL.get(name, name)} | {v['videos']} | {v['median_views_per_day']} | "
                      f"{v['mean_views_per_day']} |" for name, v in data[key].items()]
    if data.get("outliers"):
        lines += ["", f"## Acima de {OUTLIER_RATIO:g}× a mediana (detecção de virais do canal)", "",
                  "| Vídeo | Formato | Tipo | Views/dia | × mediana | Nível |", "|---|---|---|---|---|---|"]
        lines += [f"| [{o['title']}](https://youtu.be/{o['id']}) | {FORMAT_LABEL.get(o['format'], o['format'])} | "
                  f"{o['category']} | {o['views_per_day']} | {o['ratio']} | {o['level']} |" for o in data["outliers"]]
    for key, label in (("top_videos", "Melhores vídeos"), ("low_videos", "Vídeos com menor alcance")):
        lines += ["", f"## {label}", "", "| Vídeo | Views | Views/dia |", "|---|---|---|"]
        lines += [f"| [{v['title']}](https://youtu.be/{v['id']}) | {v['views']} | {v['views_per_day']} |"
                  for v in data[key]]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "monitor" / "channel.json")
    args = parser.parse_args(argv)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    token = access_token(config["refresh_token_env"])
    videos = fetch_videos(token, config["channel_id"])
    data = summarize(videos, args.channel)
    # Virais da semana (3 buscas amplas): priorizam receitas parecidas com o que está em alta.
    try:
        sys.path.insert(0, str(ROOT / "cloud"))
        from trend_discovery import discover_trending_shorts
        refs = discover_trending_shorts({"title": "", "ingredients": []}, max_results=40, all_broad=True)
        data["viral_terms"] = viral_terms_from(refs, args.channel)
        data["viral_references"] = [{k: r.get(k) for k in ("title", "channel", "views", "views_per_day",
                                                            "hook_type", "url")}
                                    for r in refs[:10]]
        if data["viral_terms"]:
            data["recommendations"].append("Termos em alta nos Shorts virais (priorizam a escolha de receitas): "
                                           + ", ".join(list(data["viral_terms"])[:10]) + ".")
    except Exception as error:  # nunca derruba o relatório
        print(f"VIRAL_TERMS_UNAVAILABLE: {type(error).__name__}: {error}")
    out = ROOT / "seo"
    out.mkdir(exist_ok=True)
    (out / f"learnings-{args.channel}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = report_markdown(data)
    # Quantidade de vídeos por dia: mede cada quantidade e planeja os próximos 7 dias.
    try:
        sys.path.insert(0, str(ROOT / "cloud"))
        from volume_plan import TZ, analyze, report_lines, update_plan
        analysis = analyze(videos)
        today = datetime.now(TZ).date()
        plan = update_plan(analysis, today)
        upcoming = {d: n for d, n in plan["days"].items() if d > today.isoformat()}
        report += "\n" + "\n".join(report_lines(analysis, upcoming))
        print("VOLUME_PLAN_OK: " + ", ".join(f"{d}={n}" for d, n in sorted(upcoming.items())))
    except Exception as error:  # nunca derruba o relatório
        print(f"VOLUME_PLAN_UNAVAILABLE: {type(error).__name__}: {error}")
    (out / f"RELATORIO-SEO-{args.channel}.md").write_text(report, encoding="utf-8")
    print(f"SEO_REVIEW_OK: {data['videos_analyzed']} vídeos | "
          f"boost={len(data['boost_terms'])} | weak={len(data['weak_terms'])}")
    for rec in data["recommendations"]:
        print(f"SEO_RECOMMENDATION: {rec}")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
