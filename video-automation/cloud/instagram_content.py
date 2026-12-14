"""Conteúdo do Instagram (@ebook.com.receitas): formato do post de cada horário e imagens 4:5.

Formatos intercalados ao longo do dia (cada horário do canal vira 1 post):
* Short (vertical) → Reels com a versão "-instagram.mp4" ("link na bio").
* Receita completa gratuita → carrossel com a receita inteira (ingredientes e preparo).
* Vídeo normal (prévia de receita dos e-books) → alterna carrossel e imagem única.
  O carrossel/imagem da prévia mostra só a foto, o nome e os nomes dos ingredientes:
  quantidades e modo de preparo ficam no e-book (mesma regra dos vídeos).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from vivaleve_thumbnail_style import CREAM, DEEP, GOLD, GREEN, _bitter, _poppins, _wrap

IW, IH = 1080, 1350
from sales_copy import INSTAGRAM_HANDLE as HANDLE  # noqa: E402
REELS, CAROUSEL, IMAGE = "reels", "carousel", "image"


def instagram_format(vertical: bool, open_recipe: bool, slot: int, horizontal_slots: list[int]) -> str:
    """Reels nos Shorts; carrossel na receita completa; nos normais, alterna carrossel e imagem."""
    if open_recipe:
        return CAROUSEL
    if vertical:
        return REELS
    teaser_slots = sorted(horizontal_slots)
    index = teaser_slots.index(slot) if slot in teaser_slots else slot
    return CAROUSEL if index % 2 == 0 else IMAGE


def _photo(frame: Path | None) -> Image.Image:
    if frame and Path(frame).is_file():
        with Image.open(frame) as src:
            return ImageOps.fit(src.convert("RGB"), (IW, IH), Image.Resampling.LANCZOS)
    return Image.new("RGB", (IW, IH), GREEN)


def _shade(img: Image.Image, top: int, alpha: int = 215) -> Image.Image:
    layer = Image.new("RGBA", (IW, IH), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rectangle((0, top, IW, IH), fill=DEEP + (alpha,))
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def _chip(d: ImageDraw.ImageDraw, y: int = 60) -> None:
    d.rounded_rectangle((60, y, 360, y + 70), radius=35, fill=GREEN)
    d.text((95, y + 8), "VivaLeve", font=_bitter(44), fill=CREAM)


def _pill(d: ImageDraw.ImageDraw, text: str, y: int, x: int = 60, size: int = 40) -> None:
    f = _poppins(size)
    w = d.textbbox((0, 0), text, font=f)[2]
    d.rounded_rectangle((x, y, x + w + 56, y + size + 32), radius=(size + 32) // 2, fill=GOLD)
    d.text((x + 28, y + 10), text, font=f, fill=DEEP)


def _title_block(d: ImageDraw.ImageDraw, title: str, y: int, size: int = 78) -> int:
    f = _bitter(size)
    lines = (_wrap(d, title.upper(), f, 960) or [title])[:3]
    for i, line in enumerate(lines):
        d.text((60, y), line, font=f, fill=GOLD if i == len(lines) - 1 else CREAM)
        y += int(size * 1.13)
    return y


def _hook_band(d: ImageDraw.ImageDraw, title: str, y: int = 160) -> None:
    """Faixa de gancho grande no topo (mesmos ganchos do vídeo viral, sem promessa de saúde)."""
    from viral_edit import HOOKS
    hook = HOOKS[sum(map(ord, title)) % len(HOOKS)]
    f = _bitter(64)
    lines = (_wrap(d, hook, f, 900) or [hook])[:2]
    height = 40 + 74 * len(lines)
    d.rounded_rectangle((40, y, IW - 40, y + height), radius=28, fill=GOLD)
    for i, line in enumerate(lines):
        _centered(d, line, f, y + 18 + 74 * i, DEEP)


def _cover(title: str, frame: Path | None, path: Path, pill: str) -> Path:
    img = _shade(_photo(frame), IH - 540)
    d = ImageDraw.Draw(img)
    _chip(d)
    _hook_band(d, title)
    _save_badge(d)
    _title_block(d, title, IH - 490)
    _pill(d, pill, IH - 150)
    img.save(path, "JPEG", quality=90)
    return path


def _centered(d, text, font, y, fill):
    w = d.textbbox((0, 0), text, font=font)[2]
    d.text(((IW - w) / 2, y), text, font=font, fill=fill)


def _save_badge(d: ImageDraw.ImageDraw) -> None:
    """Selo redondo "SALVA PRA DEPOIS" (salvamentos puxam o alcance no Instagram)."""
    cx, cy, r = IW - 150, 90, 82
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(214, 64, 48), outline=CREAM, width=6)
    for i, word in enumerate(("SALVA", "PRA", "DEPOIS")):
        f = _poppins(28)
        w = d.textbbox((0, 0), word, font=f)[2]
        d.text((cx - w / 2, cy - 52 + 34 * i), word, font=f, fill=CREAM)


def _ingredients_card(title: str, names: list[str], path: Path, frame: Path | None = None) -> Path:
    img = Image.new("RGB", (IW, IH), CREAM)
    if frame and Path(frame).is_file():  # foto do prato no topo: mais chamativo que fundo liso
        with Image.open(frame) as src:
            img.paste(ImageOps.fit(src.convert("RGB"), (IW, 430), Image.Resampling.LANCZOS), (0, 0))
    d = ImageDraw.Draw(img)
    _chip(d)
    y = 470
    _pill(d, "SÓ ISSO AQUI:", y, size=44)
    y += 120
    shown = names[:6]
    f = _bitter(78 if len(shown) <= 4 else 64)
    step = 108 if len(shown) <= 4 else 90
    for i, name in enumerate(shown, start=1):
        d.ellipse((60, y + 8, 130, y + 78), fill=GREEN)
        num = _poppins(40)
        w = d.textbbox((0, 0), str(i), font=num)[2]
        d.text((95 - w / 2, y + 16), str(i), font=num, fill=CREAM)
        d.text((160, y), (name[:1].upper() + name[1:])[:22], font=f, fill=DEEP)
        y += step
    d.text((60, IH - 200), "Quantidades e passo a passo", font=_poppins(36), fill=GREEN)
    d.text((60, IH - 150), "completos no e-book VivaLeve »", font=_poppins(36), fill=GREEN)
    img.save(path, "JPEG", quality=90)
    return path


def _result_card(frame: Path | None, minutes: int | None, path: Path) -> Path:
    img = _shade(_photo(frame), IH - 420)
    d = ImageDraw.Draw(img)
    _chip(d)
    head = f"PRONTA EM {minutes} MIN" if minutes else "FICA ASSIM!"
    d.text((60, IH - 370), head, font=_bitter(76), fill=GOLD)
    d.text((60, IH - 270), "O passo a passo completo", font=_poppins(42), fill=CREAM)
    d.text((60, IH - 214), "está no e-book VivaLeve", font=_poppins(42), fill=CREAM)
    _pill(d, "ARRASTE »", IH - 140, size=34)
    img.save(path, "JPEG", quality=90)
    return path


def cta_card(path: Path, headline: tuple[str, ...] = ("QUER A", "RECEITA", "COMPLETA?")) -> Path:
    img = Image.new("RGB", (IW, IH), GREEN)
    d = ImageDraw.Draw(img)
    y = 230
    for i, line in enumerate(headline):
        _centered(d, line, _bitter(104), y, GOLD if i == len(headline) - 1 else CREAM)
        y += 120
    y += 40
    for line in ("Mais de 1.000 receitas com", "quantidades e passo a passo", "no e-book VivaLeve"):
        _centered(d, line, _poppins(44), y, CREAM)
        y += 64
    y += 50
    f = _poppins(54)
    w = d.textbbox((0, 0), "LINK NA BIO", font=f)[2]
    d.rounded_rectangle(((IW - w) / 2 - 44, y, (IW + w) / 2 + 44, y + 100), radius=50, fill=GOLD)
    _centered(d, "LINK NA BIO", f, y + 14, DEEP)
    _centered(d, HANDLE, _poppins(44), y + 140, CREAM)
    _centered(d, "Salve este post para fazer depois!", _poppins(34), IH - 110, GOLD)
    img.save(path, "JPEG", quality=90)
    return path


def teaser_images(title: str, names: list[str], frames: list[Path], minutes: int | None,
                  directory: Path, kind: str) -> list[Path]:
    """Prévia (receita dos e-books): imagem única ou carrossel de 4, sem quantidades nem preparo."""
    directory.mkdir(parents=True, exist_ok=True)
    first = frames[-1] if frames else None
    if kind == IMAGE:
        return [_cover(title, first, directory / "ig-1-post.jpg", "RECEITA COMPLETA: LINK NA BIO")]
    second = frames[len(frames) // 2] if len(frames) > 1 else first
    return [
        _cover(title, first, directory / "ig-1-capa.jpg", "ARRASTE PARA VER »"),
        _ingredients_card(title, names, directory / "ig-2-ingredientes.jpg", second),
        _result_card(second, minutes, directory / "ig-3-resultado.jpg"),
        cta_card(directory / "ig-4-ebook.jpg"),
    ]


# ----------------------------------------------------------------------------- Stories

SW, SH = 1080, 1920
STORY_REEL, STORY_OPEN, STORY_EBOOK = "reel", "open", "ebook"
MAX_STORIES_PER_DAY = 5


def story_plan(n_slots: int, vertical: set[int], open_slots: set[int]) -> dict[int, str]:
    """4–5 Stories por dia, espalhados: Reels de manhã, no meio e à noite; receita completa;
    arte de venda do e-book à tarde (num horário normal depois da receita completa)."""
    verticals = sorted(n for n in vertical if 1 <= n <= n_slots)
    opens = sorted(n for n in open_slots if 1 <= n <= n_slots)
    horizontals = [n for n in range(1, n_slots + 1) if n not in vertical and n not in open_slots]
    plan: dict[int, str] = {}
    if verticals:
        for n in (verticals[0], verticals[len(verticals) // 2], verticals[-1]):
            plan[n] = STORY_REEL
    for n in opens[:1]:
        plan[n] = STORY_OPEN
    after = [n for n in horizontals if not opens or n > opens[0]]
    ebook_slot = (after or horizontals or [None])[0]
    if ebook_slot is not None:
        plan[ebook_slot] = STORY_EBOOK
    return dict(sorted(plan.items())[:MAX_STORIES_PER_DAY])


def _story_photo(frame: Path | None) -> Image.Image:
    if frame and Path(frame).is_file():
        with Image.open(frame) as src:
            return ImageOps.fit(src.convert("RGB"), (SW, SH), Image.Resampling.LANCZOS)
    return Image.new("RGB", (SW, SH), GREEN)


def story_image(kind: str, title: str, frame: Path | None, path: Path) -> Path:
    """Arte 1080x1920 com áreas livres em cima/embaixo (interface dos Stories)."""
    img = _story_photo(frame).convert("RGBA")
    layer = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rectangle((0, 980, SW, SH), fill=DEEP + (225,))
    img = Image.alpha_composite(img, layer).convert("RGB")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((60, 230, 360, 300), radius=35, fill=GREEN)
    d.text((95, 238), "VivaLeve", font=_bitter(44), fill=CREAM)
    if kind == STORY_OPEN:
        _pill(d, "RECEITA COMPLETA GRÁTIS", 1030, size=40)
        y = 1150
        for i, line in enumerate((_wrap(d, title.upper(), _bitter(80), 960) or [title])[:3]):
            d.text((60, y), line, font=_bitter(80), fill=GOLD if i == 2 else CREAM)
            y += 92
        lines = ("Ingredientes e modo de preparo", "no post de hoje do perfil")
    else:
        y = 1040
        for i, line in enumerate(("+1.000 RECEITAS", "NO E-BOOK", "VIVALEVE")):
            d.text((60, y), line, font=_bitter(96), fill=GOLD if i == 0 else CREAM)
            y += 108
        lines = (f"Inclusive {title.lower()}"[:44], "com quantidades e passo a passo")
    y += 30
    for line in lines:
        d.text((60, y), line, font=_poppins(42), fill=CREAM)
        y += 60
    _pill(d, "LINK NA BIO  " + HANDLE, y + 30, size=44)
    img.save(path, "JPEG", quality=92)
    return path
