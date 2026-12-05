#!/usr/bin/env python3
"""VivaLeve Short (9:16, 1080x1920) made from the validated horizontal video.

Layout (VivaLeve green/cream/gold, safe from the Shorts UI on the right/bottom):
  * blurred, darkened copy of the video filling the screen;
  * the full 16:9 video (cards + synced captions) in the middle;
  * top: "VivaLeve" chip + recipe name (the searched keyword);
  * bottom: "VISITE NOSSO CANAL" + "acesse o link do site e conheça o e-book".
Links are not clickable in Shorts, so the Short sends people to the channel,
whose profile link (site) is clickable, to get to know the e-book.

Only slots listed in config/schedule.json "shorts_slots" get a Short, to stay
inside the free daily YouTube API quota.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from recipe_preview import _brand_chip, _shadow_panel
from vivaleve_thumbnail_style import CREAM, DEEP, GOLD, GREEN, _bitter, _poppins, _wrap, recipe_name

SW, SH = 1080, 1920
MAX_SECONDS = 59.0
ROOT = Path(__file__).resolve().parents[1]
SCHEDULE = ROOT / "config" / "schedule.json"


def shorts_slots(day=None) -> set[int]:
    from schedule_config import schedule_for
    return schedule_for(day or datetime.now(ZoneInfo("America/Sao_Paulo")).date())["shorts"]


def short_path_for(video: Path) -> Path:
    return video.with_name(video.stem + "-short.mp4")


def short_overlay(title: str, path: Path) -> Path:
    img = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    _brand_chip(img, d, x=60, y=120)
    name = recipe_name(title).upper()
    size = 96
    while size > 54:
        f = _bitter(size)
        lines = _wrap(d, name, f, 940)
        if len(lines) <= 3:
            break
        size -= 6
    f = _bitter(size)
    lines = _wrap(d, name, f, 940)[:3]
    y = 250 + max(0, (3 - len(lines)) * int(size * 0.55))
    for i, line in enumerate(lines):
        w = d.textbbox((0, 0), line, font=f)[2]
        d.text(((SW - w) / 2 + 4, y + 5), line, font=f, fill=(0, 0, 0, 170), stroke_width=6, stroke_fill=(0, 0, 0, 170))
        d.text(((SW - w) / 2, y), line, font=f, fill=GOLD if i == len(lines) - 1 else CREAM, stroke_width=6, stroke_fill=DEEP)
        y += int(size * 1.08)

    top = 1300
    _shadow_panel(img, (60, top, 900, top + 270), radius=34, fill=GREEN + (240,))
    d = ImageDraw.Draw(img)
    f1 = _poppins(46)
    d.polygon([(100, top + 44), (100, top + 88), (138, top + 66)], fill=GOLD)
    d.text((154, top + 34), "VISITE NOSSO", font=f1, fill=CREAM)
    d.text((100, top + 94), "CANAL VIVALEVE", font=f1, fill=CREAM)
    f2 = _poppins(32)
    label = "Acesse o link do site e conheça o e-book"
    w = d.textbbox((0, 0), label, font=f2)[2]
    d.rounded_rectangle((96, top + 176, 96 + w + 40, top + 236), radius=30, fill=GOLD)
    d.text((116, top + 184), label, font=f2, fill=DEEP)
    img.save(path)
    return path


def make_short(video: Path, title: str, output: Path) -> Path:
    duration = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(video)],
        capture_output=True, text=True, check=True).stdout.strip() or 0)
    seconds = min(duration, MAX_SECONDS)
    overlay = short_overlay(title, output.with_suffix(".png"))
    try:
        graph = (
            "[0:v]split=2[bgsrc][fgsrc];"
            f"[bgsrc]scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},"
            "boxblur=24:2,eq=brightness=-0.18:saturation=1.15[bg];"
            f"[fgsrc]scale={SW}:-2[fg];"
            "[bg][fg]overlay=0:(H-h)/2-40[base];"
            "[base][1:v]overlay=0:0,format=yuv420p[v]"
        )
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", str(video), "-loop", "1", "-i", str(overlay),
            "-filter_complex", graph, "-map", "[v]", "-map", "0:a:0", "-t", f"{seconds:.3f}",
            "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(output),
        ], check=True)
    finally:
        overlay.unlink(missing_ok=True)
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
         "-of", "json", str(output)], capture_output=True, text=True, check=True).stdout)
    v = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), {})
    a = any(s.get("codec_type") == "audio" for s in probe.get("streams", []))
    actual = float(probe.get("format", {}).get("duration", 0))
    if (v.get("width"), v.get("height")) != (SW, SH) or not a or not 3 <= actual <= 60.5:
        raise RuntimeError(f"Invalid Short render: {v.get('width')}x{v.get('height')} audio={a} {actual:.1f}s")
    print(f"SHORT_CREATED {output} | {SW}x{SH} | {actual:.1f}s", flush=True)
    return output


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--directory", type=Path, required=True)
    ap.add_argument("--date", default=os.environ.get("VIDEO_DATE") or datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat())
    ap.add_argument("--slot", type=int, default=int(os.environ["VIDEO_SLOT"]) if os.environ.get("VIDEO_SLOT", "").isdigit() else None)
    a = ap.parse_args()
    day = datetime.fromisoformat(a.date).date()
    if a.slot not in shorts_slots(day):
        print(f"SHORT_SKIPPED_SLOT: slot={a.slot} não está em shorts_slots={sorted(shorts_slots(day))}")
        return 0
    found = []
    for video in (a.directory / a.date).glob("*.mp4"):
        sidecar = video.with_suffix(".json")
        if sidecar.is_file():
            meta = json.loads(sidecar.read_text(encoding="utf-8"))
            if meta.get("slot") == a.slot:
                found.append((video, meta))
    if len(found) != 1:
        raise SystemExit(f"Expected exactly one MP4 for date={a.date} slot={a.slot}; found {len(found)}")
    video, meta = found[0]
    if meta.get("video_format") == "vertical_9_16":
        print("SHORT_SKIPPED_ALREADY_VERTICAL: o vídeo do horário já é um Short em tela cheia")
        return 0
    make_short(video, meta["title"], short_path_for(video))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
