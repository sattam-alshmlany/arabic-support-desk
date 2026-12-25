"""Save and read tickets with SQLite."""
import secrets
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

NEW, WORKING, SOLVED = "جديدة", "قيد المعالجة", "محلولة"
STATUSES = [NEW, WORKING, SOLVED]

TABLES = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    workspace TEXT NOT NULL,
    customer TEXT NOT NULL,
    message TEXT NOT NULL,
    predicted TEXT NOT NULL,
    confidence REAL NOT NULL,
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    solved_at TEXT
);
CREATE TABLE IF NOT EXISTS replies (
    id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""
# Letters and digits that are hard to confuse with each other.
CODE_CHARACTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def connect(path=":memory:"):
    # Streamlit may run one visitor's clicks on different threads, one at a time.
    db = sqlite3.connect(path, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.executescript(TABLES)
    return db


def now():
    """Riyadh time, wherever the server is."""
    return datetime.now(ZoneInfo("Asia/Riyadh")).replace(tzinfo=None)


def _time(moment):
    return (moment or now()).isoformat(timespec="seconds")


def add_ticket(db, workspace, customer, message, category, confidence, priority, at=None):
    """Save a ticket and return the code the customer uses to follow it."""
    code = "".join(secrets.choice(CODE_CHARACTERS) for _ in range(6))
    with db:
        db.execute(
            "INSERT INTO tickets (code, workspace, customer, message, predicted,"
            " confidence, category, priority, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (code, workspace, customer, message, category, confidence, category, priority, NEW, _time(at)),
        )
    return code


def find_ticket(db, code):
    """The code alone is enough, so the customer can follow the ticket from any device."""
    return db.execute("SELECT * FROM tickets WHERE code = ?", (code.strip().upper(),)).fetchone()


def list_tickets(db, workspace):
    """Unsolved first, then by priority, then oldest first."""
    return db.execute(
        "SELECT * FROM tickets WHERE workspace = ? ORDER BY status = 'محلولة',"
        " CASE priority WHEN 'عالية' THEN 0 WHEN 'متوسطة' THEN 1 ELSE 2 END, created_at",
        (workspace,),
    ).fetchall()


def update_ticket(db, ticket_id, category, priority, status, at=None):
    """Save the employee's changes. The solve time is set once and cleared on reopening."""
    with db:
        db.execute(
            "UPDATE tickets SET category = ?, priority = ?, status = ?,"
            " solved_at = CASE WHEN ? = 'محلولة' THEN COALESCE(solved_at, ?) END WHERE id = ?",
            (category, priority, status, status, _time(at), ticket_id),
        )


def add_reply(db, ticket_id, text, at=None):
    """Save a reply. A new ticket moves to 'in progress'."""
    with db:
        db.execute(
            "INSERT INTO replies (ticket_id, text, created_at) VALUES (?,?,?)",
            (ticket_id, text, _time(at)),
        )
        db.execute(
            "UPDATE tickets SET status = ? WHERE id = ? AND status = ?", (WORKING, ticket_id, NEW)
        )


def list_replies(db, ticket_id):
    return db.execute(
        "SELECT * FROM replies WHERE ticket_id = ? ORDER BY id", (ticket_id,)
    ).fetchall()


def statistics(db, workspace):
    row = db.execute(
        "SELECT COUNT(*) AS total,"
        " COALESCE(SUM(status != 'محلولة'), 0) AS unsolved,"
        " COALESCE(SUM(status != 'محلولة' AND priority = 'عالية'), 0) AS urgent,"
        " AVG((julianday(solved_at) - julianday(created_at)) * 24) AS average_hours"
        " FROM tickets WHERE workspace = ?",
        (workspace,),
    ).fetchone()
    return dict(row)
