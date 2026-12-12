"""Quantidade de vídeos por dia variável, escolhida pelo desempenho real do canal.

Cada dia publica uma quantidade diferente (6, 8, 10, 12 ou 15), sem repetir a do dia anterior.
A revisão de SEO no GitHub (seo-review.yml, seg/qui) mede, para cada dia já encerrado, quantas
visualizações por dia os vídeos daquele dia estão trazendo e compara as quantidades:

  * enquanto uma quantidade tiver menos de MIN_DAYS dias medidos, ela é testada (exploração);
  * depois, a semana usa mais a melhor quantidade, a 2ª melhor em seguida e ainda testa as outras
    (o canal muda, então o teste nunca para totalmente).

O plano dos próximos 7 dias fica em config/volume_plan.json ({"AAAA-MM-DD": N}). O dia de hoje
e os passados nunca são reescritos, então os horários de um dia em andamento não mudam.
Datas sem plano usam config/schedule.json.
"""
from __future__ import annotations

import json
import statistics
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

PLAN = Path(__file__).resolve().parents[1] / "config" / "volume_plan.json"
TZ = ZoneInfo("America/Sao_Paulo")
# Horários cobertos pelo cron de hora em hora do vivaleve-cloud-videos.yml (":03" de 07h a 21h).
GRID = [(hour, 0) for hour in range(7, 22)]
CANDIDATES = [6, 8, 10, 12, 15]
MIN_DAYS = 3          # dias medidos antes de confiar no resultado de uma quantidade
MIN_AGE_DAYS = 2.0    # dia precisa de 2 dias de vida para ser medido
MAX_AGE_DAYS = 28.0   # dias muito antigos refletem outro momento do canal
OPEN_RECIPE_TARGET = 14 * 60  # receita completa grátis perto das 14:00
KEEP_HISTORY_DAYS = 60


def day_layout(count: int) -> dict:
    """Horários espalhados das 07:00 às 21:00; 2 Shorts para cada vídeo horizontal."""
    if count not in range(1, len(GRID) + 1):
        raise ValueError(f"Quantidade inválida: {count}")
    if count == 1:
        picks = [GRID[len(GRID) // 2]]
    else:
        picks = [GRID[round(i * (len(GRID) - 1) / (count - 1))] for i in range(count)]
    slots = list(range(1, count + 1))
    horizontal = [s for s in slots if s % 3 == 2] or [slots[0]]
    vertical = [s for s in slots if s not in horizontal]
    open_slot = min(horizontal, key=lambda s: abs(picks[s - 1][0] * 60 + picks[s - 1][1] - OPEN_RECIPE_TARGET))
    return {"publish_times": [f"{h:02d}:{m:02d}" for h, m in picks],
            "vertical_slots": vertical, "shorts_slots": [], "open_recipe_slots": [open_slot]}


def load_plan(path: Path = PLAN) -> dict[str, int]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(k): int(v) for k, v in (data.get("days") or {}).items()}


def planned_count(day: date, path: Path = PLAN) -> int | None:
    count = load_plan(path).get(day.isoformat())
    return count if count and 1 <= count <= len(GRID) else None


def _bucket(count: int) -> int:
    return min(CANDIDATES, key=lambda c: (abs(c - count), c))


def analyze(videos: list[dict], now: datetime | None = None) -> dict:
    """Vídeos da API do YouTube → desempenho por quantidade publicada no dia (função pura)."""
    now = now or datetime.now(timezone.utc)
    days: dict[str, dict] = {}
    for video in videos:
        if video.get("status", {}).get("privacyStatus") != "public":
            continue
        try:
            published = datetime.fromisoformat(video["snippet"]["publishedAt"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        age = (now - published).total_seconds() / 86400
        local_day = published.astimezone(TZ).date().isoformat()
        views = int(video.get("statistics", {}).get("viewCount", 0) or 0)
        entry = days.setdefault(local_day, {"videos": 0, "daily_views": 0.0, "min_age": age})
        entry["videos"] += 1
        entry["daily_views"] += views / max(age, 1.0)
        entry["min_age"] = min(entry["min_age"], age)
    measured = {d: e for d, e in days.items() if MIN_AGE_DAYS <= e["min_age"] <= MAX_AGE_DAYS}
    by_count: dict[int, list[dict]] = {}
    for day, entry in sorted(measured.items()):
        by_count.setdefault(_bucket(entry["videos"]), []).append({"date": day, **entry})
    buckets = {}
    for count, rows in sorted(by_count.items()):
        daily = [r["daily_views"] for r in rows]
        per_video = [r["daily_views"] / r["videos"] for r in rows]
        buckets[str(count)] = {
            "days": len(rows),
            "mean_daily_views": round(statistics.mean(daily), 2),
            "mean_views_per_video": round(statistics.mean(per_video), 2),
            "dates": [r["date"] for r in rows],
        }
    return {"generated_at": now.isoformat(timespec="seconds"), "buckets": buckets,
            "days": {d: {"videos": e["videos"], "daily_views": round(e["daily_views"], 2)}
                     for d, e in sorted(measured.items())}}


def _no_repeat(sequence: list[int], previous: int | None) -> list[int]:
    """Reordena para nunca repetir a quantidade do dia anterior."""
    out, pool = [], list(sequence)
    last = previous
    while pool:
        pick = next((c for c in pool if c != last), pool[0])
        pool.remove(pick)
        out.append(pick)
        last = pick
    return out


def choose_plan(analysis: dict, start: date, days: int = 7, previous: int | None = None) -> dict[str, int]:
    buckets = analysis.get("buckets", {})
    measured = {c: buckets.get(str(c), {}) for c in CANDIDATES}
    unexplored = sorted((c for c in CANDIDATES if measured[c].get("days", 0) < MIN_DAYS),
                        key=lambda c: (measured[c].get("days", 0), c))
    ranked = sorted((c for c in CANDIDATES if c not in unexplored),
                    key=lambda c: -measured[c]["mean_daily_views"])
    rotation = start.toordinal()
    if unexplored:
        # Testa primeiro o que falta medir; os dias restantes vão para as melhores já medidas.
        base = unexplored + ranked
        sequence = [base[i % len(base)] for i in range(days)]
    else:
        best, second = ranked[0], ranked[1]
        others = ranked[2:] or [second]
        explore = [others[(rotation + i) % len(others)] for i in range(2)]
        sequence = ([best, second, best, explore[0], second, best, explore[1]] * (days // 7 + 1))[:days]
    sequence = _no_repeat(sequence, previous)
    return {(start + timedelta(days=i)).isoformat(): n for i, n in enumerate(sequence)}


def update_plan(analysis: dict, today: date, path: Path = PLAN, days: int = 7) -> dict:
    """Grava os próximos `days` dias a partir de amanhã; hoje e o passado ficam como estão."""
    current = load_plan(path)
    keep = {d: n for d, n in current.items()
            if (today - timedelta(days=KEEP_HISTORY_DAYS)).isoformat() <= d <= today.isoformat()}
    previous = keep.get(today.isoformat())
    new = choose_plan(analysis, today + timedelta(days=1), days, previous)
    data = {"note": "Gerado por seo-review.yml (cloud/volume_plan.py). Vídeos por dia; "
                    "hoje e o passado nunca são reescritos.",
            "candidates": CANDIDATES, "days": {**keep, **new},
            "performance": analysis.get("buckets", {})}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return data


def report_lines(analysis: dict, plan: dict[str, int]) -> list[str]:
    lines = ["## Quantidade de vídeos por dia", "",
             "| Vídeos/dia | Dias medidos | Visualizações/dia do lote | Por vídeo |", "|---|---|---|---|"]
    for count in CANDIDATES:
        b = analysis.get("buckets", {}).get(str(count))
        lines.append(f"| {count} | {b['days']} | {b['mean_daily_views']} | {b['mean_views_per_video']} |"
                     if b else f"| {count} | 0 | — | — |")
    ranked = [(int(c), b) for c, b in analysis.get("buckets", {}).items() if b["days"] >= MIN_DAYS]
    if ranked:
        best = max(ranked, key=lambda item: item[1]["mean_daily_views"])
        lines += ["", f"- Melhor até agora: **{best[0]} vídeos/dia** "
                      f"({best[1]['mean_daily_views']} visualizações/dia por lote)."]
    else:
        lines += ["", f"- Ainda testando: cada quantidade precisa de {MIN_DAYS} dias medidos."]
    lines += ["- Próximos dias: " + ", ".join(f"{d[8:10]}/{d[5:7]} = {n}" for d, n in sorted(plan.items())), ""]
    return lines
