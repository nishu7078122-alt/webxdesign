from flask import Flask, render_template, request, redirect, session, send_file
import sqlite3
import json
import io
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

app = Flask(__name__)
app.secret_key = "secret123"

# ================= DATABASE =================
def get_db():
    return sqlite3.connect("database.db")

# ================= INIT TABLES =================
with get_db() as db:
    db.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        role TEXT
    )
    """)

    db.execute("""
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        assigned_to TEXT,
        status TEXT,
        hours INTEGER
    )
    """)

    db.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender TEXT,
        receiver TEXT,
        message TEXT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    """)

# ================= LOGIN =================
@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        name = request.form["name"].strip().lower()
        role = request.form["role"]

        session["user"] = name
        session["role"] = role

        with get_db() as db:
            db.execute(
                "INSERT INTO users (name, role) VALUES (?, ?)",
                (name, role)
            )

        return redirect("/dashboard")

    return render_template("login.html")

# ================= DASHBOARD =================
@app.route("/dashboard")
def dashboard():
    if "user" not in session:
        return redirect("/")

    if session["role"] == "Admin":
        with get_db() as db:
            tasks = db.execute("SELECT * FROM tasks").fetchall()
        return render_template("admin.html", tasks=tasks)
    else:
        with get_db() as db:
            tasks = db.execute(
                "SELECT * FROM tasks WHERE assigned_to=?",
                (session["user"],)
            ).fetchall()
        return render_template("member.html", tasks=tasks)

# ================= ADD TASK =================
@app.route("/add_task", methods=["POST"])
def add_task():
    title = request.form["title"]
    assigned = request.form["assigned"].strip().lower()

    with get_db() as db:
        db.execute(
            "INSERT INTO tasks (title, assigned_to, status, hours) VALUES (?, ?, ?, ?)",
            (title, assigned, "To Do", 0)
        )

    return redirect("/dashboard")

# ================= UPDATE TASK =================
@app.route("/update/<int:id>", methods=["POST"])
def update(id):
    status = request.form["status"].strip().title()
    hours = request.form["hours"]

    try:
        hours = int(hours)
        if hours < 0:
            hours = 0
    except:
        hours = 0

    with get_db() as db:
        db.execute(
            "UPDATE tasks SET status=?, hours=? WHERE id=?",
            (status, hours, id)
        )

    return redirect("/dashboard")

# ================= REPORT =================
@app.route("/report")
def report():
    with get_db() as db:
        status_data = db.execute(
            "SELECT status, COUNT(*) FROM tasks GROUP BY status"
        ).fetchall()

        hours_data = db.execute(
            "SELECT assigned_to, SUM(hours) FROM tasks GROUP BY assigned_to"
        ).fetchall()

        user_perf = db.execute("""
            SELECT assigned_to,
                   COUNT(*) AS total_tasks,
                   SUM(CASE WHEN LOWER(TRIM(status))='completed' THEN 1 ELSE 0 END),
                   SUM(hours)
            FROM tasks
            GROUP BY assigned_to
        """).fetchall()

    performance = []
    for u in user_perf:
        name, total, completed, hours = u
        completed = completed or 0
        hours = hours or 0

        rate = (completed / total) * 100 if total > 0 else 0
        if rate >= 70 and hours >= 15:
            rating = "Good"
        elif rate >= 40:
            rating = "Average"
        else:
            rating = "Poor"

        performance.append((name, total, completed, hours, rating))

    return render_template(
        "report.html",
        status_data=json.dumps(status_data),
        hours_data=json.dumps(hours_data),
        performance=performance
    )

# ================= EXPORT PDF =================
@app.route("/export_pdf")
def export_pdf():
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(50, height - 50, "Remote Team Productivity Report")

    pdf.setFont("Helvetica", 12)
    y = height - 100

    with get_db() as db:
        users = db.execute("""
            SELECT assigned_to,
                   COUNT(*) AS total_tasks,
                   SUM(CASE WHEN LOWER(TRIM(status))='completed' THEN 1 ELSE 0 END),
                   SUM(hours)
            FROM tasks
            GROUP BY assigned_to
        """).fetchall()

    for u in users:
        name, total, completed, hours = u
        completed = completed or 0
        hours = hours or 0

        rate = (completed / total) * 100 if total > 0 else 0
        rating = "Good" if rate >= 70 and hours >= 15 else "Average" if rate >= 40 else "Poor"

        pdf.drawString(50, y, f"User: {name}")
        y -= 20
        pdf.drawString(70, y, f"Total Tasks: {total}")
        y -= 20
        pdf.drawString(70, y, f"Completed Tasks: {completed}")
        y -= 20
        pdf.drawString(70, y, f"Total Hours: {hours}")
        y -= 20
        pdf.drawString(70, y, f"Rating: {rating}")
        y -= 40

        if y < 100:
            pdf.showPage()
            pdf.setFont("Helvetica", 12)
            y = height - 50

    pdf.save()
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name="productivity_report.pdf",
        mimetype="application/pdf"
    )

# ================= MESSAGES =================
@app.route("/messages", methods=["GET", "POST"])
def messages():
    if "user" not in session:
        return redirect("/")

    current_user = session["user"]
    selected_user = request.args.get("user")

    with get_db() as db:
        # All users except me (contacts)
        users = db.execute(
            "SELECT DISTINCT name FROM users WHERE name != ?",
            (current_user,)
        ).fetchall()

        # Send message
        if request.method == "POST":
            receiver = request.form["receiver"]
            msg = request.form["message"]

            db.execute(
                "INSERT INTO messages (sender, receiver, message) VALUES (?, ?, ?)",
                (current_user, receiver, msg)
            )

            return redirect(f"/messages?user={receiver}")

        chats = []
        if selected_user:
            chats = db.execute("""
                SELECT sender, message
                FROM messages
                WHERE (sender=? AND receiver=?)
                   OR (sender=? AND receiver=?)
                ORDER BY timestamp
            """, (current_user, selected_user, selected_user, current_user)).fetchall()

    return render_template(
        "messages.html",
        users=users,
        chats=chats,
        current_user=current_user,
        selected_user=selected_user
    )
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ================= RUN =================
app.run(debug=True)
