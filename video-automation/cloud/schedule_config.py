"""Agenda de publicação do VivaLeve por data (config/schedule.json).

`publish_times`/`vertical_slots` na raiz valem até a primeira entrada de `schedules`;
cada entrada de `schedules` vale a partir da sua data `from` (horário de Brasília).
Assim a escalada (6 → 10 → 15 vídeos/dia) muda só à meia-noite, sem renumerar
horários de um dia já em andamento. Datas presentes em config/volume_plan.json (quantidade
variável escolhida pelo desempenho, ver cloud/volume_plan.py) têm prioridade.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SCHEDULE = Path(__file__).resolve().parents[1] / "config" / "schedule.json"
MAX_SLOT = 20
CATCH_UP_MINUTES = 60


def _load(path: Path = SCHEDULE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def schedule_for(day: date, path: Path = SCHEDULE) -> dict:
    data = _load(path)
    if path == SCHEDULE:
        # Quantidade variável por dia (config/volume_plan.json, escolhida pela revisão de SEO).
        from volume_plan import day_layout, planned_count
        count = planned_count(day)
        if count:
            data = {**day_layout(count), "schedules": []}
    active = {"publish_times": data["publish_times"],
              "vertical_slots": data.get("vertical_slots", []),
              "shorts_slots": data.get("shorts_slots", []),
              "open_recipe_slots": data.get("open_recipe_slots", [])}
    for entry in sorted(data.get("schedules", []), key=lambda e: e["from"]):
        if date.fromisoformat(entry["from"]) <= day:
            active = {"publish_times": entry["publish_times"],
                      "vertical_slots": entry.get("vertical_slots", []),
                      "shorts_slots": entry.get("shorts_slots", []),
                      "open_recipe_slots": entry.get("open_recipe_slots", [])}
    times = [tuple(int(x) for x in t.split(":")) for t in active["publish_times"]]
    if not 1 <= len(times) <= MAX_SLOT:
        raise ValueError(f"Agenda inválida: {len(times)} horários")
    return {"times": times, "vertical": {int(s) for s in active["vertical_slots"]},
            "shorts": {int(s) for s in active["shorts_slots"]},
            "open": {int(s) for s in active["open_recipe_slots"]} - {int(s) for s in active["vertical_slots"]}}


def timezone() -> ZoneInfo:
    return ZoneInfo(_load().get("timezone", "America/Sao_Paulo"))


def due_slot(now: datetime | None = None, window: int = CATCH_UP_MINUTES) -> tuple[str, int]:
    """(data, horário) mais recente que passou há no máximo `window` minutos; 0 = nenhum."""
    now = (now or datetime.now(timezone())).astimezone(timezone())
    current = now.hour * 60 + now.minute
    due = [(slot, h * 60 + m) for slot, (h, m) in enumerate(schedule_for(now.date())["times"], start=1)
           if 0 <= current - (h * 60 + m) <= window]
    due.sort(key=lambda item: item[1], reverse=True)
    return now.date().isoformat(), (due[0][0] if due else 0)


def valid_slot(slot: int) -> bool:
    return isinstance(slot, int) and 1 <= slot <= MAX_SLOT
