"""Edição "viral" do VivaLeve (grátis): gancho, cortes rápidos com zoom, legenda grande e música.

Padrão dos Reels/Shorts de receita que mais performam:
* 1º segundo = prato pronto + texto de gancho grande (a pessoa decide em ~1 s se fica);
* cortes rápidos (~1 s no vertical) alternando as cenas de preparo, com leve zoom em cada corte;
* legenda palavra por palavra, letra grossa e grande, palavra falada em dourado;
* termina no prato pronto com "RECEITA NO E-BOOK" (salvamentos e compartilhamentos sobem o alcance);
* música de fundo baixa por baixo da narração (Mixkit, licença gratuita de música).

Tudo aqui é opcional para o render: se algo falhar, o vídeo sai no formato anterior.
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

import requests
from PIL import Image, ImageDraw

from vivaleve_thumbnail_style import CREAM, DEEP, GOLD, GREEN, _bitter, _poppins, _wrap

FONTS_DIR = Path(__file__).resolve().parent / "fonts"
MUSIC_PAGES = (
    "https://mixkit.co/free-stock-music/tag/cooking/",
    "https://mixkit.co/free-stock-music/mood/happy/",
    "https://mixkit.co/free-stock-music/mood/upbeat/",
)
MUSIC_LICENSE = "Mixkit Stock Music Free License"
MUSIC_LICENSE_URL = "https://mixkit.co/license/#musicFree"
HEADERS = {"User-Agent": "VivaLeveRecipeVideo/1.0"}


# ----------------------------------------------------------------------------- cortes

def cut_plan(clip_lengths: list[float], duration: float, vertical: bool) -> list[tuple[int, float, float]]:
    """[(índice do clipe, início no clipe, duração)] cobrindo ``duration``.

    O último clipe é o prato pronto (``order_clips_for_short``): abre o vídeo (gancho) e fecha.
    """
    n = len(clip_lengths)
    if n < 2 or duration <= 0:
        return [(i, 0.0, duration / max(n, 1)) for i in range(n)]
    cut = 1.0 if vertical else 2.4
    hook = min(1.1 if vertical else 2.0, duration * 0.2)
    ending = min(max(1.6, cut * 1.4), duration * 0.3)
    last = n - 1
    process = list(range(n - 1)) or [0]
    plan = [(last, _offset(clip_lengths[last], hook, 0.0), hook)]
    middle = duration - hook - ending
    used = {i: 0 for i in process}
    k = 0
    while middle > 0.05:
        pace = (0.85, 1.15, 1.0) if vertical else (0.8, 1.0, 1.2)
        length = min(cut * pace[k % 3], middle)
        if middle - length < cut * 0.5:  # não deixar um corte minúsculo no fim
            length = middle
        idx = process[k % len(process)]
        start = _offset(clip_lengths[idx], length, used[idx] * 1.3)
        used[idx] += 1
        plan.append((idx, start, length))
        middle -= length
        k += 1
    plan.append((last, _offset(clip_lengths[last], ending, hook + .4), ending))
    return plan


def _offset(clip_length: float, length: float, wanted: float) -> float:
    room = max(0.0, float(clip_length or 0) - length - 0.05)
    return round(wanted % room, 3) if room > 0 else 0.0


# ----------------------------------------------------------------------------- legenda

def _ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def word_groups(words: list[dict], size: int = 3) -> list[list[dict]]:
    groups, current = [], []
    for word in words:
        if not str(word.get("text", "")).strip():
            continue
        current.append(word)
        if len(current) >= size or re.search(r"[.!?;:,]$", word["text"]):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def karaoke_ass(words: list[dict], out: Path, size: tuple[int, int]) -> Path:
    """Legenda estilo Reels: 1–3 palavras por vez, MAIÚSCULAS, palavra falada em dourado."""
    width, height = size
    vertical = height > width
    font_size = 118 if vertical else 76
    pos_y = int(height * (0.64 if vertical else 0.86))
    header = "\n".join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Viral,Poppins,{font_size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,"
        f"{7 if vertical else 5},3,5,40,40,0,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])
    gold = "&H0028C8FF&"  # dourado VivaLeve (255,200,40) em BGR
    lines = []
    groups = word_groups(words, 2 if vertical else 3)
    for g, group in enumerate(groups):
        group_end = (groups[g + 1][0]["start"] if g + 1 < len(groups)
                     else group[-1]["start"] + max(group[-1].get("duration", 0.4), 0.4))
        for i, word in enumerate(group):
            start = word["start"]
            end = group[i + 1]["start"] if i + 1 < len(group) else group_end
            if end - start < 0.05:
                continue
            parts = []
            for j, other in enumerate(group):
                text = str(other["text"]).upper().replace("{", "").replace("}", "")
                parts.append(f"{{\\c{gold}}}{text}{{\\c&H00FFFFFF&}}" if j == i else text)
            pop = "{\\fscx112\\fscy112\\t(0,90,\\fscx100\\fscy100)}" if i == 0 else ""
            lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Viral,,0,0,0,,"
                         f"{{\\pos({width // 2},{pos_y})}}{pop}{' '.join(parts)}")
    out.write_text(header + "\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return out


def load_words(path: Path) -> list[dict]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return [w for w in data if isinstance(w, dict) and "start" in w and w.get("text")]
    except (OSError, ValueError):
        return []


# ----------------------------------------------------------------------------- cartelas

HOOKS = ("VOCÊ PRECISA TESTAR", "OLHA O QUE DÁ PRA FAZER", "FAZ DESSE JEITO", "FICA PRONTO RAPIDINHO",
         "TODO MUNDO PEDE A RECEITA", "SALVA PRA FAZER HOJE")


def hook_text(recipe: dict, seed: str, minutes: int | None = None) -> str:
    """Texto curto do gancho (sem promessa de saúde)."""
    if minutes:
        return f"EM {minutes} MINUTOS" if minutes > 1 else "EM 1 MINUTO"
    options = ["JÁ PROVOU?", "FARIA EM CASA?", "QUE TAL HOJE?"]
    return random.Random(seed).choice(options)


def _banner(text: str, sub: str, path: Path, size: tuple[int, int], top: int) -> Path:
    width, height = size
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    big = _bitter(104 if height > width else 80)
    lines = _wrap(d, text, big, width - 160) or [text]
    y = top
    for i, line in enumerate(lines[:2]):
        w = d.textbbox((0, 0), line, font=big)[2]
        d.text(((width - w) / 2, y), line, font=big, fill=GOLD if i == len(lines[:2]) - 1 else CREAM,
               stroke_width=8, stroke_fill=DEEP)
        y += int(big.size * 1.12)
    if sub:
        small = _poppins(50 if height > width else 40)
        w = d.textbbox((0, 0), sub, font=small)[2]
        while w > width - 150 and small.size > 26:
            small = _poppins(small.size - 2)
            w = d.textbbox((0, 0), sub, font=small)[2]
        d.rounded_rectangle(((width - w) / 2 - 34, y + 14, (width + w) / 2 + 34, y + 14 + small.size + 34),
                            radius=(small.size + 34) // 2, fill=GREEN)
        d.text(((width - w) / 2, y + 28), sub, font=small, fill=CREAM)
    img.save(path)
    return path


def viral_overlays(recipe: dict, duration: float, directory: Path, size: tuple[int, int], seed: str,
                   minutes: int | None, cta: str, words=None) -> list[dict]:
    """Gancho no início (prato pronto) e "RECEITA NO E-BOOK" no fim."""
    directory.mkdir(parents=True, exist_ok=True)
    width, height = size
    top = 250 if height > width else 70
    name = str(recipe.get("title", "")).upper()
    if len(name)>38:
        name = name[:38].rsplit(" ",1)[0].rstrip(",") + "…"
    hook = _banner(hook_text(recipe, seed, minutes), name, directory / "viral-hook.png", size, top)
    end = _banner("RECEITA NO E-BOOK", cta, directory / "viral-end.png", size, top)
    hook_end = min(1.55, duration * 0.22)
    end_start = max(hook_end + 0.5, duration - 2.4)
    overlays = [{"path": hook, "start": 0.0, "end": round(hook_end, 3)}]
    try:
        from recipe_preview import ingredient_names
        names = ingredient_names(recipe.get("ingredients") or [], limit=4)
    except Exception:  # noqa: BLE001
        names = []
    from recipe_preview import preview_actions
    actions = preview_actions(recipe)
    if names and actions and end_start-hook_end >= 3.2:
        # Reserve time to read the ingredients and reveal the dish before the CTA.
        def cue(token, fallback, low, high):
            times = [float(w["start"]) for w in (words or [])
                     if str(w.get("text","")).strip(" ,.!?:").casefold()==token.casefold()
                     and low <= float(w["start"]) <= high]
            return round(times[-1] if times else min(high,max(low,fallback)),3)

        end_start = cue("receita", end_start, hook_end+3.2, duration-1.8)
        split = cue(actions[0], hook_end+(end_start-hook_end)*.53,hook_end+1.85,end_start-1.35)
        overlays.append({"path": ingredient_list(names, directory / "viral-ingredientes.png", size, top),
                         "start": round(hook_end,3), "end": split})
        count = min(len(actions), max(1,int((end_start-split)/.92)))
        selected = actions[:count] if count<2 else actions[:count-1]+actions[-1:]
        start = split
        for j,action in enumerate(selected):
            stop = end_start if j==count-1 else cue(selected[j+1],split+(end_start-split)*(j+1)/count,
                                                     start+.82,end_start-.82*(count-j-1))
            card = _banner(action.upper(), "PRÉVIA DO PREPARO", directory / f"viral-acao-{j}.png", size, top)
            overlays.append({"path":card,"start":start,"end":stop})
            start=stop
    elif names and end_start - hook_end > 1.2:  # o que vai na receita (só nomes, sem quantidades)
        overlays.append({"path": ingredient_list(names, directory / "viral-ingredientes.png", size, top),
                         "start": round(hook_end, 3), "end": round(end_start, 3)})
    overlays.append({"path": end, "start": round(end_start, 3), "end": round(duration, 3)})
    return overlays


def ingredient_list(names: list[str], path: Path, size: tuple[int, int], top: int) -> Path:
    """Cartela "LEVA:" com os nomes dos ingredientes, em chips grandes e legíveis no celular."""
    width, height = size
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    vertical = height > width
    head = _bitter(84 if vertical else 64)
    chip = _poppins(54 if vertical else 40)
    x0 = 70
    d.text((x0, top), "INGREDIENTES", font=head, fill=GOLD, stroke_width=7, stroke_fill=DEEP)
    y = top + int(head.size * 1.25)
    for name in names:
        text = name[:1].upper() + name[1:]
        chip = _poppins(54 if vertical else 40)
        w = d.textbbox((0, 0), text, font=chip)[2]
        while w > width - 280 and chip.size > 26:
            chip = _poppins(chip.size - 2)
            w = d.textbbox((0, 0), text, font=chip)[2]
        d.rounded_rectangle((x0, y, x0 + w + 60, y + chip.size + 36), radius=(chip.size + 36) // 2,
                            fill=CREAM + (240,))
        d.text((x0 + 30, y + 14), text, font=chip, fill=DEEP)
        y += chip.size + 52
    img.save(path)
    return path


# ----------------------------------------------------------------------------- música

def fetch_music(directory: Path, seed: str, session=None) -> tuple[Path, dict] | None:
    """Trilha animada da biblioteca gratuita do Mixkit (uso em vídeos do YouTube/redes sem crédito)."""
    session = session or requests.Session()
    rng = random.Random(seed)
    pages = list(MUSIC_PAGES)
    rng.shuffle(pages)
    for page in pages:
        try:
            html = session.get(page, headers=HEADERS, timeout=25).text
        except requests.RequestException as exc:
            print(f"MUSIC_PAGE_UNAVAILABLE: {page}: {type(exc).__name__}", flush=True)
            continue
        urls = sorted(set(re.findall(r"https://assets\.mixkit\.co/[^\"'\s<>]+?\.mp3", html)))
        rng.shuffle(urls)
        for url in urls[:4]:
            try:
                response = session.get(url, headers=HEADERS, timeout=60)
                response.raise_for_status()
                if len(response.content) < 50_000:
                    continue
                directory.mkdir(parents=True, exist_ok=True)
                path = directory / ("music-" + re.sub(r"[^a-z0-9.-]", "", url.rsplit("/", 1)[-1].lower()))
                path.write_bytes(response.content)
                credit = {"source": "Mixkit", "url": url, "page": page, "license": MUSIC_LICENSE,
                          "license_url": MUSIC_LICENSE_URL}
                print(f"MUSIC_APPROVED: {path.name} ({MUSIC_LICENSE})", flush=True)
                return path, credit
            except requests.RequestException as exc:
                print(f"MUSIC_REJECTED: {url}: {type(exc).__name__}", flush=True)
    print("MUSIC_UNAVAILABLE: vídeo segue só com a narração", flush=True)
    return None
