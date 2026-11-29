"""Student Management Portal: a small Flask app used as a DevOps learning project."""
import os
import re
import secrets
import sqlite3

from flask import Flask, abort, redirect, render_template, request, session, url_for

app = Flask(__name__)
app.config["DATABASE"] = os.getenv("DATABASE_PATH", "students.db")
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

PORT = int(os.getenv("PORT", "8081"))
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FIELD_LIMITS = {"name": 100, "email": 150, "course": 100, "semester": 20}


def get_db():
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create the table if it does not exist (safe to call on every start)."""
    folder = os.path.dirname(app.config["DATABASE"])
    if folder:
        os.makedirs(folder, exist_ok=True)
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                course TEXT NOT NULL,
                semester TEXT NOT NULL
            )
            """
        )


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def verify_csrf():
    sent = request.form.get("_csrf", "").encode()
    expected = session.get("_csrf", "").encode()
    if not expected or not secrets.compare_digest(sent, expected):
        abort(400, "Invalid or missing CSRF token")


app.jinja_env.globals["csrf_token"] = csrf_token


def count_students():
    with get_db() as conn:
        return conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]


def validate_student(fields):
    """Return an error message, or None when the input is acceptable."""
    if not all(fields.values()):
        return "All fields are required."
    for key, limit in FIELD_LIMITS.items():
        if len(fields[key]) > limit:
            return f"{key.capitalize()} must be at most {limit} characters."
    if not EMAIL_PATTERN.match(fields["email"]):
        return "Please enter a valid email address."
    return None


@app.route("/", methods=["GET", "POST"])
def home():
    error = None
    if request.method == "POST":
        verify_csrf()
        fields = {key: request.form.get(key, "").strip() for key in FIELD_LIMITS}
        error = validate_student(fields)

        if error is None:
            with get_db() as conn:
                duplicate = conn.execute(
                    "SELECT 1 FROM students WHERE lower(email) = lower(?)", (fields["email"],)
                ).fetchone()
                if duplicate:
                    error = "A student with that email already exists."
                else:
                    conn.execute(
                        "INSERT INTO students (name, email, course, semester) "
                        "VALUES (:name, :email, :course, :semester)",
                        fields,
                    )
            if error is None:
                return redirect(url_for("home"))

    status = 400 if error else 200
    return render_template("index.html", total_students=count_students(), error=error), status


@app.route("/students")
def students():
    query = request.args.get("q", "").strip()
    with get_db() as conn:
        if query:
            like = f"%{query}%"
            rows = conn.execute(
                "SELECT * FROM students WHERE name LIKE ? OR course LIKE ? OR email LIKE ? "
                "ORDER BY id",
                (like, like, like),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM students ORDER BY id").fetchall()
    return render_template("students.html", students=rows, query=query)


@app.route("/delete/<int:student_id>", methods=["POST"])
def delete_student(student_id):
    verify_csrf()
    with get_db() as conn:
        cursor = conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
    if cursor.rowcount == 0:
        abort(404)
    query = request.form.get("q", "").strip()
    return redirect(url_for("students", q=query) if query else url_for("students"))


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/healthz")
def healthz():
    """Liveness/readiness endpoint used by Docker, CI and the deploy step."""
    try:
        count_students()
    except sqlite3.Error:
        return {"status": "unhealthy"}, 503
    return {"status": "ok"}


init_db()

if __name__ == "__main__":
    # Local development only. In containers the app runs under gunicorn (see Dockerfile).
    app.run(host="127.0.0.1", port=PORT, debug=True)
