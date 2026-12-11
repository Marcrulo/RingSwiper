"""How well a ring suits an engagement ring ("forlovelsesring").

Every ring gets a score. The swiper only shows engagement rings, in random order:
rings the shop sells as engagement / bridal rings, plus classic centre-stone rings
(solitaire, halo, an oval or pear diamond...) in real gold or platinum.
Wedding bands, eternity bands, stacking rings, costume jewellery and so on are hidden.
"""
import json
import re

MIN_FIT = 6          # rings scoring below this are never shown


def rx(words):
    return re.compile(words, re.I)


# Sold as engagement / bridal rings (English, Danish, Swedish, German, French, Spanish, Italian)
ENGAGEMENT = rx(r"engagement|proposal|bridal|forlovelse|förlovning|verlobung|fian[cç]ailles|"
                r"compromiso|fidanzamento|solitai?re|\bhalo\b|three[- ]stone|trilogy|toi[- ]et[- ]moi|"
                r"\bmoi et toi\b|you and me|alliance|solitær|enstens|frieri")
CLASSIC_SHAPES = rx(r"\b(oval|round|cushion|emerald|princess|pear|marquise|radiant|asscher|"
                    r"old (mine|european)|brilliant|brillant|baguette|elongated|oval|dråbe|prinsesse)\b[- ]?(cut|shape|slebne?)?|"
                    r"brillant\w*|\bm/dia\b|\bdia\b|\bcarat\b|\d(\.\d+)?\s?ct\b|\bcts?\b|\bprong|\bclaw|\bbezel|\bcathedral")
BAND = rx(r"\bbands?\b|eternity|wedding|anniversary|stack|stacker|vielse|"
           r"guard|enhancer|jacket|insert|contour|chevron|half[- ]moon|spacer|stabel")
PRECIOUS_METALS = {"Platinum", "White gold", "Yellow gold", "Rose gold"}
CENTRE_STONES = {"Diamond", "Lab diamond", "Moissanite", "Sapphire", "Emerald", "Ruby",
                 "Spinel", "Morganite", "Aquamarine", "Tourmaline", "Gemstone"}
SOFT_PLUS = rx(r"eternity|anniversary|wedding|vielse|alliance|promise|pav[eé]")

# Clearly not an engagement ring
NEVER = rx(r"signet|segl|chevali[eè]re|siegel|"
           r"\b(man|men'?s|mens|for men|gents?|gentleman|herre(ring)?|herren|homme|hombre|unisex)\b|"
           r"\btoe\b|\bkids?\b|\bchild|\bbørn|\bbaby\b|\bmidi\b|ear ?cuff|knuckle|"
           r"spinner|fidget|anxiety|mood ring|"
           r"\bset of\b|\bsæt\b|\b(ring|stacking|gift|bridal|wedding) sets?\b|\bsets?$|\bstack(s)?\b(?! ?able)|bundle|\bduo\b|\btrio\b|\bpack\b|\b\d ?pcs\b|"
           r"gift ?card|sample|charm|pendant|necklace|keychain")
MISFIT = rx(r"signet|segl|chevalière|sello|siegel|cocktail|statement|chunky|\bwide\b|\bbold\b|"
            r"\bchain\b|link ring|\blinks?\b|\bopen\b|adjustable|wrap|bypass|"
            r"enamel|emalje|resin|glass|acrylic|plastic|wood|leather|ceramic|"
            r"skull|serpent|snake|spider|palm|smile|smiley|evil eye|eye\b|zodiac|horoscope|"
            r"initial|letter|alphabet|name ring|birth ?flower|birthstone|mushroom|cherry|"
            r"\bdice\b|\bstar\b|\bmoon\b|lightning|butterfly|bee\b|dragon|lion|tiger|"
            r"\bcoin\b|medallion|\bcross\b|crucifix|peace|yin|anchor|\bdog\b|\bcat\b|"
            r"\bnugget|ingot|\bhoop|\bnail\b|claw ring|sculptural|\bswirl")

METAL_POINTS = {
    "Platinum": 3, "White gold": 3, "Yellow gold": 3, "Rose gold": 3,
    "Gold filled": -2, "Gold vermeil": -2, "Sterling silver": -2, "Gold plated": -4,
    "Brass": -6, "Titanium / steel": -6, "Other": -3,
}
STONE_POINTS = {
    "Diamond": 4, "Lab diamond": 4, "Moissanite": 3, "Sapphire": 3, "Emerald": 3, "Ruby": 3,
    "Spinel": 2, "Morganite": 2, "Aquamarine": 2, "Tourmaline": 1, "Gemstone": 1, "Topaz": 1,
    "Pearl": 0, "Opal": 0, "Garnet": 0, "Amethyst": 0, "Moonstone": 0, "Citrine": 0,
    "None": -2, "Cubic zirconia": -3, "Crystal": -4, "Enamel": -5, "Onyx": -3,
    "Turquoise": -3, "Mother of pearl": -3, "Lapis": -3, "Malachite": -3,
}
STYLE_POINTS = {
    "Engagement": 6, "Solitaire": 5, "Halo": 5, "Three stone": 5, "Toi et moi": 5,
    "Eternity": 1, "Pavé": 1, "Band": 0, "Classic": 0, "Cluster": 1, "Stacking": -1,
    "Dome": -3, "Signet": -6, "Cocktail": -4, "Chain": -6, "Open / wrap": -4,
}


def score(ring):
    """A number, roughly -20 (definitely not) to +25 (obviously an engagement ring)."""
    tags = ring.get("tags") or "[]"
    if not isinstance(tags, str):
        tags = json.dumps(tags)
    name = f"{ring.get('title') or ''} {ring.get('product_type') or ''}"
    text = f"{name} {tags}"

    if NEVER.search(name):
        return -20

    # Is it an engagement ring at all?
    if ENGAGEMENT.search(name):
        engagement = True                       # says so in the name
    elif BAND.search(name) or ring.get("style") in ("Band", "Stacking"):
        engagement = False                      # a wedding / eternity / stacking band
    elif ENGAGEMENT.search(tags) or ring.get("style") in ("Engagement", "Solitaire", "Halo",
                                                          "Three stone", "Toi et moi"):
        engagement = True                       # in the shop's engagement collection
    else:                                       # a classic centre-stone ring
        engagement = (CLASSIC_SHAPES.search(name) is not None
                      and ring.get("metal") in PRECIOUS_METALS
                      and ring.get("stone") in CENTRE_STONES)
    if not engagement:
        return -10

    points = 0
    points += METAL_POINTS.get(ring.get("metal"), 0)
    points += STONE_POINTS.get(ring.get("stone"), 0)
    points += STYLE_POINTS.get(ring.get("style"), 0)
    if ENGAGEMENT.search(text):
        points += 6
    if CLASSIC_SHAPES.search(name):
        points += 3
    if SOFT_PLUS.search(name):
        points += 1
    if MISFIT.search(name):
        points -= 6

    return points


NO_PHOTO = -50   # photo couldn't be downloaded (shop refused it): hidden until a later download gets it


def photo_missing(row):
    """True when the download tried to save a photo for this ring but the shop refused it."""
    from .database import IMAGE_DIR
    saved = json.loads(row["local_images"] or "[]")
    return bool(saved) and not (IMAGE_DIR / saved[0]).exists()


DUPLICATE = -40  # the same design in another metal colour: only the first one is shown

METAL_WORDS = re.compile(
    r"\b(hvid|rosa|rød|gul|gult|alm\.?|white|yellow|rose|red)?\s*(guld|gold)\b|\b(hvid|rosa|rød|gul)\b"
    r"|\b\d+\s*(karat|kt|k)\b\.?|\b(sterling\s+)?sølv\b|\bforgyldt\w*|\bplatin\w*|\b(white|yellow|rose)\b",
    re.I,
)


def design_key(row):
    """Same shop + same name once metal colours are removed = the same design."""
    name = METAL_WORDS.sub(" ", (row["title"] or "").lower())
    return row["store"], " ".join(re.sub(r"[^\w,.]+", " ", name).split())


def rescore_all(conn):
    """Recalculate every ring's score (takes a second or two)."""
    rows = conn.execute(
        "SELECT id, store, title, product_type, tags, metal, stone, style, display_price, display_currency,"
        " local_images FROM rings ORDER BY id"
    ).fetchall()
    scores, seen = [], set()
    for r in rows:
        if photo_missing(r):
            value = NO_PHOTO
        else:
            value = score(dict(r))
            if value >= MIN_FIT:
                key = design_key(r)
                if key in seen:
                    value = DUPLICATE
                seen.add(key)
        scores.append((value, r["id"]))
    conn.executemany("UPDATE rings SET fit = ? WHERE id = ?", scores)
    conn.commit()
