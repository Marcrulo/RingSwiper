"""Web server for the swiper (/) and the dashboard (/dashboard).

Standard library only. Listens on all network interfaces so phones and
laptops on the same Wi-Fi can open it.
"""
import json
import mimetypes
import socket
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import database, fit

WEB_DIR = Path(__file__).resolve().parent / "web"
ACTIONS = ("like", "superlike", "pass")

mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/avif", ".avif")
mimetypes.add_type("application/manifest+json", ".webmanifest")


MAX_RINGS = 1000   # the deck: at most this many rings (set by 2_start_app.py)

# A fixed, evenly mixed selection of the suitable rings from all shops. The same rings stay in
# the deck between visits (a new download may swap a few).
# No brand gets more than a quarter of the deck, so one big brand can't crowd out the rest.
IN_DECK = """id IN (SELECT id FROM (
                        SELECT id, (id * 2654435761) % 4294967291 AS mix,
                               ROW_NUMBER() OVER (PARTITION BY brand ORDER BY (id * 2654435761) % 4294967291) AS nth
                        FROM rings WHERE available = 1 AND fit >= ?)
                     WHERE nth <= ? ORDER BY mix LIMIT ?)"""


def deck_args():
    per_brand = max(MAX_RINGS // 4, 50) if MAX_RINGS > 0 else -1
    return [fit.MIN_FIT, per_brand if per_brand > 0 else 10**9, MAX_RINGS]


def clean_person(value):
    # Ring Swiper has a single user; the column is kept so extra people could be added later.
    return " ".join(str(value or "").split())[:40] or "me"


# ------------------------------------------------------------------ API logic

def api_rings(q):
    """A batch of random rings this person hasn't swiped yet."""
    person = clean_person(q.get("person"))
    n = max(1, min(int(q.get("n") or 12), 50))
    exclude = [int(x) for x in (q.get("exclude") or "").split(",") if x.strip().isdigit()][:200]
    skip_queued = f"AND id NOT IN ({','.join('?' * len(exclude))})" if exclude else ""
    conn = database.connect()
    try:
        rows = conn.execute(
            f"""SELECT * FROM rings
                WHERE {IN_DECK}
                  AND id NOT IN (SELECT ring_id FROM swipes WHERE person = ? COLLATE NOCASE)
                  {skip_queued}
                ORDER BY RANDOM() LIMIT ?""",
            deck_args() + [person] + exclude + [n],
        ).fetchall()
        return [database.ring_to_dict(r) for r in rows]
    finally:
        conn.close()


def api_progress(q):
    person = clean_person(q.get("person"))
    conn = database.connect()
    try:
        total = conn.execute(f"SELECT COUNT(*) FROM rings WHERE {IN_DECK}", deck_args()).fetchone()[0]
        swiped = conn.execute(
            f"""SELECT COUNT(DISTINCT ring_id) FROM swipes
                WHERE person = ? COLLATE NOCASE AND ring_{IN_DECK}""",
            [person] + deck_args(),
        ).fetchone()[0]
        return {"total": total, "swiped": swiped}
    finally:
        conn.close()


def api_swipe(body):
    person = clean_person(body.get("person"))
    action = body.get("action")
    ring_id = body.get("ring_id")
    if action not in ACTIONS or not isinstance(ring_id, int):
        raise ValueError("Send person, ring_id and an action of like, superlike or pass.")
    conn = database.connect()
    try:
        cur = conn.execute(
            "INSERT INTO swipes (ring_id, person, device_id, action) VALUES (?, ?, ?, ?)",
            (ring_id, person, str(body.get("device_id") or "")[:64], action),
        )
        conn.commit()
        return {"id": cur.lastrowid}
    finally:
        conn.close()


def api_undo(body):
    """Delete this person's most recent swipe and return that ring so it can be shown again."""
    person = clean_person(body.get("person"))
    conn = database.connect()
    try:
        last = conn.execute(
            "SELECT id, ring_id, action FROM swipes WHERE person = ? COLLATE NOCASE "
            "ORDER BY id DESC LIMIT 1",
            (person,),
        ).fetchone()
        if not last:
            return {"ring": None}
        conn.execute("DELETE FROM swipes WHERE id = ?", (last["id"],))
        conn.commit()
        ring = conn.execute("SELECT * FROM rings WHERE id = ?", (last["ring_id"],)).fetchone()
        return {"ring": database.ring_to_dict(ring) if ring else None, "action": last["action"]}
    finally:
        conn.close()


def api_change(body):
    """Change the verdict on a ring from the dashboard."""
    person = clean_person(body.get("person"))
    action = body.get("action")
    ring_id = body.get("ring_id")
    if action not in ACTIONS or not isinstance(ring_id, int):
        raise ValueError("Send person, ring_id and an action of like, superlike or pass.")
    conn = database.connect()
    try:
        conn.execute(
            "INSERT INTO swipes (ring_id, person, device_id, action) VALUES (?, ?, 'dashboard', ?)",
            (ring_id, person, action),
        )
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


def api_results(q):
    """Each person's latest verdict on each ring, joined with the ring details."""
    person = clean_person(q.get("person"))
    conn = database.connect()
    try:
        where, params = "WHERE s.person = ? COLLATE NOCASE", [person]
        rows = conn.execute(
            f"""SELECT s.person, s.action, s.created_at AS swiped_at, r.*
                FROM swipes s
                JOIN (SELECT MAX(id) AS id FROM swipes GROUP BY person COLLATE NOCASE, ring_id) latest
                  ON latest.id = s.id
                JOIN rings r ON r.id = s.ring_id
                {where}
                ORDER BY s.id DESC""",
            params,
        ).fetchall()
        return [database.ring_to_dict(r) for r in rows]
    finally:
        conn.close()


GET_ROUTES = {
    "/api/rings": api_rings,
    "/api/progress": api_progress,
    "/api/results": api_results,
}
POST_ROUTES = {
    "/api/swipe": api_swipe,
    "/api/undo": api_undo,
    "/api/change": api_change,
}
PAGES = {
    "/": "index.html",
    "/dashboard": "dashboard.html",
    "/manifest.webmanifest": "manifest.webmanifest",
}


# ------------------------------------------------------------------ HTTP handler

class Handler(BaseHTTPRequestHandler):
    server_version = "RingSwiper"

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    def send_json(self, data, status=HTTPStatus.OK):
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def send_file(self, path, cache_seconds=0):
        if not path.is_file():
            self.send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
            return
        data = path.read_bytes()
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", f"max-age={cache_seconds}" if cache_seconds else "no-cache")
        self.end_headers()
        self.wfile.write(data)

    @staticmethod
    def safe_join(base, rel):
        target = (base / unquote(rel)).resolve()
        return target if base.resolve() in target.parents else None

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path.rstrip("/") or "/"
        try:
            if path in GET_ROUTES:
                q = {k: v[-1] for k, v in parse_qs(url.query).items()}
                return self.send_json(GET_ROUTES[path](q))
            if path in PAGES:
                return self.send_file(WEB_DIR / PAGES[path])
            if path.startswith("/static/"):
                target = self.safe_join(WEB_DIR, path[len("/static/"):])
                cache = 604800 if "/fonts/" in path else 0
                return self.send_file(target, cache) if target else self.send_json({}, 404)
            if path.startswith("/images/"):
                target = self.safe_join(database.IMAGE_DIR, path[len("/images/"):])
                return self.send_file(target, 604800) if target else self.send_json({}, 404)
            self.send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            self.send_json({"error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self):
        path = urlsplit(self.path).path.rstrip("/")
        if path not in POST_ROUTES:
            return self.send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            self.send_json(POST_ROUTES[path](body))
        except ValueError as e:
            self.send_json({"error": str(e)}, HTTPStatus.BAD_REQUEST)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            self.send_json({"error": str(e)}, HTTPStatus.INTERNAL_SERVER_ERROR)


# ------------------------------------------------------------------ starting

def local_ip():
    """The address other devices on the network can reach this computer at."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no traffic is sent; this just picks the right interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def is_running(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def ring_count():
    conn = database.connect()
    try:
        fit.rescore_all(conn)   # picks up any change to the rules in fit.py
        return conn.execute(f"SELECT COUNT(*) FROM rings WHERE {IN_DECK}", deck_args()).fetchone()[0]
    finally:
        conn.close()


def serve(port=8000, open_page="/", engagement_only=True, max_rings=1000):
    global MAX_RINGS
    MAX_RINGS = max_rings or -1   # SQLite: LIMIT -1 means no limit
    if not engagement_only:
        fit.MIN_FIT = -1000   # show everything
    if is_running(port):
        print(f"\nRing Swiper is already running on port {port}.")
        if open_page:
            webbrowser.open(f"http://localhost:{port}{open_page}")
        return

    count = ring_count()
    try:
        httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    except OSError as e:
        print(f"\nCould not start on port {port}: {e}")
        print("Another program is using that port. Change PORT at the top of the script and try again.")
        sys.exit(1)
    httpd.daemon_threads = True

    ip = local_ip()
    line = "─" * 52
    print(f"\n{line}")
    print("  Ring Swiper is running")
    print(line)
    print(f"  On this computer:   http://localhost:{port}")
    print(f"  On phones / other   http://{ip}:{port}")
    print("  devices (same Wi-Fi)")
    print(f"  Dashboard:          http://{ip}:{port}/dashboard")
    print(line)
    if count == 0:
        print("  No rings yet. Run 1_download_rings.py first.")
    else:
        print(f"  {count} rings ready to swipe.")
    print("  Press Ctrl+C to stop.\n")

    if open_page:
        threading.Timer(0.8, webbrowser.open, args=(f"http://localhost:{port}{open_page}",)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()
