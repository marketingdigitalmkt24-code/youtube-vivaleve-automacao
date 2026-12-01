#!/usr/bin/env python3
"""Original animated VivaLeve scenes, used ONLY when no licensed footage of the
scheduled dish exists (e.g. "Wrap de Frango com Especiarias").

The scenes are illustrated backgrounds made here (no third-party image, never a
photo of another dish).  The recipe story itself — name, ingredients, step verbs
and e-book CTA — is drawn on top by ``recipe_preview.py``; the scenes add a large
watermark word of the recipe stage (ingredientes → preparo → pronto) so the
viewer still follows the creation of the recipe.
"""
from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from vivaleve_thumbnail_style import CREAM, GOLD, _bitter

W, H = 1920, 1080
PALETTES = [
    ((14, 72, 44), (36, 128, 76)),   # ingredientes: verde folha
    ((28, 60, 34), (120, 150, 60)),  # preparo: verde oliva
    ((10, 46, 30), (190, 140, 40)),  # pronto: verde + dourado
]
STAGES = ["INGREDIENTES", "PREPARO", "PRONTO!"]


def _background(index: int, title: str, seed: int) -> Image.Image:
    top, bottom = PALETTES[index % len(PALETTES)]
    img = Image.new("RGB", (W, H), top)
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / (H - 1)
        d.line((0, y, W, y), fill=tuple(int(top[c] * (1 - t) + bottom[c] * t) for c in range(3)))
    rng = random.Random(seed + index)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    for _ in range(18):
        r = rng.randint(60, 220)
        x, y = rng.randint(0, W), rng.randint(0, H)
        color = rng.choice([CREAM, GOLD, (170, 220, 140)])
        g.ellipse((x - r, y - r, x + r, y + r), fill=color + (rng.randint(18, 46),))
    for _ in range(14):  # leaves
        s = rng.randint(50, 130)
        x, y = rng.randint(0, W), rng.randint(0, H)
        angle = rng.uniform(0, math.pi)
        dx, dy = math.cos(angle) * s, math.sin(angle) * s
        g.polygon([(x - dx, y - dy), (x - dy * 0.35, y + dx * 0.35), (x + dx, y + dy), (x + dy * 0.35, y - dx * 0.35)],
                  fill=(150, 210, 120, 60))
    img = Image.alpha_composite(img.convert("RGBA"), glow.filter(ImageFilter.GaussianBlur(6)))
    # faint stage watermark (blended on its own layer, never covering the cards)
    word = STAGES[index % len(STAGES)]
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    size = 240
    while size > 120 and d.textbbox((0, 0), word, font=_bitter(size))[2] > W - 160:
        size -= 10
    f = _bitter(size)
    w = d.textbbox((0, 0), word, font=f)[2]
    d.text(((W - w) / 2, H - 330 - size), word, font=f, fill=CREAM + (40,))
    img = Image.alpha_composite(img, layer)
    return img.convert("RGB")


def make_motion_scenes(recipe: dict, directory: Path, seconds: float = 14.0, site: str = "") -> tuple[list[Path], list[dict]]:
    """Render 3 original slow-zoom clips; return (clips, credits)."""
    directory.mkdir(parents=True, exist_ok=True)
    title = str(recipe.get("title", "VivaLeve"))
    seed = sum(map(ord, title))
    clips, credits = [], []
    frames = int(seconds * 30)
    for index in range(3):
        still = directory / f"scene-{index + 1}.png"
        _background(index, title, seed).resize((W * 2, H * 2)).save(still)
        clip = directory / f"scene-{index + 1}.mp4"
        direction = ["iw/2-(iw/zoom/2)", "0", "iw-iw/zoom"][index]
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", str(still),
            "-vf", f"zoompan=z='min(zoom+0.0007,1.15)':x='{direction}':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps=30,format=yuv420p",
            "-t", f"{seconds:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", str(clip),
        ], check=True)
        clips.append(clip)
        credits.append({
            "source": "VivaLeve — cena animada original",
            "title": f"{title} — {STAGES[index].title()}",
            "license": "Original VivaLeve (produção própria)",
            "url": site or "https://viverleve.site/",
            "author": "VivaLeve",
            "kind": "original_motion_scene",
        })
    print(f"ORIGINAL_MOTION_SCENES_CREATED: {len(clips)} cenas para {title!r}", flush=True)
    return clips, credits
