"""Made-up team and tickets, so a visitor does not see an empty system.

Every few hours the made-up tickets go back to how they started, with new times. Otherwise they
would all be late. Tickets that visitors open are never changed here.
"""
from datetime import datetime, timedelta

import team
from database import now, time_text
from replies import REPLIES
from tickets import (
    DEFAULT_TARGETS, DEFAULT_TRANSFER_WAIT, NEW, SOLVED, WORKING, WORKLOAD, assign, choose_employee, correct,
    hand_over, open_ticket, save_setting, send_back, share_out,
)
from triage import choose_category, choose_priority

# username, name, role, departments
TEAM = [
    ("demo-1", "مشاعل", team.EMPLOYEE, ["تسجيل الدخول", "استفسار عام"]),
    ("demo-2", "زياد", team.EMPLOYEE, ["تسجيل الدخول", "العقود"]),
    ("demo-3", "لطيفة", team.EMPLOYEE, ["الرواتب", "شكوى"]),
    ("demo-4", "أنس", team.EMPLOYEE, ["الرواتب", "العقود", "شكوى", "استفسار عام"]),
    ("demo-viewer", "زائر", team.VIEWER, []),
]

HOUR, DAY = 60, 24 * 60
# customer, message, minutes ago, minutes until the reply, minutes until solved, a later customer message
TICKETS = [
    ("نورة", "الموقع يقول كلمة السر غلط وأنا متأكد منها", 27 * DAY, 45, 3 * HOUR, None),
    ("فهد", "متى ينزل راتب الشهر هذا", 24 * DAY, 130, 5 * HOUR, None),
    ("ريم", "وين ألقى نسخة من عقدي", 22 * DAY, 300, 8 * HOUR, None),
    ("ماجد", "أوقات الدوام عندكم كم", 19 * DAY, 50, 2 * HOUR, None),
    ("سارة", "لي أسبوع أنتظر الرد ومحد خدمني", 17 * DAY, 95, 20 * HOUR, None),
    ("عبدالله", "رمز الدخول ما وصلني على الجوال", 14 * DAY, 25, 4 * HOUR, None),
    ("هند", "انخصم من راتبي مبلغ وما أعرف السبب", 12 * DAY, 280, 26 * HOUR, None),
    ("تركي", "أبغى ألغي العقد مع الشركة", 10 * DAY, 70, 12 * HOUR, None),
    ("لمى", "كيف أتواصل معكم بالهاتف", 9 * DAY, 20, 1 * HOUR, None),
    ("يوسف", "حسابي مقفل ولازم أدخل اليوم ضروري", 8 * DAY, 15, 2 * HOUR, None),
    ("أمل", "الموظف تعامل معي بأسلوب سيئ", 6 * DAY + 300, 40, 18 * HOUR, None),
    ("بندر", "راتبي ناقص عن العقد", 5 * DAY + 200, 110, 9 * HOUR, None),
    ("جود", "ما أقدر أسجل دخول من الجوال الجديد", 5 * DAY, 35, 3 * HOUR, None),
    ("سلمان", "عقدي انتهى وأبي أجدده", 4 * DAY + 100, 60, 7 * HOUR, None),
    ("منى", "تأخر الراتب عن موعده", 4 * DAY, 30, 5 * HOUR, None),
    ("خالد", "أحد دخل حسابي وأشك إنه اختراق", 3 * DAY + 100, 12, 90, None),
    ("وليد", "أبي أرفع شكوى على تأخير المعاملة", 3 * DAY, 48, 11 * HOUR, None),
    ("دانة", "هل فيه موقف سيارات قريب من فرع جدة", 2 * DAY + 400, 90, 3 * HOUR, None),
    ("راكان", "الصفحة تحمل ببطء", 2 * DAY + 60, 55, 4 * HOUR, None),
    ("شهد", "كيف أعرف رصيد راتبي المتبقي", 2 * DAY, 80, 6 * HOUR, None),
    ("ناصر", "نسيت كلمة المرور والإيميل قديم", 30 * HOUR, 22, 100, None),
    ("غادة", "عقدي فيه مسمى وظيفي غلط", 26 * HOUR, 75, 9 * HOUR, None),
    ("مشعل", "كم تكلفة الخدمة عندكم", 21 * HOUR, 30, 70, None),
    ("العنود", "انحسب علي غياب وأنا كنت مداومة", 17 * HOUR, 65, None, "أرفقت لكم صورة الحضور، متى يتعدل؟"),
    ("سعد", "رقم الآيبان غلط في حسابي", 12 * HOUR, 28, 5 * HOUR, None),
    ("بدر", "أبغى نسخة العقد بالإنجليزي", 9 * HOUR, 50, None, None),
    ("وعد", "الراتب نزل ناقص هذا الشهر", 7 * HOUR, 40, 3 * HOUR, None),
    ("حمد", "أبي أشتكي على موظف الاستقبال", 5 * HOUR, 35, None, None),
    ("رهف", "ما وصلني رمز التحقق", 4 * HOUR, 18, 75, None),
    ("زيد", "هل الخدمة متوفرة خارج الرياض", 3 * HOUR, None, None, None),
    ("ليلى", "وقعت العقد وما ظهر في حسابي", 150, None, None, None),
    ("عادل", "وعدتوني تردون علي وما رد أحد", 85, None, None, None),
    ("مها", "كيف أغير رقم الجوال المسجل", 55, 9, 38, None),
    ("طلال", "متى يصرف بدل السكن", 34, None, None, None),
    ("نجلاء", "حسابي اخترق وتغير رقم الجوال عاجل", 21, None, None, None),
    ("هيثم", "الصفحة تعلق إذا فتحتها من الجوال", 8, None, None, None),
]

# What employees did with some of these tickets, by the customer's name.
CORRECTED = {"سعد": "الرواتب"}  # the model really gets this one wrong
# Changed by mistake to a department the employee does not know, and sent back after this many minutes.
RETURNED = {"غادة": 12, "ليلى": 130}
PASSED_ON = {"مشعل": "عندي تذاكر دخول عاجلة"}
# Change this when the made-up tickets change, so an open site gets the new ones.
VERSION = 3
LASTS = timedelta(hours=3)


def prepare(db, model):
    """Add what is missing, and start the made-up tickets again if the last start is too old."""
    _remove_open_supervisor(db)
    names = {person["username"] for person in team.list_team(db)}
    for username, name, role, departments in TEAM:
        if username not in names:
            # Tickets are given out once the whole team is there.
            team.add_person(db, username, name, role, departments, share=False)
    with db.transaction() as run:
        newest = run("SELECT MAX(created_at) AS at FROM tickets WHERE demo IS NOT NULL").fetchone()["at"]
        version = run("SELECT value FROM settings WHERE name = 'demo_version'").fetchone()
        current = version is not None and version["value"] == VERSION
        if current and newest and datetime.fromisoformat(newest) > now() - LASTS:
            return
        _reset(run, model)
        save_setting(run, "demo_version", VERSION)
    share_out(db)


def _remove_open_supervisor(db):
    """The first version let every visitor in as the supervisor. Now only a password does."""
    with db.transaction() as run:
        open_one = run("SELECT id FROM users WHERE username = 'demo-supervisor'").fetchone()
        if open_one is None:
            return
        run("DELETE FROM sessions WHERE user_id = %s", (open_one["id"],))
        run("UPDATE tickets SET assignee = NULL WHERE assignee = %s", (open_one["id"],))
        admin = run("SELECT id FROM users WHERE username = 'admin'").fetchone()
        if admin:  # What the old account did stays in the log, under the real one.
            run("UPDATE moves SET actor = %s WHERE actor = %s", (admin["id"], open_one["id"]))
            run("DELETE FROM users WHERE id = %s", (open_one["id"],))


def _reset(run, model):
    for username, _, _, departments in TEAM:
        run(
            "UPDATE users SET available = 1, departments = %s WHERE username = %s",
            ("|".join(departments), username),
        )
    for priority, hours in DEFAULT_TARGETS.items():
        run("DELETE FROM targets WHERE priority = %s", (priority,))
        run("INSERT INTO targets (priority, hours) VALUES (%s,%s)", (priority, hours))
    save_setting(run, "transfer_wait", DEFAULT_TRANSFER_WAIT)
    run("UPDATE tickets SET assignee = NULL WHERE demo IS NOT NULL")
    for number, ticket in enumerate(TICKETS):
        _write(run, model, number, *ticket)


def _write(run, model, number, customer, message, ago, reply_after, solve_after, later_message):
    opened = now() - timedelta(minutes=ago)
    category, confidence = choose_category(model, message)
    priority = choose_priority(message, category)
    row = run(
        "SELECT id FROM tickets WHERE demo = %s OR (demo IS NULL AND customer = %s AND message = %s)",
        (number, customer, message),
    ).fetchone()
    if row is None:
        code = open_ticket(run, customer, message, category, confidence, priority, opened)
        row = run("SELECT id FROM tickets WHERE code = %s", (code,)).fetchone()
    assign(run, row["id"], None)
    run("DELETE FROM replies WHERE ticket_id = %s", (row["id"],))
    run("DELETE FROM moves WHERE ticket_id = %s", (row["id"],))
    run(
        "UPDATE tickets SET demo = %s, message = %s, predicted = %s, confidence = %s, category = %s,"
        " priority = %s, status = %s, created_at = %s, solved_at = NULL WHERE id = %s",
        (
            number, message, category, confidence, category, priority, NEW, time_text(opened), row["id"],
        ),
    )
    assign(run, row["id"], choose_employee(run, category), opened)
    employee = _move(run, row["id"], customer, opened)
    category = run("SELECT category FROM tickets WHERE id = %s", (row["id"],)).fetchone()["category"]
    if reply_after:
        name = run("SELECT name FROM users WHERE id = %s", (employee,)).fetchone()
        run(
            "INSERT INTO replies (ticket_id, text, author, created_at) VALUES (%s,%s,%s,%s)",
            (row["id"], REPLIES.get(category, REPLIES["استفسار عام"]), name and name["name"],
             time_text(opened + timedelta(minutes=reply_after))),
        )
    if reply_after:
        solved_at = time_text(opened + timedelta(minutes=solve_after)) if solve_after else None
        status = SOLVED if solve_after else WORKING
        run("UPDATE tickets SET status = %s, solved_at = %s WHERE id = %s", (status, solved_at, row["id"]))
    if later_message:
        run(
            "INSERT INTO replies (ticket_id, text, from_customer, created_at) VALUES (%s,%s,1,%s)",
            (row["id"], later_message, time_text(now() - timedelta(minutes=95))),
        )


def _move(run, ticket_id, customer, opened):
    """Repeat what the employees did with this ticket, and return who has it in the end."""

    def holder():
        return run("SELECT assignee FROM tickets WHERE id = %s", (ticket_id,)).fetchone()["assignee"]

    first = holder()
    if customer in CORRECTED:
        correct(run, ticket_id, CORRECTED[customer], first, opened + timedelta(minutes=5))
    if customer in RETURNED:
        known = run("SELECT departments FROM users WHERE id = %s", (first,)).fetchone()["departments"]
        wrong = next(name for name in REPLIES if name not in known.split("|"))
        sent_back = opened + timedelta(minutes=RETURNED[customer])
        correct(run, ticket_id, wrong, first, sent_back - timedelta(minutes=7))
        send_back(run, ticket_id, holder(), sent_back)
    if customer in PASSED_ON:
        colleague = choose_employee(
            run, run("SELECT category FROM tickets WHERE id = %s", (ticket_id,)).fetchone()["category"], first
        )
        hand_over(run, ticket_id, colleague, PASSED_ON[customer], first, WORKLOAD, opened + timedelta(minutes=8))
    return holder()
