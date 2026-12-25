from datetime import datetime, timedelta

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
    return database.add_ticket(db, "a", "سعد", "نسيت كلمة المرور", "تسجيل الدخول", 0.8, "متوسطة", at)


def test_unclear_message_goes_to_a_person(model):
    assert choose_category(model, "نسيت كلمة المرور")[0] == "تسجيل الدخول"
    assert choose_category(model, "qwerty")[0] == UNSURE


def test_priority():
    assert choose_priority("سؤال بسيط", "استفسار عام") == "منخفضة"
    assert choose_priority("الموضوع عاجل", "استفسار عام") == "عالية"
    assert set(BASE_PRIORITY) == {*REPLIES, UNSURE}


def test_find_ticket_ignores_case_and_spaces(db):
    code = add(db)
    assert database.find_ticket(db, f" {code.lower()} ")["customer"] == "سعد"
    assert database.find_ticket(db, "NOPE") is None


def test_reply_starts_the_work(db):
    ticket = database.find_ticket(db, add(db))
    database.add_reply(db, ticket["id"], "أهلاً")
    assert database.find_ticket(db, ticket["code"])["status"] == database.WORKING


def test_solve_time_and_reopening(db):
    start = datetime(2026, 1, 1, 8)
    ticket = database.find_ticket(db, add(db, start))
    values = (ticket["id"], ticket["category"], ticket["priority"])
    database.update_ticket(db, *values, database.SOLVED, start + timedelta(hours=4))
    database.update_ticket(db, *values, database.SOLVED, start + timedelta(hours=9))
    assert database.statistics(db, "a")["average_hours"] == pytest.approx(4, abs=0.01)
    database.update_ticket(db, *values, database.WORKING)
    assert database.statistics(db, "a")["average_hours"] is None
    assert database.statistics(db, "a")["unsolved"] == 1


def test_strange_text_is_saved_as_text(db):
    text = "'); DROP TABLE tickets; --"
    code = database.add_ticket(db, "a", "س", text, "شكوى", 0.5, "عالية")
    assert database.find_ticket(db, code)["message"] == text


def test_demo_data(db, model):
    demo_data.fill(db, "a", model)
    assert database.statistics(db, "a")["total"] == len(demo_data.TICKETS)


def test_visitors_do_not_see_each_other(db):
    code = add(db)
    assert database.list_tickets(db, "b") == []
    assert database.find_ticket(db, code) is not None


def test_ticket_is_still_there_after_reconnecting(tmp_path):
    path = tmp_path / "tickets.db"
    code = add(database.connect(path))
    assert database.find_ticket(database.connect(path), code) is not None


def test_open_a_ticket_in_the_app(tmp_path, monkeypatch):
    monkeypatch.setenv("TICKETS_DB", str(tmp_path / "tickets.db"))
    app = AppTest.from_file("app.py", default_timeout=60).run()
    app.text_input[0].input("سعد")
    app.text_area[0].input("ما يفتح معي الموقع من أمس")
    app.button[0].click().run()
    assert not app.exception
    ticket = database.find_ticket(app.session_state.db, app.code[0].value)
    assert ticket["category"] == "تسجيل الدخول"
