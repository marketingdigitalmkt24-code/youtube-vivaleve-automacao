"""Receita completa gratuita (fora dos e-books): cartelas do vídeo e imagens do Facebook.

Vídeo (1920x1080, transparente sobre a filmagem): abertura → ingredientes com quantidades
→ cada passo numerado → "mais de 1.000 receitas no e-book". Faixa das legendas livre.
Facebook (1080x1350, JPG): capa com foto do prato, ingredientes, modo de preparo e e-book.
"""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from recipe_preview import W, _brand_chip, _canvas, _label, _shadow_panel, cta_card, opening_card
from vivaleve_thumbnail_style import CREAM, DEEP, GOLD, GREEN, _bitter, _poppins, _wrap

FW, FH = 1080, 1350


def _chunks(items: list, size: int) -> list[list]:
    return [items[i:i + size] for i in range(0, len(items), size)] or [[]]


def _list_card(title: str, rows: list[str], path: Path, numbered: bool = False, start: int = 1) -> Path:
    img, d = _canvas()
    _brand_chip(img, d)
    size = 58 if numbered else 50
    f = _poppins(size)
    step = int(size * 1.42)
    lines = []
    for i, row in enumerate(rows, start=start):
        wrapped = _wrap(d, row, f, 1580) or [row]
        prefix = f"{i}." if numbered else "•"
        lines.append((prefix, wrapped[0]))
        lines += [("", extra) for extra in wrapped[1:4]]
    top = 150
    height = 130 + len(lines) * step
    _shadow_panel(img, (40, top, W - 40, min(top + height, 810)))
    d = ImageDraw.Draw(img)
    _label(d, 76, top + 26, title, size=38)
    y = top + 120
    for prefix, text in lines:
        if y + size > 800:
            break
        d.text((80, y), prefix, font=f, fill=GOLD)
        d.text((80 + int(size * 1.6), y), text, font=f, fill=CREAM)
        y += step
    img.save(path)
    return path


def build_open_recipe_overlays(recipe: dict, duration: float, directory: Path, site: str = "") -> list[dict]:
    """Cartelas cronometradas pelo peso de cada trecho da narração."""
    directory.mkdir(parents=True, exist_ok=True)
    title = str(recipe.get("title", ""))
    ingredients = list(recipe.get("ingredients") or [])
    steps = list(recipe.get("steps") or [])
    cards = [(opening_card(title, directory / "o01-abertura.png"), len(title) + 60)]
    for n, group in enumerate(_chunks(ingredients, 5), start=1):
        label = "INGREDIENTES" if len(ingredients) <= 5 else f"INGREDIENTES {n}/{len(_chunks(ingredients, 5))}"
        cards.append((_list_card(label, group, directory / f"o02-ingredientes-{n}.png"), sum(len(x) for x in group) + 20))
    for i, step in enumerate(steps, start=1):
        cards.append((_list_card(f"PASSO {i} DE {len(steps)}", [step], directory / f"o03-passo-{i}.png",
                                 numbered=True, start=i), len(step) + 10))
    cards.append((cta_card(title, site, directory / "o04-ebook.png"), 170))
    total = sum(w for _, w in cards)
    plan, t = [], 0.0
    for path, weight in cards:
        span = duration * weight / total
        plan.append({"path": path, "start": round(t + 0.15, 3), "end": round(min(t + span, duration), 3)})
        t += span
    return [p for p in plan if p["end"] - p["start"] > 0.8]


# ----------------------------------------------------------------------------- Facebook

def _fb_canvas(color=CREAM) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (FW, FH), color)
    return img, ImageDraw.Draw(img)


def _fb_header(d, title: str, y: int = 70) -> int:
    d.rounded_rectangle((60, y, 360, y + 70), radius=35, fill=GREEN)
    d.text((95, y + 8), "VivaLeve", font=_bitter(44), fill=CREAM)
    f = _bitter(58)
    y += 110
    for line in (_wrap(d, title.upper(), f, 960) or [title])[:3]:
        d.text((60, y), line, font=f, fill=DEEP)
        y += 66
    return y + 20


def _fb_list(title: str, label: str, rows: list[str], path: Path, numbered: bool) -> Path:
    img, d = _fb_canvas()
    y = _fb_header(d, title)
    _label(d, 60, y, label, fill=GOLD, color=DEEP, size=36)
    y += 100
    f = _poppins(38)
    for i, row in enumerate(rows, start=1):
        wrapped = _wrap(d, row, f, 860) or [row]
        d.text((60, y), f"{i}." if numbered else "•", font=f, fill=GREEN)
        for line in wrapped:
            d.text((130, y), line, font=f, fill=DEEP)
            y += 52
        y += 14
        if y > FH - 120:
            break
    d.text((60, FH - 90), "Salve para fazer depois!", font=_poppins(32), fill=GREEN)
    img.save(path, "JPEG", quality=90)
    return path


def facebook_images(recipe: dict, cover_frame: Path | None, directory: Path, site: str = "",
                    cta_line: str = "Clique no link do post", prefix: str = "fb") -> list[Path]:
    """Carrossel: capa (foto do prato), ingredientes, modo de preparo (1–2 imagens) e e-book."""
    directory.mkdir(parents=True, exist_ok=True)
    title = str(recipe.get("title", ""))
    out = []
    cover, d = _fb_canvas(GREEN)
    if cover_frame and Path(cover_frame).is_file():
        with Image.open(cover_frame) as src:
            cover = ImageOps.fit(src.convert("RGB"), (FW, FH), Image.Resampling.LANCZOS)
        shade = Image.new("RGBA", (FW, FH), (0, 0, 0, 0))
        ImageDraw.Draw(shade).rectangle((0, FH - 520, FW, FH), fill=DEEP + (215,))
        cover = Image.alpha_composite(cover.convert("RGBA"), shade).convert("RGB")
        d = ImageDraw.Draw(cover)
    f = _bitter(78)
    lines = (_wrap(d, title.upper(), f, 960) or [title])[:3]
    y = FH - 470
    for i, line in enumerate(lines):
        d.text((60, y), line, font=f, fill=GOLD if i == len(lines) - 1 else CREAM)
        y += 88
    d.rounded_rectangle((60, FH - 150, 640, FH - 80), radius=35, fill=GOLD)
    d.text((88, FH - 140), "RECEITA COMPLETA »", font=_poppins(40), fill=DEEP)
    out.append(directory / f"{prefix}-1-capa.jpg")
    cover.save(out[-1], "JPEG", quality=90)
    out.append(_fb_list(title, "INGREDIENTES", list(recipe.get("ingredients") or []), directory / f"{prefix}-2-ingredientes.jpg", False))
    steps = list(recipe.get("steps") or [])
    for n, group in enumerate(_chunks(steps, 5), start=1):
        label = "MODO DE PREPARO" if len(steps) <= 5 else f"MODO DE PREPARO {n}/{len(_chunks(steps, 5))}"
        out.append(_fb_list(title, label, group, directory / f"{prefix}-3-preparo-{n}.jpg", True))
    img, d = _fb_canvas(GREEN)
    domain = re.sub(r"^https?://(www\.)?", "", site or "").split("/")[0].split("?")[0] or "viverleve.site"
    y = 300
    for i, line in enumerate(("GOSTOU?", "TEM MAIS DE", "1.000 RECEITAS", "NO E-BOOK")):
        fb = _bitter(96)
        w = d.textbbox((0, 0), line, font=fb)[2]
        d.text(((FW - w) / 2, y), line, font=fb, fill=GOLD if i == 2 else CREAM)
        y += 112
    f2 = _poppins(44)
    for line in (cta_line, domain):
        w = d.textbbox((0, 0), line, font=f2)[2]
        d.text(((FW - w) / 2, y + 60), line, font=f2, fill=CREAM)
        y += 70
    out.append(directory / f"{prefix}-4-ebook.jpg")
    img.save(out[-1], "JPEG", quality=90)
    return out
