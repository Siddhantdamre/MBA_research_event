"""Research event manager: teams submit, judges score, the organiser gets a ranking corrected for harsh judges.

python app.py --demo                    sample event in memory, prints the logins
python app.py create-user NAME ROLE     role is admin, judge or team; prints a new password
python app.py                           run with event.db

Already have a score sheet? /sheet ranks it in the browser, no accounts needed.
"""
import argparse
import hmac
import os
import random
import secrets
import sqlite3
from datetime import datetime
from functools import wraps

from flask import Flask, abort, flash, g, redirect, render_template, request, send_from_directory, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import scoring

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('admin', 'judge', 'team')));
CREATE TABLE IF NOT EXISTS rounds (number INTEGER PRIMARY KEY, deadline TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS announcements (id INTEGER PRIMARY KEY, message TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS proposals (id INTEGER PRIMARY KEY, team INTEGER NOT NULL REFERENCES users, round INTEGER NOT NULL REFERENCES rounds,
  proposal TEXT NOT NULL, updated TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE (team, round));
CREATE TABLE IF NOT EXISTS panels (proposal INTEGER NOT NULL REFERENCES proposals, judge INTEGER NOT NULL REFERENCES users, PRIMARY KEY (proposal, judge));
CREATE TABLE IF NOT EXISTS scores (proposal INTEGER NOT NULL, judge INTEGER NOT NULL, score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
  feedback TEXT NOT NULL, PRIMARY KEY (proposal, judge), FOREIGN KEY (proposal, judge) REFERENCES panels);
"""


def open_db(path):
    db = sqlite3.connect(path, uri=path.startswith("file:"))
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


def add_user(db, username, role, password=None):
    password = password or secrets.token_urlsafe(9)
    with db:
        db.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", (username, generate_password_hash(password), role))
    return password


def make_panels(db, round_no, per_team):
    """Assign judges to every proposal of a round. Refuses once scoring has started."""
    proposals = [r["id"] for r in db.execute("SELECT id FROM proposals WHERE round = ? ORDER BY id", (round_no,))]
    judges = [r["id"] for r in db.execute("SELECT id FROM users WHERE role = 'judge' ORDER BY id")]
    if db.execute("SELECT 1 FROM scores s JOIN proposals p ON p.id = s.proposal WHERE p.round = ?", (round_no,)).fetchone():
        raise ValueError("Scoring has started, so the judges for this round can no longer change.")
    if not judges or not proposals:
        raise ValueError("This round needs at least one proposal and one judge.")
    plan = scoring.assign(proposals, judges, per_team)
    with db:
        db.execute("DELETE FROM panels WHERE proposal IN (SELECT id FROM proposals WHERE round = ?)", (round_no,))
        db.executemany("INSERT INTO panels VALUES (?, ?)", [(p, j) for p, panel in plan.items() for j in panel])


def results(db, round_no):
    rows = [(r["team"], r["judge"], r["score"]) for r in db.execute(
        "SELECT t.username team, j.username judge, s.score FROM scores s JOIN proposals p ON p.id = s.proposal "
        "JOIN users t ON t.id = p.team JOIN users j ON j.id = s.judge WHERE p.round = ?", (round_no,))]
    if not rows:
        return None
    raw, (adjusted, lenient) = scoring.averages(rows), scoring.fit(rows)
    raw_place = {t: i for i, t in enumerate(scoring.ranking(raw), 1)}
    missing = db.execute("SELECT COUNT(*) FROM panels a JOIN proposals p ON p.id = a.proposal WHERE p.round = ?", (round_no,)).fetchone()[0] - len(rows)
    return {
        "teams": [{"name": t, "place": i, "adjusted": adjusted[t], "raw": raw[t], "raw_place": raw_place[t]} for i, t in enumerate(scoring.ranking(adjusted), 1)],
        "judges": [{"name": j, "leniency": v, "count": sum(1 for r in rows if r[1] == j)} for j, v in sorted(lenient.items(), key=lambda kv: kv[1])],
        "groups": scoring.groups(rows), "fragile": scoring.fragile_winner(rows), "missing": missing,
    }


def create_app(db_path="event.db", secret=None):
    app = Flask(__name__)
    app.secret_key = secret or os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True, MAX_CONTENT_LENGTH=256 * 1024)

    def db():
        if "db" not in g:
            g.db = open_db(db_path)
        return g.db

    @app.teardown_appcontext
    def close(_):
        if "db" in g:
            g.pop("db").close()

    def csrf_token():
        return session.setdefault("csrf", secrets.token_hex(16))

    @app.before_request
    def check_csrf():
        if request.method == "POST" and not hmac.compare_digest(request.form.get("csrf", ""), session.get("csrf", "-")):
            abort(400, "This form has expired. Go back, reload the page and try again.")

    app.jinja_env.globals["csrf_token"] = csrf_token

    def needs(role):
        def wrap(view):
            @wraps(view)
            def inner(*args, **kwargs):
                user = db().execute("SELECT * FROM users WHERE id = ?", (session.get("user"),)).fetchone()
                if not user:
                    return redirect(url_for("login"))
                if user["role"] != role:
                    abort(403, "Your account cannot open this page.")
                g.user = user
                return view(*args, **kwargs)
            return inner
        return wrap

    def number(name, low, high):
        try:
            value = int(request.form.get(name, ""))
        except ValueError:
            value = low - 1
        if not low <= value <= high:
            abort(400, f"{name} must be a whole number from {low} to {high}.")
        return value

    def words(name, limit=20_000):
        value = request.form.get(name, "").strip()
        if not value or len(value) > limit:
            abort(400, f"{name} must be filled in, with at most {limit} characters.")
        return value

    def rounds():
        now = datetime.now().isoformat(timespec="minutes")
        return [dict(r, open=r["deadline"] >= now) for r in db().execute("SELECT * FROM rounds ORDER BY number")]

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def problem(e):
        return render_template("problem.html", e=e), e.code

    @app.get("/")
    def home():
        user = db().execute("SELECT role FROM users WHERE id = ?", (session.get("user"),)).fetchone()
        return redirect(url_for(user["role"] if user else "login"))

    docs = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")

    @app.get("/sheet")
    def sheet():
        return send_from_directory(docs, "sheet.html")

    @app.get("/sheet.mjs")
    def sheet_js():
        return send_from_directory(docs, "sheet.mjs", mimetype="text/javascript")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user = db().execute("SELECT * FROM users WHERE username = ?", (request.form.get("username", ""),)).fetchone()
            if user and check_password_hash(user["password"], request.form.get("password", "")):
                session.clear()
                session["user"] = user["id"]
                return redirect(url_for(user["role"]))
            flash("Wrong name or password.")
        return render_template("login.html")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/team")
    @needs("team")
    def team():
        mine = db().execute("SELECT * FROM proposals WHERE team = ? ORDER BY round", (g.user["id"],)).fetchall()
        closed = {r["number"] for r in rounds() if not r["open"]}
        notes = {p["id"]: [r["feedback"] for r in db().execute("SELECT feedback FROM scores WHERE proposal = ? ORDER BY judge", (p["id"],))]
                 for p in mine if p["round"] in closed}
        return render_template("team.html", rounds=rounds(), mine=mine, notes=notes,
                               announcements=db().execute("SELECT * FROM announcements ORDER BY id DESC").fetchall())

    @app.post("/team/submit")
    @needs("team")
    def submit():
        round_no = number("round", 1, 1000)
        if round_no not in {r["number"] for r in rounds() if r["open"]}:
            abort(400, "This round is closed.")
        with db():
            db().execute("INSERT INTO proposals (team, round, proposal) VALUES (?, ?, ?) ON CONFLICT (team, round) "
                         "DO UPDATE SET proposal = excluded.proposal, updated = CURRENT_TIMESTAMP", (g.user["id"], round_no, words("proposal")))
        flash("Proposal saved. You can change it until the deadline.")
        return redirect(url_for("team"))

    @app.get("/judge")
    @needs("judge")
    def judge():
        todo = db().execute("SELECT p.id, p.round, p.proposal, t.username team, s.score, s.feedback FROM panels a JOIN proposals p ON p.id = a.proposal "
                            "JOIN users t ON t.id = p.team LEFT JOIN scores s ON s.proposal = p.id AND s.judge = a.judge WHERE a.judge = ? "
                            "ORDER BY p.round, p.id", (g.user["id"],)).fetchall()
        return render_template("judge.html", todo=todo)

    @app.post("/judge/score/<int:proposal>")
    @needs("judge")
    def score(proposal):
        if not db().execute("SELECT 1 FROM panels WHERE proposal = ? AND judge = ?", (proposal, g.user["id"])).fetchone():
            abort(403, "This proposal is not on your list.")
        with db():
            db().execute("INSERT INTO scores VALUES (?, ?, ?, ?) ON CONFLICT (proposal, judge) DO UPDATE SET score = excluded.score, feedback = excluded.feedback",
                         (proposal, g.user["id"], number("score", 0, 100), words("feedback")))
        flash("Score saved.")
        return redirect(url_for("judge"))

    @app.get("/admin")
    @needs("admin")
    def admin():
        every = rounds()
        scored = db().execute("SELECT MAX(p.round) FROM scores s JOIN proposals p ON p.id = s.proposal").fetchone()[0]
        chosen = request.args.get("round", scored or (every[-1]["number"] if every else 0), type=int)
        return render_template("admin.html", rounds=every, chosen=chosen, results=results(db(), chosen),
                               proposals=db().execute("SELECT COUNT(*) FROM proposals WHERE round = ?", (chosen,)).fetchone()[0],
                               judges=db().execute("SELECT COUNT(*) FROM users WHERE role = 'judge'").fetchone()[0])

    @app.post("/admin/round")
    @needs("admin")
    def set_round():
        try:
            deadline = datetime.fromisoformat(words("deadline", 40)).isoformat(timespec="minutes")
        except ValueError:
            abort(400, "The deadline must be a date and time.")
        with db():
            db().execute("INSERT INTO rounds VALUES (?, ?) ON CONFLICT (number) DO UPDATE SET deadline = excluded.deadline", (number("round", 1, 1000), deadline))
        return redirect(url_for("admin", round=number("round", 1, 1000)))

    @app.post("/admin/panels")
    @needs("admin")
    def panels():
        round_no = number("round", 1, 1000)
        try:
            make_panels(db(), round_no, number("per_team", 1, 50))
            flash("Judges assigned.")
        except ValueError as e:
            flash(str(e))
        return redirect(url_for("admin", round=round_no))

    @app.post("/admin/announce")
    @needs("admin")
    def announce():
        with db():
            db().execute("INSERT INTO announcements (message) VALUES (?)", (words("message", 2000),))
        flash("Announcement posted.")
        return redirect(url_for("admin"))

    return app


def fill_demo(db, seed=6):
    """A made-up event: 12 teams, 6 judges, two of them far from the middle. This seed was picked because the winner changes."""
    logins = [(name, role, add_user(db, name, role)) for name, role in (("organiser", "admin"), ("judge1", "judge"), ("team01", "team"))]
    quick = generate_password_hash(secrets.token_hex(16), method="pbkdf2:sha256:1")  # nobody logs in with the rest
    rng = random.Random(seed)
    with db:
        db.executemany("INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                       [(f"judge{i}", quick, "judge") for i in range(2, 7)] + [(f"team{i:02}", quick, "team") for i in range(2, 13)])
        db.executemany("INSERT INTO rounds VALUES (?, ?)", [(1, "2026-01-15T17:00"), (2, "2099-01-01T17:00")])
        db.execute("INSERT INTO announcements (message) VALUES ('Sample event. Every name and score here is made up.')")
        db.execute("INSERT INTO proposals (team, round, proposal) SELECT id, 1, 'Sample proposal by ' || username FROM users WHERE role = 'team' ORDER BY username")
    make_panels(db, 1, 3)
    judges = [r["id"] for r in db.execute("SELECT id FROM users WHERE role = 'judge' ORDER BY username")]
    lenient, quality = dict(zip(judges, (0, -14, 3, 12, -2, 1))), {}
    with db:
        for r in db.execute("SELECT proposal, judge FROM panels ORDER BY proposal, judge").fetchall():
            q = quality.setdefault(r["proposal"], rng.gauss(65, 8))
            db.execute("INSERT INTO scores VALUES (?, ?, ?, 'Sample feedback')", (r["proposal"], r["judge"], round(min(100, max(0, q + lenient[r["judge"]] + rng.gauss(0, 4))))))
    return logins


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("command", nargs="*", help="create-user NAME ROLE")
    cli.add_argument("--demo", action="store_true")
    cli.add_argument("--db", default="event.db")
    cli.add_argument("--port", type=int, default=5000)
    args = cli.parse_args()
    if args.demo:
        path = "file:demo?mode=memory&cache=shared"
        keep = open_db(path)  # the in-memory database lives as long as this connection
        for name, role, password in fill_demo(keep):
            print(f"{role:<6} {name:<10} {password}")
        create_app(path).run(port=args.port)
    elif args.command[:1] == ["create-user"] and len(args.command) == 3:
        print("Password (shown once):", add_user(open_db(args.db), *args.command[1:]))
    elif args.command:
        cli.error("unknown command")
    else:
        create_app(args.db).run(port=args.port)


if __name__ == "__main__":
    main()
