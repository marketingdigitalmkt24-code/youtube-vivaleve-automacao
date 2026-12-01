#!/usr/bin/env python3
"""Click-oriented "VivaLeve" recipe thumbnail style (1280x720).

Style (different from the Instagram-tips and Achadinhos Shopee channels):
  * the dish is the hero: the cleanest video frame, full-bleed, sharpened and
    with a little more colour ("dá fome" effect);
  * soft dark-green gradient on the left only where the text sits;
  * recipe name (from the video title) in a warm slab serif (Bitter Black),
    cream-white with the last line in golden yellow;
  * round badge with a benefit read from the title (FIT, SEM FORNO, AIRFRYER,
    RÁPIDA, CREMOSA...) or "FÁCIL";
  * "VivaLeve" leaf chip and a "RECEITA COMPLETA" ribbon.
Nothing important in the bottom-right corner (YouTube shows the duration there).
"""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

TW, TH = 1280, 720
HERE = Path(__file__).resolve().parent
BITTER = HERE / "fonts" / "Bitter-Variable.ttf"
POPPINS = HERE / "fonts" / "Poppins-Bold.ttf"
FALLBACK = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

GREEN = (24, 98, 58)
DEEP = (6, 34, 20)
CREAM = (255, 249, 236)
GOLD = (255, 200, 40)
TOMATO = (232, 64, 42)

BADGES = [
    (r"air\s*fryer|airfryer", "AIRFRYER"),
    (r"sem forno", "SEM FORNO"),
    (r"low\s*carb", "LOW CARB"),
    (r"sem a[cç][uú]car", "SEM AÇÚCAR"),
    (r"sem gl[uú]ten", "SEM GLÚTEN"),
    (r"\bfit\b|saud[aá]v|leve\b|light", "FIT"),
    (r"\b(\d{1,2})\s*min", "{0} MIN"),
    (r"r[aá]pid|pr[aá]tic", "RÁPIDA"),
    (r"cremos", "CREMOSA"),
    (r"crocan|sequinh", "CROCANTE"),
    (r"proteic|prote[ií]na", "PROTEICA"),
]


def _bitter(size: int) -> ImageFont.FreeTypeFont:
    if BITTER.exists():
        f = ImageFont.truetype(str(BITTER), size=size)
        try:
            f.set_variation_by_name("Black")
        except (OSError, ValueError):
            pass
        return f
    return ImageFont.truetype(FALLBACK, size=size)


def _poppins(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(POPPINS if POPPINS.exists() else FALLBACK), size=size)


def recipe_name(title: str) -> str:
    name = re.split(r"\s[|–-]\s|:", str(title))[0]
    name = re.sub(r"^(receita\s+de|como\s+fazer|aprenda\s+a\s+fazer)\s+", "", name.strip(), flags=re.I)
    return name.strip() or str(title).strip()


def badge_for(title: str) -> str:
    low = str(title).lower()
    for pattern, label in BADGES:
        match = re.search(pattern, low)
        if match:
            return label.format(*match.groups()) if match.groups() else label
    return "FÁCIL"


def _wrap(d, text, fnt, width):
    lines, line = [], ""
    for word in text.split():
        cand = (line + " " + word).strip()
        if d.textbbox((0, 0), cand, font=fnt)[2] <= width:
            line = cand
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _leaf(d, x, y, s, color):
    d.ellipse((x, y, x + s, y + s * 0.6), fill=color)
    d.line((x + s * 0.1, y + s * 0.5, x + s * 0.9, y + s * 0.1), fill=CREAM, width=3)


def _ingredient_chips(d, names, y):
    """'COM: frango • batata-doce • brócolis' – the products of the recipe."""
    f = _poppins(26)
    x = 46
    lf = _poppins(24)
    d.rounded_rectangle((x, y, x + 78, y + 48), radius=24, fill=GOLD)
    d.text((x + 12, y + 9), "COM", font=lf, fill=DEEP)
    x += 90
    for name in names:
        label = name.upper()
        w = d.textbbox((0, 0), label, font=f)[2]
        if x + w + 36 > 800:
            break
        d.rounded_rectangle((x, y, x + w + 32, y + 48), radius=24, fill=CREAM + (240,))
        d.text((x + 16, y + 8), label, font=f, fill=DEEP)
        x += w + 44


def render(frame: Path, title: str, output: Path, ingredients: list[str] | None = None) -> None:
    with Image.open(frame) as source:
        photo = ImageOps.exif_transpose(source).convert("RGB")
    # food photo, full-bleed, focused on the right
    photo = ImageOps.fit(photo, (TW, TH), Image.Resampling.LANCZOS, centering=(0.62, 0.5))
    photo = ImageEnhance.Color(photo).enhance(1.25)
    photo = ImageEnhance.Contrast(photo).enhance(1.08)
    photo = photo.filter(ImageFilter.UnsharpMask(radius=2, percent=80, threshold=3))
    img = photo.convert("RGBA")

    # left-side green gradient for legibility
    grad = Image.new("L", (TW, TH), 0)
    gp = grad.load()
    for x in range(TW):
        a = int(235 * max(0.0, min(1.0, (820 - x) / 560)) ** 1.25)
        for y in range(TH):
            gp[x, y] = a
    shade = Image.new("RGBA", (TW, TH), DEEP + (255,))
    shade.putalpha(grad)
    img = Image.alpha_composite(img, shade)
    d = ImageDraw.Draw(img)

    # brand chip
    d.rounded_rectangle((40, 34, 300, 98), radius=32, fill=CREAM)
    _leaf(d, 58, 48, 40, GREEN)
    d.text((108, 40), "VivaLeve", font=_bitter(40), fill=GREEN)

    # recipe name
    name = recipe_name(title).upper()
    chips = [n for n in (ingredients or []) if len(n) <= 18][:3]
    bottom = 520 if chips else 580
    size = 112
    while size > 50:
        f = _bitter(size)
        lines = _wrap(d, name, f, 640)
        if len(lines) <= 4 and 150 + len(lines) * size * 1.08 <= bottom:
            break
        size -= 6
    f = _bitter(size)
    lines = _wrap(d, name, f, 640)[:4]
    y = 140 + max(0, (bottom - 140 - int(len(lines) * size * 1.08)) // 2)
    for i, line in enumerate(lines):
        color = GOLD if i == len(lines) - 1 else CREAM
        d.text((50, y + 5), line, font=f, fill=(0, 0, 0, 170), stroke_width=6, stroke_fill=(0, 0, 0, 170))
        d.text((46, y), line, font=f, fill=color, stroke_width=6, stroke_fill=DEEP)
        y += int(size * 1.08)

    if chips:
        _ingredient_chips(d, chips, 540)

    # benefit badge (top-right, away from the duration corner)
    label = badge_for(title)
    cx, cy, r = 1150, 120, 96
    d.ellipse((cx - r + 6, cy - r + 8, cx + r + 6, cy + r + 8), fill=(0, 0, 0, 120))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=TOMATO, outline=CREAM, width=8)
    bf = _poppins(34 if len(label) <= 8 else 28)
    parts = label.split(" ", 1) if len(label) > 8 else [label]
    total = len(parts) * (bf.size + 4)
    for i, part in enumerate(parts):
        w = d.textbbox((0, 0), part, font=bf)[2]
        d.text((cx - w / 2, cy - total / 2 + i * (bf.size + 4) - 4), part, font=bf, fill=CREAM)

    # ribbon
    rf = _poppins(30)
    text = "RECEITA COMPLETA"
    w = d.textbbox((0, 0), text, font=rf)[2]
    d.rounded_rectangle((46, 612, 46 + w + 56, 676), radius=16, fill=GREEN, outline=CREAM, width=4)
    d.text((74, 620), text, font=rf, fill=CREAM)

    out = img.convert("RGB")
    out.save(output, "JPEG", quality=92, optimize=True)
    if output.stat().st_size > 2_000_000:
        out.save(output, "JPEG", quality=80, optimize=True)
