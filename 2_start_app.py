"""Step 2: start Ring Swiper.

Run:  python3 2_start_app.py

Opens the swiper in your browser. Anyone on the same Wi-Fi can open the
address printed in the terminal on their phone. Keep this window open while
swiping; press Ctrl+C to stop.
"""

# ---- Settings you can change -------------------------------------------------
PORT = 8000   # change this if another program already uses port 8000

# True:  only engagement rings (forlovelsesringe).
# False: every ring, including signet rings, costume jewellery and novelty rings.
ENGAGEMENT_RINGS_ONLY = True

# The most rings to swipe through (None = all of them).
MAX_RINGS = 1000
# -----------------------------------------------------------------------------

from app.server import serve

if __name__ == "__main__":
    serve(port=PORT, open_page="/", engagement_only=ENGAGEMENT_RINGS_ONLY, max_rings=MAX_RINGS)
