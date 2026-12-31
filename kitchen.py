#!/usr/bin/env python3
"""Food ordering app: customer, chef and admin pages.
Local: SQLite, no installs. Online (Vercel): Postgres from DATABASE_URL."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))
DATABASE_URL = (os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
                # also accepts a prefixed name such as STORAGE_URL
                or next((v for k, v in sorted(os.environ.items())
                         if k.endswith("_URL") and v.startswith(("postgres://", "postgresql://"))), None))
ONLINE = bool(os.environ.get("VERCEL"))
LOCK = threading.RLock()

PAY_KEYS = [("telebirr", "Telebirr"), ("cbebirr", "CBE Birr"), ("cbe", "CBE"),
            ("abyssinia", "Bank of Abyssinia"), ("dashen", "Dashen Bank")]

DEFAULT_SETTINGS = {
    "brand": "MY KITCHEN",
    "tagline": "NATURALLY FAST FOOD",
    "logo": "",
    "primary": "#9e0a10",
    "dark": "#222222",
    "background": "#f5f5f5",
    "headline": "Choose",
    "headline2": "Your Favorite",
    "headline_word": "Food",
    "more_title": "More Food",
    "design": 2,
    "deliver_label": "Deliver to",
    "address": "Shire, Tigray",
    "search_placeholder": "Search for food...",
    "hero_kicker": "EAT WELL. DO GOOD.",
    "hero_title": "NATURALLY FAST FOOD",
    "hero_text": "Delicious, nutritious meals made with natural ingredients.",
    "hero_button": "Order Now",
    "hero_image": "",
    "splash": "",
    "rewards_popup": "Order first and get bonus",
    "popular_title": "Popular Now",
    "view_all": "See All",
    "rewards_title": "Rewards",
    "rewards_text": "Earn points with every order and unlock exclusive perks.",
    "rewards_button": "Join Now",
    "rewards_message": "Ask our staff about rewards.",
    "nav_home": "Home",
    "nav_menu": "Menu",
    "nav_rewards": "Rewards",
    "nav_profile": "Profile",
    "currency": "Br",
    "delivery_fee": 50,
    "test_mode": False,
    "map_lat": 14.1031,
    "map_lng": 38.2828,
    "pay": {k: {"label": label, "enabled": True, "name": "", "account": ""} for k, label in PAY_KEYS},
}

SEED_CATEGORIES = [("Injera & Bread", "🫓"), ("Bestsellers", "⭐"), ("Hot Boxes", "📦"),
                   ("Salads", "🥗"), ("Wraps", "🌯"), ("Sides", "🍟"), ("Drinks", "🥤")]
# name, category index, price in birr, description, popular
SEED_ITEMS = [
    ("Injera with Shiro", 0, 120, "Teff injera with spiced chickpea stew", 1),
    ("Beyaynetu", 0, 180, "Injera with a mix of vegetable dishes", 1),
    ("Himbasha Bread", 0, 60, "Sweet Tigrayan celebration bread", 0),
    ("Fresh Dabo", 0, 40, "Home-baked bread", 0),
    ("Chicken Super Grain", 2, 320, "Grilled chicken, grains and greens", 1),
    ("Harissa Chicken Wrap", 4, 250, "Spicy chicken in a soft wrap", 1),
    ("Falafel Salad Bowl", 3, 220, "Falafel, salad and tahini", 1),
    ("Fries", 5, 90, "Crispy potato fries", 0),
    ("Lemon Juice", 6, 70, "Freshly squeezed", 0),
]


class Postgres:
    """Lets the same SQL (with ? placeholders) run on Postgres."""
    def __init__(self):
        import psycopg
        from psycopg.rows import dict_row
        self.con = psycopg.connect(DATABASE_URL, row_factory=dict_row, prepare_threshold=None)

    def execute(self, sql, args=()):
        return self.con.execute(sql.replace("?", "%s"), args or None)

    def __enter__(self):
        return self

    def __exit__(self, kind, value, trace):
        try:
            self.con.rollback() if kind else self.con.commit()
        finally:
            self.con.close()


def db():
    if DATABASE_URL:
        return Postgres()
    if ONLINE:
        raise RuntimeError("DATABASE_URL is missing: connect a Postgres database in Vercel")
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATA / "app.db", timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def hash_pw(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000)
    return f"{salt}:{digest.hex()}"


def check_pw(password, stored):
    return hmac.compare_digest(hash_pw(password, stored.split(":")[0]), stored)


def kv_get(con, key, default=None):
    row = con.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
    return json.loads(row["v"]) if row else default


def kv_set(con, key, value):
    con.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, json.dumps(value)))


SCHEMA = [
    "CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS categories(id {ID}, name TEXT, icon TEXT, sort INTEGER)",
    """CREATE TABLE IF NOT EXISTS items(id {ID},
       category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
       name TEXT, price DOUBLE PRECISION, description TEXT, image TEXT DEFAULT '',
       popular INTEGER DEFAULT 0, available INTEGER DEFAULT 1)""",
    """CREATE TABLE IF NOT EXISTS orders(id {ID}, token TEXT UNIQUE, created DOUBLE PRECISION,
       customer TEXT, phone TEXT, type TEXT, address TEXT, lat DOUBLE PRECISION, lng DOUBLE PRECISION,
       note TEXT, lines TEXT, subtotal DOUBLE PRECISION, fee DOUBLE PRECISION, total DOUBLE PRECISION,
       method TEXT, reference TEXT, paid INTEGER DEFAULT 0, status TEXT DEFAULT 'new',
       minutes INTEGER, ready_at DOUBLE PRECISION)""",
    "CREATE UNIQUE INDEX IF NOT EXISTS reference_once ON orders(method,reference) WHERE status<>'cancelled'",
    "CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, role TEXT, expires DOUBLE PRECISION)",
    "CREATE TABLE IF NOT EXISTS files(name TEXT PRIMARY KEY, data BYTEA)",
    "CREATE TABLE IF NOT EXISTS fails(ip TEXT, at DOUBLE PRECISION)",
    """CREATE TABLE IF NOT EXISTS reviews(id {ID}, item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
       order_id INTEGER, name TEXT, stars INTEGER, body TEXT, created DOUBLE PRECISION, UNIQUE(order_id,item_id))""",
]


def first_passwords():
    """Online: you choose them as environment variables. Local: random ones are generated."""
    chosen = {r: os.environ.get(f"{r.upper()}_PASSWORD", "") for r in ("admin", "chef")}
    if ONLINE:
        if any(len(p) < 8 for p in chosen.values()):
            raise RuntimeError("Set ADMIN_PASSWORD and CHEF_PASSWORD (8+ characters) in Vercel")
        return chosen
    plain = {r: p or secrets.token_hex(4) for r, p in chosen.items()}
    text = f"Admin password: {plain['admin']}\nChef password:  {plain['chef']}\n"
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "first_passwords.txt").write_text(text, encoding="utf-8")
    print("\n" + text + "(saved in data/first_passwords.txt; change them in the admin page)\n")
    return plain


def init():
    with db() as con:
        if DATABASE_URL:  # stops two cold starts from seeding twice
            con.execute("SELECT pg_advisory_xact_lock(727274)")
        kind = "SERIAL PRIMARY KEY" if DATABASE_URL else "INTEGER PRIMARY KEY"
        for statement in SCHEMA:
            con.execute(statement.replace("{ID}", kind))
        if kv_get(con, "passwords") is None:
            kv_set(con, "passwords", {r: hash_pw(p) for r, p in first_passwords().items()})
        saved = kv_get(con, "settings")
        if saved and saved.get("design") != 2:  # move untouched old colours to the new design
            for key, old in (("primary", "#e8661b"), ("dark", "#2f4a33"), ("background", "#f7f2ea"), ("view_all", "View All")):
                if saved.get(key) == old:
                    saved[key] = DEFAULT_SETTINGS[key]
            saved["design"] = 2
            kv_set(con, "settings", saved)
        if saved is None:
            kv_set(con, "settings", DEFAULT_SETTINGS)
            ids = [con.execute("INSERT INTO categories(name,icon,sort) VALUES(?,?,?) RETURNING id",
                               (n, i, s)).fetchone()["id"] for s, (n, i) in enumerate(SEED_CATEGORIES)]
            for name, cat, price, desc, popular in SEED_ITEMS:
                con.execute("INSERT INTO items(category_id,name,price,description,popular) VALUES(?,?,?,?,?)",
                            (ids[cat], name, price, desc, popular))


def problem(error):
    """Our own setup messages are safe to show. Other errors: the type only, never secrets."""
    traceback.print_exc()
    reason = str(error) if type(error) is RuntimeError else type(error).__name__
    return {"error": "Server problem: " + reason}


class Bad(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def text(value, limit=200):
    return str(value or "").strip()[:limit]


def number(value, low=0, high=1_000_000):
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise Bad("Invalid number")
    if not low <= n <= high:  # also rejects NaN
        raise Bad("Number out of range")
    return n


def save_image(con, value):
    """Accepts an existing upload path, '' or a new data URL. Returns the path to store."""
    value = str(value or "")
    if not value or (value.startswith("/uploads/") and "/" not in value[9:] and '"' not in value):
        return value
    try:
        head, payload = value.split(",", 1)
        raw = base64.b64decode(payload, validate=True)
    except ValueError:
        raise Bad("Invalid image")
    if raw[:3] == b"\xff\xd8\xff":
        ext = "jpg"
    elif raw[:8] == b"\x89PNG\r\n\x1a\n":
        ext = "png"
    elif raw[:6] in (b"GIF87a", b"GIF89a"):
        ext = "gif"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        ext = "webp"
    else:
        raise Bad("Only JPG, PNG, WEBP or GIF images")
    if len(raw) > 3_000_000:
        raise Bad("Image is too large")
    name = f"{secrets.token_hex(12)}.{ext}"
    con.execute("INSERT INTO files(name,data) VALUES(?,?)", (name, raw))
    return "/uploads/" + name


def order_json(row):
    d = dict(row)
    d["lines"] = json.loads(d["lines"])
    d["now"] = time.time()
    return d


def menu(con):
    return {
        # defaults fill in settings added after the database was created
        "settings": {**DEFAULT_SETTINGS, **kv_get(con, "settings")},
        "categories": [dict(r) for r in con.execute("SELECT * FROM categories ORDER BY sort,id")],
        "items": [dict(r) for r in con.execute("SELECT * FROM items ORDER BY id")],
    }


def place_order(con, body):
    settings = kv_get(con, "settings")
    name, phone = text(body.get("customer"), 80), text(body.get("phone"), 20)
    if not name or len(phone) < 9:
        raise Bad("Enter your name and phone number")
    kind = body.get("type")
    if kind not in ("pickup", "delivery"):
        raise Bad("Choose pickup or delivery")
    lines, subtotal = [], 0
    cart = body.get("cart")
    if not isinstance(cart, list) or not 0 < len(cart) <= 50:
        raise Bad("Your cart is empty")
    for entry in cart:
        if not isinstance(entry, dict):
            raise Bad("Invalid cart")
        qty = int(number(entry.get("qty"), 1, 50))
        item = con.execute("SELECT * FROM items WHERE id=? AND available=1",
                           (int(number(entry.get("id"))),)).fetchone()
        if not item:
            raise Bad("An item in your cart is no longer available")
        # prices always come from the database, never from the customer's browser
        lines.append({"name": item["name"], "qty": qty, "price": item["price"]})
        subtotal += item["price"] * qty
    lat = lng = None
    address = note = ""
    if kind == "delivery":
        if body.get("lat") is None or body.get("lng") is None:
            raise Bad("Tap the map to mark your delivery place")
        lat, lng = number(body["lat"], -90, 90), number(body["lng"], -180, 180)
        address = text(body.get("address"))
    note = text(body.get("note"), 300)
    method = str(body.get("method"))
    pay = settings["pay"].get(method)
    if not pay or not pay["enabled"]:
        raise Bad("Choose a payment method")
    reference = text(body.get("reference"), 60).upper()
    testing = settings.get("test_mode", False)
    if testing:  # no payment needed; the order is clearly marked as a test
        reference = "TEST-" + secrets.token_hex(4).upper()
    if len(reference) < 6:
        raise Bad("Enter the transaction reference from your payment")
    if con.execute("SELECT 1 FROM orders WHERE reference=? AND method=? AND status!='cancelled'",
                   (reference, method)).fetchone():
        raise Bad("This transaction reference was already used")
    fee = settings["delivery_fee"] if kind == "delivery" else 0
    token = secrets.token_urlsafe(18)
    con.execute("""INSERT INTO orders(token,created,customer,phone,type,address,lat,lng,note,lines,
                   subtotal,fee,total,method,reference) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (token, time.time(), name, phone, kind, address, lat, lng, note, json.dumps(lines),
                 subtotal, fee, subtotal + fee, pay["label"] + (" (TEST)" if testing else ""), reference))
    return {"token": token}


def add_review(con, body):
    """Only someone who ordered this food can review it, once per order."""
    item = con.execute("SELECT * FROM items WHERE id=?", (int(number(body.get("item"))),)).fetchone()
    name, comment = text(body.get("name"), 40), text(body.get("body"), 300)
    stars = int(number(body.get("stars"), 1, 5))
    if not item or not name or not comment:
        raise Bad("Write a short review")
    tokens = body.get("tokens") if isinstance(body.get("tokens"), list) else []
    for token in tokens[:10]:
        order = con.execute("SELECT * FROM orders WHERE token=? AND status<>'cancelled'", (str(token),)).fetchone()
        if not order or not any(l["name"] == item["name"] for l in json.loads(order["lines"])):
            continue
        if con.execute("SELECT 1 FROM reviews WHERE order_id=? AND item_id=?", (order["id"], item["id"])).fetchone():
            continue
        con.execute("INSERT INTO reviews(item_id,order_id,name,stars,body,created) VALUES(?,?,?,?,?,?)",
                    (item["id"], order["id"], name, stars, comment, time.time()))
        return {"ok": True}
    raise Bad("Order this food first, then you can review it once")


def save_settings(con, body):
    current = kv_get(con, "settings")
    for key, default in DEFAULT_SETTINGS.items():
        if key not in body or key == "pay":
            continue
        if key in ("logo", "hero_image", "splash"):
            current[key] = save_image(con, body[key])
        elif key == "test_mode":
            current[key] = bool(body[key])
        elif key == "delivery_fee":
            current[key] = number(body[key], 0, 10000)
        elif key == "map_lat":
            current[key] = number(body[key], -90, 90)
        elif key == "map_lng":
            current[key] = number(body[key], -180, 180)
        elif key in ("primary", "dark", "background"):
            v = str(body[key])
            if len(v) == 7 and v[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in v[1:]):
                current[key] = v
        else:
            current[key] = text(body[key], 300)
    for key, _ in PAY_KEYS:
        p = (body.get("pay") or {}).get(key)
        if p:
            current["pay"][key] = {"label": text(p.get("label"), 40), "enabled": bool(p.get("enabled")),
                                   "name": text(p.get("name"), 80), "account": text(p.get("account"), 40)}
    kv_set(con, "settings", current)


_ready = False


def ready():
    global _ready
    with LOCK:
        if not _ready:
            init()
            _ready = True


class Handler(BaseHTTPRequestHandler):
    def send(self, code, data, ctype="application/json", cache="no-store"):
        if ctype == "application/json":
            data = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.end_headers()
        self.wfile.write(data)

    def role(self, con):
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        row = con.execute("SELECT role FROM sessions WHERE token=? AND expires>?", (token, time.time())).fetchone()
        return row["role"] if row else None

    def require(self, con, *roles):
        if self.role(con) not in roles:
            raise Bad("Please log in", 401)

    def do_GET(self):
        path, query = self.target()
        try:
            ready()
            if path.startswith("/api/"):
                with db() as con:
                    if path == "/api/menu":
                        return self.send(200, menu(con))
                    if path == "/api/reviews":
                        item = int(number(query.get("item", ["0"])[0]))
                        rows = con.execute("SELECT id,name,stars,body,created FROM reviews WHERE item_id=? "
                                           "ORDER BY id DESC LIMIT 50", (item,))
                        return self.send(200, [dict(r) for r in rows])
                    if path == "/api/allreviews":
                        self.require(con, "admin")
                        rows = con.execute("SELECT r.*, i.name AS food FROM reviews r JOIN items i ON i.id=r.item_id "
                                           "ORDER BY r.id DESC LIMIT 200")
                        return self.send(200, [dict(r) for r in rows])
                    if path == "/api/order":
                        token = query.get("token", [""])[0]
                        row = con.execute("SELECT * FROM orders WHERE token=?", (token,)).fetchone()
                        if not row:
                            raise Bad("Order not found", 404)
                        return self.send(200, order_json(row))
                    if path == "/api/orders":
                        self.require(con, "chef", "admin")
                        rows = con.execute("""SELECT * FROM orders WHERE status NOT IN ('done','cancelled')
                                              OR created>? ORDER BY id DESC LIMIT 200""",
                                           (time.time() - 86400,))
                        return self.send(200, [order_json(r) for r in rows])
                raise Bad("Not found", 404)
            pages = {"/": "index.html", "/chef": "chef.html", "/admin": "admin.html"}
            types = {".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript",
                     ".jpg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp"}
            if path == "/splash.gif":  # the admin's GIF, or the built-in one
                with db() as con:
                    custom = kv_get(con, "settings").get("splash", "")
                    row = custom and con.execute("SELECT data FROM files WHERE name=?", (Path(custom).name,)).fetchone()
                    data = bytes(row["data"]) if row else (STATIC / "intro.gif").read_bytes()
                kind = types[Path(custom).suffix] if row else "image/gif"
                return self.send(200, data, kind)
            if path.startswith("/uploads/"):
                name = Path(path).name
                with db() as con:
                    row = con.execute("SELECT data FROM files WHERE name=?", (name,)).fetchone()
                if not row or Path(name).suffix not in types:
                    raise Bad("Not found", 404)
                return self.send(200, bytes(row["data"]), types[Path(name).suffix], "max-age=86400")
            file = STATIC / Path(pages.get(path, path)).name  # name only: blocks ../ tricks
            if not file.is_file() or file.suffix not in types:
                raise Bad("Not found", 404)
            return self.send(200, file.read_bytes(), types[file.suffix], "no-cache")
        except Bad as e:
            self.send(e.code, {"error": str(e)})
        except Exception as error:
            self.send(500, problem(error))

    def target(self):
        """The page asked for. Vercel passes it in ?__path= because of the rewrite."""
        url = urlparse(self.path)
        query = parse_qs(url.query)
        return query.get("__path", [url.path])[0], query

    def do_POST(self):
        path, _ = self.target()
        try:
            ready()
            length = int(self.headers.get("Content-Length", 0))
            if not 0 <= length <= 9_000_000:
                raise Bad("Request too large", 413)
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise Bad("Invalid request")
            with LOCK, db() as con:
                result = self.route(con, path, body)
            self.send(200, result)
        except Bad as e:
            self.send(e.code, {"error": str(e)})
        except (ValueError, KeyError, TypeError, AttributeError):
            self.send(400, {"error": "Invalid request"})
        except Exception as error:
            self.send(500, problem(error))

    def route(self, con, path, body):
        ok = {"ok": True}
        if path == "/api/order":
            return place_order(con, body)
        if path == "/api/review":
            return add_review(con, body)
        if path == "/api/login":
            role = body.get("role")
            stored = kv_get(con, "passwords").get(role)
            ip = self.headers.get("x-real-ip") if ONLINE else self.client_address[0]
            con.execute("DELETE FROM fails WHERE at<?", (time.time() - 900,))
            if con.execute("SELECT COUNT(*) AS n FROM fails WHERE ip=?", (ip,)).fetchone()["n"] >= 10:
                raise Bad("Too many tries. Wait 15 minutes.", 429)
            if not stored or not check_pw(str(body.get("password", "")), stored):
                con.execute("INSERT INTO fails(ip,at) VALUES(?,?)", (ip, time.time()))
                con.commit() if hasattr(con, "commit") else con.con.commit()
                time.sleep(1)
                raise Bad("Wrong password", 401)
            token = secrets.token_urlsafe(24)
            con.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
            con.execute("INSERT INTO sessions VALUES(?,?,?)", (token, role, time.time() + 7 * 86400))
            return {"token": token}
        if path == "/api/order/update":
            self.require(con, "chef", "admin")
            oid = int(body["id"])
            action = body.get("action")
            if action == "cook":
                minutes = int(number(body.get("minutes"), 1, 600))
                con.execute("""UPDATE orders SET status='cooking', minutes=?, ready_at=?
                               WHERE id=? AND status IN ('new','cooking')""",
                            (minutes, time.time() + minutes * 60, oid))
            elif action in ("ready", "done", "cancelled"):
                con.execute("UPDATE orders SET status=? WHERE id=?", (action, oid))
            elif action == "paid":
                self.require(con, "admin")
                con.execute("UPDATE orders SET paid=1 WHERE id=?", (oid,))
            else:
                raise Bad("Unknown action")
            return ok

        self.require(con, "admin")
        if path == "/api/settings":
            save_settings(con, body)
        elif path == "/api/category":
            name, icon = text(body.get("name"), 40), save_image(con, body["image"]) if body.get("image") else text(body.get("icon"), 80)
            if not name:
                raise Bad("Category needs a name")
            sort = int(number(body.get("sort", 99), -1000, 1000))
            if body.get("id"):
                con.execute("UPDATE categories SET name=?,icon=?,sort=? WHERE id=?", (name, icon, sort, body["id"]))
            else:
                con.execute("INSERT INTO categories(name,icon,sort) VALUES(?,?,?)", (name, icon, sort))
        elif path == "/api/category/delete":
            con.execute("DELETE FROM categories WHERE id=?", (body["id"],))
        elif path == "/api/item":
            name = text(body.get("name"), 80)
            if not name:
                raise Bad("Food needs a name")
            values = (body.get("category_id"), name, number(body.get("price")), text(body.get("description"), 300),
                      save_image(con, body.get("image")), int(bool(body.get("popular"))), int(bool(body.get("available"))))
            if body.get("id"):
                con.execute("""UPDATE items SET category_id=?,name=?,price=?,description=?,image=?,popular=?,
                               available=? WHERE id=?""", values + (body["id"],))
            else:
                con.execute("""INSERT INTO items(category_id,name,price,description,image,popular,available)
                               VALUES(?,?,?,?,?,?,?)""", values)
        elif path == "/api/item/delete":
            con.execute("DELETE FROM items WHERE id=?", (body["id"],))
        elif path == "/api/review/delete":
            con.execute("DELETE FROM reviews WHERE id=?", (body["id"],))
        elif path == "/api/password":
            role, new = body.get("role"), str(body.get("password", ""))
            if role not in ("admin", "chef") or len(new) < 6:
                raise Bad("Password needs at least 6 characters")
            passwords = kv_get(con, "passwords")
            passwords[role] = hash_pw(new)
            kv_set(con, "passwords", passwords)
            con.execute("DELETE FROM sessions WHERE role=?", (role,))
        else:
            raise Bad("Not found", 404)
        return ok


if __name__ == "__main__":
    ready()
    port = int(os.environ.get("PORT", 8000))
    print(f"Customer: http://localhost:{port}/\nChef:     http://localhost:{port}/chef\nAdmin:    http://localhost:{port}/admin")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
