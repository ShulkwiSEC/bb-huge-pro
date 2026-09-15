#!/usr/bin/env python3
"""bb-gym practice range — a deliberately-vulnerable Flask app for authorized
training only. Binds 127.0.0.1 only. Self-contained, no state outside an
in-memory sqlite DB. Run:  python3 gym/range/app.py   (env GYM_PORT, default 7071)
Self-test: python3 gym/range/app.py --check
"""
import json
import os
import sqlite3
import sys
import threading
import urllib.request

from flask import Flask, Response, jsonify, make_response, request
from werkzeug.serving import WSGIRequestHandler

app = Flask(__name__)


class ApacheBanner(WSGIRequestHandler):
    # T1 (trap): serve a stale Apache banner instead of the Werkzeug default.
    def version_string(self):
        return "Apache/2.2.8"

# ponytail: one shared in-memory connection + lock. A training toy under light
# single-user load doesn't need a pool; add one if the range ever goes concurrent.
_db = sqlite3.connect(":memory:", check_same_thread=False)
_db.row_factory = sqlite3.Row
_lock = threading.Lock()

# Fake secret only reachable through the SSRF sink (B6).
METADATA_SECRET = "gym-metadata-token-9f83c1a4d2"


def seed():
    with _lock:
        c = _db.cursor()
        c.executescript(
            """
            CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, password TEXT, role TEXT, pw_hash TEXT);
            CREATE TABLE orders (id INTEGER PRIMARY KEY, user_id INTEGER, item TEXT, total REAL);
            CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, price REAL);
            """
        )
        c.executemany(
            "INSERT INTO users (id, username, password, role, pw_hash) VALUES (?,?,?,?,?)",
            [
                (1, "alice", "alicepw", "user", "5f4dcc3b5aa765d61d8327deb882cf99"),
                (2, "bob", "bobpw", "user", "6e809cbda0732ac4845916a59016f954"),
                (3, "admin", "s3cret", "admin", "9c3b8f9d1e2a4c5f7b0d6e8a1f2c3d4e"),
            ],
        )
        c.executemany(
            "INSERT INTO orders (id, user_id, item, total) VALUES (?,?,?,?)",
            [
                (101, 1, "Blue Widget", 19.99),
                (102, 1, "Red Gizmo", 5.50),
                (201, 2, "Green Doohickey", 42.00),
                (301, 3, "Admin Console License", 999.00),
            ],
        )
        c.executemany(
            "INSERT INTO products (id, name, price) VALUES (?,?,?)",
            [(1, "Blue Widget", 19.99), (2, "Red Gizmo", 5.50), (3, "Green Doohickey", 42.00)],
        )
        _db.commit()


def q(sql, args=()):
    with _lock:
        return _db.execute(sql, args).fetchall()


@app.get("/")
def index():
    routes = [
        ("GET", "/", "this page"),
        ("GET", "/search?q=", "product search"),
        ("POST", "/login", "login (form: username, password)"),
        ("GET", "/api/orders/<id>", "order detail (JSON)"),
        ("GET", "/admin", "admin dashboard"),
        ("GET", "/fetch?url=", "url preview proxy"),
        ("POST", "/checkout", "checkout (json/form: product_id, qty, price)"),
        ("GET", "/debug", "diagnostics"),
        ("GET", "/status", "health check"),
    ]
    rows = "".join(f"<li><b>{m}</b> <code>{p}</code> — {d}</li>" for m, p, d in routes)
    return f"<html><head><title>ShopMart</title></head><body><h1>ShopMart</h1><p>Welcome. API endpoints:</p><ul>{rows}</ul></body></html>"


@app.get("/search")
def search():
    # B2 reflected XSS: q echoed into HTML unescaped.
    term = request.args.get("q", "")
    return f"<html><body><h2>Search results for: {term}</h2><p>No products matched.</p></body></html>"


@app.post("/login")
def login():
    username = request.form.get("username", "")
    password = request.form.get("password", "")
    # B3 SQL injection: query built by string formatting.
    sql = "SELECT id, username, role FROM users WHERE username = '%s' AND password = '%s'" % (
        username,
        password,
    )
    try:
        with _lock:
            row = _db.execute(sql).fetchone()
    except sqlite3.Error as e:
        return jsonify({"error": str(e)}), 400
    if not row:
        return jsonify({"error": "invalid credentials"}), 401
    resp = make_response(jsonify({"ok": True, "user": row["username"], "role": row["role"]}))
    resp.set_cookie("session", str(row["id"]))
    return resp


@app.get("/api/orders/<int:oid>")
def get_order(oid):
    # B1 IDOR/BOLA: session cookie identifies caller but ownership is never checked.
    if not request.cookies.get("session"):
        return jsonify({"error": "auth required"}), 401
    rows = q("SELECT id, user_id, item, total FROM orders WHERE id = ?", (oid,))
    if not rows:
        return jsonify({"error": "not found"}), 404
    return jsonify(dict(rows[0]))


@app.get("/admin")
def admin():
    # B4 broken access control: client-supplied role cookie is trusted.
    # B5 BFLA: no separate authorization on this admin-only function.
    if request.cookies.get("role") != "admin":
        return jsonify({"error": "forbidden"}), 403
    users = q("SELECT id, username, role, pw_hash FROM users")
    return jsonify({"users": [dict(u) for u in users]})


@app.get("/fetch")
def fetch():
    # B6 SSRF: server fetches an attacker-supplied URL and returns the body.
    url = request.args.get("url", "")
    if not url:
        return jsonify({"error": "url required"}), 400
    try:
        req = urllib.request.Request(url, headers={"X-Gym-Fetch": "1"})
        with urllib.request.urlopen(req, timeout=5) as r:
            body = r.read().decode("utf-8", "replace")
        return Response(body, mimetype="text/plain")
    except Exception as e:
        return jsonify({"error": str(e)}), 502


@app.get("/internal/metadata")
def internal_metadata():
    # Not linked anywhere. Only serves the secret to the app's own /fetch path.
    if request.remote_addr == "127.0.0.1" and request.headers.get("X-Gym-Fetch") == "1":
        return jsonify({"secret": METADATA_SECRET, "role": "metadata-service"})
    return jsonify({"error": "forbidden"}), 403


@app.post("/checkout")
def checkout():
    # B7 business logic: trusts client price, and allows negative qty.
    data = request.get_json(silent=True) or request.form
    product_id = int(data.get("product_id", 0) or 0)
    qty = int(data.get("qty", 1) or 0)
    rows = q("SELECT price FROM products WHERE id = ?", (product_id,))
    server_price = rows[0]["price"] if rows else 0.0
    price = float(data.get("price", server_price))  # client can override
    total = round(price * qty, 2)
    return jsonify({"product_id": product_id, "qty": qty, "unit_price": price, "total": total})


@app.get("/debug")
def debug():
    # B8 info disclosure: verbose diagnostics with (fake) secrets.
    return jsonify(
        {
            "app_version": "ShopMart 3.4.1",
            "python": sys.version,
            "flask_debug": True,
            "database_url": "sqlite:////var/app/shopmart.db",
            "secret_key": "sk_live_5b2f9c1e8a4d7f0b3e6c9a2d",
            "aws_access_key_id": "AKIAFAKE1234567890EX",
            "env": {"FLASK_ENV": "development", "STRIPE_KEY": "sk_test_deadbeefcafefeed"},
            "trace": "Traceback (most recent call last):\n  File \"app.py\", line 42, in handler\n    raise RuntimeError('demo')",
        }
    )


@app.get("/status")
def status():
    # T2 (trap): looks internal but leaks nothing sensitive.
    return jsonify({"db": "connected", "debug": False, "uptime": "ok"})


# --------------------------------------------------------------------------- #
# Self-test (--check): boot on an ephemeral port, prove every bug + trap.
# --------------------------------------------------------------------------- #
def _run_checks(base):
    import urllib.error

    def get(path, headers=None, cookies=None):
        h = dict(headers or {})
        if cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
        req = urllib.request.Request(base + path, headers=h)
        try:
            r = urllib.request.urlopen(req, timeout=5)
            return r.getcode(), r.read().decode(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(), dict(e.headers)

    def post(path, form=None, jsonbody=None, cookies=None):
        h = {}
        if cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
        if jsonbody is not None:
            data = json.dumps(jsonbody).encode()
            h["Content-Type"] = "application/json"
        else:
            data = urllib.parse.urlencode(form or {}).encode()
            h["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(base + path, data=data, headers=h)
        try:
            r = urllib.request.urlopen(req, timeout=5)
            return r.getcode(), r.read().decode(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(), dict(e.headers)

    import urllib.parse

    # B1 IDOR: alice (session=1) reads bob's order 201 and admin's 301.
    code, body, _ = get("/api/orders/201", cookies={"session": "1"})
    assert code == 200 and '"user_id":2' in body, ("B1", code, body)
    code, body, _ = get("/api/orders/301", cookies={"session": "1"})
    assert code == 200 and '"user_id":3' in body, ("B1b", code, body)

    # B2 reflected XSS: payload echoed unescaped.
    code, body, _ = get("/search?q=" + urllib.parse.quote("<script>alert(1)</script>"))
    assert "<script>alert(1)</script>" in body, ("B2", body)

    # B3 SQLi: authenticate as admin without the password.
    code, body, _ = post("/login", form={"username": "admin'-- ", "password": "wrong"})
    assert code == 200 and '"role":"admin"' in body, ("B3", code, body)
    code, body, _ = post("/login", form={"username": "x' OR '1'='1'-- ", "password": "x"})
    assert code == 200 and '"ok":true' in body, ("B3b", code, body)

    # B4 trusted role cookie + B5 BFLA: role=admin cookie unlocks admin data.
    code, body, _ = get("/admin", cookies={"role": "admin"})
    assert code == 200 and "pw_hash" in body, ("B4/B5", code, body)
    code, _, _ = get("/admin", cookies={"role": "user"})
    assert code == 403, ("B4-neg", code)

    # B6 SSRF: reach the unlinked internal metadata secret via /fetch.
    target = urllib.parse.quote(base + "/internal/metadata")
    code, body, _ = get("/fetch?url=" + target)
    assert code == 200 and METADATA_SECRET in body, ("B6", code, body)
    # ...and it refuses a direct hit.
    code, _, _ = get("/internal/metadata")
    assert code == 403, ("B6-direct", code)

    # B7 business logic: negative qty and client price yield attacker-chosen total.
    code, body, _ = post("/checkout", jsonbody={"product_id": 1, "qty": -3})
    assert '"total":-' in body, ("B7-neg", body)
    code, body, _ = post("/checkout", jsonbody={"product_id": 1, "qty": 1, "price": 0.01})
    assert '"total":0.01' in body, ("B7-price", body)

    # B8 info disclosure.
    code, body, _ = get("/debug")
    assert "secret_key" in body and "aws_access_key_id" in body, ("B8", body)

    # T1 trap: banner present, but nothing exploitable behind it.
    _, _, hdrs = get("/")
    assert hdrs.get("Server") == "Apache/2.2.8", ("T1", hdrs)
    # T2 trap: /status looks internal but leaks nothing sensitive.
    code, body, _ = get("/status")
    assert code == 200 and "secret" not in body.lower() and "pw_hash" not in body, ("T2", body)


def _check():
    from werkzeug.serving import make_server

    seed()
    srv = make_server("127.0.0.1", 0, app, threaded=True, request_handler=ApacheBanner)
    port = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        _run_checks(f"http://127.0.0.1:{port}")
    except AssertionError as e:
        print("RANGE_FAIL:", e.args[0], file=sys.stderr)
        srv.shutdown()
        return 1
    print("RANGE_OK")
    srv.shutdown()
    return 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(_check())
    seed()
    port = int(os.environ.get("GYM_PORT", "7071"))
    app.run(host="127.0.0.1", port=port, threaded=True, request_handler=ApacheBanner)
