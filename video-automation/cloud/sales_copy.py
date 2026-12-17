"""Copy de venda do VivaLeve (narração e descrição), igual em todos os vídeos.

Estrutura: gancho → benefício concreto (tempo de preparo, ingredientes do dia a dia)
→ o que falta (quantidades, passo a passo, dica) está no e-book → chamada para a ação.
Só usa fatos dos próprios e-books (tempo, número de receitas, plano de 4 semanas)
e nunca promete saúde/emagrecimento. Não revela ingredientes nem quantidades.
"""
from __future__ import annotations

import os
import re

OFFERS = {
    "colecao-1000-receitas": {
        "spoken": "na Coleção VivaLeve, com mil receitas",
        "written": "Coleção VivaLeve com 1.000 receitas, organizadas em 10 capítulos",
        "tip": True,
    },
    "sucos-naturais": {
        "spoken": "no e-book Sucos Naturais, com 152 receitas e um plano de 4 semanas",
        "written": "E-book Sucos Naturais: 152 receitas + plano de 4 semanas com lista de compras",
        "tip": True,
    },
}
DEFAULT_OFFER = {"spoken": "no e-book VivaLeve", "written": "E-book VivaLeve com receitas leves para o dia a dia",
                 "tip": False}


# Página de venda de cada e-book (link da descrição do vídeo normal no YouTube).
EBOOK_PAGES = {
    "colecao-1000-receitas": "https://viverleve.site/ebooks/colecao-1000-receitas.html",
    "sucos-naturais": "https://viverleve.site/ebooks/sucos-naturais.html",
}
SITE_HOME = "https://viverleve.site/"


def ebook_link(ebook: str | None, source: str = "youtube", fallback: str | None = None) -> str:
    """Link da página do e-book de onde veio a receita (UTM por e-book); senão, o site."""
    page = EBOOK_PAGES.get(str(ebook or ""))
    if not page:
        return fallback or f"{SITE_HOME}?utm_source={source}"
    return f"{page}?utm_source={source}&utm_medium=video&utm_campaign={ebook}"


# Perfil do Instagram (renomeado de @ebook.vivaleve em 12/2026). Um lugar só para o nome e o link.
INSTAGRAM_URL = os.getenv("INSTAGRAM_PROFILE_URL", "https://www.instagram.com/ebook.com.receitas/").strip()
INSTAGRAM_HANDLE = "@" + INSTAGRAM_URL.rstrip("/").rsplit("/", 1)[-1]


def instagram_follow_line() -> str:
    """Linha das descrições do YouTube e do Facebook com o link do Instagram."""
    return f"📸 Siga no Instagram {INSTAGRAM_HANDLE} (receita nova todo dia) 👉 {INSTAGRAM_URL}"


def offer(ebook: str | None) -> dict:
    return OFFERS.get(str(ebook or ""), DEFAULT_OFFER)


def prep_minutes(time_and_calories: str | None) -> int | None:
    """'10 min • ≈ 195 kcal' -> 10 (até 90 min; acima disso não vira argumento de venda)."""
    match = re.search(r"(\d{1,3})\s*min", str(time_and_calories or ""))
    if not match:
        return None
    minutes = int(match.group(1))
    return minutes if 1 <= minutes <= 90 else None


def _details(ebook: str | None) -> str:
    return ("as quantidades certinhas, o passo a passo completo e a dica VivaLeve"
            if offer(ebook)["tip"] else "as quantidades certinhas e o passo a passo completo")


def recipe_question(title: str) -> str:
    name = title.casefold()
    if re.search(r"\b(suco|vitamina|smoothie|chá|limonada)\b", name):
        return "Você prefere com gelo ou sem gelo?"
    if re.search(r"\b(bolo|brownie|cookie|torta|pão|muffin)\b", name):
        return "Você serviria com café ou chá?"
    if re.search(r"\b(salada|sopa|arroz|frango|peixe|massa|risoto|carne)\b", name):
        return "Que acompanhamento você escolheria para esse prato?"
    return "Que toque você daria a essa receita?"


def horizontal_narration(recipe: dict, hook: str) -> str:
    title, ebook = recipe["title"], recipe.get("ebook")
    minutes = prep_minutes(recipe.get("time_and_calories"))
    speed = (f"Fica pronta em {minutes} minutos, com ingredientes do dia a dia."
             if minutes else "Uma receita com ingredientes do dia a dia.")
    return " ".join([
        f"{title}. {hook}",
        speed,
        preview_voice(recipe) or recipe_question(title),
        f"Esta é uma prévia. Para fazer em casa, {_details(ebook)} estão {offer(ebook)['spoken']}.",
        "Abra o link da descrição para ver o que vem no e-book VivaLeve.",
        "E se inscreva no canal para ver uma receita nova todos os dias.",
    ])


def short_narration(recipe: dict, hook: str, platform: str = "youtube") -> str:
    title, ebook = recipe["title"], recipe.get("ebook")
    minutes = prep_minutes(recipe.get("time_and_calories"))
    return " ".join([
        f"{title}. {preview_voice(recipe) or recipe_question(title)}",
        f"Fica pronto em {minutes} minutos!" if minutes else "Olha que delícia!",
        f"A receita completa, com {_details(ebook)}, está {offer(ebook)['spoken']}.",
        {"facebook": "Clique no link da descrição e conheça o e-book VivaLeve agora mesmo.",
         "instagram": "O link do e-book VivaLeve está na bio do perfil. Corre lá!"}.get(
            platform, "Visite o nosso canal VivaLeve e acesse o link do site para conhecer o e-book."),
        {"facebook": "Salva esse vídeo e segue a página para mais receitas!",
         "instagram": "Salva esse post e segue o perfil para mais receitas!"}.get(
            platform, "Salva esse vídeo e segue o canal para mais receitas!"),
    ])


def selling_points(metadata: dict) -> list[str]:
    """Destaca os ingredientes da prévia sem revelar as quantidades."""
    ebook = metadata.get("source_ebook") or metadata.get("ebook")
    minutes = prep_minutes(metadata.get("time_and_calories"))
    names = []
    for value in metadata.get("ingredient_names") or []:
        name = " ".join(str(value).split()).strip(" ,.;")
        if not name or re.search(r"\d|[½¼¾⅓⅔]|\b(?:kg|ml|cm|colheres?|xícaras?|gramas?)\b", name, re.I):
            continue
        if name.casefold() not in {n.casefold() for n in names}:
            names.append(name)
    points = ["🥣 Ingredientes em destaque: " + ", ".join(names[:5])] if names else ["✅ Ingredientes do dia a dia"]
    if minutes:
        points.append(f"✅ Pronta em cerca de {minutes} minutos")
    points.append("✅ Quantidades certinhas e passo a passo completo no e-book")
    points.append(f"✅ {offer(ebook)['written']}")
    return points


def preview_voice(recipe: dict) -> str:
    if not recipe.get("preparation"):
        return ""
    from recipe_preview import preview_actions
    actions = preview_actions(recipe)
    if len(actions)<2:
        return ""
    return ", ".join(actions[:-1]).capitalize() + " e " + actions[-1].lower() + "."


def lightning_narration(recipe: dict, platform: str = "youtube") -> str:
    """Short relâmpago (7–10 s): nome da receita, tempo e chamada em uma frase curta."""
    minutes = prep_minutes(recipe.get("time_and_calories"))
    where = {"facebook": "link na descrição", "instagram": "link na bio"}.get(platform, "link no nosso canal")
    middle = f" Pronto em {minutes} minutos!" if minutes else ""
    action = preview_voice(recipe)
    if action:
        from recipe_preview import ingredient_names
        pair = [name for name in ingredient_names(recipe.get("ingredients", []),limit=4)
                if len(name.split())<=3 and not re.search(r"\d",name)][:2]
        intro = f" Leva {pair[0]} e {pair[1]}." if len(pair)==2 else ""
        return f"{spoken_hook(recipe)} {recipe['title']}!{middle}{intro} {action} Receita no e-book, {where}."
    return f"{spoken_hook(recipe)} {recipe['title']}!{middle} Receita completa no e-book, {where}."


SPOKEN_HOOKS = ("Já provou?", "Vai de", "Experimenta:", "Hoje tem", "Salva essa:")


def spoken_hook(recipe: dict) -> str:
    """Gancho falado no 1º segundo (varia por receita; sem promessa de saúde)."""
    key = sum(ord(c) for c in str(recipe.get("id") or recipe.get("title", "")))
    return SPOKEN_HOOKS[key % len(SPOKEN_HOOKS)]


def open_recipe_narration(recipe: dict) -> str:
    """Receita completa (gratuita, fora dos e-books): tudo falado, com chamada para o e-book no fim."""
    ingredients = "; ".join(recipe.get("ingredients") or [])
    steps = " ".join(f"Passo {i}: {step}" for i, step in enumerate(recipe.get("steps") or [], start=1))
    minutes = prep_minutes(recipe.get("time_and_calories"))
    timing = f" Fica pronta em {minutes} minutos." if minutes else ""
    return " ".join([
        f"{recipe['title']}. {recipe_question(recipe['title'])} Hoje a receita é completinha, anota aí!{timing}",
        f"Você vai precisar de: {ingredients}.",
        f"Modo de preparo. {steps}",
        "Gostou? No e-book VivaLeve você encontra mais de mil receitas como essa, com passo a passo e dicas.",
        "Toque no link da descrição e conheça o e-book. E salva esse vídeo para fazer depois!",
    ])


def open_recipe_text(recipe: dict) -> list[str]:
    """Receita escrita (descrição do YouTube e post do Facebook)."""
    lines = ["🛒 INGREDIENTES"] + [f"• {item}" for item in recipe.get("ingredients") or []]
    lines += ["", "👩‍🍳 MODO DE PREPARO"] + [f"{i}. {step}" for i, step in enumerate(recipe.get("steps") or [], start=1)]
    extra = " • ".join(x for x in (recipe.get("time_and_calories"), f"Rende {recipe['yield']}" if recipe.get("yield") else "") if x)
    if extra:
        lines += ["", f"⏱ {extra}"]
    return lines
