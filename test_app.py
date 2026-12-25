import os
from datetime import timedelta

import psycopg
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import database
import demo_data
import team
import tickets
from classifier import load_data, train
from replies import REPLIES
from triage import BASE_PRIORITY, UNSURE, choose_category, choose_priority
from views import counted

LOGIN, SALARIES, COMPLAINT = "تسجيل الدخول", "الرواتب", "شكوى"


@pytest.fixture(scope="module")
def model():
    return train(load_data())


@pytest.fixture
def address(tmp_path):
    """A new SQLite file, or an emptied PostgreSQL database if TEST_POSTGRES has its link."""
    link = os.environ.get("TEST_POSTGRES")
    if not link:
        return str(tmp_path / "tickets.db")
    with psycopg.connect(link) as connection:
        connection.execute("DROP TABLE IF EXISTS replies, sessions, targets, tickets, users")
    return link


@pytest.fixture
def db(address):
    return database.connect(address)


@pytest.fixture
def people(db):
    """A supervisor, two employees who know LOGIN, and one who knows SALARIES."""
    team.add_person(db, "boss", "المشرف", team.SUPERVISOR, password="boss-password")
    team.add_person(db, "a", "أحمد", team.EMPLOYEE, [LOGIN], "a-password")
    team.add_person(db, "b", "بسام", team.EMPLOYEE, [LOGIN], "b-password")
    team.add_person(db, "c", "جواهر", team.EMPLOYEE, [SALARIES], "c-password")
    return {person["username"]: person["id"] for person in team.list_team(db)}


def add(db, category=LOGIN, priority="متوسطة", at=None, customer="سعد", message="نسيت كلمة المرور"):
    code = tickets.add_ticket(db, customer, message, category, 0.8, priority, at)
    return tickets.find_ticket(db, code)


def again(db, ticket):
    return tickets.find_ticket(db, ticket["code"])


# ---------- Sorting tickets ----------


def test_unclear_message_goes_to_a_person(model):
    assert choose_category(model, "نسيت كلمة المرور")[0] == LOGIN
    assert choose_category(model, "qwerty")[0] == UNSURE


def test_priority():
    assert choose_priority("سؤال بسيط", "استفسار عام") == "منخفضة"
    assert choose_priority("الموضوع عاجل", "استفسار عام") == "عالية"
    assert set(BASE_PRIORITY) == {*REPLIES, UNSURE}


# ---------- Giving tickets to employees ----------


def test_tickets_are_shared_equally_among_those_who_know_the_department(db, people):
    given = [add(db)["employee"] for _ in range(6)]
    assert given.count("أحمد") == given.count("بسام") == 3
    assert add(db, SALARIES)["employee"] == "جواهر"


def test_the_least_busy_employee_gets_the_next_ticket(db, people):
    first, _ = add(db), add(db)
    tickets.staff_reply(db, first["id"], "تم", first["employee"], close=True)
    assert add(db)["employee"] == first["employee"]


def test_unknown_department_goes_to_anyone_available(db, people):
    assert {add(db, COMPLAINT)["employee"] for _ in range(3)} == {"أحمد", "بسام", "جواهر"}


def test_an_employee_who_leaves_passes_on_unsolved_tickets(db, people):
    solved, waiting = add(db), add(db)
    for ticket in (solved, waiting):
        tickets.transfer(db, ticket["id"], people["a"], "له", "المشرف")
    tickets.set_status(db, solved["id"], tickets.SOLVED)
    assert team.set_available(db, people["a"], False) == 1
    assert again(db, waiting)["employee"] == "بسام"
    assert again(db, solved)["employee"] == "أحمد"


def test_tickets_wait_until_someone_is_available(db, people):
    for name in "abc":
        team.set_available(db, people[name], False)
    ticket = add(db)
    assert ticket["employee"] is None
    team.set_available(db, people["b"], True)
    assert again(db, ticket)["employee"] == "بسام"


def test_correcting_the_department_moves_the_ticket(db, people):
    ticket = add(db)
    tickets.set_category(db, ticket["id"], SALARIES)
    assert again(db, ticket)["employee"] == "جواهر"


# ---------- Conversation and deadlines ----------


def test_conversation_goes_back_and_forth(db, people):
    ticket = add(db)
    assert ticket["due"] and ticket["status"] == tickets.NEW
    tickets.staff_reply(db, ticket["id"], "وش رسالة الخطأ؟", "أحمد")
    assert again(db, ticket)["due"] is None  # waiting for the customer
    tickets.customer_reply(db, ticket["id"], "يقول الرمز غلط")
    after = again(db, ticket)
    assert after["due"] and after["employee"] == ticket["employee"]
    assert [reply["from_customer"] for reply in tickets.list_replies(db, ticket["id"])] == [0, 1]


def test_customer_can_open_a_solved_ticket_again(db, people):
    ticket = add(db)
    tickets.staff_reply(db, ticket["id"], "تم", "أحمد", close=True)
    assert again(db, ticket)["solved_at"]
    tickets.customer_reply(db, ticket["id"], "ما زالت المشكلة")
    after = again(db, ticket)
    assert after["status"] == tickets.WORKING and after["solved_at"] is None and after["due"]


def test_late_depends_on_the_priority_and_the_target(db, people):
    two_hours_ago = database.now() - timedelta(hours=2)
    high, normal = add(db, priority="عالية", at=two_hours_ago), add(db, at=two_hours_ago)
    assert high["late"] and not normal["late"]
    assert tickets.by_urgency([normal, high])[0]["id"] == high["id"]
    tickets.set_target(db, "متوسطة", 1)
    assert again(db, normal)["late"]


def test_summary_counts_only_the_period(db, people):
    now = database.now()
    old, new = add(db, at=now - timedelta(days=3)), add(db, at=now - timedelta(hours=3))
    tickets.staff_reply(db, old["id"], "تم", "أحمد", close=True, at=now - timedelta(days=2))
    tickets.staff_reply(db, new["id"], "تم", "أحمد", close=True, at=now - timedelta(hours=1))
    day = tickets.summary(tickets.list_tickets(db), now - timedelta(days=1), now)
    assert (day["opened"], day["solved"], day["on_time"]) == (1, 1, 1)
    assert day["solve_hours"] == pytest.approx(2, abs=0.01)


def test_corrections_of_the_model_are_measured(db, people):
    right, wrong = add(db), add(db)
    tickets.set_category(db, wrong["id"], SALARIES)
    for ticket in (right, wrong):
        tickets.staff_reply(db, ticket["id"], "تم", "أحمد")
    now = database.now()
    result = tickets.summary(tickets.list_tickets(db), now - timedelta(hours=1), now + timedelta(minutes=1))
    assert result["model_right"] == 0.5


def test_transfer_keeps_the_deadline_and_hides_the_note_from_the_customer(db, people):
    ticket = add(db)
    tickets.transfer(db, ticket["id"], people["c"], "يحتاج خبرة في الرواتب", ticket["employee"])
    after = again(db, ticket)
    assert after["employee"] == "جواهر"
    assert after["due"] == ticket["due"] and after["replied_at"] is None
    assert tickets.list_replies(db, ticket["id"]) == []
    assert len(tickets.list_replies(db, ticket["id"], with_notes=True)) == 1


# ---------- Accounts ----------


def test_passwords(db, people):
    assert team.check_password(db, " A ", "a-password")["name"] == "أحمد"
    assert team.check_password(db, "a", "wrong") is None
    assert team.check_password(db, "nobody", "a-password") is None
    with db.transaction() as run:
        assert "a-password" not in str([tuple(dict(row).values()) for row in run("SELECT * FROM users").fetchall()])


def test_demo_accounts_cannot_sign_in_with_a_password(db):
    team.add_person(db, "demo", "تجربة", team.EMPLOYEE)
    assert team.check_password(db, "demo", "") is None


def test_sessions(db, people):
    token = team.start_session(db, people["a"])
    assert team.find_session(db, token)["name"] == "أحمد"
    team.end_session(db, token)
    assert team.find_session(db, token) is None


# ---------- Saving ----------


def test_ticket_keeps_its_number_after_reconnecting(address, db, people):
    ticket = add(db)
    assert again(database.connect(address), ticket)["id"] == ticket["id"]


def test_first_version_of_the_database_is_upgraded(address):
    old = database.connect(address)
    with old.transaction() as run:
        for table in ("replies", "sessions", "targets", "tickets", "users"):
            run(f"DROP TABLE {table}")
        number = "INTEGER PRIMARY KEY" if isinstance(old, database.SQLite) else "INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY"
        for table in database.TABLES[1:3]:
            run(table.format(number=number))
        run(
            "INSERT INTO tickets (code, customer, message, predicted, confidence, category, priority,"
            " status, created_at) VALUES ('ABC234','ليان','متى الراتب','الرواتب',0.9,'الرواتب','متوسطة','جديدة',%s)",
            (database.time_text(),),
        )
    new = database.connect(address)
    team.add_person(new, "c", "جواهر", team.EMPLOYEE, [SALARIES])
    assert tickets.find_ticket(new, "abc234")["employee"] == "جواهر"


def test_demo_starts_again_every_day_and_keeps_real_tickets(db, model):
    demo_data.prepare(db, model)
    real = add(db, customer="ليان")
    count = len(tickets.list_tickets(db))
    demo_ticket = next(ticket for ticket in tickets.list_tickets(db) if ticket["demo"] == 35)
    tickets.staff_reply(db, demo_ticket["id"], "تم", "أنس", close=True)
    with db.transaction() as run:
        run("UPDATE tickets SET created_at = '2026-01-01T00:00:00' WHERE demo IS NOT NULL")
    demo_data.prepare(db, model)
    assert len(tickets.list_tickets(db)) == count
    assert again(db, demo_ticket)["status"] == tickets.NEW
    assert again(db, real)["customer"] == "ليان"


# ---------- Pages ----------


@pytest.fixture
def visit(address, people, monkeypatch):
    """Open the app as a new visitor, signed in as `username` if given."""
    monkeypatch.setenv("DATABASE_URL", address)
    monkeypatch.setenv("DEMO", "no")
    import shared

    monkeypatch.setattr(shared, "DATABASE_URL", address)
    monkeypatch.setattr(shared, "DEMO", False)
    st.cache_resource.clear()

    def run(page, username=None, **query):
        app = AppTest.from_string(
            f"import streamlit as st, staff, supervisor, customer\n{page}()", default_timeout=60
        )
        if username:
            app.session_state.token = team.start_session(shared.get_db(), people[username])
        for name, value in query.items():
            app.query_params[name] = value
        app.run()
        assert not app.exception
        return app

    return run


def html(app):
    return "".join(part.proto.body for part in app.get("html"))


def button(app, label):
    return next(each for each in app.button if each.label == label)


def test_whole_conversation_in_the_pages(visit, db):
    customer = visit("customer.page")
    customer.text_input[0].input("سعد")
    customer.text_area[0].input("ما يفتح معي الموقع من أمس")
    button(customer, "افتح التذكرة").click().run()
    assert not customer.exception
    code = "".join(customer.query_params["ticket"])
    assert code in html(customer)

    username = {"أحمد": "a", "بسام": "b"}[tickets.find_ticket(db, code)["employee"]]
    employee = visit("staff.inbox_page", username)
    employee.text_area[0].input("وش رسالة الخطأ؟")
    button(employee, "إرسال الرد").click().run()
    assert not employee.exception

    customer = visit("customer.page", ticket=code)
    assert "وش رسالة الخطأ؟" in html(customer)
    customer.text_area[0].input("يقول الرمز غلط")
    button(customer, "إرسال").click().run()
    assert "يقول الرمز غلط" in html(visit("staff.inbox_page", username))

    customer = visit("customer.page", ticket=code)
    button(customer, "انحلّت مشكلتي").click().run()
    assert tickets.find_ticket(db, code)["status"] == tickets.SOLVED


def test_employee_sees_only_their_tickets(visit, db, people):
    add(db, SALARIES, customer="فهد")
    assert "فهد" in html(visit("staff.inbox_page", "c"))
    assert "فهد" not in html(visit("staff.inbox_page", "a"))
    assert "فهد" in html(visit("staff.inbox_page", "boss"))


def test_search_by_code_and_confirmed_change(visit, db):
    first, second = add(db, customer="فهد"), add(db, customer="منى")
    page = visit("staff.inbox_page", "boss")
    page.text_input[0].input(second["code"].lower()).run()
    labels = [each.label for each in page.button]
    assert f"افتح تذكرة {second['id']}" in labels and f"افتح تذكرة {first['id']}" not in labels
    opened = next(each for each in (first, second) if each["id"] == page.session_state.opened)
    assert opened["code"] in html(page)
    next(box for box in page.selectbox if box.label == "الأولوية").select("عالية").run()
    assert "انحفظ" in page.success[0].value
    assert again(db, opened)["priority"] == "عالية"


def test_employee_transfers_a_ticket(visit, db):
    ticket = add(db)
    username = {"أحمد": "a", "بسام": "b"}[ticket["employee"]]
    page = visit("staff.inbox_page", username)
    button(page, "حوّل التذكرة").click().run()
    assert again(db, ticket)["employee"] == ticket["employee"]  # a reason is needed
    page.text_area[-1].input("مشغول الآن")
    button(page, "حوّل التذكرة").click().run()
    assert not page.exception
    moved = again(db, ticket)
    assert moved["employee"] in {"أحمد", "بسام"} - {ticket["employee"]}  # who knows the department
    assert "مشغول الآن" in html(visit("staff.inbox_page", {"أحمد": "a", "بسام": "b"}[moved["employee"]]))
    assert "مشغول الآن" not in html(visit("customer.page", ticket=ticket["code"]))


def test_dashboard_with_and_without_tickets(visit, db):
    assert visit("supervisor.dashboard_page", "boss").title[0].value == "كل الردود في وقتها"
    add(db, priority="عالية", at=database.now() - timedelta(hours=2))
    assert visit("supervisor.dashboard_page", "boss").title[0].value == "تذكرة وحدة تأخر الرد عليها"


def test_supervisor_adds_an_employee(visit, db):
    page = visit("supervisor.team_page", "boss")
    page.text_input[0].input("هدى")
    page.text_input[1].input("huda")
    page.text_input[2].input("long-password")
    button(page, "أضف العضو").click().run()
    assert not page.exception
    assert team.check_password(db, "huda", "long-password")["role"] == team.EMPLOYEE


def test_wrong_password_and_then_the_right_one(visit):
    page = visit("staff.sign_in_page")
    page.text_input[0].input("a")
    page.text_input[1].input("wrong")
    button(page, "دخول").click().run()
    assert "غلط" in page.error[0].value
    page.text_input[1].input("a-password")
    button(page, "دخول").click().run()
    assert page.session_state.token


def test_typed_html_stays_as_text(visit, db):
    add(db, customer="<b>سعد</b>", message="<img src=x>")
    for page in ("staff.inbox_page", "supervisor.dashboard_page"):
        shown = html(visit(page, "boss"))
        assert "&lt;img src=x&gt;" in shown
        assert "<img" not in shown and "<b>سعد" not in shown


def test_arabic_numbers():
    words = ("تذكرة", "تذكرتين", "تذاكر", "تذكرة")
    assert [counted(n, *words) for n in (1, 2, 3, 11)] == ["تذكرة", "تذكرتين", "3 تذاكر", "11 تذكرة"]
