from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3
from datetime import datetime
from services.ai_service import analyze_text
from services.telegram_service import send_telegram_notification

app = Flask(__name__)
app.secret_key = "college_secret_key"
DB_NAME = "database.db"


def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            curator TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            group_id INTEGER,
            telegram_id TEXT,
            FOREIGN KEY(group_id) REFERENCES groups(id)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER,
            title TEXT,
            text TEXT,
            priority TEXT,
            tags TEXT,
            ai_summary TEXT,
            created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS read_status (
            notification_id INTEGER,
            student_id INTEGER,
            read_at TEXT,
            PRIMARY KEY (notification_id, student_id)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS delivery_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            notification_id INTEGER,
            student_id INTEGER,
            channel TEXT,
            status TEXT,
            sent_at TEXT
        )
    """)

    cur.execute("SELECT COUNT(*) FROM groups")
    if cur.fetchone()[0] == 0:
        groups = [
            ("П-307", "Иванов И.И."),
            ("ИС-21", "Петрова А.С."),
            ("БУ-11", "Сидоров В.В."),
            ("ЭК-22", "Козлова М.Н."),
            ("ЮР-31", "Орлов Д.А."),
        ]
        cur.executemany("INSERT INTO groups (name, curator) VALUES (?, ?)", groups)

    conn.commit()
    conn.close()


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


@app.route("/")
def index():
    conn = get_db()
    priority_filter = request.args.get("priority", "")
    search = request.args.get("search", "").strip()
    group_filter = request.args.get("group", "")

    query = """
        SELECT n.*, g.name AS group_name
        FROM notifications n
        LEFT JOIN groups g ON g.id = n.group_id
        WHERE 1=1
    """
    params = []

    if priority_filter:
        query += " AND n.priority = ?"
        params.append(priority_filter)
    if search:
        query += " AND (n.title LIKE ? OR n.text LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])
    if group_filter:
        query += " AND n.group_id = ?"
        params.append(group_filter)

    query += " ORDER BY n.id DESC"
    notifications = conn.execute(query, params).fetchall()

    enriched = []
    for n in notifications:
        n_dict = dict(n)
        total_students = conn.execute(
            "SELECT COUNT(*) FROM students WHERE group_id = ?", (n['group_id'],)
        ).fetchone()[0]
        read_count = conn.execute(
            "SELECT COUNT(*) FROM read_status WHERE notification_id = ?", (n['id'],)
        ).fetchone()[0]
        n_dict['total_students'] = total_students
        n_dict['read_count'] = read_count
        enriched.append(n_dict)

    groups = conn.execute("SELECT * FROM groups ORDER BY name").fetchall()
    all_students = conn.execute("SELECT id, full_name, group_id FROM students ORDER BY full_name").fetchall()

    group_stats = conn.execute("""
        SELECT g.id, g.name, COUNT(n.id) AS notif_count
        FROM groups g
        LEFT JOIN notifications n ON n.group_id = g.id
        GROUP BY g.id
        ORDER BY g.name
    """).fetchall()

    stats = {
        "total": conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0],
        "critical": conn.execute("SELECT COUNT(*) FROM notifications WHERE priority='Критично'").fetchone()[0],
        "high": conn.execute("SELECT COUNT(*) FROM notifications WHERE priority='Высокое'").fetchone()[0],
        "normal": conn.execute("SELECT COUNT(*) FROM notifications WHERE priority='Обычное'").fetchone()[0],
    }

    conn.close()
    return render_template("index.html", notifications=enriched, stats=stats,
                           groups=groups, priority_filter=priority_filter,
                           search=search, group_filter=group_filter,
                           all_students=all_students, group_stats=group_stats)


@app.route("/notifications/<int:notification_id>/read", methods=["POST"])
def mark_read(notification_id):
    student_id = request.form.get("student_id")
    if not student_id:
        flash("Выберите студента", "error")
        return redirect(url_for("index"))
    conn = get_db()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO read_status (notification_id, student_id, read_at) VALUES (?, ?, ?)",
            (notification_id, student_id, datetime.now().strftime("%d.%m.%Y %H:%M"))
        )
        conn.commit()
        flash("Отмечено как прочитанное!", "success")
    except Exception as e:
        flash(f"Ошибка: {e}", "error")
    conn.close()
    return redirect(url_for("index"))


@app.route("/notifications/<int:notification_id>/delete", methods=["POST"])
def delete_notification(notification_id):
    conn = get_db()
    conn.execute("DELETE FROM read_status WHERE notification_id = ?", (notification_id,))
    conn.execute("DELETE FROM delivery_log WHERE notification_id = ?", (notification_id,))
    conn.execute("DELETE FROM notifications WHERE id = ?", (notification_id,))
    conn.commit()
    conn.close()
    flash("Уведомление удалено.", "success")
    return redirect(url_for("index"))


@app.route("/groups")
def groups():
    conn = get_db()
    search = request.args.get("search", "").strip()
    query = """
        SELECT g.*, COUNT(s.id) AS students_count
        FROM groups g
        LEFT JOIN students s ON s.group_id = g.id
        WHERE 1=1
    """
    params = []
    if search:
        query += " AND (g.name LIKE ? OR g.curator LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])
    query += " GROUP BY g.id ORDER BY g.name"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return render_template("groups.html", groups=rows, search=search)


@app.route("/group/<int:group_id>")
def group_detail(group_id):
    conn = get_db()
    group = conn.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        conn.close()
        flash("Группа не найдена", "error")
        return redirect(url_for("groups"))

    students = conn.execute(
        "SELECT * FROM students WHERE group_id = ? ORDER BY full_name", (group_id,)
    ).fetchall()

    notifications = conn.execute("""
        SELECT * FROM notifications WHERE group_id = ? ORDER BY id DESC
    """, (group_id,)).fetchall()

    conn.close()
    return render_template("group_detail.html", group=group, students=students, notifications=notifications)


@app.route("/group/<int:group_id>/add_student", methods=["POST"])
def add_student(group_id):
    full_name = request.form.get("full_name", "").strip()
    telegram_id = request.form.get("telegram_id", "").strip()

    if full_name:
        conn = get_db()
        conn.execute(
            "INSERT INTO students (full_name, group_id, telegram_id) VALUES (?, ?, ?)",
            (full_name, group_id, telegram_id or "—")
        )
        conn.commit()
        conn.close()
        flash(f"Студент {full_name} добавлен в группу.", "success")
    else:
        flash("Введите ФИО студента.", "error")

    return redirect(url_for("group_detail", group_id=group_id))


@app.route("/group/<int:group_id>/delete_student/<int:student_id>", methods=["POST"])
def delete_student(group_id, student_id):
    conn = get_db()
    conn.execute("DELETE FROM students WHERE id = ? AND group_id = ?", (student_id, group_id))
    conn.commit()
    conn.close()
    flash("Студент удалён.", "success")
    return redirect(url_for("group_detail", group_id=group_id))


@app.route("/group/create", methods=["GET", "POST"])
def create_group():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        curator = request.form.get("curator", "").strip()
        if name:
            conn = get_db()
            conn.execute("INSERT INTO groups (name, curator) VALUES (?, ?)", (name, curator))
            conn.commit()
            conn.close()
            flash(f"Группа {name} создана.", "success")
            return redirect(url_for("groups"))
        flash("Введите название группы.", "error")
    return render_template("create_group.html")


@app.route("/group/<int:group_id>/edit", methods=["GET", "POST"])
def edit_group(group_id):
    conn = get_db()
    group = conn.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        conn.close()
        flash("Группа не найдена", "error")
        return redirect(url_for("groups"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        curator = request.form.get("curator", "").strip()
        if name:
            conn.execute(
                "UPDATE groups SET name = ?, curator = ? WHERE id = ?",
                (name, curator, group_id)
            )
            conn.commit()
            conn.close()
            flash(f"Группа обновлена: {name}.", "success")
            return redirect(url_for("group_detail", group_id=group_id))
        flash("Название группы не может быть пустым.", "error")

    conn.close()
    return render_template("edit_group.html", group=group)


@app.route("/group/<int:group_id>/delete", methods=["POST"])
def delete_group(group_id):
    conn = get_db()
    group = conn.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        conn.close()
        flash("Группа не найдена", "error")
        return redirect(url_for("groups"))

    notif_ids = [row["id"] for row in conn.execute(
        "SELECT id FROM notifications WHERE group_id = ?", (group_id,)
    ).fetchall()]

    for nid in notif_ids:
        conn.execute("DELETE FROM read_status WHERE notification_id = ?", (nid,))
        conn.execute("DELETE FROM delivery_log WHERE notification_id = ?", (nid,))
    conn.execute("DELETE FROM notifications WHERE group_id = ?", (group_id,))
    conn.execute("DELETE FROM students WHERE group_id = ?", (group_id,))
    conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))

    conn.commit()
    conn.close()
    flash(f"Группа «{group['name']}» и все её данные удалены.", "success")
    return redirect(url_for("groups"))


@app.route("/create", methods=["GET", "POST"])
def create():
    conn = get_db()

    if request.method == "POST":
        group_id = request.form.get("group_id")
        title = request.form.get("title")
        text = request.form.get("text")

        priority, tags, summary = analyze_text(text)

        if group_id == "all":
            target_groups = [row["id"] for row in conn.execute("SELECT id FROM groups").fetchall()]
        else:
            target_groups = [int(group_id)]

        total_students = 0
        sent_telegram = 0

        for gid in target_groups:
            cur = conn.execute("""
                INSERT INTO notifications (group_id, title, text, priority, tags, ai_summary, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (gid, title, text, priority, tags, summary, datetime.now().strftime("%d.%m.%Y %H:%M")))
            notif_id = cur.lastrowid

            students = conn.execute(
                "SELECT id, full_name, telegram_id FROM students WHERE group_id = ?", (gid,)
            ).fetchall()

            for st in students:
                total_students += 1
                msg = (
                    f"🔔 <b>{title}</b>\n"
                    f"Приоритет: <b>{priority}</b>\n"
                    f"🤖 {summary}\n\n"
                    f"{text}"
                )
                ok = send_telegram_notification(st["telegram_id"], msg)
                if ok:
                    sent_telegram += 1
                conn.execute("""
                    INSERT INTO delivery_log (notification_id, student_id, channel, status, sent_at)
                    VALUES (?, ?, 'Telegram', ?, ?)
                """, (notif_id, st["id"], "Доставлено" if ok else "Ошибка",
                      datetime.now().strftime("%d.%m.%Y %H:%M")))

        conn.commit()
        conn.close()
        flash(f"Уведомление создано! ИИ: приоритет «{priority}», теги: {tags}. "
              f"Студентов: {total_students}, доставлено в Telegram: {sent_telegram}.", "success")
        return redirect(url_for("index"))

    groups_list = conn.execute("SELECT * FROM groups ORDER BY name").fetchall()
    conn.close()
    return render_template("create.html", groups=groups_list)


@app.route("/delivery")
def delivery():
    conn = get_db()
    rows = conn.execute("""
        SELECT d.*, s.full_name, n.title
        FROM delivery_log d
        LEFT JOIN students s ON s.id = d.student_id
        LEFT JOIN notifications n ON n.id = d.notification_id
        ORDER BY d.id DESC
    """).fetchall()
    conn.close()
    return render_template("delivery.html", rows=rows)


@app.route("/students")
def students():
    conn = get_db()
    search = request.args.get("search", "").strip()
    query = """
        SELECT s.*, g.name AS group_name
        FROM students s
        LEFT JOIN groups g ON g.id = s.group_id
        WHERE 1=1
    """
    params = []
    if search:
        query += " AND (s.full_name LIKE ? OR s.telegram_id LIKE ? OR g.name LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%", f"%{search}%"])
    query += " ORDER BY g.name, s.full_name"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return render_template("students.html", students=rows, search=search)

if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)