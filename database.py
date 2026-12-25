"""Save and read tickets, in PostgreSQL online or in an SQLite file on one computer."""
import secrets
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

NEW, WORKING, SOLVED = "جديدة", "قيد المعالجة", "محلولة"
STATUSES = [NEW, WORKING, SOLVED]

TABLES = [
    """CREATE TABLE IF NOT EXISTS tickets (
    id {number},
    code TEXT NOT NULL UNIQUE,
    customer TEXT NOT NULL,
    message TEXT NOT NULL,
    predicted TEXT NOT NULL,
    confidence REAL NOT NULL,
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    solved_at TEXT
)""",
    """CREATE TABLE IF NOT EXISTS replies (
    id {number},
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
)""",
]
# Supabase also puts tables on a public web address. This closes it: only the app can read them.
CLOSE_PUBLIC_ACCESS = [
    "ALTER TABLE tickets ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE replies ENABLE ROW LEVEL SECURITY",
]
# Letters and digits that are hard to confuse with each other.
CODE_CHARACTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


class SQLite:
    def __init__(self, path):
        self.path = path
        with self.transaction() as run:
            for table in TABLES:
                run(table.format(number="INTEGER PRIMARY KEY AUTOINCREMENT"))

    @contextmanager
    def transaction(self):
        """Everything inside is saved together, or not at all."""
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.row_factory = sqlite3.Row
            yield lambda sql, values=(): connection.execute(sql.replace("%s", "?"), values)


class PostgreSQL:
    def __init__(self, address):
        # All visitors share a few connections, because the free plan allows a limited number.
        self.pool = ConnectionPool(
            address,
            min_size=1,
            max_size=5,
            timeout=20,
            check=ConnectionPool.check_connection,
            # Supabase's connection pooler does not support prepared statements.
            kwargs={"row_factory": dict_row, "prepare_threshold": None},
            open=False,
        )
        try:
            self.pool.open(wait=True, timeout=20)
        except Exception:
            self.pool.close()
            raise
        with self.transaction() as run:
            for table in TABLES:
                run(table.format(number="INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY"))
            for command in CLOSE_PUBLIC_ACCESS:
                run(command)

    @contextmanager
    def transaction(self):
        """Everything inside is saved together, or not at all."""
        with self.pool.connection() as connection:
            yield connection.execute


def connect(address):
    """address: a PostgreSQL link, or the path of an SQLite file."""
    if str(address).startswith(("postgres://", "postgresql://")):
        return PostgreSQL(address)
    return SQLite(address)


def now():
    """Riyadh time, wherever the server is."""
    return datetime.now(ZoneInfo("Asia/Riyadh")).replace(tzinfo=None)


def _time(moment):
    return (moment or now()).isoformat(timespec="seconds")


def add_ticket(db, customer, message, category, confidence, priority, at=None):
    """Save a ticket and return it with its number (id) and follow-up code."""
    code = "".join(secrets.choice(CODE_CHARACTERS) for _ in range(6))
    with db.transaction() as run:
        run(
            "INSERT INTO tickets (code, customer, message, predicted, confidence,"
            " category, priority, status, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (code, customer, message, category, confidence, category, priority, NEW, _time(at)),
        )
    return find_ticket(db, code)


def find_ticket(db, code):
    with db.transaction() as run:
        return run("SELECT * FROM tickets WHERE code = %s", (code.strip().upper(),)).fetchone()


def list_tickets(db):
    """Newest first, each with the time of its first reply."""
    with db.transaction() as run:
        return run(
            "SELECT tickets.*, (SELECT MIN(created_at) FROM replies WHERE ticket_id = tickets.id)"
            " AS replied_at FROM tickets ORDER BY id DESC"
        ).fetchall()


def update_ticket(db, ticket_id, category, priority, status, at=None):
    """Save the employee's changes. The solve time is set once and cleared on reopening."""
    with db.transaction() as run:
        run(
            "UPDATE tickets SET category = %s, priority = %s, status = %s,"
            " solved_at = CASE WHEN %s = 'محلولة' THEN COALESCE(solved_at, %s) END WHERE id = %s",
            (category, priority, status, status, _time(at), ticket_id),
        )


def add_reply(db, ticket_id, text, at=None):
    """Save a reply. A new ticket moves to 'in progress'."""
    with db.transaction() as run:
        run(
            "INSERT INTO replies (ticket_id, text, created_at) VALUES (%s,%s,%s)",
            (ticket_id, text, _time(at)),
        )
        run(
            "UPDATE tickets SET status = %s WHERE id = %s AND status = %s", (WORKING, ticket_id, NEW)
        )


def list_replies(db, ticket_id):
    with db.transaction() as run:
        return run("SELECT * FROM replies WHERE ticket_id = %s ORDER BY id", (ticket_id,)).fetchall()


def statistics(tickets):
    unsolved = [ticket for ticket in tickets if ticket["status"] != SOLVED]
    return {
        "total": len(tickets),
        "unsolved": len(unsolved),
        "urgent": sum(ticket["priority"] == "عالية" for ticket in unsolved),
        "average_hours": _average_hours(tickets, "solved_at"),
        "average_reply_hours": _average_hours(tickets, "replied_at"),
    }


def _average_hours(tickets, end):
    """Average time from opening until `end`, for the tickets that reached it."""
    hours = [
        (datetime.fromisoformat(t[end]) - datetime.fromisoformat(t["created_at"])).total_seconds() / 3600
        for t in tickets
        if t[end]
    ]
    return sum(hours) / len(hours) if hours else None
