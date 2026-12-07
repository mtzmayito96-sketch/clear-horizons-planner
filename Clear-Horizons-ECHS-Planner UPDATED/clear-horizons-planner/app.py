"""Clear Horizons Early College High School: assignment planner + time boxer.

Flow (matches the logic flowchart):
  1. Login / register
  2. Dashboard (weekly calendar)
  3. Create / edit assignments
  4. Secure storage (hashed passwords, per-user data in SQLite)
  5. Crunch-week check (more than 1 item due in a week)
  6. Dashboard refresh
Plus a daily time boxer with a focus timer.
"""
import os
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

try:
    from zoneinfo import ZoneInfo
    APP_TZ = ZoneInfo(os.environ.get("APP_TZ", "America/Chicago"))
except Exception:  # pragma: no cover - tz database missing
    APP_TZ = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE_DIR, "instance", "planner.db"))

KINDS = ["Exam", "Project", "Essay", "Quiz", "Homework", "Other"]
GRID_START_MIN = 6 * 60      # time boxer grid starts at 6:00 AM
GRID_END_MIN = 24 * 60       # ...and ends at midnight
HOUR_PX = 48

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY") or "dev-only-secret-change-me",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")),
    PERMANENT_SESSION_LIFETIME=timedelta(days=14),
    MAX_CONTENT_LENGTH=64 * 1024,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    class_name TEXT NOT NULL,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    due_date TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_assign_user_due ON assignments(user_id, due_date);
CREATE TABLE IF NOT EXISTS blocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day TEXT NOT NULL,
    start_min INTEGER NOT NULL,
    end_min INTEGER NOT NULL,
    label TEXT NOT NULL,
    class_name TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_blocks_user_day ON blocks(user_id, day);
"""


# ---------------------------------------------------------------- database
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()


init_db()


# ----------------------------------------------------------------- helpers
def today():
    return (datetime.now(APP_TZ) if APP_TZ else datetime.utcnow()).date()


def parse_date(value, default=None):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


def monday(d):
    return d - timedelta(days=d.weekday())


def parse_clock(value):
    """'HH:MM' -> minutes since midnight, or None."""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", (value or "").strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


@app.template_filter("clock")
def clock_filter(minutes):
    h, m = divmod(int(minutes), 60)
    h %= 24
    suffix = "AM" if h < 12 else "PM"
    return f"{(h % 12) or 12}:{m:02d} {suffix}"


@app.template_filter("pretty_date")
def pretty_date(value):
    d = value if isinstance(value, date) else date.fromisoformat(value)
    return f"{d.strftime('%a %b')} {d.day}"


def safe_back(default):
    back = request.form.get("back", "")
    if back.startswith("/") and not back.startswith("//"):
        return back
    return default


def week_count(user_id, week_start):
    row = get_db().execute(
        "SELECT COUNT(*) AS n FROM assignments WHERE user_id = ? AND due_date BETWEEN ? AND ?",
        (user_id, week_start.isoformat(), (week_start + timedelta(days=6)).isoformat()),
    ).fetchone()
    return row["n"]


# -------------------------------------------------------- auth + security
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token
app.jinja_env.globals["SCHOOL"] = "Clear Horizons Early College High School"


@app.before_request
def load_user_and_protect():
    g.user = None
    uid = session.get("uid")
    if uid:
        g.user = get_db().execute("SELECT id, username FROM users WHERE id = ?", (uid,)).fetchone()
        if g.user is None:
            session.clear()
    if request.method == "POST":
        sent = request.form.get("csrf_token", "").encode()
        expected = session.get("csrf", "").encode()
        if not sent or not expected or not secrets.compare_digest(sent, expected):
            abort(400, "Your session expired. Go back, refresh the page and try again.")


@app.after_request
def security_headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "frame-ancestors 'none'"
    )
    return resp


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.route("/")
def index():
    return redirect(url_for("dashboard" if g.user else "login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,30}", username):
            flash("Username must be 3-30 characters: letters, numbers, . _ -", "error")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
        elif password != request.form.get("confirm", ""):
            flash("Passwords don't match.", "error")
        else:
            db = get_db()
            try:
                cur = db.execute(
                    "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                    (username, generate_password_hash(password)),
                )
                db.commit()
            except sqlite3.IntegrityError:
                flash("That username is taken. Try another.", "error")
            else:
                session.clear()
                session["uid"] = cur.lastrowid
                session.permanent = True
                flash(f"Welcome, {username}! Add your first assignment below.", "success")
                return redirect(url_for("dashboard"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["uid"] = user["id"]
            session.permanent = True
            return redirect(url_for("dashboard"))
        flash("Wrong username or password.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You're logged out. See you next time!", "success")
    return redirect(url_for("login"))


# -------------------------------------------------------------- dashboard
@app.route("/dashboard")
@login_required
def dashboard():
    t = today()
    week = monday(parse_date(request.args.get("w"), t))
    db = get_db()

    rows = db.execute(
        "SELECT * FROM assignments WHERE user_id = ? AND due_date BETWEEN ? AND ? "
        "ORDER BY due_date, class_name, title",
        (g.user["id"], week.isoformat(), (week + timedelta(days=6)).isoformat()),
    ).fetchall()
    by_day = {}
    for r in rows:
        by_day.setdefault(r["due_date"], []).append(r)
    days = [{"date": week + timedelta(days=i), "items": by_day.get((week + timedelta(days=i)).isoformat(), [])}
            for i in range(7)]

    # Look-ahead strip: next 8 weeks starting from this real week.
    start = monday(t)
    end = start + timedelta(weeks=8) - timedelta(days=1)
    ahead_rows = db.execute(
        "SELECT due_date FROM assignments WHERE user_id = ? AND due_date BETWEEN ? AND ?",
        (g.user["id"], start.isoformat(), end.isoformat()),
    ).fetchall()
    counts = {}
    for r in ahead_rows:
        k = monday(date.fromisoformat(r["due_date"]))
        counts[k] = counts.get(k, 0) + 1
    ahead = [{"start": start + timedelta(weeks=i), "count": counts.get(start + timedelta(weeks=i), 0)}
             for i in range(8)]

    return render_template(
        "dashboard.html",
        week=week, days=days, today=t, total=len(rows), crunch=len(rows) > 1,
        prev_week=week - timedelta(weeks=1), next_week=week + timedelta(weeks=1),
        ahead=ahead, kinds=KINDS, default_due=min(max(t, week), week + timedelta(days=6)),
    )


def read_assignment_form():
    class_name = request.form.get("class_name", "").strip()
    title = request.form.get("title", "").strip()
    kind = request.form.get("kind", "")
    due = parse_date(request.form.get("due_date"))
    if not class_name or not title or len(class_name) > 60 or len(title) > 120:
        flash("Enter a class (max 60 chars) and a title (max 120 chars).", "error")
    elif kind not in KINDS:
        flash("Pick an assignment type.", "error")
    elif due is None:
        flash("Pick a valid due date.", "error")
    else:
        return class_name, title, kind, due
    return None


def crunch_flash(user_id, due):
    ws = monday(due)
    n = week_count(user_id, ws)
    if n > 1:
        flash(f"Crunch week! You now have {n} things due the week of {pretty_date(ws)}. "
              "Consider time boxing early.", "warning")
    else:
        flash("Saved. That week looks manageable.", "success")


@app.route("/assignments", methods=["POST"])
@login_required
def add_assignment():
    data = read_assignment_form()
    if data is None:
        return redirect(safe_back(url_for("dashboard")))
    class_name, title, kind, due = data
    db = get_db()
    db.execute(
        "INSERT INTO assignments (user_id, class_name, title, kind, due_date) VALUES (?, ?, ?, ?, ?)",
        (g.user["id"], class_name, title, kind, due.isoformat()),
    )
    db.commit()
    crunch_flash(g.user["id"], due)
    return redirect(url_for("dashboard", w=monday(due).isoformat()))


def owned_assignment(aid):
    row = get_db().execute(
        "SELECT * FROM assignments WHERE id = ? AND user_id = ?", (aid, g.user["id"])
    ).fetchone()
    if row is None:
        abort(404)
    return row


@app.route("/assignments/<int:aid>/edit", methods=["GET", "POST"])
@login_required
def edit_assignment(aid):
    a = owned_assignment(aid)
    if request.method == "POST":
        data = read_assignment_form()
        if data is not None:
            class_name, title, kind, due = data
            db = get_db()
            db.execute(
                "UPDATE assignments SET class_name=?, title=?, kind=?, due_date=? WHERE id=? AND user_id=?",
                (class_name, title, kind, due.isoformat(), aid, g.user["id"]),
            )
            db.commit()
            crunch_flash(g.user["id"], due)
            return redirect(url_for("dashboard", w=monday(due).isoformat()))
    return render_template("edit.html", a=a, kinds=KINDS)


@app.route("/assignments/<int:aid>/toggle", methods=["POST"])
@login_required
def toggle_assignment(aid):
    a = owned_assignment(aid)
    db = get_db()
    db.execute("UPDATE assignments SET done = ? WHERE id = ? AND user_id = ?",
               (0 if a["done"] else 1, aid, g.user["id"]))
    db.commit()
    return redirect(safe_back(url_for("dashboard")))


@app.route("/assignments/<int:aid>/delete", methods=["POST"])
@login_required
def delete_assignment(aid):
    owned_assignment(aid)
    db = get_db()
    db.execute("DELETE FROM assignments WHERE id = ? AND user_id = ?", (aid, g.user["id"]))
    db.commit()
    flash("Assignment deleted.", "success")
    return redirect(safe_back(url_for("dashboard")))


# --------------------------------------------------------------- time boxer
@app.route("/timebox")
@login_required
def timebox():
    t = today()
    day = parse_date(request.args.get("day"), t)
    db = get_db()
    blocks = []
    for b in db.execute("SELECT * FROM blocks WHERE user_id = ? AND day = ? ORDER BY start_min",
                        (g.user["id"], day.isoformat())).fetchall():
        blocks.append({
            **dict(b),
            "top": (b["start_min"] - GRID_START_MIN) / 60 * HOUR_PX,
            "height": max((b["end_min"] - b["start_min"]) / 60 * HOUR_PX, 22),
            "minutes": b["end_min"] - b["start_min"],
        })
    due = db.execute(
        "SELECT * FROM assignments WHERE user_id = ? AND due_date = ? ORDER BY class_name, title",
        (g.user["id"], day.isoformat()),
    ).fetchall()
    # Things coming up in the next 7 days (to plan ahead).
    soon = db.execute(
        "SELECT * FROM assignments WHERE user_id = ? AND done = 0 AND due_date > ? AND due_date <= ? "
        "ORDER BY due_date LIMIT 8",
        (g.user["id"], day.isoformat(), (day + timedelta(days=7)).isoformat()),
    ).fetchall()
    hours = list(range(GRID_START_MIN // 60, GRID_END_MIN // 60))
    return render_template(
        "timebox.html", day=day, today=t, blocks=blocks, due=due, soon=soon, hours=hours,
        hour_px=HOUR_PX, grid_height=len(hours) * HOUR_PX,
        prev_day=day - timedelta(days=1), next_day=day + timedelta(days=1),
        crunch_week=week_count(g.user["id"], monday(day)) > 1,
    )


@app.route("/blocks", methods=["POST"])
@login_required
def add_block():
    day = parse_date(request.form.get("day"))
    start = parse_clock(request.form.get("start"))
    end = parse_clock(request.form.get("end"))
    label = request.form.get("label", "").strip()
    class_name = request.form.get("class_name", "").strip()[:60]
    back = url_for("timebox", day=day.isoformat()) if day else url_for("timebox")

    if day is None or not label or len(label) > 120:
        flash("Give the block a name (max 120 chars).", "error")
    elif start is None or end is None or end <= start:
        flash("End time must be after the start time.", "error")
    elif start < GRID_START_MIN or end > GRID_END_MIN:
        flash("Blocks must fit between 6:00 AM and midnight.", "error")
    else:
        db = get_db()
        clash = db.execute(
            "SELECT label FROM blocks WHERE user_id = ? AND day = ? AND start_min < ? AND end_min > ?",
            (g.user["id"], day.isoformat(), end, start),
        ).fetchone()
        if clash:
            flash(f"That overlaps with \"{clash['label']}\". Pick a free slot.", "error")
        else:
            db.execute(
                "INSERT INTO blocks (user_id, day, start_min, end_min, label, class_name) VALUES (?,?,?,?,?,?)",
                (g.user["id"], day.isoformat(), start, end, label, class_name),
            )
            db.commit()
            flash("Time block added.", "success")
    return redirect(back)


@app.route("/blocks/<int:bid>/delete", methods=["POST"])
@login_required
def delete_block(bid):
    db = get_db()
    row = db.execute("SELECT day FROM blocks WHERE id = ? AND user_id = ?", (bid, g.user["id"])).fetchone()
    if row is None:
        abort(404)
    db.execute("DELETE FROM blocks WHERE id = ? AND user_id = ?", (bid, g.user["id"]))
    db.commit()
    return redirect(url_for("timebox", day=row["day"]))


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", code=404, message="We couldn't find that page."), 404


@app.errorhandler(400)
def bad_request(e):
    return render_template("error.html", code=400, message=getattr(e, "description", "Bad request.")), 400


if __name__ == "__main__":
    app.run(debug=bool(os.environ.get("FLASK_DEBUG")), port=int(os.environ.get("PORT", 5000)))
