import os
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import database
import demo_data
from classifier import load_data, train
from replies import REPLIES
from triage import BASE_PRIORITY, UNSURE, choose_category, choose_priority
from views import counted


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
        connection.execute("DROP TABLE IF EXISTS replies, tickets")
    return link


@pytest.fixture
def db(address):
    return database.connect(address)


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
    assert database.statistics(database.list_tickets(db))["average_hours"] == pytest.approx(4, abs=0.01)
    database.update_ticket(db, *values, database.WORKING)
    assert database.statistics(database.list_tickets(db))["average_hours"] is None
    assert database.statistics(database.list_tickets(db))["unsolved"] == 1


def test_strange_text_is_saved_as_text(db):
    text = "'); DROP TABLE tickets; --"
    assert database.add_ticket(db, "س", text, "شكوى", 0.5, "عالية")["message"] == text


def test_demo_data(db, model):
    demo_data.fill(db, model)
    assert database.statistics(database.list_tickets(db))["total"] == len(demo_data.TICKETS)


def test_ticket_keeps_its_number_after_reconnecting(address):
    first = add(database.connect(address))
    second = add(database.connect(address))
    assert (first["id"], second["id"]) == (1, 2)
    assert database.find_ticket(database.connect(address), first["code"])["id"] == 1


def test_demo_numbers_follow_the_time(db, model):
    demo_data.fill(db, model)
    times = [ticket["created_at"] for ticket in database.list_tickets(db)]
    assert times == sorted(times, reverse=True)


@pytest.fixture
def open_page(address, monkeypatch):
    """Open one page of the app, as a new visitor each time."""
    monkeypatch.setenv("DATABASE_URL", address)
    monkeypatch.setenv("DEMO", "no")
    st.cache_resource.clear()

    def run(page):
        script = Path("app.py").read_text(encoding="utf-8").replace("page.run()", f"{page}()").replace("__file__", repr(str(Path("app.py").resolve())))
        return AppTest.from_string(script, default_timeout=60).run()

    return run


def page_html(app):
    return "".join(part.proto.body for part in app.get("html"))


def button(app, label):
    return next(b for b in app.button if b.label == label)


def test_ticket_goes_from_the_customer_to_the_employee_and_back(open_page):
    customer = open_page("new_ticket_page")
    customer.text_input[0].input("سعد")
    customer.text_area[0].input("ما يفتح معي الموقع من أمس")
    customer.button[0].click().run()
    assert not customer.exception
    assert "<b>1</b>" in page_html(customer)
    assert customer.text_input[0].value == ""
    code = customer.code[0].value

    employee = open_page("inbox_page")
    assert "سعد" in page_html(employee)
    button(employee, "إرسال وإغلاق التذكرة").click().run()
    assert not employee.exception

    visitor = open_page("follow_page")
    visitor.text_input[0].input(code).run()
    assert "استعادة كلمة المرور" in page_html(visitor)
    assert f"<dd>{database.SOLVED}</dd>" in page_html(visitor)


def test_employee_stays_on_the_same_ticket_when_a_new_one_arrives(open_page, db):
    add(db), add(db)
    employee = open_page("inbox_page")
    button(employee, "افتح تذكرة 1").click().run()
    add(db)
    employee.run()
    assert employee.session_state.opened == 1
    assert button(employee, "افتح تذكرة 3")


def test_a_changed_box_is_saved_at_once(open_page, db):
    code = add(db)["code"]
    employee = open_page("inbox_page")
    next(box for box in employee.selectbox if box.label == "الأولوية").select("عالية").run()
    assert database.find_ticket(db, code)["priority"] == "عالية"


def test_dashboard(open_page, db):
    assert not open_page("dashboard_page").exception
    add(db)
    assert open_page("dashboard_page").title[0].value == "تذكرة وحدة تنتظر الحل"


def test_arabic_numbers():
    words = ("تذكرة", "تذكرتين", "تذاكر", "تذكرة")
    assert [counted(n, *words) for n in (1, 2, 3, 11)] == ["تذكرة", "تذكرتين", "3 تذاكر", "11 تذكرة"]


def test_typed_html_stays_as_text(open_page, db):
    database.add_ticket(db, "<b>سعد</b>", "<img src=x>", "شكوى", 0.9, "عالية")
    for page in ("inbox_page", "dashboard_page"):
        html = page_html(open_page(page))
        assert "&lt;img src=x&gt;" in html
        assert "<img" not in html and "<b>سعد" not in html
