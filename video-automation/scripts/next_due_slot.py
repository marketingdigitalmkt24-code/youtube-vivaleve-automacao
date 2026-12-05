#!/usr/bin/env python3
"""Imprime/grava o horário devido agora (agenda de config/schedule.json) para os workflows."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from schedule_config import due_slot  # noqa: E402

day, slot = due_slot()
event = os.environ.get("EVENT_NAME", "")
requested = os.environ.get("REQUESTED_SLOT", "").strip()
if event == "workflow_dispatch" and requested:
    slot = int(requested)
elif event not in ("schedule", "workflow_dispatch"):
    slot = 0  # push / pull_request: só testes, nunca publica
output = os.environ.get("GITHUB_OUTPUT")
if output:
    with open(output, "a", encoding="utf-8") as handle:
        handle.write(f"slot={slot}\ndate={day}\n")
print(f"VivaLeve slot resolver: {day} slot={slot}")
