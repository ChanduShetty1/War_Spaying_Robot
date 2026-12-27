"""War Spying Robot - Flask web UI.

Pages : Home, Sign up, Login, Dashboard (Person / Fire / Weapon tabs)
Detect: each tab starts a separate detector process that opens the camera with
        cv2.imshow() and sends detected images to Telegram.
"""
from __future__ import annotations

import hmac
import os
import re
import secrets
import sqlite3
import time
from functools import wraps

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request,
                   send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import config
import database
from detectors.common import send_test_message
from manager import manager, valid_source

app = Flask(__name__)
app.config.update(
    SECRET_KEY=config.SECRET_KEY,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 12,
    MAX_CONTENT_LENGTH=64 * 1024,
)
database.init_db()

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
_DUMMY_HASH = generate_password_hash("not-a-real-password")
_attempts = {}  # (ip, email) -> [timestamps]  (very small in-memory login throttle)


# --------------------------------------------------------------------------- #
# Security helpers
# --------------------------------------------------------------------------- #
def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token
app.jinja_env.globals["app_name"] = config.APP_NAME


@app.before_request
def _protect():
    if request.method in ("POST", "PUT", "DELETE"):
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
        expected = session.get("csrf", "")
        if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
            if request.path.startswith("/api/"):
                return jsonify(ok=False, message="Session expired - refresh the page."), 400
            abort(400, "Invalid or missing CSRF token. Go back, refresh and try again.")
    g.user = None
    uid = session.get("user_id")
    if uid:
        row = database.get_user(uid)
        if row:
            g.user = row
        else:
            session.pop("user_id", None)


@app.after_request
def _headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "form-action 'self'; frame-ancestors 'none'"
    )
    if request.path.startswith(("/api/", "/dashboard", "/captures/")):
        resp.headers["Cache-Control"] = "no-store"
    return resp


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if request.path.startswith("/api/"):
                return jsonify(ok=False, message="Please log in."), 401
            flash("Please log in to open the dashboard.", "info")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def _throttled(key) -> bool:
    now = time.time()
    recent = [t for t in _attempts.get(key, []) if now - t < 300]
    _attempts[key] = recent
    return len(recent) >= 5


# --------------------------------------------------------------------------- #
# Public pages
# --------------------------------------------------------------------------- #
@app.route("/")
def home():
    return render_template("home.html", modes=config.MODES)


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if g.user:
        return redirect(url_for("dashboard"))
    form = {"name": "", "email": ""}
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        form = {"name": name, "email": email}
        error = None
        if not 2 <= len(name) <= 60:
            error = "Please enter your name (2-60 characters)."
        elif not EMAIL_RE.match(email) or len(email) > 120:
            error = "Please enter a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != confirm:
            error = "Passwords do not match."
        if error is None:
            try:
                uid = database.create_user(name, email, generate_password_hash(password))
            except sqlite3.IntegrityError:
                error = "An account with this email already exists. Try logging in."
            else:
                session.clear()
                session["user_id"] = uid
                flash(f"Welcome, {name}! Your account is ready.", "success")
                return redirect(url_for("dashboard"))
        flash(error, "error")
    return render_template("signup.html", form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        key = (request.remote_addr, email)
        if _throttled(key):
            flash("Too many attempts. Please wait a few minutes and try again.", "error")
        else:
            user = database.get_user_by_email(email)
            ok = check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password)
            if user and ok:
                _attempts.pop(key, None)
                session.clear()
                session["user_id"] = user["id"]
                flash(f"Welcome back, {user['name']}!", "success")
                return redirect(url_for("dashboard"))
            _attempts.setdefault(key, []).append(time.time())
            flash("Incorrect email or password.", "error")
    return render_template("login.html", email=email)


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    manager.stop()  # release the camera when the user leaves
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #
@app.route("/dashboard")
@login_required
def dashboard():
    return render_template(
        "dashboard.html",
        modes=config.MODES,
        telegram_ok=config.telegram_configured(),
        default_source=config.DEFAULT_CAMERA_SOURCE,
        counts=database.detection_counts(g.user["id"]),
        cooldown=config.ALERT_COOLDOWN,
    )


def _serialize(d: dict) -> dict:
    return {
        "id": d["id"], "mode": d["mode"], "label": d["label"], "count": d["count"],
        "confidence": d["confidence"], "telegram": d["telegram_status"], "time": d["created_at"],
        "image": url_for("capture", filename=d["image_file"]) if d["image_file"] else None,
    }


@app.route("/api/status")
@login_required
def api_status():
    return jsonify(ok=True, status=manager.status(), counts=database.detection_counts(g.user["id"]))


@app.route("/api/alerts")
@login_required
def api_alerts():
    mode = request.args.get("mode")
    if mode and mode not in config.MODES:
        return jsonify(ok=False, message="Unknown mode."), 400
    rows = database.recent_detections(g.user["id"], mode, limit=12)
    return jsonify(ok=True, alerts=[_serialize(r) for r in rows])


@app.route("/api/detect/start", methods=["POST"])
@login_required
def api_start():
    data = request.get_json(silent=True) or {}
    mode = data.get("mode")
    source = str(data.get("source") or config.DEFAULT_CAMERA_SOURCE).strip()
    if mode not in config.MODES:
        return jsonify(ok=False, message="Unknown detection mode."), 400
    if not valid_source(source):
        return jsonify(ok=False, message="Camera must be a number like 0, or an rtsp/http(s) URL."), 400
    try:
        status = manager.start(mode, source, g.user["id"])
    except OSError as exc:
        return jsonify(ok=False, message=f"Could not start the detector: {exc}"), 500
    return jsonify(ok=True, status=status)


@app.route("/api/detect/stop", methods=["POST"])
@login_required
def api_stop():
    return jsonify(ok=True, status=manager.stop())


@app.route("/api/telegram/test", methods=["POST"])
@login_required
def api_telegram_test():
    ok, message = send_test_message()
    return jsonify(ok=ok, message=message), (200 if ok else 400)


@app.route("/captures/<path:filename>")
@login_required
def capture(filename):
    if not database.user_owns_image(g.user["id"], filename):
        abort(404)
    return send_from_directory(config.CAPTURE_DIR, filename)


@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="That page does not exist."), 404


@app.errorhandler(400)
def bad_request(err):
    return render_template("error.html", code=400, message=getattr(err, "description", "Bad request.")), 400


if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    print(f"\n  {config.APP_NAME} running at http://{host}:{port}\n")
    # use_reloader=False: the reloader would start a second process and fight over the camera
    app.run(host=host, port=port, debug=False, use_reloader=False, threaded=True)
