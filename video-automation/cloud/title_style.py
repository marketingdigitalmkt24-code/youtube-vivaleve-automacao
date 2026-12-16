"""Títulos no estilo dos Shorts que mais performam no VivaLeve.

Modelo real do canal (4.256 views): "Smoothie Bowl de Açaí 🍓 Com Frutas, Chia e Granola | VivaLeve".
  * nome da receita em Title Case no início (palavra-chave da busca);
  * 1 emoji do prato;
  * Short: "Com <ingredientes que não estão no nome>" ou "Fácil e Rápida";
  * horizontal: "Com <ingredientes>" e, sem espaço, "Receita Fácil". Os horizontais com
    "Receita Fácil e Rápida" ficaram com 0 views no relatório de SEO (dez/2026) e "rápida"
    é termo fraco, então o padrão dos vencedores (ingredientes) vem primeiro;
  * sem "prática/leve/saudável" (termos abaixo da média no relatório de SEO)
    e sem promessa de saúde.
"""
from __future__ import annotations

import re
import unicodedata

SMALL = {"de", "da", "do", "das", "dos", "com", "e", "em", "ao", "aos", "a", "o", "as", "os",
         "na", "no", "nas", "nos", "para", "sem", "ou"}
ADJECTIVES = {"pequena", "pequeno", "media", "medio", "grande", "madura", "maduro", "fresca", "fresco",
              "picada", "picado", "ralada", "ralado", "cozida", "cozido", "congelada", "congelado"}
SKIP = {"agua", "sal", "azeite", "oleo", "pimenta", "gelo", "acucar", "adocante"}
EMOJIS = [  # ordem: prato/ingrediente mais específico primeiro
    (r"morango|frutas vermelhas|framboesa|amora|açaí|acai", "🍓"), (r"abacaxi", "🍍"), (r"banana", "🍌"),
    (r"laranja|tangerina", "🍊"), (r"lim[aã]o|limonada", "🍋"), (r"ma[cç][aã]", "🍎"), (r"uva", "🍇"),
    (r"manga", "🥭"), (r"coco", "🥥"), (r"abacate", "🥑"), (r"melancia", "🍉"), (r"p[eê]ra", "🍐"),
    (r"kiwi", "🥝"), (r"suco|vitamina|smoothie|shake", "🥤"), (r"ch[aá]\b", "🍵"), (r"caf[eé]", "☕"),
    (r"omelete|ovos?\b|crepioca", "🍳"), (r"panqueca", "🥞"), (r"tapioca|wrap|burrito", "🌯"),
    (r"frango", "🍗"), (r"salm[aã]o|til[aá]pia|peixe|atum|sardinha|pescada", "🐟"), (r"camar[aã]o", "🦐"),
    (r"carne|patinho|m[uú]sculo|bife|alm[oô]ndega|hamb[uú]rguer", "🥩"), (r"sopa|caldo|creme de", "🍲"),
    (r"salada", "🥗"), (r"bowl|mingau|aveia|overnight|granola", "🥣"), (r"p[aã]o|torrada|sandu[ií]che", "🍞"),
    (r"mousse|sorvete|pudim|doce|brigadeiro|bolo", "🍨"), (r"cenoura", "🥕"), (r"br[oó]colis", "🥦"),
    (r"batata", "🥔"), (r"cogumelo", "🍄"), (r"tomate", "🍅"), (r"milho", "🌽"), (r"berinjela", "🍆"),
]


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()


def title_case(name: str) -> str:
    words = re.sub(r"\s+", " ", str(name)).strip().split(" ")
    out = []
    for i, word in enumerate(words):
        low = word.lower()
        if i > 0 and low in SMALL:
            out.append(low)
        else:
            out.append("-".join(p[:1].upper() + p[1:] for p in word.split("-")))
    return " ".join(out)


def dish_emoji(name: str) -> str:
    """Emoji do tipo de prato (parte antes de 'com'), senão do ingrediente."""
    low = str(name).lower()
    head = re.split(r"\s(?:com|de)\s", low, maxsplit=1)[0]
    for text in (head, low):
        for pattern, emoji in EMOJIS:
            if re.search(pattern, text):
                return emoji
    return "🥗"


def extra_ingredients(name: str, names: list[str], limit: int = 2) -> list[str]:
    """Ingredientes que ainda não aparecem no nome (ex.: 'Cottage', 'Tomate')."""
    folded = _fold(name)
    extras = []
    for item in names or []:
        words = [w for w in re.findall(r"[a-z]+", _fold(item)) if w not in SMALL and len(w) > 2]
        if not words or any(w in folded for w in words) or words[0] in SKIP:
            continue
        kept = [w for w in str(item).split() if _fold(w) not in ADJECTIVES]
        if not kept or re.search(r"\d", str(item)):
            continue
        if _fold(kept[0]) in {"cm", "g", "kg", "ml", "l", "colher", "colheres", "xicara", "xicaras", "fatia", "fatias"}:
            continue
        if any(w.rstrip("s") in folded.split() for w in words if len(w) > 3):
            continue
        short = " ".join(kept)
        if _fold(kept[-1]) in SMALL | {"sem", "para", "ou"} or title_case(short) in extras:
            continue
        if len(short) > 18:
            continue
        extras.append(title_case(short))
        if len(extras) == limit:
            break
    return extras


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " e " + items[-1]


def catchy_title(name: str, ingredient_names: list[str] | None = None, vertical: bool = False,
                 suffix: str = " | VivaLeve", visible: int = 70, hook: str | None = None,
                 hook_first: bool = False) -> str:
    name = title_case(name)
    emoji = dish_emoji(name)
    extras = extra_ingredients(name, ingredient_names or [])
    if vertical:
        by_ingredients = ([f" {emoji} Com {_join(extras)}"] if extras else []) + \
                         ([f" {emoji} Com {extras[0]}"] if len(extras) > 1 else [])
        by_hook = [f" {emoji} {hook}"] if hook else []
        middles = (by_hook + by_ingredients if hook_first else by_ingredients + by_hook) + \
                  [f" {emoji} Fácil e Rápida", f" {emoji}", ""]
    else:
        middles = ([f" {emoji} Com {_join(extras)}"] if extras else []) + \
                  ([f" {emoji} Com {extras[0]}"] if len(extras) > 1 else []) + \
                  [f" {emoji} Receita Fácil", f" {emoji}", ""]
    for middle in middles:
        if len(name + middle) <= visible:
            return f"{name}{middle}{suffix}"
    return f"{name}{suffix}"[:100]


# Ganchos neutros (sem promessa e sem afirmar algo que a receita pode não ter, como
# "sem forno"), escolhidos pelo tipo de gancho que mais aparece nos Shorts virais.
VIRAL_HOOKS = {
    "curiosity": "Você Precisa Provar",
    "transformation": "Fica Perfeito",
    "speed": "Fácil e Rápida",
    "social_proof": "Todo Mundo Ama",
    "challenge": "Vale a Pena Testar",
    "direct_recipe": "Desse Jeito",
}


def viral_hook(references: list[dict] | None) -> str | None:
    """Gancho dominante entre os virais (peso = viral_score; mesmo prato vale o dobro)."""
    scores: dict[str, float] = {}
    for ref in references or []:
        hook = ref.get("hook_type")
        if hook not in VIRAL_HOOKS:
            continue
        weight = float(ref.get("viral_score") or 1.0) * (2.0 if ref.get("matched_recipe_terms") else 1.0)
        scores[hook] = scores.get(hook, 0.0) + weight
    if not scores:
        return None
    return VIRAL_HOOKS[max(scores, key=scores.get)]


def same_dish_is_trending(references: list[dict] | None) -> bool:
    return any(ref.get("matched_recipe_terms") for ref in references or [])
