"""Downloads ring catalogues from jewelry webshops into data/rings.db.

Shopify shops publish their products at https://<shop>/products.json and
https://<shop>/collections/<name>/products.json; WooCommerce (WordPress) shops
at https://<shop>/wp-json/wc/store/v1/products. The platform is detected per shop.
A few shops have neither, so we read their category pages (see LISTING_PAGES).
We read the shop's ring category, work out metal / stone / style from the product
text, convert the price to one display currency, and save one photo per ring.
"""
import html
import json
import re
import sys
import threading
import time
from collections import Counter
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import PurePosixPath

from . import database, fit
from .stores import LISTING_PAGES, RING_COLLECTIONS, STORES

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PAGE_SIZE = 250
MAX_PAGES = 40
IMAGE_WIDTH = 800        # px; plenty for the swiper card on a sharp phone screen
PARALLEL_SHOPS = 2       # shops downloaded at the same time (each shop is asked one page at a time)


# --------------------------------------------------------------------------- HTTP

PAGE_GAP = 2.5   # seconds between any two catalogue requests (all shops together), to stay under rate limits
_page_lock = threading.Lock()
_last_page = [0.0]


def wait_turn():
    """Space catalogue requests out over all worker threads. Photos don't wait (they come from CDNs)."""
    with _page_lock:
        pause = _last_page[0] + PAGE_GAP - time.monotonic()
        if pause > 0:
            time.sleep(pause)
        _last_page[0] = time.monotonic()


def fetch(url, accept="application/json", timeout=20, retries=5):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    for attempt in range(retries):
        if not accept.startswith("image"):
            wait_turn()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < retries - 1:  # busy / rate limited: wait and retry
                wait = e.headers.get("Retry-After") if e.headers else None
                try:
                    wait = min(float(wait), 120)
                except (TypeError, ValueError):
                    wait = 10 * 2 ** attempt   # 10, 20, 40, 80 seconds
                time.sleep(wait)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt < retries - 1:
                time.sleep(2)
                continue
            raise


def fetch_json(url):
    return json.loads(fetch(url).decode("utf-8"))


def paginate(base_url):
    """Yield every product from a Shopify products.json endpoint."""
    for page in range(1, MAX_PAGES + 1):
        sep = "&" if "?" in base_url else "?"
        data = fetch_json(f"{base_url}{sep}limit={PAGE_SIZE}&page={page}")
        products = data.get("products", [])
        yield from products
        if len(products) < PAGE_SIZE:
            return
        time.sleep(1)  # be polite to the shop


# ---------------------------------------------------------------- classification

NOT_A_RING = re.compile(
    r"earring|ear ring|ear cuff|ohrring|\bboucles?\b|pendiente|øreringe?|örhänge|"
    r"ørestik|ørehænger|creol|vedhæng|smykkesæt|"
    r"necklace|pendant|halskæde|collier|collar\b|bracelet|armbånd|pulsera|anklet|"
    r"nose ring|keyring|key ring|keychain|næsering|nøglering|"
    r"ring sizer|sizer|gift ?card|ring box|ring dish|ring holder|ring stand|ring guard|"
    r"ring adjuster|e-gift|insurance|warranty|polishing|cleaning|engraving service",
    re.I,
)
# Used when a shop has no ring collection and the whole catalogue is searched.
# Includes Danish/German (ring, ringe), French (bague), Spanish (anillo) and Italian (anello).
IS_RING = re.compile(
    r"\b(rings?|ringe|ringen|bagues?|anillos?|anell[oi]|signet|solitaire|"
    r"eternity band|wedding band|stacking band|(forlovelses|vielses|alliance|solitaire|solitær|diamant|brillant|guld|hvidguld|dame|sten|perle|safir|smaragd|rubin|enstens|halo|signet|memoire|sølv)ring(e|en|ene)?)\b",
    re.I,
)

# Checked in order; first match wins. Patterns cover English plus the French, Spanish,
# Danish/Swedish and German words used by some shops.
METALS = [
    ("Platinum", r"platinum|platine|platino|platin\b"),
    ("Rose gold", r"rose[- ]gold|or rose|oro rosa|ros[ée]guld|roségold"),
    ("White gold", r"white[- ]gold|or blanc|oro blanco|hvidguld|vitguld|weißgold|weissgold"),
    ("Gold vermeil", r"vermeil"),
    ("Gold plated", r"gold[- ]plat(e|ed|ing)\b|\bplated\b|gold plate|gold[- ]?tone|plaqu[ée]|"
                    r"ba[ñn]o (de )?oro|ba[ñn]ad[oa]|dorad[oa]|\bdor[ée]e?\b|forgyldt|förgylld|vergoldet"),
    ("Gold filled", r"gold[- ]filled"),
    ("Yellow gold", r"\b(8|9|10|14|18|22|24) ?(k|kt|karat|carats?|ct)\b|\b(333|375|585|750)\b|solid gold|yellow gold|"
                    r"\bgold\b|\ben or\b|or jaune|\boro\b|\bguld\b|gelbgold"),
    ("Sterling silver", r"sterling|silver|\b925\b|argent|\bplata\b|s[øö]lv|silber"),
    ("Titanium / steel", r"titanium|titane|titanio|stainless|steel|tungsten|acero|acier|\bst[åa]l\b|edelstahl"),
    ("Brass", r"brass|bronze|laiton|lat[oó]n|messing"),
]

STONES = [
    ("Lab diamond", r"lab[- ]?(grown|created)? ?diamond|lab[- ]grown|laboratoire|laboratorio|labgrown"),
    ("Diamond", r"diamond|diamant|diamante|brillant"),
    ("Moissanite", r"moissanite"),
    ("Mother of pearl", r"mother[- ]of[- ]pearl|nacre|n[áa]car|perlemor"),
    ("Pearl", r"pearl|perle|perla"),
    ("Sapphire", r"sapphire|saphir|zafiro|safir"),
    ("Emerald", r"emerald|[ée]meraude|esmeralda|smaragd"),
    ("Ruby", r"\bruby|rubies|rubis|\brub[íi]\b|rubin"),
    ("Opal", r"\bopal|[óo]palo"),
    ("Topaz", r"topaz|topaze|topacio"),
    ("Amethyst", r"amethyst|am[ée]thyste|amatista|ametyst"),
    ("Aquamarine", r"aquamarine|aigue[- ]marine|aguamarina|akvamarin"),
    ("Garnet", r"garnet|grenat|granate|granat"),
    ("Tourmaline", r"tourmaline|turmalina|turmalin"),
    ("Peridot", r"peridot"),
    ("Morganite", r"morganite"),
    ("Moonstone", r"moonstone|pierre de lune|piedra luna|m[åa]nesten"),
    ("Spinel", r"spinel"),
    ("Tanzanite", r"tanzanite"),
    ("Citrine", r"citrine|citrino|citrin"),
    ("Onyx", r"onyx|[óo]nix"),
    ("Turquoise", r"turquoise|turquesa|turkis"),
    ("Malachite", r"malachite|malaquita|malakit"),
    ("Lapis", r"lapis"),
    ("Carnelian", r"carnelian|cornaline|cornalina|karneol"),
    ("Tiger's eye", r"tiger'?s? ?eye|oeil de tigre|ojo de tigre|tigerøje"),
    ("Quartz", r"quartz|cuarzo|kvarts"),
    ("Cubic zirconia", r"zirconia|zircon|circonita|zirkon|\bcz\b|strass"),
    ("Enamel", r"enamel|[ée]mail|esmalte|emalje"),
    ("Crystal", r"crystal|cristal|krystal"),
    ("Gemstone", r"gemstone|birthstone|gem\b|pierre|piedra|ædelsten"),
]

STYLES = [
    ("Engagement", r"engagement|proposal|forlovelse|frieri"),
    ("Toi et moi", r"toi et moi|toi-et-moi|you and me"),
    ("Three stone", r"three[- ]stone|trilogy|trinity|tre[- ]?stens?"),
    ("Halo", r"\bhalo\b"),
    ("Solitaire", r"solitaire|solitær|enstens"),
    ("Eternity", r"eternity|alliance|memoire"),
    ("Signet", r"signet|seal ring|signetring|segl"),
    ("Cocktail", r"cocktail"),
    ("Cluster", r"cluster"),
    ("Pavé", r"pav[eé]"),
    ("Chain", r"chain"),
    ("Stacking", r"stack|stabel"),
    ("Dome", r"dome|chunky|bold"),
    ("Open / wrap", r"\bopen\b|wrap|adjustable|bypass"),
    ("Band", r"\bband\b|wedding|vielsesring"),
]


def first_match(table, *texts):
    """Return the label of the first pattern that matches, searching texts in order."""
    for text in texts:
        if not text:
            continue
        for label, pattern in table:
            if re.search(pattern, text, re.I):
                return label
    return None


def html_to_text(raw):
    text = re.sub(r"<(br|/p|/li|/div)[^>]*>", "\n", raw or "", flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    return text[:900]


def looks_like_ring(p, from_ring_collection):
    words = f"{p.get('title', '')} {p.get('product_type', '')}"
    if NOT_A_RING.search(words):
        return False
    return from_ring_collection or bool(IS_RING.search(words))


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_product(store, p):
    variants = p.get("variants") or []
    prices = [to_float(v.get("price")) for v in variants]
    prices = [x for x in prices if x]
    if not prices:
        return None
    compare = [to_float(v.get("compare_at_price")) for v in variants]
    compare = [x for x in compare if x and x > min(prices)]

    images = [img.get("src") for img in (p.get("images") or []) if img.get("src")]
    if not images:
        return None

    options = p.get("options") or []
    sizes = []
    for opt in options:
        if "size" in (opt.get("name") or "").lower():
            sizes = [str(v) for v in opt.get("values") or []]
    first_variant = " ".join(
        str(variants[0].get(k) or "") for k in ("option1", "option2", "option3")
    ) if variants else ""

    tags = p.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    tag_text = " ".join(tags)
    title = (p.get("title") or "").strip()
    ptype = p.get("product_type") or ""
    description = html_to_text(p.get("body_html"))

    return {
        "store": store,
        "product_id": str(p.get("id")),
        "brand": (p.get("vendor") or "").strip(),  # replaced by the shop name in run()
        "title": title,
        "url": f"https://{store}/products/{p.get('handle')}",
        "price": min(prices),
        "price_max": max(prices),
        "compare_at_price": max(compare) if compare else None,
        "metal": first_match(METALS, title, first_variant, tag_text, description) or "Other",
        "stone": first_match(STONES, title, first_variant, tag_text) or "None",
        "style": first_match(STYLES, title, ptype, tag_text) or "Classic",
        "product_type": ptype,
        "description": description,
        "tags": json.dumps(tags[:40]),
        "sizes": json.dumps(sizes),
        "image_urls": json.dumps(images),
        "available": 1 if any(v.get("available", True) for v in variants) else 0,
    }


# ------------------------------------------------------------------ per store

def pick_brand(products, shop_name):
    """Brand shops list their own name or a line name as vendor; retailers list each brand.

    Returns a function product -> brand.
    """
    vendors = Counter((p.get("vendor") or "").strip() for p in products)
    vendors.pop("", None)
    total = sum(vendors.values())
    is_retailer = total >= 10 and len(vendors) >= 4 and vendors.most_common(1)[0][1] / total < 0.6
    if not is_retailer:
        return lambda p: shop_name
    squashed_shop = re.sub(r"\W", "", shop_name).lower()

    def brand(p):
        vendor = (p.get("vendor") or "").strip()
        looks_broken = re.search(r"\.(jpe?g|png|webp)$|[()_]|\d{3}", vendor, re.I)
        if not vendor or looks_broken or squashed_shop in re.sub(r"\W", "", vendor).lower():
            return shop_name
        return vendor
    return brand


def store_info(store):
    """Return (currency, shop name). Falls back to USD and the domain name."""
    currency, name = None, None
    try:
        meta = fetch_json(f"https://{store}/meta.json")
        currency, name = meta.get("currency"), meta.get("name")
    except Exception:
        pass
    if not currency:
        try:
            currency = fetch_json(f"https://{store}/cart.js").get("currency")
        except Exception:
            pass
    if not name:
        name = store.replace("www.", "").split(".")[0].title()
    return (currency or "USD").upper(), name.strip()


RING_COLLECTION_TITLE = re.compile(
    r"^(all |shop |fine |the |alle )?(rings?|ringe|bagues?|anillos?|anelli|dameringe|guldringe|diamantringe)$", re.I
)


ENGAGEMENT_COLLECTION = re.compile(
    r"engagement|bridal|forlovelse|förlovning|verlobung|fian[cç]ailles|compromiso|fidanzamento|solitaire",
    re.I,
)


def ring_collection_handles(store):
    """Ring collection names to try: the shop's own (from /collections.json) first, then common ones.
    Also returns the shop's engagement / bridal collections, if it has any."""
    found = []
    engagement = []
    try:
        for page in range(1, 6):
            cols = fetch_json(f"https://{store}/collections.json?limit=250&page={page}").get("collections", [])
            for c in cols:
                title = (c.get("title") or "").strip()
                if RING_COLLECTION_TITLE.match(title) or c.get("handle") in RING_COLLECTIONS:
                    found.append(c["handle"])
                elif ENGAGEMENT_COLLECTION.search(f"{title} {c.get('handle')}") and not NOT_A_RING.search(title):
                    engagement.append(c["handle"])
            if len(cols) < 250:
                break
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise
    except Exception:
        pass
    found.sort(key=lambda h: (h not in RING_COLLECTIONS, RING_COLLECTIONS.index(h) if h in RING_COLLECTIONS else 0))
    engagement.sort(key=len)   # "engagement-rings" before "engagement-rings-oval-under-1-carat"
    return (found[:3] or RING_COLLECTIONS), engagement[:2]


def engagement_products(store, handles):
    """Products from the shop's engagement collections, tagged so the swiper knows."""
    products = []
    for handle in handles:
        time.sleep(1)
        try:
            for p in paginate(f"https://{store}/collections/{handle}/products.json"):
                if looks_like_ring(p, True):
                    tags = p.get("tags") or []
                    if isinstance(tags, str):
                        tags = [t.strip() for t in tags.split(",") if t.strip()]
                    p["tags"] = ["Engagement collection"] + tags
                    products.append(p)
        except Exception:
            continue
    return products


def store_ring_products(store):
    """Return (list of raw ring products, how they were found)."""
    handles, engagement_handles = ring_collection_handles(store)
    engagement = engagement_products(store, engagement_handles)
    rings, how = ring_products(store, handles)
    if engagement:
        by_id = {p.get("id"): p for p in rings}
        by_id.update({p.get("id"): p for p in engagement})   # keep the engagement tag
        rings = list(by_id.values())
        how += f" + engagement '{engagement_handles[0]}'"
    return rings, how


def ring_products(store, handles):
    for handle in handles:
        try:
            products = list(paginate(f"https://{store}/collections/{handle}/products.json"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise  # the whole shop blocks us; no point trying more collections
            time.sleep(1)
            continue
        rings = [p for p in products if looks_like_ring(p, True)]
        if rings:
            return rings, f"collection '{handle}'"
    # No ring collection: scan the whole catalogue and keep products that look like rings.
    products = list(paginate(f"https://{store}/products.json"))
    return [p for p in products if looks_like_ring(p, False)], "full catalogue"


def download_shopify(store):
    currency, shop_name = store_info(store)
    products, how = store_ring_products(store)
    brand_of = pick_brand(products, shop_name)
    rings = []
    for p in products:
        ring = parse_product(store, p)
        if ring:
            ring["brand"] = brand_of(p)
            ring["currency"] = currency
            rings.append(ring)
    return rings, currency, how


# ------------------------------------------------------------------ WooCommerce shops
# WordPress shops publish their catalogue at /wp-json/wc/store/v1/products.

WOO_RING_CATEGORY = re.compile(r"\b(rings?|ringe|bagues?|anillos?|anelli|(forlovelses|vielses|alliance|solitaire|solitær|diamant|brillant|guld|hvidguld|dame|sten|perle|safir|smaragd|rubin|enstens|halo|signet|memoire|sølv)ring(e|en|ene)?)\b", re.I)


def is_shopify(store):
    try:
        return "products" in fetch_json(f"https://{store}/products.json?limit=1")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 429):
            raise
        return False
    except ValueError:  # not JSON: some other kind of shop
        return False


def woo_shop_name(store):
    try:
        name = html.unescape(fetch_json(f"https://{store}/wp-json/").get("name") or "").strip()
        if name:
            return name
    except Exception:
        pass
    return store.replace("www.", "").split(".")[0].title()


def woo_image(img):
    """Pick the smallest image at least IMAGE_WIDTH wide from WordPress's ready-made sizes."""
    best = img.get("src")
    options = []
    for part in (img.get("srcset") or "").split(","):
        bits = part.strip().split()
        if len(bits) == 2 and bits[1].endswith("w") and bits[1][:-1].isdigit():
            options.append((int(bits[1][:-1]), bits[0]))
    big_enough = sorted(o for o in options if o[0] >= IMAGE_WIDTH)
    return big_enough[0][1] if big_enough else best


def parse_woo_product(store, p, shop_name):
    prices = p.get("prices") or {}
    unit = 10 ** int(prices.get("currency_minor_unit") or 0)

    def amount(value):
        v = to_float(value)
        return v / unit if v else None

    rng = prices.get("price_range") or {}
    low = amount(rng.get("min_amount")) or amount(prices.get("price"))
    high = amount(rng.get("max_amount")) or low
    regular = amount(prices.get("regular_price"))
    images = [woo_image(i) for i in (p.get("images") or []) if i.get("src")]
    if not low or not images:
        return None

    title = html_to_text(p.get("name")).replace("\n", " ").strip()
    attrs = p.get("attributes") or []
    attr_text = " ".join(t.get("name", "") for a in attrs for t in a.get("terms") or [])
    sizes = []
    for a in attrs:
        if re.search(r"size|st[øo]rrelse|taille|talla", a.get("name") or "", re.I):
            sizes = [t.get("name", "") for t in a.get("terms") or []]
    categories = " ".join(c.get("name", "") for c in p.get("categories") or [])
    tags = [html.unescape(c.get("name", "")) for c in p.get("categories") or []]
    tags += [t.get("name", "") for t in p.get("tags") or []]
    description = html_to_text((p.get("description") or "") or (p.get("short_description") or ""))
    brands = p.get("brands") or []
    brand = brands[0].get("name") if brands and isinstance(brands[0], dict) else shop_name

    return {
        "store": store,
        "product_id": str(p.get("id")),
        "brand": html.unescape(brand or shop_name),
        "title": title,
        "url": p.get("permalink"),
        "price": low,
        "price_max": high,
        "compare_at_price": regular if regular and regular > low else None,
        "currency": (prices.get("currency_code") or "DKK").upper(),
        "metal": first_match(METALS, title, attr_text, categories, description) or "Other",
        "stone": first_match(STONES, title, attr_text, " ".join(tags)) or "None",
        "style": first_match(STYLES, title, categories, " ".join(tags)) or "Classic",
        "product_type": "Ring",
        "description": description,
        "tags": json.dumps(tags[:40]),
        "sizes": json.dumps(sizes),
        "image_urls": json.dumps(images),
        "available": 1 if p.get("is_in_stock", True) else 0,
    }


def download_woocommerce(store):
    base = f"https://{store}/wp-json/wc/store/v1"
    categories = []
    for page in range(1, 6):
        batch = fetch_json(f"{base}/products/categories?per_page=100&page={page}")
        categories += batch
        if len(batch) < 100:
            break
    ring_cats = [c for c in categories
                 if (WOO_RING_CATEGORY.search(f"{c.get('name', '')} {c.get('slug', '')}")
                     or ENGAGEMENT_COLLECTION.search(f"{c.get('name', '')} {c.get('slug', '')}"))
                 and not NOT_A_RING.search(c.get("name", ""))]
    shop_name = woo_shop_name(store)
    seen, rings = set(), []
    for cat in ring_cats:
        for page in range(1, MAX_PAGES + 1):
            batch = fetch_json(f"{base}/products?category={cat['id']}&per_page=100&page={page}")
            for p in batch:
                if p.get("id") in seen or NOT_A_RING.search(html_to_text(p.get("name"))):
                    continue
                seen.add(p.get("id"))
                ring = parse_woo_product(store, p, shop_name)
                if ring:
                    rings.append(ring)
            if len(batch) < 100:
                break
            time.sleep(1)
    names = ", ".join(sorted({html.unescape(c["name"]) for c in ring_cats}))[:40]
    currency = rings[0]["currency"] if rings else "?"
    return rings, currency, f"WooCommerce: {names}"


# ------------------------------------------------------------------ category pages
# A few shops have no product feed, so we read their category pages, page 1, 2, 3, ...
# Two common shop systems are understood: Magento (Chanti) and DanDomain (Guldsmykket).

CARD_LINK = re.compile(r'class="product-item-link"\s+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
CARD_ID = re.compile(r'data-product-id="(\d+)"')
CARD_PRICE = re.compile(r'class="price">([\d.,]+)')
CARD_IMAGE = re.compile(r'<img[^>]+src="([^"]+/media/catalog/product/[^"]+)"')

DD_ID = re.compile(r'ID="productlistBuyForm(\d+)"')
DD_NAME = re.compile(r'<div class="name"><A href="([^"]+)"[^>]*>(.*?)</A>', re.S | re.I)
DD_BRAND = re.compile(r'<div class="manufactor"><A[^>]*>(.*?)</A>', re.S | re.I)
DD_PRICE = re.compile(r'<div class="price"(?: data-retail="([\d.,]+)")?>\s*([\d.,]+)', re.I)
DD_IMAGE = re.compile(r'<div class="image">.*?<IMG[^>]+src="([^"]+)"', re.S | re.I)


def listing_price(text):
    digits = (text or "").replace(".", "").replace(",-", "").replace(",", ".")
    return to_float(digits)


def listing_ring(store, pid, title, url, image, price, before, brand, category):
    title = html_to_text(title).replace("\n", " ").strip()
    return {
        "store": store,
        "product_id": pid,
        "brand": html_to_text(brand).strip(),
        "title": title,
        "url": html.unescape(url),
        "price": price,
        "price_max": price,
        "compare_at_price": before if before and before > price else None,
        "currency": "DKK",
        "metal": first_match(METALS, title) or "Other",
        "stone": first_match(STONES, title) or "None",
        "style": first_match(STYLES, title, category) or "Classic",
        "product_type": "Ring",
        "description": "",
        "tags": json.dumps([category]),
        "sizes": "[]",
        "image_urls": json.dumps([html.unescape(image)]),
        "available": 1,
    }


def magento_cards(store, raw, shop_name, category):
    for card in raw.split("product-item-info")[1:]:
        link, image, pid = CARD_LINK.search(card), CARD_IMAGE.search(card), CARD_ID.search(card)
        prices = [p for p in (listing_price(x) for x in CARD_PRICE.findall(card)) if p]
        if link and image and pid and prices:
            full_image = re.sub(r"/cache/[0-9a-f]+/", "/", image.group(1))   # original size, not the thumbnail
            yield listing_ring(store, pid.group(1), link.group(2), link.group(1), full_image,
                               min(prices), max(prices), shop_name, category)


def dandomain_cards(store, raw, shop_name, category):
    base = f"https://{store}"
    for card in raw.split("productlistBuyForm")[1:]:
        card = 'ID="productlistBuyForm' + card
        pid, name, price, image = DD_ID.search(card), DD_NAME.search(card), DD_PRICE.search(card), DD_IMAGE.search(card)
        if not (pid and name and price and image):
            continue
        brand = DD_BRAND.search(card)
        full_image = re.sub(r"-t(\.\w+)$", r"\1", image.group(1))   # "-t" is the thumbnail
        yield listing_ring(store, pid.group(1), name.group(2), urllib.parse.urljoin(base, name.group(1)),
                           urllib.parse.urljoin(base, full_image), listing_price(price.group(2)),
                           listing_price(price.group(1)), brand.group(1) if brand else shop_name, category)


def download_listing(store):
    """Read each category page by page until a page shows nothing new (these shops repeat their
    last or first page when you ask for one past the end)."""
    shop_name = store.replace("www.", "").split(".")[0].title()
    seen, rings = set(), []
    for category, page_url in LISTING_PAGES[store]:
        for page in range(1, MAX_PAGES * 3):
            raw = fetch(page_url.format(page=page), accept="text/html").decode("utf-8", "ignore")
            cards = dandomain_cards if "productlistBuyForm" in raw else magento_cards
            new = 0
            for ring in cards(store, raw, shop_name, category):
                if ring["product_id"] in seen or NOT_A_RING.search(ring["title"]):
                    continue
                seen.add(ring["product_id"])
                rings.append(ring)
                new += 1
            if not new:
                break
    return rings, "DKK", "category pages"


def download_store(store):
    """Fetch and parse one shop. Runs in a worker thread; does not touch the database."""
    if store in LISTING_PAGES:
        return download_listing(store)
    if is_shopify(store):
        return download_shopify(store)
    return download_woocommerce(store)


# ------------------------------------------------------------------ currency

def exchange_rates(display_currency):
    """Rates as 'units of X per 1 display_currency' from the European Central Bank."""
    try:
        data = fetch_json(f"https://api.frankfurter.app/latest?from={display_currency}")
        rates = data.get("rates", {})
        rates[display_currency] = 1.0
        return rates
    except Exception as e:
        print(f"  ! Could not get exchange rates ({e}); prices stay in each shop's currency.")
        return None


# ------------------------------------------------------------------ images

def resized(url, width):
    parts = urllib.parse.urlsplit(url)
    if "shopify" not in parts.netloc and "/cdn/shop/" not in parts.path:
        return url
    query = urllib.parse.parse_qsl(parts.query)
    query = [(k, v) for k, v in query if k != "width"] + [("width", str(width))]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def image_filename(ring_id, url):
    ext = PurePosixPath(urllib.parse.urlsplit(url).path).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"):
        ext = ".jpg"
    return f"{ring_id}{ext}"


def download_image(job):
    url, target = job
    if target.exists() and target.stat().st_size > 0:
        return True
    try:
        data = fetch(resized(url, IMAGE_WIDTH), accept="image/*", timeout=30, retries=2)
        tmp = target.with_suffix(target.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(target)
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ main

UPSERT = """
INSERT INTO rings (store, product_id, brand, title, url, price, price_max, compare_at_price,
                   currency, display_price, display_currency, metal, stone, style, product_type,
                   description, tags, sizes, image_urls, available, last_seen)
VALUES (:store, :product_id, :brand, :title, :url, :price, :price_max, :compare_at_price,
        :currency, :display_price, :display_currency, :metal, :stone, :style, :product_type,
        :description, :tags, :sizes, :image_urls, :available, CURRENT_TIMESTAMP)
ON CONFLICT (store, product_id) DO UPDATE SET
    brand=excluded.brand, title=excluded.title, url=excluded.url, price=excluded.price,
    price_max=excluded.price_max, compare_at_price=excluded.compare_at_price,
    currency=excluded.currency, display_price=excluded.display_price,
    display_currency=excluded.display_currency, metal=excluded.metal, stone=excluded.stone,
    style=excluded.style, product_type=excluded.product_type, description=excluded.description,
    tags=excluded.tags, sizes=excluded.sizes, image_urls=excluded.image_urls,
    available=excluded.available, last_seen=CURRENT_TIMESTAMP
"""


def run(display_currency="DKK", download_images=True, stores=None, min_price=None, max_price=None):
    display_currency = display_currency.upper()
    stores = stores or STORES
    conn = database.connect()
    rates = exchange_rates(display_currency)
    run_started = conn.execute("SELECT CURRENT_TIMESTAMP").fetchone()[0]

    print(f"\nDownloading rings from {len(stores)} shops (prices shown in {display_currency})\n")
    total = shops_ok = 0
    image_jobs = []
    pending = list(stores)
    for attempt in range(3):
        busy = []
        with ThreadPoolExecutor(max_workers=PARALLEL_SHOPS) as pool:
            futures = {pool.submit(download_store, store): store for store in pending}
            for future in as_completed(futures):
                store = futures[future]
                try:
                    rings, currency, how = future.result()
                except urllib.error.HTTPError as e:
                    if e.code == 429 and attempt < 2:
                        busy.append(store)
                        print(f"  {store:<36} busy right now, will try again at the end")
                        continue
                    reason = "blocks automated downloads" if e.code in (401, 403) else f"error {e.code}"
                    print(f"  {store:<36} skipped ({reason})")
                    continue
                except Exception as e:
                    print(f"  {store:<36} skipped ({type(e).__name__})")
                    continue
                if not rings:
                    print(f"  {store:<36} skipped (no rings found)")
                    continue

                in_range = []
                for ring in rings:
                    if rates and ring["currency"] in rates:
                        ring["display_price"] = round(ring["price"] / rates[ring["currency"]], 2)
                        ring["display_currency"] = display_currency
                    else:
                        ring["display_price"] = ring["price"]
                        ring["display_currency"] = ring["currency"]
                    if min_price and ring["display_price"] < min_price:
                        continue
                    if max_price and ring["display_price"] > max_price:
                        continue
                    in_range.append(ring)
                if not in_range:
                    print(f"  {store:<36} skipped (no rings in the price range)")
                    continue
                rings = in_range

                for ring in rings:
                    conn.execute(UPSERT, ring)
                    ring_id = conn.execute(
                        "SELECT id FROM rings WHERE store=? AND product_id=?",
                        (store, ring["product_id"]),
                    ).fetchone()["id"]
                    if download_images:
                        url = json.loads(ring["image_urls"])[0]
                        filename = image_filename(ring_id, url)
                        conn.execute(
                            "UPDATE rings SET local_images=? WHERE id=?", (json.dumps([filename]), ring_id)
                        )
                        image_jobs.append((url, database.IMAGE_DIR / filename))

                # Rings the shop no longer lists are hidden from the swiper (swipes are kept).
                conn.execute(
                    "UPDATE rings SET available=0 WHERE store=? AND last_seen < ?", (store, run_started)
                )
                conn.commit()
                total += len(rings)
                shops_ok += 1
                print(f"  {store:<36} {len(rings):>5} rings  ({currency}, {how})")

        if not busy:
            break
        print(f"\n  {len(busy)} shops were busy. Waiting 3 minutes, then trying them again...\n")
        time.sleep(180)
        pending = busy

    print(f"\n  {total} rings from {shops_ok} shops saved to {database.DB_PATH.relative_to(database.ROOT)}")

    if image_jobs:
        todo = [j for j in image_jobs if not (j[1].exists() and j[1].stat().st_size > 0)]
        print(f"\nDownloading photos: {len(todo)} new, {len(image_jobs) - len(todo)} already saved")
        done = failed = 0
        with ThreadPoolExecutor(max_workers=16) as pool:
            for ok in pool.map(download_image, todo):
                done += 1
                failed += 0 if ok else 1
                if done % 100 == 0 or done == len(todo):
                    sys.stdout.write(f"\r  {done}/{len(todo)} photos")
                    sys.stdout.flush()
        print()
        if failed:
            print(f"  {failed} photos failed; the app will load those from the shop instead.")

    fit.rescore_all(conn)
    count = conn.execute(
        "SELECT COUNT(*) FROM rings WHERE available=1 AND fit >= ?", (fit.MIN_FIT,)
    ).fetchone()[0]
    conn.close()
    print(f"\nDone. {count} rings are ready to swipe (the ones that suit an engagement ring).\n")
