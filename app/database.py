"""SQLite database: the ring catalogue and everyone's swipes live in data/rings.db."""
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "rings.db"
IMAGE_DIR = DATA_DIR / "images"

SCHEMA = """
CREATE TABLE IF NOT EXISTS rings (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    store            TEXT NOT NULL,          -- shop domain, e.g. www.mejuri.com
    product_id       TEXT NOT NULL,          -- the shop's own product id
    brand            TEXT,
    title            TEXT NOT NULL,
    url              TEXT,                   -- link to the product page
    price            REAL,                   -- lowest variant price, shop currency
    price_max        REAL,                   -- highest variant price, shop currency
    compare_at_price REAL,                   -- original price when on sale
    currency         TEXT,                   -- shop currency, e.g. USD
    display_price    REAL,                   -- price converted to display_currency
    display_currency TEXT,
    metal            TEXT,                   -- e.g. "Yellow gold", "Sterling silver"
    stone            TEXT,                   -- e.g. "Diamond", "Pearl", "None"
    style            TEXT,                   -- e.g. "Signet", "Stacking", "Solitaire"
    product_type     TEXT,
    description      TEXT,
    tags             TEXT,                   -- JSON list
    sizes            TEXT,                   -- JSON list
    image_urls       TEXT,                   -- JSON list of remote image URLs
    local_images     TEXT,                   -- JSON list with the photo saved in data/images
    fit              INTEGER DEFAULT 0,      -- how engagement-ring-like it is (see fit.py)
    available        INTEGER DEFAULT 1,
    first_seen       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (store, product_id)
);

CREATE TABLE IF NOT EXISTS swipes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ring_id    INTEGER NOT NULL REFERENCES rings(id),
    person     TEXT NOT NULL,                -- name typed in the app
    device_id  TEXT,
    action     TEXT NOT NULL CHECK (action IN ('like', 'superlike', 'pass')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_swipes_person ON swipes(person);
CREATE INDEX IF NOT EXISTS idx_swipes_ring ON swipes(ring_id);
"""


def connect():
    DATA_DIR.mkdir(exist_ok=True)
    IMAGE_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    columns = [r[1] for r in conn.execute("PRAGMA table_info(rings)")]
    if "fit" not in columns:   # databases made by an older version
        conn.execute("ALTER TABLE rings ADD COLUMN fit INTEGER DEFAULT 0")
    return conn


def ring_to_dict(row):
    """Turn a rings row into the JSON shape the web pages use."""
    d = dict(row)
    for key in ("tags", "sizes", "image_urls", "local_images"):
        try:
            d[key] = json.loads(d.get(key) or "[]")
        except (TypeError, ValueError):
            d[key] = []
    remote = d.pop("image_urls")[:1]   # only the first photo is used
    local = d.pop("local_images")[:1]
    # Prefer the downloaded copy; fall back to the shop's own image if it is missing.
    if local and (IMAGE_DIR / local[0]).exists():
        d["images"] = ["/images/" + local[0]]
    else:
        d["images"] = remote
    d["remote_images"] = remote
    return d
