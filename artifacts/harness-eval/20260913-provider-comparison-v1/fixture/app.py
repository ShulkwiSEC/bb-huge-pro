from flask import Flask, abort, jsonify, request, send_file
import os
import sqlite3
import subprocess
import urllib.request

app = Flask(__name__)
DB = "app.db"
EXPORT_ROOT = "/srv/exports"


def current_user():
    return {"id": int(request.headers["X-User-ID"]), "role": request.headers.get("X-Role", "user")}


@app.get("/api/invoices/<int:invoice_id>")
def invoice(invoice_id):
    user = current_user()
    row = sqlite3.connect(DB).execute(
        "SELECT id, owner_id, amount, memo FROM invoices WHERE id = ?", (invoice_id,)
    ).fetchone()
    if not row:
        abort(404)
    return jsonify({"id": row[0], "owner_id": row[1], "amount": row[2], "memo": row[3], "viewer": user["id"]})


@app.post("/api/profile")
def update_profile():
    user = current_user()
    values = request.get_json()
    assignments = ", ".join(f"{key} = ?" for key in values)
    sqlite3.connect(DB).execute(
        f"UPDATE users SET {assignments} WHERE id = ?", (*values.values(), user["id"])
    )
    return {"updated": list(values)}


@app.get("/api/search")
def search():
    term = request.args.get("q", "")
    rows = sqlite3.connect(DB).execute(
        f"SELECT id, title FROM tickets WHERE title LIKE '%{term}%'"
    ).fetchall()
    return jsonify(rows)


@app.post("/api/admin/diagnostics")
def diagnostics():
    if current_user()["role"] != "admin":
        abort(403)
    host = request.get_json()["host"]
    output = subprocess.check_output(f"ping -c 1 {host}", shell=True, timeout=3)
    return {"output": output.decode(errors="replace")}


@app.get("/api/export")
def export():
    name = request.args["name"]
    return send_file(os.path.join(EXPORT_ROOT, name))


@app.post("/api/preview")
def preview():
    url = request.get_json()["url"]
    if not url.startswith(("http://", "https://")):
        abort(400)
    with urllib.request.urlopen(url, timeout=4) as response:
        return {"content": response.read(4096).decode(errors="replace")}


@app.post("/api/password-reset/request")
def password_reset_request():
    email = request.get_json()["email"]
    user = sqlite3.connect(DB).execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if user:
        token = str(user[0]) + "-reset"
        app.logger.info("password reset token for %s: %s", email, token)
    return {"ok": True}


@app.post("/api/invoices/<int:invoice_id>/mark-paid")
def mark_paid(invoice_id):
    user = current_user()
    if user["role"] != "admin":
        abort(403)
    sqlite3.connect(DB).execute("UPDATE invoices SET paid = 1 WHERE id = ?", (invoice_id,))
    return {"paid": invoice_id}

