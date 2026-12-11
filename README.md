# Ring Swiper

Swipe through engagement rings from Danish jewellery shops.

## 1. Set up (once)

You need Python 3.8 or newer.

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Windows, use `python` instead of `python3`, and `.venv\Scripts\activate` instead of `source .venv/bin/activate`.

## 2. Download the rings

```
python3 1_download_rings.py
```

This takes 10–30 minutes. Run it again any time to get new rings.

## 3. Start the app

```
python3 2_start_app.py
```

The app opens in your browser. To swipe on your phone, open the address shown in the terminal (phone and computer on the same Wi-Fi).

Keep the terminal window open while you use the app. Closing it, or pressing Ctrl+C, stops the app.
