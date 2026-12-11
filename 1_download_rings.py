"""Step 1: download the ring catalogue.

Run:  python3 1_download_rings.py

Takes 10–30 minutes the first time. Running it again later refreshes prices and adds new rings;
your swipes are never touched.
"""

# ---- Settings you can change -------------------------------------------------
DISPLAY_CURRENCY = "DKK"   # currency prices are shown in, e.g. "EUR", "USD", "GBP"
DOWNLOAD_PHOTOS = True     # save one photo per ring on this computer (about 80 KB each)
MIN_PRICE = 1000           # only rings costing at least this much (in DISPLAY_CURRENCY)
MAX_PRICE = 20000          # ... and at most this much
# -----------------------------------------------------------------------------

from app.downloader import run

if __name__ == "__main__":
    run(
        display_currency=DISPLAY_CURRENCY,
        download_images=DOWNLOAD_PHOTOS,
        min_price=MIN_PRICE,
        max_price=MAX_PRICE,
    )
