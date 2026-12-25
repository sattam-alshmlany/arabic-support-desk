"""Everything that happens to a ticket: opened, given to an employee, answered, solved."""
import secrets
from collections import Counter
from datetime import datetime, timedelta

from database import now, time_text
from triage import UNSURE

NEW, WORKING, SOLVED = "جديدة", "قيد المعالجة", "محلولة"
STATUSES = [NEW, WORKING, SOLVED]
# Hours allowed before an employee must answer. The supervisor can change them.
DEFAULT_TARGETS = {"عالية": 1, "متوسطة": 4, "منخفضة": 24}
# Letters and digits that are hard to confuse with each other.
CODE_CHARACTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


# ---------- Who gets the ticket ----------


def choose_employee(run, category):
    """From the available employees who know the department, the one with the fewest open tickets.

    If they are equal, the one who has received fewer tickets so far. If nobody available knows
    the department, any available employee. None if nobody is available.
    """
    team = run(
        "SELECT id, departments FROM users WHERE role = 'employee' AND available = 1 ORDER BY id"
    ).fetchall()
    skilled = [person for person in team if category in person["departments"].split("|")]
    given = run("SELECT assignee, status FROM tickets WHERE assignee IS NOT NULL").fetchall()
    received = Counter(ticket["assignee"] for ticket in given)
    still_open = Counter(ticket["assignee"] for ticket in given if ticket["status"] != SOLVED)
    best = min(
        skilled or team,
        key=lambda person: (still_open[person["id"]], received[person["id"]]),
        default=None,
    )
    return best["id"] if best else None


def assign(run, ticket_id, employee):
    run("UPDATE tickets SET assignee = %s WHERE id = %s", (employee, ticket_id))


def share_out(db, leaving=None):
    """Give out the unsolved tickets that have no employee, or whose employee is leaving."""
    with db.transaction() as run:
        waiting = run(
            "SELECT id, category FROM tickets WHERE status != %s AND"
            " (assignee IS NULL OR assignee = %s) ORDER BY id",
            (SOLVED, leaving or 0),
        ).fetchall()
        for ticket in waiting:
            assign(run, ticket["id"], None)
        for ticket in waiting:
            assign(run, ticket["id"], choose_employee(run, ticket["category"]))
    return len(waiting)


# ---------- Changes ----------


def open_ticket(run, customer, message, category, confidence, priority, at=None):
    code = "".join(secrets.choice(CODE_CHARACTERS) for _ in range(6))
    employee = choose_employee(run, category)
    run(
        "INSERT INTO tickets (code, customer, message, predicted, confidence, category,"
        " priority, status, created_at, assignee) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (code, customer, message, category, confidence, category, priority, NEW, time_text(at), employee),
    )
    return code


def add_ticket(db, customer, message, category, confidence, priority, at=None):
    """Save a ticket, give it to an employee, and return the customer's follow-up code."""
    with db.transaction() as run:
        return open_ticket(run, customer, message, category, confidence, priority, at)


def staff_reply(db, ticket_id, text, author, close=False, at=None):
    with db.transaction() as run:
        run(
            "INSERT INTO replies (ticket_id, text, author, created_at) VALUES (%s,%s,%s,%s)",
            (ticket_id, text, author, time_text(at)),
        )
        _set_status(run, ticket_id, SOLVED if close else WORKING, at)


def customer_reply(db, ticket_id, text, at=None):
    """The ticket waits for its employee again, and opens again if it was solved."""
    with db.transaction() as run:
        ticket = run("SELECT * FROM tickets WHERE id = %s", (ticket_id,)).fetchone()
        run(
            "INSERT INTO replies (ticket_id, text, from_customer, created_at) VALUES (%s,%s,1,%s)",
            (ticket_id, text, time_text(at)),
        )
        if ticket["status"] == SOLVED:
            _set_status(run, ticket_id, WORKING, at)
        employee = run("SELECT available FROM users WHERE id = %s", (ticket["assignee"],)).fetchone()
        if not employee or not employee["available"]:
            assign(run, ticket_id, choose_employee(run, ticket["category"]))


def set_status(db, ticket_id, status):
    with db.transaction() as run:
        _set_status(run, ticket_id, status)


def _set_status(run, ticket_id, status, at=None):
    """The solve time is kept while a ticket stays solved, and cleared when it opens again."""
    run(
        "UPDATE tickets SET status = %s, solved_at ="
        " CASE WHEN %s = 'محلولة' THEN COALESCE(solved_at, %s) END WHERE id = %s",
        (status, status, time_text(at), ticket_id),
    )


def set_priority(db, ticket_id, priority):
    with db.transaction() as run:
        run("UPDATE tickets SET priority = %s WHERE id = %s", (priority, ticket_id))


def set_category(db, ticket_id, category):
    """If the ticket's employee does not know the new department, it moves to one who does."""
    with db.transaction() as run:
        ticket = run("SELECT * FROM tickets WHERE id = %s", (ticket_id,)).fetchone()
        run("UPDATE tickets SET category = %s WHERE id = %s", (category, ticket_id))
        employee = run(
            "SELECT departments FROM users WHERE id = %s", (ticket["assignee"],)
        ).fetchone()
        if not employee or category not in employee["departments"].split("|"):
            assign(run, ticket_id, choose_employee(run, category))


def transfer(db, ticket_id, employee, note, author):
    """Give the ticket to a colleague, with a note that only the team sees. The deadline stays."""
    with db.transaction() as run:
        assign(run, ticket_id, employee)
        run(
            "INSERT INTO replies (ticket_id, text, author, internal, created_at) VALUES (%s,%s,%s,1,%s)",
            (ticket_id, note, author, time_text()),
        )


def get_targets(db):
    with db.transaction() as run:
        saved = run("SELECT * FROM targets").fetchall()
    return DEFAULT_TARGETS | {row["priority"]: row["hours"] for row in saved}


def set_target(db, priority, hours):
    with db.transaction() as run:
        run("DELETE FROM targets WHERE priority = %s", (priority,))
        run("INSERT INTO targets (priority, hours) VALUES (%s,%s)", (priority, hours))


# ---------- Reading ----------


def list_replies(db, ticket_id, with_notes=False):
    """The team's own notes are left out unless asked for, so a customer never gets them."""
    with db.transaction() as run:
        replies = run("SELECT * FROM replies WHERE ticket_id = %s ORDER BY id", (ticket_id,)).fetchall()
    return [reply for reply in replies if with_notes or not reply["internal"]]


def list_tickets(db):
    """Newest first. See `_describe` for what is added to each ticket."""
    targets = get_targets(db)
    with db.transaction() as run:
        rows = run(
            "SELECT tickets.*, users.name AS employee FROM tickets"
            " LEFT JOIN users ON users.id = tickets.assignee ORDER BY tickets.created_at DESC, tickets.id DESC"
        ).fetchall()
        replies = run(
            "SELECT ticket_id, from_customer, created_at FROM replies WHERE internal = 0 ORDER BY id"
        ).fetchall()
    by_ticket = {}
    for reply in replies:
        by_ticket.setdefault(reply["ticket_id"], []).append(reply)
    return [_describe(dict(row), by_ticket.get(row["id"], []), targets) for row in rows]


def find_ticket(db, code):
    code = code.strip().upper()
    return next((ticket for ticket in list_tickets(db) if ticket["code"] == code), None)


def _describe(ticket, replies, targets):
    """Add when it was first answered, and when the next answer is due.

    due is None unless the customer is waiting: either nobody has answered, or the customer
    wrote again after the last answer.
    """
    ticket["replied_at"] = None
    waiting_since = ticket["created_at"]
    for reply in replies:
        if not reply["from_customer"]:
            ticket["replied_at"] = ticket["replied_at"] or reply["created_at"]
            waiting_since = None
        elif waiting_since is None:
            waiting_since = reply["created_at"]
    allowed = timedelta(hours=targets[ticket["priority"]])
    if ticket["status"] == SOLVED:
        waiting_since = None
    ticket["due"] = datetime.fromisoformat(waiting_since) + allowed if waiting_since else None
    ticket["late"] = bool(ticket["due"] and ticket["due"] < now())
    first_answer = hours_between(ticket, "replied_at")
    ticket["on_time"] = None if first_answer is None else first_answer <= targets[ticket["priority"]]
    return ticket


def hours_between(ticket, end):
    """Hours from opening the ticket until `end`, or None if it has not happened."""
    if not ticket[end]:
        return None
    start = datetime.fromisoformat(ticket["created_at"])
    return (datetime.fromisoformat(ticket[end]) - start).total_seconds() / 3600


def by_urgency(tickets):
    """The next answer due comes first. Tickets that wait for the customer come last."""
    return sorted(tickets, key=lambda ticket: ticket["due"] or datetime.max)


def average(values):
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def summary(tickets, start, end):
    """The numbers for the tickets opened or solved between two times."""

    def inside(ticket, field):
        return ticket[field] is not None and time_text(start) < ticket[field] <= time_text(end)

    solved = [ticket for ticket in tickets if inside(ticket, "solved_at")]
    answered = [ticket for ticket in tickets if inside(ticket, "replied_at")]
    return {
        "opened": sum(inside(ticket, "created_at") for ticket in tickets),
        "solved": len(solved),
        "reply_hours": average(hours_between(ticket, "replied_at") for ticket in answered),
        "solve_hours": average(hours_between(ticket, "solved_at") for ticket in solved),
        "on_time": average(ticket["on_time"] for ticket in answered),
        # Of the tickets the model sorted by itself, how many the employees left as they were.
        "model_right": average(
            ticket["category"] == ticket["predicted"] for ticket in answered if ticket["predicted"] != UNSURE
        ),
    }
