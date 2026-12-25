"""Connect to the database: PostgreSQL online, or an SQLite file on one computer."""
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

NUMBER = "{number}"  # Each database has its own way to write a number that grows by itself.
TABLES = [
    f"""CREATE TABLE IF NOT EXISTS users (
    id {NUMBER},
    username TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    departments TEXT NOT NULL,
    password TEXT,
    available INTEGER NOT NULL DEFAULT 1
)""",
    f"""CREATE TABLE IF NOT EXISTS tickets (
    id {NUMBER},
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
    f"""CREATE TABLE IF NOT EXISTS replies (
    id {NUMBER},
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
)""",
    """CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    expires_at TEXT NOT NULL
)""",
    "CREATE TABLE IF NOT EXISTS targets (priority TEXT PRIMARY KEY, hours REAL NOT NULL)",
    "CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value REAL NOT NULL)",
    # Every time a ticket changes hands or department: who did it, and why.
    f"""CREATE TABLE IF NOT EXISTS moves (
    id {NUMBER},
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    kind TEXT NOT NULL,
    actor INTEGER NOT NULL REFERENCES users(id),
    from_employee INTEGER REFERENCES users(id),
    to_employee INTEGER REFERENCES users(id),
    old_category TEXT NOT NULL,
    new_category TEXT NOT NULL,
    reason TEXT,
    created_at TEXT NOT NULL
)""",
]
# Added after the first version. A database that already has tickets gets them without losing any.
NEW_COLUMNS = {
    "tickets": {"assignee": "INTEGER REFERENCES users(id)", "demo": "INTEGER", "assigned_at": "TEXT"},
    "replies": {"author": "TEXT", "from_customer": "INTEGER NOT NULL DEFAULT 0", "internal": "INTEGER NOT NULL DEFAULT 0"},
    "moves": {"old_priority": "TEXT"},
}
# Supabase can also put tables on a public web address. This closes it: only the app can read them.
CLOSE_PUBLIC_ACCESS = [
    f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"
    for table in ("users", "tickets", "replies", "sessions", "targets", "settings", "moves")
]


def _create_tables(run, number):
    for table in TABLES:
        run(table.format(number=number))
    for table, columns in NEW_COLUMNS.items():
        existing = {column[0] for column in run(f"SELECT * FROM {table} LIMIT 0").description}
        for name, kind in columns.items():
            if name not in existing:
                run(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


class SQLite:
    def __init__(self, path):
        self.path = path
        with self.transaction() as run:
            _create_tables(run, "INTEGER PRIMARY KEY AUTOINCREMENT")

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
            _create_tables(run, "INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY")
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


def time_text(moment=None):
    return (moment or now()).isoformat(timespec="seconds")
