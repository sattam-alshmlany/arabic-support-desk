"""Everything that happens to a ticket: opened, given to an employee, answered, solved."""
import secrets
from collections import Counter
from datetime import datetime, timedelta

from database import now, time_text
from triage import PRIORITIES, UNSURE

NEW, WORKING, SOLVED = "جديدة", "قيد المعالجة", "محلولة"
STATUSES = [NEW, WORKING, SOLVED]
# Hours allowed before an employee must answer. The supervisor can change them.
DEFAULT_TARGETS = {"عالية": 1, "متوسطة": 4, "منخفضة": 24}
# Minutes an employee must keep a ticket before passing it on because of the workload.
DEFAULT_TRANSFER_WAIT = 4
# Why a ticket moved. A correction or a return changes the department, the others do not.
CORRECTION, RETURN, WORKLOAD, BY_SUPERVISOR = "correction", "return", "workload", "supervisor"
# Letters and digits that are hard to confuse with each other.
CODE_CHARACTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


# ---------- Who gets the ticket ----------


def choose_employee(run, category, instead_of=None):
    """From the available employees who know the department, the one with the fewest open tickets.

    If they are equal, the one who has received fewer tickets so far. If nobody available knows
    the department, any available employee. None if nobody is available. `instead_of` is an employee
    who is passing the ticket on, chosen only if there is nobody else.
    """
    team = run(
        "SELECT id, departments FROM users WHERE role = 'employee' AND available = 1 ORDER BY id"
    ).fetchall()
    team = [person for person in team if person["id"] != instead_of] or team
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


def assign(run, ticket_id, employee, at=None):
    run(
        "UPDATE tickets SET assignee = %s, assigned_at = %s WHERE id = %s",
        (employee, time_text(at), ticket_id),
    )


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
        " priority, status, created_at, assignee, assigned_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (code, customer, message, category, confidence, category, priority, NEW, time_text(at), employee,
         time_text(at)),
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


def get_targets(db):
    with db.transaction() as run:
        saved = run("SELECT * FROM targets").fetchall()
    return DEFAULT_TARGETS | {row["priority"]: row["hours"] for row in saved}


def set_target(db, priority, hours):
    with db.transaction() as run:
        run("DELETE FROM targets WHERE priority = %s", (priority,))
        run("INSERT INTO targets (priority, hours) VALUES (%s,%s)", (priority, hours))


def get_transfer_wait(db):
    with db.transaction() as run:
        row = run("SELECT value FROM settings WHERE name = 'transfer_wait'").fetchone()
    return int(row["value"]) if row else DEFAULT_TRANSFER_WAIT


def set_transfer_wait(db, minutes):
    with db.transaction() as run:
        save_setting(run, "transfer_wait", minutes)


def save_setting(run, name, value):
    run("DELETE FROM settings WHERE name = %s", (name,))
    run("INSERT INTO settings (name, value) VALUES (%s,%s)", (name, value))


# ---------- Moving a ticket to another employee ----------
#
# A wrong department is corrected at once, and the ticket moves by itself. The employee who gets it
# can say the department was right: it goes back, and the supervisor sees that. Passing a ticket on
# because of the workload is possible only after a while. The deadline never changes.


def _get(run, table, row_id):
    return run(f"SELECT * FROM {table} WHERE id = %s", (row_id,)).fetchone()


def _record(run, ticket, kind, actor, employee, category, reason, note, at=None):
    """Keep the move for the supervisor, and a note in the ticket that only the team sees."""
    time = time_text(at)
    run(
        "INSERT INTO moves (ticket_id, kind, actor, from_employee, to_employee, old_category,"
        " new_category, reason, old_priority, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (ticket["id"], kind, actor, ticket["assignee"], employee, ticket["category"], category, reason,
         ticket["priority"], time),
    )
    run(
        "INSERT INTO replies (ticket_id, text, author, internal, created_at) VALUES (%s,%s,%s,1,%s)",
        (ticket["id"], note, _get(run, "users", actor)["name"], time),
    )


def correct(run, ticket_id, category, actor, at=None):
    ticket = _get(run, "tickets", ticket_id)
    if ticket["category"] == category:
        return
    run("UPDATE tickets SET category = %s WHERE id = %s", (category, ticket_id))
    employee = ticket["assignee"]
    note = f"تغيّر القسم من {ticket['category']} إلى {category}"
    if employee is None or category not in _get(run, "users", employee)["departments"].split("|"):
        employee = choose_employee(run, category, instead_of=employee)
        if employee != ticket["assignee"]:
            assign(run, ticket_id, employee, at)
            note += f"، وانتقلت التذكرة إلى {_get(run, 'users', employee)['name']}"
    _record(run, ticket, CORRECTION, actor, employee, category, None, note, at)


def set_category(db, ticket_id, category, actor):
    """If the ticket's employee does not know the new department, it moves to one who does."""
    with db.transaction() as run:
        correct(run, ticket_id, category, actor)


def _wrong_correction(run, ticket):
    """The correction that brought the ticket to its employee, if they may still send it back."""
    move = run(
        "SELECT * FROM moves WHERE ticket_id = %s ORDER BY id DESC LIMIT 1", (ticket["id"],)
    ).fetchone()
    if (
        move is None
        or move["kind"] != CORRECTION
        or move["actor"] != move["from_employee"]
        or move["from_employee"] == move["to_employee"]
        or move["to_employee"] != ticket["assignee"]
        or move["old_category"] == UNSURE
        or ticket["status"] == SOLVED
    ):
        return None
    answered = run(
        "SELECT id FROM replies WHERE ticket_id = %s AND from_customer = 0 AND internal = 0"
        " AND created_at > %s",
        (ticket["id"], move["created_at"]),
    ).fetchone()
    return None if answered else move


def send_back(run, ticket_id, actor, at=None):
    """The department was right: put it back, and return the ticket to who changed it.

    The customer lost time, so the priority goes up one step and the ticket goes to the top.
    """
    ticket = _get(run, "tickets", ticket_id)
    move = _wrong_correction(run, ticket)
    if move is None:
        return False
    category, employee = move["old_category"], move["from_employee"]
    if not _get(run, "users", employee)["available"]:
        employee = choose_employee(run, category, instead_of=ticket["assignee"])
    priority = PRIORITIES[max(PRIORITIES.index(ticket["priority"]) - 1, 0)]
    run("UPDATE tickets SET category = %s, priority = %s WHERE id = %s", (category, priority, ticket_id))
    assign(run, ticket_id, employee, at)
    note = f"قسم {category} كان صحيح، ورجعت التذكرة إلى {_get(run, 'users', employee)['name']}"
    if priority != ticket["priority"]:
        note += f"، وارتفعت أولويتها إلى {priority} تعويضاً للعميل"
    _record(run, ticket, RETURN, actor, employee, category, None, note, at)
    return True


def return_ticket(db, ticket_id, actor):
    with db.transaction() as run:
        return send_back(run, ticket_id, actor)


def ticket_moves(db, ticket_id):
    """What the pages need to know: the correction to confirm, and whether one was already refused."""
    with db.transaction() as run:
        move = _wrong_correction(run, _get(run, "tickets", ticket_id))
        refused = run(
            "SELECT id FROM moves WHERE ticket_id = %s AND kind = %s", (ticket_id, RETURN)
        ).fetchone()
    return move, refused is not None


def transfer_opens_at(ticket, minutes):
    return datetime.fromisoformat(ticket["assigned_at"] or ticket["created_at"]) + timedelta(minutes=minutes)


def hand_over(run, ticket_id, employee, reason, actor, kind, at=None):
    ticket = _get(run, "tickets", ticket_id)
    assign(run, ticket_id, employee, at)
    note = f"تحولت إلى {_get(run, 'users', employee)['name']}: {reason}"
    _record(run, ticket, kind, actor, employee, ticket["category"], reason, note, at)


def transfer(db, ticket_id, employee, reason, actor, is_supervisor=False):
    """Give the ticket to a colleague. Returns False if it is too early for an employee to do so."""
    wait = get_transfer_wait(db)
    with db.transaction() as run:
        if not is_supervisor and transfer_opens_at(_get(run, "tickets", ticket_id), wait) > now():
            return False
        hand_over(run, ticket_id, employee, reason, actor, BY_SUPERVISOR if is_supervisor else WORKLOAD)
    return True


def list_moves(db):
    """Newest first, with the names of the people. A return also has the correction it refused."""
    with db.transaction() as run:
        rows = run(
            "SELECT moves.*, giver.name AS from_name, taker.name AS to_name, person.name AS actor_name,"
            " tickets.customer FROM moves JOIN tickets ON tickets.id = moves.ticket_id"
            " JOIN users person ON person.id = moves.actor"
            " LEFT JOIN users giver ON giver.id = moves.from_employee"
            " LEFT JOIN users taker ON taker.id = moves.to_employee"
            " ORDER BY moves.created_at DESC, moves.id DESC"
        ).fetchall()
    moves = [dict(row) for row in rows]
    for place, move in enumerate(moves):
        if move["kind"] == RETURN:
            move["refused"] = next(
                each for each in moves[place + 1 :]
                if each["ticket_id"] == move["ticket_id"] and each["kind"] == CORRECTION
            )
    return moves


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
        returns = run("SELECT * FROM moves WHERE kind = %s ORDER BY id", (RETURN,)).fetchall()
    sent_back = {move["ticket_id"]: move for move in returns}
    by_ticket = {}
    for reply in replies:
        by_ticket.setdefault(reply["ticket_id"], []).append(reply)
    return [_describe(dict(row), by_ticket.get(row["id"], []), sent_back.get(row["id"]), targets) for row in rows]


def find_ticket(db, code):
    code = code.strip().upper()
    return next((ticket for ticket in list_tickets(db) if ticket["code"] == code), None)


def _describe(ticket, replies, sent_back, targets):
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
    if ticket["status"] == SOLVED:
        waiting_since = None

    def answer_by(since):
        since = datetime.fromisoformat(since)
        due = since + timedelta(hours=targets[ticket["priority"]])
        if sent_back and datetime.fromisoformat(sent_back["created_at"]) >= since:
            # The higher priority counts from the return. Otherwise the ticket could come back late.
            back = datetime.fromisoformat(sent_back["created_at"])
            due = min(
                since + timedelta(hours=targets[sent_back["old_priority"] or ticket["priority"]]),
                back + timedelta(hours=targets[ticket["priority"]]),
            )
        return due

    ticket["due"] = answer_by(waiting_since) if waiting_since else None
    ticket["late"] = bool(ticket["due"] and ticket["due"] < now())
    ticket["came_back"] = bool(ticket["due"] and sent_back and sent_back["created_at"] >= waiting_since)
    ticket["hours_allowed"] = (
        (ticket["due"] - datetime.fromisoformat(waiting_since)).total_seconds() / 3600 if waiting_since else None
    )
    ticket["on_time"] = (
        datetime.fromisoformat(ticket["replied_at"]) <= answer_by(ticket["created_at"])
        if ticket["replied_at"]
        else None
    )
    return ticket


def hours_between(ticket, end):
    """Hours from opening the ticket until `end`, or None if it has not happened."""
    if not ticket[end]:
        return None
    start = datetime.fromisoformat(ticket["created_at"])
    return (datetime.fromisoformat(ticket[end]) - start).total_seconds() / 3600


def by_urgency(tickets):
    """Tickets that were sent back come first, then the next answer due.

    Tickets that wait for the customer come last.
    """
    return sorted(tickets, key=lambda ticket: (not ticket["came_back"], ticket["due"] or datetime.max))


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
