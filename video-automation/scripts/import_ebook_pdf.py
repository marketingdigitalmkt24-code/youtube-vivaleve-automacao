#!/usr/bin/env python3
"""Extract VivaLeve e-book recipes from the PDF into the private catalog format.

Only the CODE lives in this public repository. The output JSON holds the full
recipes (paid content) and must be stored ONLY in the private repository
`emagrecer-vivaleve` (video-automation/data/extra/), never committed here.

Usage:
  python import_ebook_pdf.py --kind colecao --pdf "VivaLeve - Colecao 1000 Receitas.pdf" --out colecao-1000.json
  python import_ebook_pdf.py --kind sucos   --pdf "VivaLeve - Sucos Naturais.pdf"        --out sucos-naturais.json

Requires `pdftotext` (poppler-utils).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

EBOOKS = {
    "colecao": {"ebook": "colecao-1000-receitas", "title": "VivaLeve – Coleção 1.000 Receitas",
                "id_prefix": "col", "digits": 4, "left_header": "INGREDIENTES", "right_header": "MODO DE PREPARO"},
    "sucos": {"ebook": "sucos-naturais", "title": "VivaLeve – Sucos Naturais",
              "id_prefix": "suc", "digits": 3, "left_header": "INGREDIENTES", "right_header": "SUBSTITUIÇÕES"},
}
PAGE_HEADER = re.compile(r"^\s*VivaLeve\s{3,}\S")
PAGE_NUMBER = re.compile(r"^\s*\d{1,3}\s*$")
DRINK_PREFIXES = ("suco", "água", "agua", "chá", "cha ", "limonada", "vitamina", "smoothie", "shot", "refresco")


def pdf_pages(pdf: Path) -> list[list[str]]:
    text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    return [page.splitlines() for page in text.split("\f")]


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def display_title(kind: str, title: str) -> str:
    """Sucos: 'Verde de abacaxi' -> 'Suco verde de abacaxi' (palavra buscada no YouTube)."""
    title = clean(title)
    if kind == "sucos" and not title.lower().startswith(DRINK_PREFIXES):
        return "Suco " + title[:1].lower() + title[1:]
    return title


def split_columns(lines: list[str], header_line: str, right_header: str) -> tuple[list[str], list[str]]:
    col = header_line.index(right_header)
    left, right = [], []
    for line in lines:
        # tolerate small drifts: cut at the last run of 2+ spaces near the column
        cut = col
        match = None
        for m in re.finditer(r"\s{2,}", line):
            if abs(m.end() - col) <= 6:
                match = m
        if match:
            cut = match.end()
        left.append(line[:cut].rstrip())
        right.append(line[cut:].strip())
    return left, right


def bullets(lines: list[str]) -> list[str]:
    items = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        if text.startswith("•"):
            items.append(clean(text[1:]))
        elif items:
            items[-1] = clean(items[-1] + " " + text)
    return [i for i in items if i]


def parse(kind: str, pdf: Path) -> dict:
    cfg = EBOOKS[kind]
    header_re = re.compile(rf"^\s*(\d{{{cfg['digits']}}})\s+(\S.*\S)\s*$")
    # flatten with page numbers, dropping running headers/footers
    flat: list[tuple[int, str]] = []
    for page_number, lines in enumerate(pdf_pages(pdf), start=1):
        for line in lines:
            if PAGE_HEADER.match(line) or PAGE_NUMBER.match(line):
                continue
            flat.append((page_number, line))

    starts = []  # (header index, number of title lines)
    for i in range(len(flat) - 2):
        if not header_re.match(flat[i][1]):
            continue
        if "Voltar ao capítulo" in flat[i + 1][1]:
            starts.append((i, 1))
        elif flat[i + 1][1].strip() and "Voltar ao capítulo" in flat[i + 2][1]:
            starts.append((i, 2))  # long title wrapped onto a second line
    recipes, chapters = [], {}
    for n, (start, title_lines) in enumerate(starts):
        end = starts[n + 1][0] if n + 1 < len(starts) else len(flat)
        block = [line for _, line in flat[start:end]]
        number, raw_title = header_re.match(block[0]).groups()
        if title_lines == 2:
            raw_title = raw_title + " " + block[1].strip()
        meta = [clean(x) for x in block[title_lines].split("|")]
        body = block[title_lines + 1:]
        # stop at the end of the recipe (chapter pages / index after the last recipe)
        for k, line in enumerate(body):
            if re.match(r"^\s*(CAPÍTULO \d+|Índice alfabético|Plano de 4 semanas|Listas de compras)", line):
                body = body[:k]
                break
        tip = ""
        for k, line in enumerate(body):
            if "Dica VivaLeve:" in line:
                tip = clean(" ".join(x.strip() for x in body[k:]).split("Dica VivaLeve:", 1)[1])
                body = body[:k]
                break
        head_idx = next(k for k, line in enumerate(body) if cfg["left_header"] in line)
        head = body[head_idx]
        rest = body[head_idx + 1:]
        if kind == "colecao":
            left, right = split_columns(rest, head, cfg["right_header"])
            ingredients = bullets(left)
            preparation = clean(" ".join(right))
            chapter_title = meta[1] if len(meta) > 1 else ""
            minutes = next((m for m in meta if m.startswith("Tempo:")), "").replace("Tempo:", "").strip()
            kcal = next((m for m in meta if "kcal" in m), "")
            time_and_calories = " • ".join(x for x in (minutes, kcal.replace("aprox. ", "≈ ")) if x)
            portion = re.search(r"\((.*?)\)", head)
            yield_text = portion.group(1) if portion else ""
            substitutions = []
            storage = ""
        else:
            prep_idx = next((k for k, line in enumerate(rest) if line.strip() == "MODO DE PREPARO"), len(rest))
            left, right = split_columns(rest[:prep_idx], head, cfg["right_header"])
            ingredients = bullets(left)
            substitutions = bullets(right)
            tail = rest[prep_idx + 1:]
            cons_idx = next((k for k, line in enumerate(tail) if line.strip() == "CONSERVAÇÃO"), len(tail))
            preparation = clean(" ".join(tail[:cons_idx]))
            storage = clean(" ".join(tail[cons_idx + 1:]))
            chapter_title = meta[-1] if meta else ""
            minutes = next((m for m in meta if m.startswith("Preparo:")), "").replace("Preparo:", "").strip()
            yield_text = next((m.replace("Rende ", "") for m in meta if m.startswith("Rende")), "")
            time_and_calories = " • ".join(x for x in (minutes, yield_text) if x)
        chapter_number = chapters.setdefault(chapter_title, len(chapters) + 1)
        recipes.append({
            "id": f"{cfg['id_prefix']}-{number}",
            "ebook": cfg["ebook"],
            "ebook_number": int(number),
            "title": display_title(kind, raw_title),
            "source_title": clean(raw_title),
            "chapter": chapter_number,
            "chapter_title": chapter_title,
            "ingredients": ingredients,
            "preparation": preparation,
            "time_and_calories": time_and_calories,
            "yield": yield_text,
            "substitutions": substitutions,
            "storage": storage,
            "tip": tip,
            "recipe_source_page": flat[start][0],
            "details_status": "transcribed_from_ebook",
            "status": "details_transcribed_pending_editorial_review",
        })
    return {
        "source": {"ebook": cfg["ebook"], "title": cfg["title"], "pdf": pdf.name,
                   "pages": len(pdf_pages(pdf)), "recipe_count": len(recipes)},
        "chapters": [{"number": num, "title": title,
                      "recipe_count": sum(1 for r in recipes if r["chapter"] == num)}
                     for title, num in chapters.items()],
        "recipes": recipes,
    }


def validate(data: dict) -> list[str]:
    errors = []
    ids = [r["id"] for r in data["recipes"]]
    if len(ids) != len(set(ids)):
        errors.append("IDs duplicados")
    for r in data["recipes"]:
        for field in ("title", "preparation", "time_and_calories"):
            if not r.get(field):
                errors.append(f"{r['id']}: sem {field}")
        if not r.get("ingredients"):
            errors.append(f"{r['id']}: sem ingredientes")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=sorted(EBOOKS), required=True)
    ap.add_argument("--pdf", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    data = parse(a.kind, a.pdf)
    errors = validate(data)
    a.out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"EBOOK_IMPORTED {a.kind}: {len(data['recipes'])} receitas, {len(data['chapters'])} capítulos -> {a.out}")
    for e in errors[:20]:
        print("ERRO:", e)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
