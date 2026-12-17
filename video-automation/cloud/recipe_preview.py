#!/usr/bin/env python3
"""VivaLeve "prévia de criação" overlays for the 16:9 recipe teaser.

The licensed footage plays underneath; these transparent 1920x1080 cards tell the
story of the recipe being created, in the channel's own style (deep green,
cream, golden last line, Bitter Black + Poppins):

  1. abertura     – recipe name (the searched keyword) + benefit badge
  2. ingredientes – the products used (names only, no quantities)
  3. preparo      – the preparation steps as action verbs only (no full method)
  4. resultado    – "receita completa no e-book • link na descrição"

Only ingredient *names* and step *verbs* are shown, so the video stays a teaser
(`full_recipe_disclosed: False`); quantities and the detailed method stay in the
e-book.  Nothing is drawn in the bottom ~260 px, where the synced captions live.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from vivaleve_thumbnail_style import CREAM, DEEP, GOLD, GREEN, TOMATO, _bitter, _leaf, _poppins, _wrap, badge_for

W, H = 1920, 1080

UNITS = (
    r"x[ií]caras?(?:\s*\(ch[aá]\))?|colher(?:es)?(?:\s*\((?:sopa|ch[aá]|sobremesa)\))?(?:\s+de\s+(?:sopa|ch[aá]|sobremesa))?"
    r"|fil[eé]s?|copos?|latas?|pacotes?|potes?|ma[cç]os?|ramos?|dentes?|fatias?|pitadas?|unidades?|un\b|folhas?|talos?"
    r"|cm\b|kg\b|g\b|gramas?|ml\b|l\b|litros?|x[ií]c\.?|cols?\.(?:\s*\(?(?:sopa|ch[aá]|sobremesa)\)?)?|col\b|c\.\s*(?:sopa|ch[aá])|cs\b|cc\b|punhados?|por[cç][oõ](?:es)?|peda[cç]os?|fio\b"
)
LEADING_QTY = re.compile(
    r"^\s*(?:(?:[\d½¼¾⅓⅔]+[\d.,/½¼¾⅓⅔ ]*|um|uma|meia|meio|dois|duas|tr[eê]s|quatro|cinco|seis|algumas?|alguns)\s*)?"
    rf"(?:(?:{UNITS})\s*)?(?:de\s+|do\s+|da\s+)?",
    re.I,
)
TRAILING = re.compile(r"\s*(?:\(.*?\)|,.*|\bpicad[oa]s?\b.*|\bralad[oa]s?\b.*|\ba gosto\b.*|\bem cubos\b.*|\bem rodelas\b.*"
                      r"|\bcortad[oa]s?\b.*|\bfatiad[oa]s?\b.*|\bdesfiad[oa]s?\b.*|\bcozid[oa]s?\b.*|\bamassad[oa]s?\b.*"
                      r"|\bsem pele\b.*|\bsem casca\b.*|\bpara\b.*|\bopcional\b.*|\bmadur[oa]s?\b.*|\bem p[oó]\b.*"
                      r"|\bem flocos\b.*)$", re.I)
SKIP_INGREDIENTS = re.compile(r"^(?:sal|pimenta|[aá]gua|azeite|[oó]leo|sal e pimenta|sal a gosto)\b", re.I)

STEP_VERBS = (
    "adicione", "acrescente", "aqueça", "asse", "bata", "cozinhe", "corte", "coloque", "despeje", "doure",
    "escorra", "espalhe", "finalize", "grelhe", "higienize", "junte", "leve", "lave", "misture", "monte",
    "pique", "polvilhe", "prepare", "rale", "recheie", "refogue", "regue", "retire", "sirva", "tempere",
    "toste", "triture", "unte", "deixe", "descasque", "amasse", "enrole", "frite", "ferva", "mexa", "modele",
    "processe", "separe", "sele", "cubra", "decore", "distribua", "divida", "incorpore", "pincele", "envolva",
)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def ingredient_name(raw: str) -> str:
    """'200 g de peito de frango desfiado' -> 'peito de frango' (no quantity)."""
    text = re.sub(r"\([^)]*\)", " ", str(raw))
    text = re.sub(r"\s+", " ", text).strip(" .;:-•")
    text = LEADING_QTY.sub("", text, count=1).strip()
    text = TRAILING.sub("", text).strip(" .;:-")
    words = text.split()[:4]
    while words and words[-1].lower() in {"de", "do", "da", "dos", "das", "com", "e", "em", "a", "o", "sem", "para"}:
        words.pop()
    return " ".join(words)


def ingredient_names(ingredients: list, limit: int = 5) -> list[str]:
    names, seen = [], set()
    for item in ingredients or []:
        name = ingredient_name(item)
        key = _fold(name)
        if not name or len(name) < 3 or SKIP_INGREDIENTS.match(name) or key in seen:
            continue
        seen.add(key)
        names.append(name)
        if len(names) == limit:
            break
    if not names:  # very short lists: keep whatever we have, even seasonings
        names = [ingredient_name(x) for x in (ingredients or []) if ingredient_name(x)][:limit]
    return names


def preview_actions(recipe: dict) -> list[str]:
    """Only explicit positive actions, in source order, without measures."""
    source = str(recipe.get("preparation") or "").lower()
    actions = []
    for clause in re.split(r"[.;!?\n]+|,\s*|\s+e\s+", source):
        words = re.findall(r"[a-zà-ÿ]+", clause)
        while words and words[0] in ("depois", "então", "agora", "por", "fim", "em", "seguida"):
            words.pop(0)
        if not words or words[0] not in STEP_VERBS or words[0] in (
                "deixe", "leve", "retire", "coloque", "adicione", "acrescente", "prepare", "separe"):
            continue
        verb = words[0].capitalize()
        if verb not in actions:
            actions.append(verb)
    return actions[:2] + actions[-1:] if len(actions)>3 else actions


def step_verbs(preparation: str, limit: int = 4) -> list[str]:
    """Action verbs of the method, in order ('Refogue', 'Misture', 'Asse')."""
    found = []
    for word in re.findall(r"[A-Za-zÀ-ÿ]+", str(preparation)):
        low = word.lower()
        if low in STEP_VERBS and low not in (x.lower() for x in found):
            found.append(low.capitalize())
            if len(found) == limit:
                break
    defaults = ["Separe", "Prepare", "Finalize", "Sirva"]
    for verb in defaults:
        if len(found) >= 3:
            break
        if verb not in found:
            found.append(verb)
    return found[:limit]


def _canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def _shadow_panel(img: Image.Image, box, radius=36, fill=DEEP + (225,)):
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((box[0] + 8, box[1] + 12, box[2] + 8, box[3] + 12), radius=radius, fill=(0, 0, 0, 120))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10)))
    ImageDraw.Draw(img).rounded_rectangle(box, radius=radius, fill=fill)


def _brand_chip(img, d, x=56, y=48):
    d.rounded_rectangle((x, y, x + 300, y + 76), radius=38, fill=CREAM)
    _leaf(d, x + 20, y + 16, 46, GREEN)
    d.text((x + 80, y + 8), "VivaLeve", font=_bitter(46), fill=GREEN)


def _label(d, x, y, text, fill=GOLD, color=DEEP, size=34):
    f = _poppins(size)
    w = d.textbbox((0, 0), text, font=f)[2]
    d.rounded_rectangle((x, y, x + w + 44, y + size + 30), radius=(size + 30) // 2, fill=fill)
    d.text((x + 22, y + 10), text, font=f, fill=color)
    return w + 44


def opening_card(title: str, path: Path) -> Path:
    img, d = _canvas()
    _brand_chip(img, d)
    name = title.upper()
    size = 104
    while size > 56:
        f = _bitter(size)
        lines = _wrap(d, name, f, 1180)
        if len(lines) <= 3:
            break
        size -= 6
    f = _bitter(size)
    lines = _wrap(d, name, f, 1180)[:3]
    top = 160
    height = int(len(lines) * size * 1.1) + 150
    _shadow_panel(img, (40, top, 1300, top + height))
    d = ImageDraw.Draw(img)
    _label(d, 76, top + 28, "RECEITA DO DIA", fill=GOLD)
    y = top + 100
    for i, line in enumerate(lines):
        d.text((76, y), line, font=f, fill=GOLD if i == len(lines) - 1 else CREAM)
        y += int(size * 1.1)
    # benefit badge
    label = badge_for(title)
    cx, cy, r = 1730, 190, 120
    d.ellipse((cx - r + 8, cy - r + 10, cx + r + 8, cy + r + 10), fill=(0, 0, 0, 110))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=TOMATO, outline=CREAM, width=10)
    bf = _poppins(42 if len(label) <= 8 else 34)
    parts = label.split(" ", 1) if len(label) > 8 else [label]
    total = len(parts) * (bf.size + 6)
    for i, part in enumerate(parts):
        w = d.textbbox((0, 0), part, font=bf)[2]
        d.text((cx - w / 2, cy - total / 2 + i * (bf.size + 6) - 6), part, font=bf, fill=CREAM)
    img.save(path)
    return path


def ingredients_card(names: list[str], path: Path) -> Path:
    img, d = _canvas()
    _brand_chip(img, d)
    f = _poppins(44)
    rows = [n[:1].upper() + n[1:] for n in names[:5]]
    width = max([d.textbbox((0, 0), r, font=f)[2] for r in rows] + [420]) + 150
    width = min(width, 880)
    top = 160
    height = 120 + len(rows) * 86
    x0 = W - width - 56
    _shadow_panel(img, (x0, top, W - 56, top + height))
    d = ImageDraw.Draw(img)
    _label(d, x0 + 34, top + 28, "INGREDIENTES", fill=GOLD)
    y = top + 112
    for row in rows:
        lines = _wrap(d, row, f, width - 140) or [row]
        d.ellipse((x0 + 40, y + 14, x0 + 72, y + 46), fill=GREEN, outline=CREAM, width=4)
        d.text((x0 + 92, y), lines[0], font=f, fill=CREAM)
        y += 86
    img.save(path)
    return path


def steps_card(verbs: list[str], path: Path) -> Path:
    img, d = _canvas()
    _brand_chip(img, d)
    top = 160
    f = _poppins(44)
    nf = _bitter(52)
    chips = []
    for i, verb in enumerate(verbs, start=1):
        w = d.textbbox((0, 0), verb, font=f)[2]
        chips.append((i, verb, w + 150))
    total = sum(c[2] for c in chips) + 24 * (len(chips) - 1)
    panel_w = max(total + 80, 640)
    _shadow_panel(img, (40, top, 40 + panel_w, top + 230))
    d = ImageDraw.Draw(img)
    _label(d, 76, top + 26, "PRÉVIA DO PREPARO", fill=GOLD)
    x = 80
    for i, verb, w in chips:
        d.rounded_rectangle((x, top + 110, x + w, top + 196), radius=43, fill=CREAM)
        d.ellipse((x + 10, top + 118, x + 80, top + 188), fill=GREEN)
        nw = d.textbbox((0, 0), str(i), font=nf)[2]
        d.text((x + 45 - nw / 2, top + 120), str(i), font=nf, fill=CREAM)
        d.text((x + 98, top + 124), verb, font=f, fill=DEEP)
        x += w + 24
    img.save(path)
    return path


def cta_card(title: str, site: str, path: Path) -> Path:
    img, d = _canvas()
    _brand_chip(img, d)
    domain = re.sub(r"^https?://(www\.)?", "", site or "").split("/")[0].split("?")[0] or "link na descrição"
    top = 150
    _shadow_panel(img, (360, top, 1560, top + 330), fill=GREEN + (238,))
    d = ImageDraw.Draw(img)
    f1 = _bitter(70)
    head = "RECEITA COMPLETA NO E-BOOK"
    w = d.textbbox((0, 0), head, font=f1)[2]
    if w > 1120:
        f1 = _bitter(58)
        w = d.textbbox((0, 0), head, font=f1)[2]
    d.text(((W - w) / 2, top + 40), head, font=f1, fill=CREAM)
    f2 = _poppins(40)
    sub = "Ingredientes, quantidades e passo a passo"
    w2 = d.textbbox((0, 0), sub, font=f2)[2]
    d.text(((W - w2) / 2, top + 140), sub, font=f2, fill=CREAM)
    f3 = _poppins(44)
    link = f"{domain}  •  LINK NA DESCRIÇÃO"
    w3 = d.textbbox((0, 0), link, font=f3)[2]
    d.rounded_rectangle(((W - w3) / 2 - 36, top + 220, (W + w3) / 2 + 36, top + 300), radius=40, fill=GOLD)
    d.text(((W - w3) / 2, top + 232), link, font=f3, fill=DEEP)
    img.save(path)
    return path


def build_preview_overlays(recipe: dict, duration: float, directory: Path, site: str = "") -> list[dict]:
    """Return [{'path', 'start', 'end'}] timed over the narration (seconds)."""
    directory.mkdir(parents=True, exist_ok=True)
    title = str(recipe.get("title", "")).strip()
    names = ingredient_names(recipe.get("ingredients") or [])
    verbs = preview_actions(recipe) or step_verbs(recipe.get("preparation", ""))
    d = max(duration, 12.0)
    opening_end = min(4.5, d * 0.15)
    cta_start = max(d - 7.0, d * 0.78)
    middle = (cta_start - opening_end)
    ingredients_end = opening_end + middle * 0.5
    plan = [
        (opening_card(title, directory / "01-abertura.png"), 0.0, opening_end),
        (ingredients_card(names, directory / "02-ingredientes.png"), opening_end + 0.3, ingredients_end),
        (steps_card(verbs, directory / "03-preparo.png"), ingredients_end + 0.3, cta_start),
        (cta_card(title, site, directory / "04-ebook.png"), cta_start + 0.2, duration),
    ]
    return [{"path": p, "start": round(s, 3), "end": round(min(e, duration), 3)} for p, s, e in plan if e - s > 0.8]


# ---------------------------------------------------------------------------
# Short em tela cheia (1080x1920). Área livre: legendas em ~1180-1420 px e a
# interface do Shorts embaixo (~1500+) e na lateral direita (botões).
VW, VH = 1080, 1920


def _vcanvas():
    img = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def _centered(d, text, font, y, fill, stroke=6):
    w = d.textbbox((0, 0), text, font=font)[2]
    x = (VW - w) / 2
    d.text((x + 4, y + 5), text, font=font, fill=(0, 0, 0, 170), stroke_width=stroke, stroke_fill=(0, 0, 0, 170))
    d.text((x, y), text, font=font, fill=fill, stroke_width=stroke, stroke_fill=DEEP)


def vertical_opening(title: str, path: Path) -> Path:
    img, d = _vcanvas()
    _brand_chip(img, d, x=(VW - 300) // 2, y=170)
    name = title.upper()
    size = 108
    while size > 60:
        f = _bitter(size)
        lines = _wrap(d, name, f, 960)
        if len(lines) <= 4:
            break
        size -= 6
    f = _bitter(size)
    lines = _wrap(d, name, f, 960)[:4]
    y = 300
    for i, line in enumerate(lines):
        _centered(d, line, f, y, GOLD if i == len(lines) - 1 else CREAM)
        y += int(size * 1.08)
    label = badge_for(title)
    bf = _poppins(40)
    w = d.textbbox((0, 0), label, font=bf)[2]
    d.rounded_rectangle(((VW - w) / 2 - 34, y + 30, (VW + w) / 2 + 34, y + 110), radius=40, fill=TOMATO,
                        outline=CREAM, width=6)
    d.text(((VW - w) / 2, y + 44), label, font=bf, fill=CREAM)
    img.save(path)
    return path


def vertical_ingredients(names: list[str], path: Path) -> Path:
    img, d = _vcanvas()
    _brand_chip(img, d, x=60, y=150)
    rows = [n[:1].upper() + n[1:] for n in names[:5]]
    f = _poppins(50)
    top = 270
    _shadow_panel(img, (60, top, 900, top + 130 + len(rows) * 96))
    d = ImageDraw.Draw(img)
    _label(d, 96, top + 30, "INGREDIENTES", size=38)
    y = top + 120
    for row in rows:
        line = (_wrap(d, row, f, 720) or [row])[0]
        d.ellipse((100, y + 18, 136, y + 54), fill=GREEN, outline=CREAM, width=4)
        d.text((158, y), line, font=f, fill=CREAM)
        y += 96
    img.save(path)
    return path


def vertical_steps(verbs: list[str], path: Path) -> Path:
    img, d = _vcanvas()
    _brand_chip(img, d, x=60, y=150)
    top = 270
    rows = verbs[:4]
    _shadow_panel(img, (60, top, 900, top + 130 + len(rows) * 110))
    d = ImageDraw.Draw(img)
    _label(d, 96, top + 30, "PRÉVIA DO PREPARO", size=38)
    f, nf = _poppins(54), _bitter(56)
    y = top + 125
    for i, verb in enumerate(rows, start=1):
        d.rounded_rectangle((96, y, 860, y + 92), radius=46, fill=CREAM)
        d.ellipse((106, y + 8, 182, y + 84), fill=GREEN)
        nw = d.textbbox((0, 0), str(i), font=nf)[2]
        d.text((144 - nw / 2, y + 10), str(i), font=nf, fill=CREAM)
        d.text((206, y + 14), verb, font=f, fill=DEEP)
        y += 110
    img.save(path)
    return path


def vertical_cta(site: str, path: Path, target: str = "youtube") -> Path:
    """Chamada final: YouTube → visitar o canal e o link do site; Facebook → clicar no link da descrição."""
    img, d = _vcanvas()
    domain = re.sub(r"^https?://(www\.)?", "", site or "").split("/")[0].split("?")[0] or "viverleve.site"
    top = 230
    _shadow_panel(img, (60, top, 1020, top + 640), fill=GREEN + (240,))
    d = ImageDraw.Draw(img)
    f1 = _bitter(84)
    for i, line in enumerate(("CONHEÇA O", "E-BOOK", "VIVALEVE")):
        _centered(d, line, f1, top + 36 + i * 92, GOLD if i == 2 else CREAM, stroke=4)
    f2 = _poppins(38)
    sub = "Receita completa e passo a passo"
    w = d.textbbox((0, 0), sub, font=f2)[2]
    d.text(((VW - w) / 2, top + 326), sub, font=f2, fill=CREAM)
    f3 = _poppins(46)
    pill = {"facebook": "CLIQUE NO LINK", "instagram": "LINK NA BIO"}.get(target, "VISITE NOSSO CANAL")
    w3 = d.textbbox((0, 0), pill, font=f3)[2]
    d.rounded_rectangle(((VW - w3) / 2 - 36, top + 400, (VW + w3) / 2 + 36, top + 486), radius=43, fill=GOLD)
    d.text(((VW - w3) / 2, top + 412), pill, font=f3, fill=DEEP)
    f4 = _poppins(40)
    line = {"facebook": "da descrição e conheça o e-book",
            "instagram": "do perfil e conheça o e-book"}.get(target, "e acesse o link do site")
    w4 = d.textbbox((0, 0), line, font=f4)[2]
    d.text(((VW - w4) / 2, top + 508), line, font=f4, fill=CREAM)
    f5 = _poppins(36)
    w5 = d.textbbox((0, 0), domain, font=f5)[2]
    d.text(((VW - w5) / 2, top + 568), domain, font=f5, fill=GOLD)
    img.save(path)
    return path


def build_vertical_overlays(recipe: dict, duration: float, directory: Path, site: str = "",
                            target: str = "youtube") -> list[dict]:
    """Mesma história da prévia, desenhada para o Short em tela cheia."""
    directory.mkdir(parents=True, exist_ok=True)
    title = str(recipe.get("title", "")).strip()
    names = ingredient_names(recipe.get("ingredients") or [])
    verbs = preview_actions(recipe) or step_verbs(recipe.get("preparation", ""))
    d = max(duration, 10.0)
    opening_end = min(3.5, d * 0.16)
    cta_start = max(d - 6.0, d * 0.75)
    ingredients_end = opening_end + (cta_start - opening_end) * 0.5
    plan = [
        (vertical_opening(title, directory / "v01-abertura.png"), 0.0, opening_end),
        (vertical_ingredients(names, directory / "v02-ingredientes.png"), opening_end + 0.2, ingredients_end),
        (vertical_steps(verbs, directory / "v03-preparo.png"), ingredients_end + 0.2, cta_start),
        (vertical_cta(site, directory / f"v04-ebook-{target}.png", target), cta_start + 0.2, duration),
    ]
    return [{"path": p, "start": round(s, 3), "end": round(min(e, duration), 3)} for p, s, e in plan if e - s > 0.8]
