"""Erweiterte Funktionen der Couple-App: Ausgaben, Aufgaben, Geschichte, Dankbarkeit, Merkliste, Rueckblick, Export.

Alle Datums-Werte der neuen Tabellen sind ISO-Strings (YYYY-MM-DD), Geld wird als ganze Cent gespeichert.
Die Anbindung erfolgt in main.py ueber `features.setup(DB_FILE)` und `app.include_router(features.router)`.
"""
import calendar
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator

try:  # Zeitzone fuer "heute" (Container laufen sonst in UTC und wechseln den Tag 1-2 Stunden zu frueh)
    from zoneinfo import ZoneInfo
    import os
    _TZ: Optional[ZoneInfo] = ZoneInfo(os.getenv("APP_TZ", "Europe/Berlin"))
except Exception:  # tzdata fehlt -> lokale Serverzeit
    _TZ = None

router = APIRouter()
_DB_FILE = ""

PARTNERS = ("Partner A", "Partner B")
Partner = Literal["Partner A", "Partner B"]
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def setup(db_file: str) -> None:
    """Merkt sich den DB-Pfad und legt die Tabellen an."""
    global _DB_FILE
    _DB_FILE = db_file
    with db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                amount_cents INTEGER NOT NULL,
                paid_by TEXT NOT NULL,
                share_a_pct INTEGER NOT NULL DEFAULT 50,
                category TEXT NOT NULL DEFAULT 'Sonstiges',
                date TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'expense',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                assignee TEXT NOT NULL DEFAULT 'Beide',
                due_date TEXT,
                repeat TEXT NOT NULL DEFAULT 'none',
                is_done INTEGER NOT NULL DEFAULT 0,
                done_at TEXT,
                done_by TEXT,
                created_by TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                date TEXT NOT NULL,
                description TEXT DEFAULT '',
                emoji TEXT DEFAULT '💗',
                author TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS gratitude (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                partner TEXT NOT NULL,
                text TEXT NOT NULL,
                date TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS watchlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'Film',
                added_by TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'todo',
                rating_a INTEGER,
                rating_b INTEGER,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_gratitude_date ON gratitude(date);
            CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date);
        """)


@contextmanager
def db():
    conn = sqlite3.connect(_DB_FILE)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def now() -> datetime:
    return datetime.now(_TZ) if _TZ else datetime.now()


def today() -> date:
    return now().date()


def _stamp() -> str:
    return now().strftime("%Y-%m-%dT%H:%M:%S")


def _check_date(value: Optional[str]) -> Optional[str]:
    if value in (None, ""):
        return None
    if not ISO_DATE.match(value):
        raise ValueError("Datum muss das Format JJJJ-MM-TT haben")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError("Ungueltiges Datum")
    return value


def _add_months(d: date, months: int) -> date:
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


# ---------------------------------------------------------------------------
# Ausgaben (Haushaltskasse)
# ---------------------------------------------------------------------------
EXPENSE_CATEGORIES = ("Lebensmittel", "Restaurant", "Haushalt", "Freizeit", "Reisen", "Geschenke", "Wohnen", "Sonstiges")


class ExpenseIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    amount_cents: int = Field(gt=0, le=10_000_000)
    paid_by: Partner
    share_a_pct: int = Field(default=50, ge=0, le=100)  # Anteil von Partner A an den Kosten
    category: str = Field(default="Sonstiges", max_length=30)
    date: Optional[str] = None

    @field_validator("date")
    @classmethod
    def _valid_date(cls, v):
        return _check_date(v)


def _expense_row(r: sqlite3.Row) -> Dict[str, Any]:
    return {k: r[k] for k in ("id", "title", "amount_cents", "paid_by", "share_a_pct", "category", "date", "kind", "created_at")}


def _balance(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Wer schuldet wem wie viel? Ganzzahlig in Cent, Ausgleichszahlungen sind normale Zeilen mit kind='settlement'."""
    a_gets = 0   # Partner A hat bezahlt: B schuldet seinen Anteil (in Cent*100)
    a_pays = 0   # Partner B hat bezahlt: A schuldet seinen Anteil
    for r in conn.execute("SELECT amount_cents, paid_by, share_a_pct FROM expenses"):
        if r["paid_by"] == "Partner A":
            a_gets += r["amount_cents"] * (100 - r["share_a_pct"])
        else:
            a_pays += r["amount_cents"] * r["share_a_pct"]
    net = a_gets - a_pays
    cents = (abs(net) + 50) // 100
    if cents == 0:
        return {"owed_by": None, "owed_to": None, "amount_cents": 0}
    if net > 0:
        return {"owed_by": "Partner B", "owed_to": "Partner A", "amount_cents": cents}
    return {"owed_by": "Partner A", "owed_to": "Partner B", "amount_cents": cents}


@router.get("/api/expenses")
def list_expenses():
    with db() as conn:
        rows = conn.execute("SELECT * FROM expenses ORDER BY date DESC, id DESC LIMIT 500").fetchall()
    return [_expense_row(r) for r in rows]


@router.post("/api/expenses")
def add_expense(item: ExpenseIn):
    day = item.date or today().isoformat()
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO expenses (title, amount_cents, paid_by, share_a_pct, category, date, kind, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'expense', ?)",
            (item.title.strip(), item.amount_cents, item.paid_by, item.share_a_pct, item.category.strip() or "Sonstiges", day, _stamp()))
        row = conn.execute("SELECT * FROM expenses WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _expense_row(row)


@router.delete("/api/expenses/{expense_id}")
def delete_expense(expense_id: int):
    with db() as conn:
        conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
    return {"success": True}


@router.get("/api/expenses/summary")
def expense_summary(month: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}$")):
    month = month or today().strftime("%Y-%m")
    with db() as conn:
        balance = _balance(conn)
        rows = conn.execute(
            "SELECT category, paid_by, SUM(amount_cents) AS cents FROM expenses "
            "WHERE kind = 'expense' AND substr(date, 1, 7) = ? GROUP BY category, paid_by", (month,)).fetchall()
    by_category: Dict[str, int] = {}
    paid = {p: 0 for p in PARTNERS}
    for r in rows:
        by_category[r["category"]] = by_category.get(r["category"], 0) + r["cents"]
        paid[r["paid_by"]] = paid.get(r["paid_by"], 0) + r["cents"]
    return {
        "month": month,
        "balance": balance,
        "month_total_cents": sum(by_category.values()),
        "by_category": sorted(({"category": k, "cents": v} for k, v in by_category.items()), key=lambda x: -x["cents"]),
        "paid": paid,
    }


@router.post("/api/expenses/settle")
def settle_expenses():
    """Gleicht den aktuellen Saldo aus: der Schuldner zahlt dem anderen, der andere traegt 100 % dieser Zahlung."""
    with db() as conn:
        balance = _balance(conn)
        if balance["amount_cents"] <= 0:
            raise HTTPException(status_code=400, detail="Es gibt nichts auszugleichen.")
        debtor = balance["owed_by"]
        share_a = 100 if debtor == "Partner B" else 0  # der Glaeubiger traegt die komplette Zahlung
        cur = conn.execute(
            "INSERT INTO expenses (title, amount_cents, paid_by, share_a_pct, category, date, kind, created_at) "
            "VALUES ('Ausgleich', ?, ?, ?, 'Ausgleich', ?, 'settlement', ?)",
            (balance["amount_cents"], debtor, share_a, today().isoformat(), _stamp()))
        row = conn.execute("SELECT * FROM expenses WHERE id = ?", (cur.lastrowid,)).fetchone()
        new_balance = _balance(conn)
    return {"settlement": _expense_row(row), "balance": new_balance}


# ---------------------------------------------------------------------------
# Aufgaben
# ---------------------------------------------------------------------------
class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    assignee: Literal["Partner A", "Partner B", "Beide"] = "Beide"
    due_date: Optional[str] = None
    repeat: Literal["none", "daily", "weekly", "monthly"] = "none"
    created_by: Optional[str] = ""

    @field_validator("due_date")
    @classmethod
    def _valid_due(cls, v):
        return _check_date(v)


class TaskDone(BaseModel):
    is_done: bool = True
    by: Optional[Partner] = None


def _task_row(r: sqlite3.Row) -> Dict[str, Any]:
    d = {k: r[k] for k in ("id", "title", "assignee", "due_date", "repeat", "done_at", "done_by", "created_by", "created_at")}
    d["is_done"] = bool(r["is_done"])
    return d


def _next_due(task: sqlite3.Row) -> Optional[str]:
    base = date.fromisoformat(task["due_date"]) if task["due_date"] else today()
    step = task["repeat"]
    nxt = base + timedelta(days=1) if step == "daily" else base + timedelta(days=7) if step == "weekly" else _add_months(base, 1)
    # Nicht in der Vergangenheit anlegen, falls eine Routine laenger liegen blieb
    while nxt < today():
        nxt = nxt + timedelta(days=1) if step == "daily" else nxt + timedelta(days=7) if step == "weekly" else _add_months(nxt, 1)
    return nxt.isoformat()


@router.get("/api/tasks")
def list_tasks():
    with db() as conn:
        open_rows = conn.execute(
            "SELECT * FROM tasks WHERE is_done = 0 ORDER BY due_date IS NULL, due_date ASC, id DESC LIMIT 300").fetchall()
        done_rows = conn.execute("SELECT * FROM tasks WHERE is_done = 1 ORDER BY done_at DESC, id DESC LIMIT 100").fetchall()
    return [_task_row(r) for r in open_rows] + [_task_row(r) for r in done_rows]


@router.post("/api/tasks")
def add_task(item: TaskIn):
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (title, assignee, due_date, repeat, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (item.title.strip(), item.assignee, item.due_date, item.repeat, item.created_by or "", _stamp()))
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _task_row(row)


@router.put("/api/tasks/{task_id}/done")
def set_task_done(task_id: int, body: TaskDone):
    with db() as conn:
        task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not task:
            raise HTTPException(status_code=404, detail="Aufgabe nicht gefunden.")
        next_task = None
        if body.is_done and not task["is_done"]:
            conn.execute("UPDATE tasks SET is_done = 1, done_at = ?, done_by = ? WHERE id = ?", (_stamp(), body.by, task_id))
            if task["repeat"] != "none":
                cur = conn.execute(
                    "INSERT INTO tasks (title, assignee, due_date, repeat, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (task["title"], task["assignee"], _next_due(task), task["repeat"], task["created_by"], _stamp()))
                next_task = _task_row(conn.execute("SELECT * FROM tasks WHERE id = ?", (cur.lastrowid,)).fetchone())
        elif not body.is_done and task["is_done"]:
            conn.execute("UPDATE tasks SET is_done = 0, done_at = NULL, done_by = NULL WHERE id = ?", (task_id,))
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return {"task": _task_row(row), "next_task": next_task}


@router.delete("/api/tasks/{task_id}")
def delete_task(task_id: int):
    with db() as conn:
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    return {"success": True}


# ---------------------------------------------------------------------------
# Unsere Geschichte (Erinnerungen)
# ---------------------------------------------------------------------------
class MemoryIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    date: str
    description: Optional[str] = Field(default="", max_length=1000)
    emoji: Optional[str] = Field(default="💗", max_length=8)
    author: Optional[str] = ""

    @field_validator("date")
    @classmethod
    def _valid_date(cls, v):
        checked = _check_date(v)
        if checked is None:
            raise ValueError("Datum fehlt")
        return checked


@router.get("/api/memories")
def list_memories():
    with db() as conn:
        rows = conn.execute("SELECT * FROM memories ORDER BY date DESC, id DESC LIMIT 1000").fetchall()
    return [dict(r) for r in rows]


@router.post("/api/memories")
def add_memory(item: MemoryIn):
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO memories (title, date, description, emoji, author, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (item.title.strip(), item.date, item.description or "", item.emoji or "💗", item.author or "", _stamp()))
        row = conn.execute("SELECT * FROM memories WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


@router.delete("/api/memories/{memory_id}")
def delete_memory(memory_id: int):
    with db() as conn:
        conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
    return {"success": True}


# ---------------------------------------------------------------------------
# Dankbarkeits-Tagebuch
# ---------------------------------------------------------------------------
class GratitudeIn(BaseModel):
    partner: Partner
    text: str = Field(min_length=1, max_length=280)


@router.get("/api/gratitude")
def list_gratitude(limit: int = Query(default=120, ge=1, le=500)):
    with db() as conn:
        rows = conn.execute("SELECT * FROM gratitude ORDER BY date DESC, id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


@router.post("/api/gratitude")
def add_gratitude(item: GratitudeIn):
    with db() as conn:
        cur = conn.execute("INSERT INTO gratitude (partner, text, date, created_at) VALUES (?, ?, ?, ?)",
                           (item.partner, item.text.strip(), today().isoformat(), _stamp()))
        row = conn.execute("SELECT * FROM gratitude WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


@router.delete("/api/gratitude/{entry_id}")
def delete_gratitude(entry_id: int):
    with db() as conn:
        conn.execute("DELETE FROM gratitude WHERE id = ?", (entry_id,))
    return {"success": True}


def _gratitude_streak(conn: sqlite3.Connection) -> int:
    """Aufeinanderfolgende Tage, an denen BEIDE etwas aufgeschrieben haben (heute noch offen zaehlt nicht als Bruch)."""
    rows = conn.execute("SELECT date FROM gratitude GROUP BY date HAVING COUNT(DISTINCT partner) >= 2").fetchall()
    both = {r["date"] for r in rows}
    day = today()
    if day.isoformat() not in both:
        day -= timedelta(days=1)
    streak = 0
    while day.isoformat() in both:
        streak += 1
        day -= timedelta(days=1)
    return streak


# ---------------------------------------------------------------------------
# Merkliste (Filme, Serien, Restaurants, Reisen ...)
# ---------------------------------------------------------------------------
WATCH_KINDS = ("Film", "Serie", "Restaurant", "Reise", "Spiel", "Buch", "Sonstiges")


class WatchIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    kind: Literal["Film", "Serie", "Restaurant", "Reise", "Spiel", "Buch", "Sonstiges"] = "Film"
    added_by: Optional[str] = ""


class WatchUpdate(BaseModel):
    status: Optional[Literal["todo", "done"]] = None
    rating_partner: Optional[Partner] = None
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    notes: Optional[str] = Field(default=None, max_length=500)


@router.get("/api/watchlist")
def list_watchlist():
    with db() as conn:
        rows = conn.execute("SELECT * FROM watchlist ORDER BY status ASC, id DESC LIMIT 500").fetchall()
    return [dict(r) for r in rows]


@router.post("/api/watchlist")
def add_watch(item: WatchIn):
    with db() as conn:
        cur = conn.execute("INSERT INTO watchlist (title, kind, added_by, created_at) VALUES (?, ?, ?, ?)",
                           (item.title.strip(), item.kind, item.added_by or "", _stamp()))
        row = conn.execute("SELECT * FROM watchlist WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


@router.put("/api/watchlist/{watch_id}")
def update_watch(watch_id: int, body: WatchUpdate):
    with db() as conn:
        if not conn.execute("SELECT 1 FROM watchlist WHERE id = ?", (watch_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Eintrag nicht gefunden.")
        if body.status is not None:
            conn.execute("UPDATE watchlist SET status = ? WHERE id = ?", (body.status, watch_id))
        if body.rating is not None and body.rating_partner is not None:
            column = "rating_a" if body.rating_partner == "Partner A" else "rating_b"
            conn.execute(f"UPDATE watchlist SET {column} = ?, status = 'done' WHERE id = ?", (body.rating, watch_id))
        if body.notes is not None:
            conn.execute("UPDATE watchlist SET notes = ? WHERE id = ?", (body.notes, watch_id))
        row = conn.execute("SELECT * FROM watchlist WHERE id = ?", (watch_id,)).fetchone()
    return dict(row)


@router.delete("/api/watchlist/{watch_id}")
def delete_watch(watch_id: int):
    with db() as conn:
        conn.execute("DELETE FROM watchlist WHERE id = ?", (watch_id,))
    return {"success": True}


# ---------------------------------------------------------------------------
# Startseiten-Zusammenfassung, Rueckblick, Export
# ---------------------------------------------------------------------------
def _on_this_day(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    t = today()
    md = t.strftime("-%m-%d")
    out: List[Dict[str, Any]] = []
    for r in conn.execute("SELECT title, date, emoji FROM memories WHERE substr(date, 5) = ? AND substr(date, 1, 4) < ?", (md, str(t.year))):
        out.append({"kind": "memory", "title": r["title"], "date": r["date"], "emoji": r["emoji"] or "💗"})
    for r in conn.execute("SELECT title, date FROM events WHERE substr(date, 5) = ? AND substr(date, 1, 4) < ?", (md, str(t.year))):
        out.append({"kind": "event", "title": r["title"], "date": r["date"], "emoji": "📅"})
    # Fotos speichern ihr Datum als TT.MM.JJJJ
    for r in conn.execute("SELECT title, created_at FROM photos WHERE substr(created_at, 1, 5) = ? AND substr(created_at, 7, 4) < ?",
                          (t.strftime("%d.%m"), str(t.year))):
        iso = f"{r['created_at'][6:10]}-{r['created_at'][3:5]}-{r['created_at'][0:2]}"
        out.append({"kind": "photo", "title": r["title"] or "Foto", "date": iso, "emoji": "📸"})
    for item in out:
        item["years_ago"] = t.year - int(item["date"][:4])
    return sorted(out, key=lambda x: x["years_ago"])


@router.get("/api/summary")
def home_summary():
    t = today()
    with db() as conn:
        open_by: Dict[str, int] = {"Partner A": 0, "Partner B": 0, "Beide": 0}
        overdue = 0
        for r in conn.execute("SELECT assignee, due_date FROM tasks WHERE is_done = 0"):
            open_by[r["assignee"]] = open_by.get(r["assignee"], 0) + 1
            if r["due_date"] and r["due_date"] < t.isoformat():
                overdue += 1
        next_tasks = [_task_row(r) for r in conn.execute(
            "SELECT * FROM tasks WHERE is_done = 0 ORDER BY due_date IS NULL, due_date ASC, id DESC LIMIT 4")]
        wrote = {r["partner"] for r in conn.execute("SELECT DISTINCT partner FROM gratitude WHERE date = ?", (t.isoformat(),))}
        return {
            "today": t.isoformat(),
            "tasks": {"open_by_assignee": open_by, "overdue": overdue, "next": next_tasks},
            "balance": _balance(conn),
            "gratitude_today": {p: p in wrote for p in PARTNERS},
            "gratitude_streak": _gratitude_streak(conn),
            "on_this_day": _on_this_day(conn),
        }


def _count(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    """Einzelwert-Abfrage (COUNT/SUM); fehlende Zeile oder Tabelle ergibt 0."""
    try:
        row = conn.execute(sql, params).fetchone()
    except sqlite3.OperationalError:
        return 0
    return int(row[0] or 0) if row else 0


@router.get("/api/stats")
def stats(year: Optional[int] = Query(default=None, ge=2000, le=2100)):
    """Zahlen fuer den Rueckblick (ein Kalenderjahr)."""
    year = year or today().year
    y = str(year)
    d_like = f"{y}-%"
    with db() as conn:
        done_by = {r["done_by"] or "?": r["n"] for r in conn.execute(
            "SELECT done_by, COUNT(*) AS n FROM tasks WHERE is_done = 1 AND substr(done_at, 1, 4) = ? GROUP BY done_by", (y,))}
        spent = _count(conn, "SELECT SUM(amount_cents) FROM expenses WHERE kind = 'expense' AND substr(date, 1, 4) = ?", (y,))
        gratitude_by = {r["partner"]: r["n"] for r in conn.execute(
            "SELECT partner, COUNT(*) AS n FROM gratitude WHERE substr(date, 1, 4) = ? GROUP BY partner", (y,))}
        return {
            "year": year,
            "dates_planned": _count(conn, "SELECT COUNT(*) FROM events WHERE date LIKE ?", (d_like,)),
            "photos": _count(conn, "SELECT COUNT(*) FROM photos WHERE substr(created_at, 7, 4) = ?", (y,)),
            "memories": _count(conn, "SELECT COUNT(*) FROM memories WHERE date LIKE ?", (d_like,)),
            "gratitude_entries": sum(gratitude_by.values()),
            "gratitude_by": gratitude_by,
            "tasks_done": sum(done_by.values()),
            "tasks_done_by": done_by,
            "spent_cents": spent,
            "coupons_redeemed": _count(conn, "SELECT COUNT(*) FROM coupons WHERE is_redeemed = 1"),
            "letters_opened": _count(conn, "SELECT COUNT(*) FROM letters WHERE is_opened = 1"),
            "quiz_questions_answered": _count(conn, "SELECT COUNT(DISTINCT question_id) FROM quiz_answers"),
            "watched_together": _count(conn, "SELECT COUNT(*) FROM watchlist WHERE status = 'done'"),
            "bucket_done": _count(conn, "SELECT COUNT(*) FROM bucket_list WHERE is_done = 1"),
            "hugs": _count(conn, "SELECT CAST(value AS INTEGER) FROM profile WHERE key = 'hugs_count'"),
        }


EXPORT_TABLES = ("profile", "events", "meals", "notes", "shopping_list", "bucket_list", "countdown", "moods",
                 "quiz_answers", "coupons", "most_likely", "date_ideas", "letters", "photos",
                 "expenses", "tasks", "memories", "gratitude", "watchlist")


@router.get("/api/export")
def export_all():
    """Komplette Sicherung aller Daten als JSON (Fotos als Dateipfade, die Bilddateien selbst liegen im Upload-Ordner)."""
    import json
    payload: Dict[str, Any] = {"exported_at": _stamp(), "version": 1}
    with db() as conn:
        for table in EXPORT_TABLES:
            try:
                payload[table] = [dict(r) for r in conn.execute(f"SELECT * FROM {table}")]
            except sqlite3.OperationalError:
                payload[table] = []
    filename = f"couple-backup-{today().isoformat()}.json"
    return Response(content=json.dumps(payload, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})
