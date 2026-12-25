from datetime import datetime, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import database
import demo_data
from classifier import load_data, train
from replies import REPLIES
from triage import BASE_PRIORITY, UNSURE, choose_category, choose_priority


@pytest.fixture(scope="module")
def model():
    return train(load_data())


@pytest.fixture
def db():
    return database.connect()


def add(db, at=None):
    return database.add_ticket(db, "سعد", "نسيت كلمة المرور", "تسجيل الدخول", 0.8, "متوسطة", at)


def test_unclear_message_goes_to_a_person(model):
    assert choose_category(model, "نسيت كلمة المرور")[0] == "تسجيل الدخول"
    assert choose_category(model, "qwerty")[0] == UNSURE


def test_priority():
    assert choose_priority("سؤال بسيط", "استفسار عام") == "منخفضة"
    assert choose_priority("الموضوع عاجل", "استفسار عام") == "عالية"
    assert set(BASE_PRIORITY) == {*REPLIES, UNSURE}


def test_find_ticket_ignores_case_and_spaces(db):
    code = add(db)["code"]
    assert database.find_ticket(db, f" {code.lower()} ")["customer"] == "سعد"
    assert database.find_ticket(db, "NOPE") is None


def test_reply_starts_the_work(db):
    ticket = add(db)
    database.add_reply(db, ticket["id"], "أهلاً")
    assert database.find_ticket(db, ticket["code"])["status"] == database.WORKING


def test_solve_time_and_reopening(db):
    start = datetime(2026, 1, 1, 8)
    ticket = add(db, start)
    values = (ticket["id"], ticket["category"], ticket["priority"])
    database.update_ticket(db, *values, database.SOLVED, start + timedelta(hours=4))
    database.update_ticket(db, *values, database.SOLVED, start + timedelta(hours=9))
    assert database.statistics(db)["average_hours"] == pytest.approx(4, abs=0.01)
    database.update_ticket(db, *values, database.WORKING)
    assert database.statistics(db)["average_hours"] is None
    assert database.statistics(db)["unsolved"] == 1


def test_strange_text_is_saved_as_text(db):
    text = "'); DROP TABLE tickets; --"
    assert database.add_ticket(db, "س", text, "شكوى", 0.5, "عالية")["message"] == text


def test_demo_data(db, model):
    demo_data.fill(db, model)
    assert database.statistics(db)["total"] == len(demo_data.TICKETS)


def test_ticket_keeps_its_number_after_reconnecting(tmp_path):
    path = tmp_path / "tickets.db"
    first = add(database.connect(path))
    second = add(database.connect(path))
    assert (first["id"], second["id"]) == (1, 2)
    assert database.find_ticket(database.connect(path), first["code"])["id"] == 1


def test_demo_numbers_follow_the_time(db, model):
    demo_data.fill(db, model)
    times = [ticket["created_at"] for ticket in database.list_tickets(db)]
    assert times == sorted(times, reverse=True)


@pytest.fixture
def open_page(tmp_path, monkeypatch):
    """Open one page of the app, as a new visitor each time."""
    monkeypatch.setenv("TICKETS_DB", str(tmp_path / "tickets.db"))

    def run(page):
        script = Path("app.py").read_text(encoding="utf-8").replace("page.run()", f"{page}()")
        return AppTest.from_string(script, default_timeout=60).run()

    return run


def test_ticket_goes_from_the_customer_to_the_employee_and_back(open_page):
    customer = open_page("new_ticket_page")
    customer.text_input[0].input("سعد")
    customer.text_area[0].input("ما يفتح معي الموقع من أمس")
    customer.button[0].click().run()
    assert not customer.exception
    assert "رقم 1." in customer.success[0].value
    assert customer.text_input[0].value == ""
    code = customer.code[0].value

    employee = open_page("staff_page")
    assert employee.subheader[0].value == "تذكرة 1"
    employee.selectbox[-1].select(database.SOLVED).run()
    next(b for b in employee.button if b.label == "إرسال الرد").click().run()
    assert not employee.exception

    visitor = open_page("follow_page")
    visitor.text_input[0].input(code).run()
    assert visitor.subheader[0].value == f"تذكرة 1 · {database.SOLVED}"
    assert any("استعادة كلمة المرور" in part.proto.body for part in visitor.get("html"))


def test_employee_stays_on_the_same_ticket_when_a_new_one_arrives(open_page, tmp_path):
    db = database.connect(tmp_path / "tickets.db")
    add(db), add(db)
    employee = open_page("staff_page")
    employee.selectbox[3].select(1).run()
    add(db)
    employee.run()
    assert employee.selectbox[3].value == 1
    assert len(employee.selectbox[3].options) == 3


def test_typed_html_stays_as_text(open_page, tmp_path):
    db = database.connect(tmp_path / "tickets.db")
    database.add_ticket(db, "<b>سعد</b>", "<img src=x>", "شكوى", 0.9, "عالية")
    page = "".join(part.proto.body for part in open_page("staff_page").get("html"))
    assert "&lt;img src=x&gt;" in page
    assert "<img" not in page and "<b>" not in page
