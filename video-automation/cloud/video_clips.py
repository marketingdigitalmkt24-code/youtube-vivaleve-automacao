"""Rate-limited, batch discovery and rendering of openly licensed cooking footage."""
from __future__ import annotations
import html, json, re, subprocess, time, tempfile, unicodedata
from pathlib import Path
from urllib.parse import unquote
import requests

API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "VivaLeveRecipeVideo/2.1 (automated recipe education; respectful API client)"}
SESSION = requests.Session()
SESSION.headers.update(HEADERS)

def _request(params=None, url=API, stream=False, attempts=3):
    """Respect Retry-After and back off on Wikimedia rate limits/transient errors."""
    last = None
    for attempt in range(attempts):
        try:
            response = SESSION.get(url, params=params, timeout=(20, 90), stream=stream)
            if response.status_code == 429:
                # Do not sleep for Wikimedia's sometimes very large Retry-After
                # value inside a time-limited video build. The caller stops the
                # Commons search batch and keeps the already collected evidence.
                last = requests.HTTPError("429 from Wikimedia; stop this batch")
                print("COMMONS_RATE_LIMITED stop_search_batch=true", flush=True)
                raise last
            if response.status_code in (500, 502, 503, 504):
                delay = min(3 * (2 ** attempt), 12)
                print(f"COMMONS_BACKOFF status={response.status_code} seconds={delay}")
                time.sleep(delay)
                last = requests.HTTPError(f"{response.status_code} from Wikimedia")
                continue
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last = exc
            if attempt + 1 < attempts:
                delay = min(3 * (2 ** attempt), 30)
                print(f"COMMONS_RETRY seconds={delay} reason={type(exc).__name__}")
                time.sleep(delay)
    raise RuntimeError(f"Wikimedia request failed after retries: {last}")

def _license_code(value):
    v = re.sub(r"[^a-z0-9]+", "", html.unescape(str(value or "")).lower())
    if "cc0" in v: return "cc0"
    if "publicdomain" in v: return "pdm"
    if "nc" in v or "nd" in v: return ""
    if "ccby" in v and "sa" in v: return "by-sa"
    if "ccby" in v: return "by"
    return ""

def is_youtube_compatible_license(code):
    # CC BY-SA derivatives require ShareAlike downstream terms not offered by YouTube's upload API.
    return code in {"cc0", "pdm", "by"}


def _relevance(text, ingredient_tokens, required_anchor=None):
    tokens=set(re.findall(r"[a-z]+",unquote(html.unescape(str(text))).lower()))
    # Normalize common English plurals in Commons filenames/titles so recipe
    # ingredients such as "carrot" match footage indexed as "carrots".
    singulars=set()
    for token in tokens:
        if len(token)>4 and token.endswith("ies"):
            singulars.add(token[:-3]+"y")
        elif len(token)>4 and token.endswith("oes"):
            singulars.add(token[:-2])
        elif len(token)>3 and token.endswith("s") and not token.endswith(("ss","us","is")):
            singulars.add(token[:-1])
        else:
            singulars.add(token)
    tokens |= singulars
    matched=tokens & set(ingredient_tokens)
    # The defining ingredient must appear in the source title/snippet when an
    # anchor is supplied. Supporting-ingredient matches alone are not proof that
    # footage depicts this dish (e.g. pork picadillo is not lentil soup).
    if required_anchor and required_anchor not in matched:
        return 0, sorted(matched), []
    actions={"cook","cooks","cooking","chop","chops","chopping","chopped","cut","cuts","cutting",
      "fry","frying","fried","boil","boiling","boiled","stir","stirring","stirred",
      "mix","mixing","mixed","bake","baked","baking","saute","sauteed","sauté",
      "prepare","preparing","prepared","roast","roasted","roasting","grill","grilled",
      "grilling","slice","sliced","slicing","peel","peeled","peeling","dice","diced",
      "steamed","steam","simmer","simmering","simmered"}
    actions.update({"juicing","squeezing","blending","washing","chopping","pouring","squeezed"})
    action_matches=tokens & actions
    forbidden={"animating","animation","animated","laptop","computer","cartoon","illustration"}
    if tokens & forbidden:
        return 0, [], []
    score=len(matched)*10 + len(action_matches)*2
    return score, sorted(matched), sorted(action_matches)

def _distinct_preparation_actions(actions, used_actions):
    """Return new cooking actions while allowing multiple shots of one ingredient."""
    return sorted(set(actions) - set(used_actions))


def _is_suspicious_overlay_text(text):
    """Reject source/title branding; allow only short, ordinary cooking instructions."""
    value = html.unescape(str(text or "")).strip().lower()
    if not value:
        return False
    if re.search(r"(?:https?://|www\\.|\\b[a-z0-9.-]+\\.(?:com|net|org|tv|io)\\b|[\\w.+-]+@[\\w.-]+\\.[a-z]{2,}|@[a-z0-9_.]{2,})", value):
        return True
    words = set(re.findall(r"[a-z]+", value))
    # Explicit institutional/platform/channel identifiers and common source marks.
    branding = {
        "youtube", "tiktok", "instagram", "facebook", "vimeo", "watermark",
        "watermarked", "logo", "subscribe", "follow", "official", "channel",
        "copyright", "reserved", "usda", "department", "agriculture",
        "gastronomic", "cacfp", "garden", "nutrition", "team",
    }
    if words & branding:
        return True
    # Permit only plain recipe vocabulary. Any title-card, organization, product,
    # or unexplained overlay text fails closed instead of slipping through.
    cooking_words = {
        "a","an","and","add","after","all","along","as","at","boil","boiled",
        "boiling","chop","chopped","chopping","cook","cooked","cooking","cut",
        "cuts","cutting","dice","diced","drain","for","fresh","from","grill",
        "grilled","heat","how","in","into","is","it","mix","mixed","mixing","of",
        "on","or","peel","peeled","peeling","prepare","prepared","preparing",
        "roast","roasted","roasting","saute","sauté","simmer","simmered",
        "simmering","slice","sliced","slicing","stir","stirred","stirring",
        "the","then","to","until","with","minutes","minute","seconds","second",
        "salt","pepper","oil","water","broth","carrot","carrots","onion",
        "onions","garlic","tomato","tomatoes","zucchini","potato","potatoes",
        "celery","lentil","lentils","beans","chicken","fish","rice","broccoli",
        "spinach","pumpkin","ginger","lemon","lime","cucumber","corn","peas",
        "mushroom","mushrooms","shallot","vinegar","soup","vegetable","vegetables","herbs","parsley",
        "cilantro","cheese","milk","yogurt","egg","eggs","flour","oats",
        "banana","apple","strawberry","avocado","cabbage","kale","pepper",
        "bell","sweet","potatoes","green","red","yellow","small","large",
        "medium","finely","thinly","gently","well","until","soft","tender",
    }
    meaningful = {word for word in words if not word.isdigit()}
    unknown = meaningful - cooking_words
    # One unfamiliar ingredient word is normal ("shallot", "vinegar", etc.).
    # Multi-word unknown phrases are characteristic of title cards or credits.
    return len(unknown) >= 4 or (len(unknown) >= 1 and len(meaningful) >= 5)


def _has_baked_in_text(path):
    """Reject textual source branding while allowing ordinary cooking captions."""
    # Missing OCR must never silently approve a clip: the previous permissive
    # behavior let institutional branding and recipe title cards into finished videos.
    import shutil
    if not shutil.which("tesseract"):
        print("FOOTAGE_REJECT_OCR_UNAVAILABLE", flush=True)
        return True
    with tempfile.TemporaryDirectory(prefix="vivaleve-ocr-") as tmp:
        probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration",
          "-of","default=noprint_wrappers=1:nokey=1",str(path)],capture_output=True,text=True)
        duration=float(probe.stdout.strip() or 0) if probe.returncode==0 else 0
        if duration<=0: return True
        detected=[]
        # Five evenly distributed frames catch persistent and intermittent overlays.
        for index, fraction in enumerate((0.08, 0.28, 0.50, 0.72, 0.92)):
            frame=Path(tmp)/f"frame-{index}.jpg"
            at=max(0.1,duration*fraction)
            shot=subprocess.run(["ffmpeg","-y","-v","error","-ss",str(at),"-i",str(path),
              "-frames:v","1","-vf","scale=1280:-1",str(frame)],capture_output=True)
            if shot.returncode or not frame.exists():
                return True
            ocr=subprocess.run(["tesseract",str(frame),"stdout","--psm","11","tsv"],
              capture_output=True,text=True)
            if ocr.returncode != 0:
                return True
            # Use only words with strong OCR confidence. Raw OCR noise from
            # vegetable textures otherwise falsely rejects clean footage.
            confident=[]
            for row in (ocr.stdout or "").splitlines()[1:]:
                fields=row.split("\t")
                if len(fields) >= 12:
                    try:
                        confidence=float(fields[10])
                    except ValueError:
                        continue
                    word=fields[11].strip()
                    if confidence >= 65 and re.search(r"[A-Za-zÀ-ÿ]{3,}",word):
                        confident.append(word)
            recognized = " ".join(confident)
            if _is_suspicious_overlay_text(recognized):
                detected.append(recognized[:180])
                print(f"FOOTAGE_REJECT_BRANDING_TEXT frame={index} text={recognized[:180]!r}", flush=True)
        return bool(detected)


def commons_cooking_title(title,ingredients,dish_kind):
    # A snippet alone can describe a lab experiment with a food ingredient.
    if not _recipe_footage_compatible(title,dish_kind,ingredients):
        return False
    _,matched,actions=_relevance(title,ingredients)
    if not matched or not actions:
        return False
    return bool(set(actions)-{"mix","mixed","mixing"}) or bool(
        re.search(r"\b(?:recipe|kitchen|salad|juice|smoothie|dough|batter|soup)\b",str(title).lower()))


def _recipe_footage_compatible(source_text, dish_kind, ingredient_tokens, ingredients=None):
    """Reject footage clearly depicting another dish or an unlisted animal protein.

    Accept both (source_text, dish_kind, ingredients) and the explicit
    (title, description, dish_kind, ingredients) form used by regression tests.
    """
    if ingredients is not None:
        source_text = str(source_text) + " " + str(dish_kind)
        dish_kind, ingredient_tokens = ingredient_tokens, ingredients
    tokens=set(re.findall(r"[a-z]+",unquote(html.unescape(str(source_text))).lower()))
    if tokens & {"chromatography","photosynthetic","pigments","laboratory","experiment","microscope",
                 "science","chemistry","chromatogram","extraction","botany","photosynthesis","biology",
                 "cartoon","timelapse","animation","gameplay","parody","trailer","documentary"}:
        return False
    if dish_kind in {"juice","smoothie"} and tokens & {"frying","saute","roasting","baked","grilling","simmer","fry","fried","stew","sauteed"}:
        return False
    incompatible_dishes={
      "soup":{"salad","fries","burger","pizza","sandwich","picadillo","giniling","casserole"},
      "stew":{"salad","fries","burger","pizza","sandwich","smoothie","juice"},
      "salad":{"soup","stew","fries","burger","pizza","casserole"},
      "smoothie":{"soup","stew","salad","fries","roast","grilled"},
      "juice":{"soup","stew","salad","fries","roast","grilled"},
      "pasta":{"salad","smoothie","juice","fries"},
      "rice":{"salad","smoothie","juice","fries","cake"},
    }
    if dish_kind and tokens & incompatible_dishes.get(dish_kind,set()):
        return False
    protein_aliases={
      "pork":{"pork","pig","ham","bacon","sausage","giniling"},
      "beef":{"beef","steak","cow","veal"},
      "chicken":{"chicken","poultry"},
      "turkey":{"turkey"},
      "fish":{"fish","salmon","tuna","cod"},
      "shrimp":{"shrimp","prawn"},
      "lamb":{"lamb","mutton"},
    }
    declared=set(ingredient_tokens)
    for protein, aliases in protein_aliases.items():
        if tokens & aliases and not (declared & aliases) and protein not in declared:
            return False
    return True


def _normalize_search_text(value):
    """Normalize Portuguese accents before tokenizing ingredient names."""
    return unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")


SECONDARY_INGREDIENTS={"tomato","onion","garlic","oil","olive","salt","pepper","water","herbs","parsley",
    "cilantro","lemon","paprika","oregano","cumin","sugar","flour","butter","milk"}
DISH_WORDS={"pancake":"pancake","panqueca":"pancake","omelete":"omelette","omelette":"omelette",
    "tapioca":"tapioca","crepioca":"crepe","wrap":"wrap","sanduiche":"sandwich","torrada":"toast",
    "pao":"bread","mingau":"porridge","sopa":"soup","caldo":"broth","creme":"soup","salada":"salad",
    "suco":"juice","vitamina":"smoothie","smoothie":"smoothie","bowl":"bowl","cha":"tea","agua":"water",
    "limonada":"lemonade","bolo":"cake","mousse":"mousse","sorvete":"ice cream","pudim":"pudding",
    "hamburguer":"burger","almondega":"meatballs","almondegas":"meatballs","espetinho":"skewer",
    "quiche":"quiche","muffin":"muffin","risoto":"risotto","macarrao":"pasta","escondidinho":"casserole",
    "frango":"chicken","peixe":"fish","tilapia":"tilapia","salmao":"salmon","atum":"tuna",
    "patinho":"beef","carne":"beef","bife":"steak","musculo":"beef","ovos":"eggs","ovo":"egg",
    "aveia":"oats","banana":"banana","morango":"strawberry","abacaxi":"pineapple","manga":"mango",
    "maca":"apple","pera":"pear","uva":"grape","laranja":"orange","melancia":"watermelon",
    "mamao":"papaya","abacate":"avocado","acai":"acai","gengibre":"ginger","beterraba":"beet",
    "cenoura":"carrot","abobora":"pumpkin","abobrinha":"zucchini","berinjela":"eggplant",
    "brocolis":"broccoli","couve":"kale","espinafre":"spinach","lentilha":"lentil","grao":"chickpea",
    "feijao":"beans","quinoa":"quinoa","arroz":"rice","batata":"potato","cogumelos":"mushrooms",
    "camarao":"shrimp","iogurte":"yogurt","chia":"chia","coco":"coconut","cafe":"coffee"}


# Ingredientes/pratos PT → termos de busca em inglês (também usado por recipe_story).
PT_EN={"lentilha":"lentil","lentilhas":"lentils","cenoura":"carrot","cebola":"onion",
    "alho":"garlic","tomate":"tomato","tomates":"tomato","frango":"chicken",
    "abobrinha":"zucchini","batata":"potato","arroz":"rice","feijao":"beans","peixe":"fish",
    "carne":"beef","ovo":"egg","ovos":"eggs","banana":"banana","morango":"strawberry",
    "aveia":"oats","brocolis":"broccoli","espinafre":"spinach","abobora":"pumpkin",
    "grao-de-bico":"chickpea","queijo":"cheese","macarrao":"pasta","sopa":"soup",
    "salsao":"celery","aipo":"celery","legumes":"vegetables","caldo":"broth",
    "cenouras":"carrot","cebolas":"onion","alhos":"garlic","batatas":"potato",
    "maca":"apple","macas":"apple","limoes":"lemon","limao":"lemon",
    "abacaxi":"pineapple","gengibre":"ginger","pepino":"cucumber","pimentao":"bellpepper",
    "couve":"kale","iogurte":"yogurt","leite":"milk","milho":"corn",
    "pimenta":"pepper","coentro":"cilantro","salsinha":"parsley","cogumelos":"mushrooms",
    "cogumelo":"mushroom","curcuma":"turmeric","berinjela":"eggplant",
    "vagem":"green beans","beterraba":"beet","abacate":"avocado","farinha":"flour",
    "mel":"honey","canela":"cinnamon","curry":"curry","cha":"tea",
    "sache":"tea bag","agua":"water","chia":"chia","quinoa":"quinoa",
    "homus":"hummus","edamame":"edamame","claras":"egg","clara":"egg",
    "suco":"juice","sucos":"juice","laranja":"orange","melancia":"watermelon","manga":"mango",
    "mamao":"papaya","melao":"melon","uva":"grape","kiwi":"kiwi","hortela":"mint","tangerina":"tangerine",
    "goiaba":"guava","coco":"coconut","limonada":"lemonade","omelete":"omelette","panqueca":"pancake",
    "mingau":"porridge","salada":"salad","pao":"bread","tilapia":"tilapia","salmao":"salmon","atum":"tuna",
    "sardinha":"sardine","camarao":"shrimp","patinho":"beef","musculo":"beef","alface":"lettuce",
    "rucula":"arugula","morangos":"strawberry","framboesa":"raspberry","amora":"blackberry",
    "abacaxis":"pineapple","ovo":"egg","hamburguer":"burger","quiche":"quiche","tapioca":"tapioca"}


# Ingredientes de duas palavras que mudam de sentido se separados (batata-doce ≠ batata).
# Viram um termo só ("sweet potato") em toda a busca; o Pixabay exige a etiqueta inteira.
COMPOUNDS={"batata doce":"sweet_potato","batatas doces":"sweet_potato","repolho roxo":"red_cabbage",
    "cebola roxa":"red_onion","leite de coco":"coconut_milk","agua de coco":"coconut_water",
    "pasta de amendoim":"peanut_butter","manteiga de amendoim":"peanut_butter","creme de leite":"cream",
    "queijo cottage":"cottage_cheese","queijo branco":"white_cheese","feijao verde":"green_beans",
    "tomate cereja":"cherry_tomato","tomates cereja":"cherry_tomato","pimentao vermelho":"red_bell_pepper",
    "pimentao":"bell_pepper","grao de bico":"chickpea","milho verde":"corn","peito de frango":"chicken_breast",
    "carne moida":"ground_beef","farinha de aveia":"oat_flour","aveia em flocos":"oats",
    "couve flor":"cauliflower","abobora cabotia":"pumpkin","mandioquinha":"parsnip","inhame":"yam"}


def apply_compounds(text):
    """Texto já sem acento e em minúsculas: troca os nomes compostos por um termo único com '_'."""
    text=re.sub(r"(?<=[a-z])-(?=[a-z])"," ",text)
    for pt,en in sorted(COMPOUNDS.items(),key=lambda x:len(x[0]),reverse=True):
        text=re.sub(r"\b"+re.escape(pt)+r"\b",en,text)
    return text


def compound_term(word):
    return word.replace("_"," ")


def dish_focus_terms(recipe):
    """Termos (em inglês) do prato: o nome antes de "com"/"recheado" (ex.: panqueca de aveia)."""
    title=apply_compounds(_normalize_search_text(recipe.get("title","")).lower())
    head=re.split(r"\b(?:com|recheada|recheado|recheadas|recheados|e)\b",title,maxsplit=1)[0]
    words=re.findall(r"[a-z_]+",head)
    terms=[compound_term(w) if "_" in w else DISH_WORDS[w] for w in words if "_" in w or w in DISH_WORDS]
    # "bowl" (tigela) é recipiente, não comida: virar âncora trazia tigelas vazias/de outra coisa.
    return list(dict.fromkeys(t for t in terms if t not in ("water", "bowl")))


def recipe_search_terms(recipe):
    """(ingredient_tokens, primary_anchor, dish_kind, title_words) in English search terms."""
    translations=PT_EN
    # Search ingredients only; dish labels must never become ingredient anchors.
    raw_ingredients=apply_compounds(_normalize_search_text(" ".join(str(x) for x in recipe.get("ingredients",[]))).lower())
    # Medidas "colher de chá"/"(chá)"/"de sopa" não são ingrediente (chá ≠ tea).
    raw_ingredients=re.sub(r"\b(?:c|col|colher|colheres|cs|cc)\.?\s*(?:\(\s*)?(?:de\s+)?(?:cha|sopa|sobremesa)\b\)?"," ",raw_ingredients)
    raw_ingredients=re.sub(r"\((?:cha|sopa)\)"," ",raw_ingredients)
    for pt,en in sorted(translations.items(),key=lambda x:len(x[0]),reverse=True):
        raw_ingredients=re.sub(r"\b"+re.escape(pt)+r"\b",en,raw_ingredients)
    ingredient_tokens=list(dict.fromkeys(
      compound_term(w) for w in re.findall(r"[a-z_]+",raw_ingredients)
      if len(w)>2 and w not in {"the","and","with","for","from","com","dos","das","que","cup","cups","tbsp","tsp","fresh","chopped","optional","water","salt","pepper","oil","broth","soup","salad","recipe","food","dish",
        "pelados","pelado","peeled","freshly","medium","large","small","sliced","chopped",
        "tablespoon","tablespoons","teaspoon","teaspoons","grams","gram","liter","liters",
        "col","colher","colheres","xic","xíc","xícara","xicaras","xícaras","unidade",
        "unidades","medio","media","médio","média","madura","maduro","para","cobrir",
        "fit","integral","light","po","pó","em","e","de","do","da","dos","das",
        "natural","caseiro","caseira","picante","termogenico","termogênico","pau","sache","bag",
        "xicara","xicaras","medias","medios","grandes","pequenas","pequenos","fatiado","fatiada","fatiados",
        "picado","picada","picados","ralado","ralada","cozido","cozida","cozidos","sal","gosto","fio",
        "folhas","folha","pitada","dente","dentes","inteiro","inteira","lata","pacote","unidade"}
    ))
    if not ingredient_tokens:
        raise RuntimeError("Recipe ingredients did not yield searchable food terms")
    # Anchor searches on the dish's defining title ingredient, not any incidental ingredient.
    title_text=apply_compounds(_normalize_search_text(recipe.get("title","")).lower())
    for pt,en in sorted(translations.items(),key=lambda x:len(x[0]),reverse=True):
        title_text=re.sub(r"\b"+re.escape(pt)+r"\b",en,title_text)
    generic={"soup","stew","salad","recipe","healthy","easy","quick","homemade","with","and","the","for","com","vegetables","vegetable","fruit","food","spicy","picante","legumes","bowl","fit"}
    title_words=[compound_term(w) for w in re.findall(r"[a-z_]+",title_text) if len(w)>2 and w not in generic]
    # Select an ingredient actually present in both the dish title and ingredient list.
    # This avoids treating generic title words such as "suco" or "chá" as the food anchor.
    title_anchors=[w for w in title_words if w in ingredient_tokens]
    # Prato primeiro: termos do nome antes de "com" (ex.: "Panqueca de Aveia" em
    # "Panqueca de Aveia Recheada com Tomate"); temperos/ingredientes secundários
    # (tomate, cebola, alho...) nunca viram âncora se houver outra opção.
    focus=[w for w in dish_focus_terms(recipe) if w not in SECONDARY_INGREDIENTS]
    anchors=[w for w in focus if w in ingredient_tokens] + focus + \
            [w for w in title_anchors if w not in SECONDARY_INGREDIENTS] + \
            [w for w in ingredient_tokens if w not in SECONDARY_INGREDIENTS]
    primary_anchor=anchors[0] if anchors else (title_anchors[0] if title_anchors else ingredient_tokens[0])
    # Search all meaningful recipe ingredients, not just the first three. Commons
    # often has prep clips for supporting ingredients but no clip named after the dish.
    query_terms=list(dict.fromkeys([primary_anchor]+ingredient_tokens))[:8]
    # Include the dish category in the lead query so the discovery stage
    # prioritizes footage of the actual recipe rather than unrelated dishes.
    dish_terms={"soup","stew","salad","curry","pasta","bread","cake","smoothie","juice","rice","tea","coffee","infusion","drink","beverage"}
    dish_kind=next((w for w in title_words if w in dish_terms), "")
    return ingredient_tokens, primary_anchor, dish_kind, title_words


def find_food_videos(recipe, directory, limit=5, exclude=None):
    """Search Commons in batches; reject unrelated dishes even when their license is valid."""
    directory.mkdir(parents=True, exist_ok=True)
    ingredient_tokens, primary_anchor, dish_kind, title_words = recipe_search_terms(recipe)
    query_terms=list(dict.fromkeys([primary_anchor]+ingredient_tokens))[:8]
    # Prioritize action-specific searches for the defining ingredient. Generic
    # ingredient searches were returning branded institutional recipe videos
    # while missing clean preparation footage such as cutting/chopping clips.
    preparation_queries=[
        f"{primary_anchor} cutting filetype:video",
        f"{primary_anchor} chopping filetype:video",
        f"{primary_anchor} cooking filetype:video",
        f"{primary_anchor} preparation filetype:video",
    ]
    queries=preparation_queries + ([f"{primary_anchor} {dish_kind} filetype:video"] if dish_kind else []) + [f"{term} filetype:video" for term in query_terms]
    # Commons search is noisy and its default ranking can bury relevant cooking
    # footage. Search the two curated cooking-video categories as well, scoped
    # to the defining ingredient, and include common singular/plural variants.
    anchor_variants=[primary_anchor]
    if primary_anchor.endswith("y"):
        anchor_variants.append(primary_anchor[:-1]+"ies")
    elif not primary_anchor.endswith("s"):
        anchor_variants.append(primary_anchor+"s")
    for anchor in dict.fromkeys(anchor_variants):
        queries.extend([
            f"{anchor} incategory:Videos of food preparation",
            f"{anchor} incategory:Videos of cooking recipes",
        ])
    queries=list(dict.fromkeys(queries))
    print(f"FOOTAGE_FOCUS anchor={primary_anchor!r} dish={dish_focus_terms(recipe)}", flush=True)
    partial, partial_credits = [], []
    # Pixabay (free key in PIXABAY_VIDEO_API_KEY or PIXABAY_API_KEY): large library of
    # real cooking footage; accepted only when its tags contain the defining ingredient.
    try:
        from pixabay_clips import find_pixabay_food_videos
        pixabay_clips, pixabay_credits = find_pixabay_food_videos(
            recipe, directory / "pixabay", ingredient_tokens, primary_anchor,
            limit=min(limit, 3), has_baked_in_text=_has_baked_in_text, dish_hint=dish_kind,
            exclude=exclude,
        )
        print("FOOTAGE_SOURCE_SELECTED=Pixabay", flush=True)
        return pixabay_clips, pixabay_credits
    except Exception as exc:
        paths, sources = getattr(exc, "approved_footage", ([], []))
        for path, source in zip(paths, sources):
            if source.get("url") and source["url"] not in {s.get("url") for s in partial_credits}:
                partial.append(path)
                partial_credits.append(source)
        if len(partial) >= 2:
            print("FOOTAGE_SOURCE_SELECTED=Pixabay + Mixkit", flush=True)
            return partial, partial_credits
        print(f"PIXABAY_VIDEO_PROVIDER_UNAVAILABLE: {type(exc).__name__}: {exc}", flush=True)
    # Mixkit has a public catalog and does not require an API key. Check the
    # per-item commercial Free License and keep the same OCR/branding gate.
    try:
        from mixkit_clips import find_mixkit_food_videos
        mixkit_clips, mixkit_credits = find_mixkit_food_videos(
            recipe, directory / "mixkit", ingredient_tokens, primary_anchor,
            limit=limit, has_baked_in_text=_has_baked_in_text,
            required_terms=[w for w in dish_focus_terms(recipe) if w not in SECONDARY_INGREDIENTS] or [primary_anchor],
            exclude=exclude,
        )
        print("FOOTAGE_SOURCE_SELECTED=Mixkit", flush=True)
        return mixkit_clips, mixkit_credits
    except Exception as exc:
        paths, sources = getattr(exc, "approved_footage", ([], []))
        for path, source in zip(paths, sources):
            if source.get("url") and source["url"] not in {s.get("url") for s in partial_credits}:
                partial.append(path)
                partial_credits.append(source)
        if len(partial) >= 2:
            print("FOOTAGE_SOURCE_SELECTED=Pixabay + Mixkit", flush=True)
            return partial, partial_credits
        print(f"MIXKIT_PROVIDER_UNAVAILABLE: {type(exc).__name__}: {exc}", flush=True)
    # Use Internet Archive as a secondary no-key fallback. It has a single metadata
    # search endpoint and avoids repeatedly hitting Commons rate limits for
    # recipes that have no relevant Commons footage.
    try:
        from internet_archive_clips import find_internet_archive_food_videos
        ia_clips, ia_credits = find_internet_archive_food_videos(
            recipe, directory / "internet-archive", ingredient_tokens, primary_anchor,
            limit=2, require_anchor=True, has_baked_in_text=_has_baked_in_text,
        )
        print("FOOTAGE_SOURCE_SELECTED=Internet Archive", flush=True)
        return ia_clips, ia_credits
    except Exception as exc:
        print(f"INTERNET_ARCHIVE_PRIMARY_UNAVAILABLE: {type(exc).__name__}: {exc}", flush=True)
    # Pexels remains an optional fallback when a repository API key is available.
    try:
        from pexels_clips import find_pexels_food_videos
        pexels_clips, pexels_credits = find_pexels_food_videos(
            recipe, directory / "pexels", ingredient_tokens, primary_anchor,
            limit=limit, has_baked_in_text=_has_baked_in_text,
        )
        print("FOOTAGE_SOURCE_SELECTED=Pexels", flush=True)
        return pexels_clips, pexels_credits
    except Exception as exc:
        print(f"PEXELS_PROVIDER_UNAVAILABLE: {type(exc).__name__}: {exc}", flush=True)
    candidates={}
    print(f"COMMONS_SEARCH_BEGIN queries={queries} ingredients={ingredient_tokens}", flush=True)
    # Search the action-specific queries first, then ingredient and category
    # variants. Eight bounded queries improve discovery without unbounded crawling.
    for query in queries[:8]:
        try:
            data=_request({"action":"query","format":"json","list":"search","srnamespace":6,
              "srsearch":query,"srlimit":50,"srwhat":"text"}).json()
            for item in data.get("query",{}).get("search",[]):
                title=item.get("title","")
                if title and re.search(r"\.(webm|ogv|mp4|mov)$",title,re.I):
                    candidates[title]=html.unescape(re.sub("<[^>]+>"," ",str(item.get("snippet",""))))
        except Exception as exc:
            print(f"COMMONS_VIDEO_SEARCH_FAILED query={query!r} reason={exc}", flush=True)
            if "429" in str(exc):
                break
        time.sleep(0.35)
    print(f"COMMONS_SEARCH_DONE candidates={len(candidates)}", flush=True)
    if not candidates:
        error = RuntimeError("Wikimedia search returned no candidate video files")
        error.approved_footage = (partial, partial_credits)
        raise error
    candidates={title:snippet for title,snippet in candidates.items()
      if _recipe_footage_compatible(title+" "+snippet,dish_kind,ingredient_tokens)}
    ranked=sorted(candidates,key=lambda t:_relevance(t+" "+candidates[t],ingredient_tokens,primary_anchor)[0],reverse=True)
    metadata=[]
    batch=ranked[:25]
    data=_request({"action":"query","format":"json","titles":"|".join(batch),
      "prop":"imageinfo","iiprop":"url|extmetadata|size|mime|mediatype",
      "iiextmetadatalanguage":"en"}).json()
    for page in data.get("query",{}).get("pages",{}).values():
        for info in page.get("imageinfo",[]):
            title=page.get("title","")
            mime=str(info.get("mime","")).lower()
            meta=info.get("extmetadata") or {}
            license_name=meta.get("LicenseShortName",{}).get("value","")
            code=_license_code(license_name)
            if not mime.startswith("video/") or not is_youtube_compatible_license(code): continue
            if int(info.get("size",0))>80_000_000 or min(int(info.get("width",0)),int(info.get("height",0)))<240: continue
            if not commons_cooking_title(title,ingredient_tokens,dish_kind):
                print(f"COMMONS_REJECT_NON_COOKING title={title!r}")
                continue
            source_text=title+" "+candidates.get(title,"")
            # Score each source against every real recipe ingredient. The first
            # selected clip must establish the defining ingredient; subsequent
            # clips may show other ingredients from this same recipe. Requiring
            # the dish name on every supporting-ingredient clip rejects valid
            # prep footage such as chopping the recipe's onion or carrot.
            score,matched,actions=_relevance(source_text,ingredient_tokens,primary_anchor)
            if not _recipe_footage_compatible(source_text,dish_kind,ingredient_tokens):
                print(f"COMMONS_REJECT_INCOMPATIBLE_DISH title={title!r}")
                continue
            if not matched or not actions:
                print(f"COMMONS_REJECT_NOT_DISH_SPECIFIC title={title!r} matched={matched} actions={actions}")
                continue
            metadata.append((score,title,info,meta,code,matched,actions))
    metadata.sort(key=lambda x:x[0],reverse=True)
    print(f"COMMONS_LICENSE_FILTER_DONE approved_candidates={len(metadata)}", flush=True)
    clips,credits=partial,partial_credits
    # A recipe can legitimately have several licensed shots of the same ingredient
    # (for example, cutting and then cooking carrots). Require distinct preparation
    # actions and distinct source files, not artificially distinct ingredients.
    used_actions=set()
    for score,title,info,meta,code,matched,actions in metadata:
        # Require at least one verified clip of the recipe's defining ingredient.
        # Once that anchor is secured, allow different listed ingredients to
        # provide the remaining authentic preparation shots.
        if primary_anchor not in matched and not any(primary_anchor in c.get("matched_recipe_ingredients", []) for c in partial_credits):
            print(f"COMMONS_REJECT_MISSING_PRIMARY_ANCHOR title={title!r} anchor={primary_anchor!r} matched={matched}")
            continue
        if not _recipe_footage_compatible(title+" "+candidates.get(title,""),dish_kind,ingredient_tokens):
            print(f"COMMONS_REJECT_INCOMPATIBLE_DISH title={title!r}")
            continue
        distinct_actions=_distinct_preparation_actions(actions, used_actions)
        if not distinct_actions:
            print(f"COMMONS_REJECT_DUPLICATE_ACTION title={title!r} actions={actions}")
            continue
        if len(clips)>=limit: break
        try:
            path=directory/f"cooking-clip-{len(clips)+1:02d}.webm"
            print(f"COMMONS_DOWNLOAD_BEGIN title={title!r}", flush=True)
            response=_request(url=info["url"],stream=True)
            total=0
            with path.open("wb") as out:
                for chunk in response.iter_content(1024*1024):
                    if not chunk: continue
                    total+=len(chunk)
                    if total>80_000_000: raise ValueError("download exceeds 80 MB")
                    out.write(chunk)
            probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration",
              "-of","default=noprint_wrappers=1:nokey=1",str(path)],capture_output=True,text=True)
            seconds=float(probe.stdout.strip() or 0) if probe.returncode==0 else 0
            if seconds<2:
                path.unlink(missing_ok=True); continue
            if _has_baked_in_text(path):
                print(f"COMMONS_REJECT_TEXT_OR_BRANDING title={title!r}")
                path.unlink(missing_ok=True); continue
            artist=html.unescape(re.sub("<[^>]+>","",str(meta.get("Artist",{}).get("value","Unknown author"))))
            credits.append({"source":"Wikimedia Commons","title":title,"artist":artist[:240],
              "license":html.unescape(str(meta.get("LicenseShortName",{}).get("value",""))),
              "license_code":code,"license_url":meta.get("LicenseUrl",{}).get("value",""),
              "url":info.get("descriptionurl",""),"duration":seconds,"mime":info.get("mime",""),
              "matched_recipe_ingredients":matched,"matched_preparation_actions":distinct_actions})
            clips.append(path)
            used_actions.update(distinct_actions)
            print(f"COMMONS_VIDEO_APPROVED title={title!r} license={code} ingredients={matched} actions={actions} duration={seconds:.1f}s", flush=True)
            time.sleep(2)
        except Exception as exc:
            print(f"COMMONS_VIDEO_REJECTED title={title!r}: {type(exc).__name__}: {exc}")
    if len(clips)<2:
        error = RuntimeError(
          f"Only {len(clips)} licensed videos matched recipe ingredients and cooking actions "
          f"({ingredient_tokens}); Commons and Internet Archive exhausted; refusing unrelated footage or slideshow fallback."
        )
        error.approved_footage = (clips, credits)
        raise error
    return clips,credits

VERTICAL_SUBTITLE_STYLE = ("FontName=Arial,FontSize=15,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,"
                           "BackColour=&H90000000,Bold=1,Outline=2,Shadow=0,Alignment=2,MarginV=78,MarginL=14,MarginR=14")


def render_video_clips(clips,audio,out,duration,subtitles=None,overlays=None,size=(1920,1080),subtitle_style=None,
                       cuts=None,zoom=False,music=None,ass=None):
    """Create a 16:9 landscape montage; discard source audio and use original narration.

    ``overlays``: optional [{'path': png, 'start': s, 'end': s}] transparent cards
    faded in/out over the footage, below captions.
    Edição viral (opcional): ``cuts`` [(clipe, início, duração)] com cortes rápidos,
    ``zoom`` leve em cada corte, ``music`` (mp3 baixinho sob a narração) e ``ass``
    (legenda palavra por palavra, usada no lugar do .srt queimado).
    """
    if len(clips)<2: raise ValueError("At least two video clips required")
    width,height=size
    overlays=list(overlays or [])
    if not cuts:
        segment=duration/len(clips)
        cuts=[(i,0.0,segment) for i in range(len(clips))]
    args=["ffmpeg","-y","-v","error"]
    for clip_index,start,_ in cuts:
        args += ["-stream_loop","-1","-ss",f"{float(start):.3f}","-i",str(clips[clip_index])]
    audio_index=len(cuts)
    args += ["-i",str(audio)]
    music_index=None
    if music:
        music_index=audio_index+1
        args += ["-stream_loop","-1","-i",str(music)]
    first_overlay=audio_index+1+(1 if music else 0)
    for item in overlays: args += ["-loop","1","-framerate","30","-t",f"{duration:.3f}","-i",str(item["path"])]
    filters=[]; labels=[]
    for i,(_,_,length) in enumerate(cuts):
        label=f"v{i}"; labels.append(f"[{label}]")
        chain=(f"[{i}:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps=30,setsar=1,"
               f"trim=duration={float(length):.6f},setpts=PTS-STARTPTS")
        if zoom:
            z=0.09 if i%2==0 else 0.05
            chain+=(f",scale=w='trunc({width}*(1+{z}*t/{float(length):.3f})/2)*2':h=-2:eval=frame,"
                    f"crop={width}:{height},setsar=1")
        filters.append(chain+f"[{label}]")
    filters.append("".join(labels)+f"concat=n={len(cuts)}:v=1:a=0[vout]")
    video_map = "[vout]"
    for k,item in enumerate(overlays):
        index=first_overlay+k
        start=float(item["start"]); end=float(item["end"]); fade=min(0.35,(end-start)/4)
        filters.append(f"[{index}:v]format=rgba,fade=t=in:st={start:.3f}:d={fade:.3f}:alpha=1,"
                       f"fade=t=out:st={max(start,end-fade):.3f}:d={fade:.3f}:alpha=1[ov{k}]")
        filters.append(f"{video_map}[ov{k}]overlay=0:0:eof_action=pass:enable='between(t,{start:.3f},{end:.3f})'[vo{k}]")
        video_map=f"[vo{k}]"
    if ass:
        fonts=(Path(__file__).resolve().parent/"fonts").as_posix()
        filters.append(f"{video_map}subtitles=filename='{Path(ass).resolve().as_posix()}':fontsdir='{fonts}'[vcaption]")
        video_map = "[vcaption]"
    elif subtitles:
        subtitle_file = Path(subtitles).resolve().as_posix()
        style = subtitle_style or "FontName=Arial,FontSize=26,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,BackColour=&H90000000,Bold=1,Outline=2,Shadow=0,Alignment=2,MarginV=55"
        filters.append(f"{video_map}subtitles=filename='{subtitle_file}':force_style='{style}'[vcaption]")
        video_map = "[vcaption]"
    audio_map=f"{audio_index}:a:0"
    if music_index is not None:
        fade_at=max(0.0,duration-1.2)
        filters.append(f"[{music_index}:a]volume=0.14,atrim=duration={duration:.3f},afade=t=in:d=0.4,"
                       f"afade=t=out:st={fade_at:.3f}:d=1.2[music]")
        filters.append(f"[{audio_index}:a][music]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]")
        audio_map="[aout]"
    args += ["-filter_complex",";".join(filters),"-map",video_map,"-map",audio_map,
      "-t",f"{duration:.3f}","-c:v","libx264","-preset","veryfast","-crf","21",
      "-pix_fmt","yuv420p","-c:a","aac","-b:a","160k","-shortest","-movflags","+faststart",str(out)]
    result=subprocess.run(args,capture_output=True,text=True)
    if result.returncode: raise RuntimeError("FFmpeg landscape render failed: "+result.stderr[-3000:])
    probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration:stream=codec_type,width,height",
      "-of","json",str(out)],capture_output=True,text=True,check=True)
    data=json.loads(probe.stdout); streams=data.get("streams",[])
    types={s.get("codec_type") for s in streams}
    video=next((s for s in streams if s.get("codec_type")=="video"),{})
    actual=float(data.get("format",{}).get("duration",0))
    if actual<duration*.9 or not {"video","audio"}.issubset(types):
        raise RuntimeError(f"Invalid landscape render: {actual:.2f}s streams={types}")
    if video.get("width")!=width or video.get("height")!=height:
        raise RuntimeError(f"Invalid render dimensions: {video.get('width')}x{video.get('height')}")
    kind = "LANDSCAPE_16_9" if width > height else "VERTICAL_9_16"
    print(f"{kind}_RENDER_OK clips={len(clips)} overlays={len(overlays)} duration={actual:.2f}s size={width}x{height}", flush=True)
