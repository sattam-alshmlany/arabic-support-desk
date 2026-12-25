"""Pages for the supervisor: the dashboard, and the team."""
from collections import Counter
from sqlite3 import IntegrityError

import streamlit as st
from psycopg import errors

import team
import tickets
import views
from database import now, time_text
from replies import REPLIES
from shared import covered_button, current_person, get_db
from staff import ALL, CATEGORIES, LATE, OPEN, PERIODS, SOLVED, WAITING
from triage import PRIORITIES

# How the chart divides each period: number of bars, and what is written under them.
BARS = {"آخر ساعة": (6, "time"), "24 ساعة": (12, "hour"), "7 أيام": (7, "day"), "30 يوم": (15, "day")}

# Hours the supervisor can choose from, and how they are written.
WAITING_TIMES = {
    0.25: "ربع ساعة", 0.5: "نص ساعة", 1: "ساعة", 2: "ساعتين", 4: "4 ساعات", 8: "8 ساعات", 24: "يوم", 48: "يومين",
}


def go_to_inbox(view, period=ALL, category=ALL, employee=ALL, ticket=None):
    """Open the inbox showing exactly the tickets behind a number."""
    st.session_state.inbox_view = view
    st.session_state.inbox_period = period
    st.session_state.inbox_category = category
    st.session_state.inbox_employee = employee
    if ticket:
        st.session_state.opened = ticket
    st.switch_page(st.session_state.pages["inbox"])


def dashboard_page():
    title, period_box, category_box = st.columns([6, 4, 2], vertical_alignment="bottom")
    with title:
        headline()
    period = period_box.segmented_control(
        "المدة", list(PERIODS), default="24 ساعة", key="dashboard_period", width="stretch", required=True
    )
    category = category_box.selectbox("القسم", [ALL, *CATEGORIES], key="dashboard_category")
    numbers(period, category)


@st.fragment(run_every="15s")
def headline():
    late = sum(ticket["late"] for ticket in tickets.list_tickets(get_db()))
    if late:
        text = views.counted(late, "تذكرة وحدة", "تذكرتين", "تذاكر", "تذكرة") + " تأخر الرد عليها"
    else:
        text = "كل الردود في وقتها"
    st.title(text, anchor=False)


@st.fragment(run_every="15s")
def numbers(period, category):
    everything = tickets.by_urgency(tickets.list_tickets(get_db()))
    chosen = [ticket for ticket in everything if category in (ALL, ticket["category"])]
    length = PERIODS[period]
    current = tickets.summary(chosen, now() - length, now())
    before = tickets.summary(chosen, now() - 2 * length, now() - length)

    # Each number opens its tickets.
    tiles = [
        ("متأخرة الآن", sum(ticket["late"] for ticket in chosen), LATE, ALL, "late"),
        ("تنتظر الرد الآن", sum(ticket["due"] is not None for ticket in chosen), WAITING, ALL, ""),
        ("مفتوحة الآن", sum(ticket["status"] != tickets.SOLVED for ticket in chosen), OPEN, ALL, ""),
        (f"انفتحت، {period}", current["opened"], ALL, period, "period"),
        (f"انحلّت، {period}", current["solved"], SOLVED, period, "period"),
    ]
    with st.container(key="tiles"):
        columns = st.columns(len(tiles), gap="small")
    for column, (name, value, view, inbox_period, kind) in zip(columns, tiles):
        with column:
            html = views.tile(name, value, kind if value or kind != "late" else "")
            if covered_button(html, f"اعرض تذاكر: {name}", f"tile_{view}_{inbox_period != ALL}"):
                go_to_inbox(view, inbox_period, category)

    st.html(
        views.measures(
            [
                time_measure("متوسط أول رد", current["reply_hours"], before["reply_hours"]),
                time_measure("متوسط وقت الحل", current["solve_hours"], before["solve_hours"]),
                share_measure("ردود في وقتها", current["on_time"], before["on_time"]),
                share_measure("تصنيف ما احتاج تصحيح", current["model_right"], before["model_right"]),
            ]
        )
    )

    urgent, load = st.columns([6, 5], gap="medium")
    with urgent.container(key="urgent"):
        st.subheader("الأقرب لموعد الرد", anchor=False)
        waiting = [ticket for ticket in chosen if ticket["due"]][:5]
        if not waiting:
            st.html('<p class="note">ما فيه عميل ينتظر رد.</p>')
        for ticket in waiting:
            row = views.ticket_row(ticket, show_employee=True)
            if covered_button(row, f"افتح تذكرة {ticket['id']}", f"row_{ticket['id']}"):
                go_to_inbox(WAITING, category=category, ticket=ticket["id"])
    with load.container(key="team_load"):
        st.subheader("ضغط الفريق", anchor=False)
        team_load(chosen, period, category)

    chart, departments = st.columns([6, 5], gap="medium")
    chart.html(views.period_chart(f"انفتحت وانحلّت، {period}", chart_bars(chosen, period)))
    start = time_text(now() - length)
    opened = Counter(ticket["category"] for ticket in chosen if ticket["created_at"] > start)
    departments.html(views.departments_chart(dict(opened.most_common())))


def time_measure(name, hours, before):
    change = None
    if hours is not None and before:
        percent = round(100 * (hours - before) / before)
        if percent:
            change = f"{'أسرع' if percent < 0 else 'أبطأ'} {abs(percent)}% من المدة اللي قبلها"
    return views.measure(name, views.duration(hours), change, better=bool(change) and hours < before)


def share_measure(name, share, before):
    change = None
    if share is not None and before is not None and round(100 * share) != round(100 * before):
        change = f"كانت {before:.0%} في المدة اللي قبلها"
    value = "لا يوجد بعد" if share is None else f"{share:.0%}"
    return views.measure(name, value, change, better=bool(change) and share > before)


def team_load(chosen, period, category):
    start = time_text(now() - PERIODS[period])
    employees = [person for person in team.list_team(get_db()) if person["role"] == team.EMPLOYEE]
    theirs = {
        person["id"]: [ticket for ticket in chosen if ticket["assignee"] == person["id"]]
        for person in employees
    }
    still_open = {
        number: sum(ticket["status"] != tickets.SOLVED for ticket in given) for number, given in theirs.items()
    }
    for person in employees:
        given = theirs[person["id"]]
        html = views.workload(
            person["name"],
            person["departments"],
            person["available"],
            still_open[person["id"]],
            sum(ticket["late"] for ticket in given),
            sum((ticket["solved_at"] or "") > start for ticket in given),
            views.duration(
                tickets.average(
                    tickets.hours_between(ticket, "replied_at")
                    for ticket in given
                    if (ticket["replied_at"] or "") > start
                )
            ),
            max(still_open.values()),
        )
        if covered_button(html, f"اعرض تذاكر {person['name']}", f"person_{person['id']}"):
            go_to_inbox(OPEN, category=category, employee=person["name"])


def chart_bars(chosen, period):
    count, label = BARS[period]
    step = PERIODS[period] / count
    first = now() - PERIODS[period]
    bars = []
    for number in range(count):
        start, end = first + number * step, first + (number + 1) * step
        part = tickets.summary(chosen, start, end)
        name = f"{end.day}/{end.month}" if label == "day" else end.strftime("%H:%M")
        bars.append((name, part["opened"], part["solved"]))
    return bars


# ---------- Team ----------


def team_page():
    st.title("الفريق وقواعد التوزيع", anchor=False)
    st.html(
        '<p class="lead wide">كل تذكرة تروح لموظف متاح يعرف قسمها، وعنده أقل تذاكر مفتوحة.'
        " إذا صار الموظف غير متاح، تتوزع تذاكره على زملائه.</p>"
    )
    people, rules = st.columns([7, 4], gap="large")
    db = get_db()
    with people:
        for person in team.list_team(db):
            if person["role"] == team.EMPLOYEE:
                employee_card(db, person)
    with rules:
        with st.container(border=True, key="targets"):
            st.subheader("مهلة الرد على العميل", anchor=False)
            saved = tickets.get_targets(db)
            for priority in PRIORITIES:
                key = f"target-{priority}-{saved[priority]}"
                choices = sorted({*WAITING_TIMES, saved[priority]})
                st.selectbox(
                    f"أولوية {priority}", choices, choices.index(saved[priority]), key=key,
                    format_func=lambda hours: WAITING_TIMES.get(hours) or views.duration(hours),
                    on_change=lambda priority=priority, key=key: tickets.set_target(
                        db, priority, st.session_state[key]
                    ),
                )
        add_person_form(db)


def employee_card(db, person):
    number = person["id"]
    available_key = f"available-{number}-{person['available']}"
    departments_key = f"departments-{number}-{'|'.join(person['departments'])}"

    def save_available():
        moved = team.set_available(db, number, st.session_state[available_key])
        if moved:
            st.toast("انتقلت " + views.counted(moved, "تذكرة وحدة", "تذكرتين", "تذاكر", "تذكرة") + ".")

    with st.container(border=True, key=f"employee_{number}"):
        name, toggle = st.columns([3, 1], vertical_alignment="center")
        name.subheader(person["name"], anchor=False)
        toggle.toggle("متاح", bool(person["available"]), key=available_key, on_change=save_available)
        st.multiselect(
            "الأقسام اللي يعرفها", list(REPLIES), person["departments"], key=departments_key,
            placeholder="اختر قسم أو أكثر",
            on_change=lambda: team.set_departments(db, number, st.session_state[departments_key]),
        )


def add_person_form(db):
    with st.container(border=True, key="new_person"):
        st.subheader("أضف عضو للفريق", anchor=False)
        if current_person()["is_demo"]:
            st.html('<p class="note">إضافة الحسابات مقفلة في الحساب التجريبي.</p>')
            return
        with st.form("new_person", border=False, clear_on_submit=True):
            name = st.text_input("الاسم", max_chars=40)
            username = st.text_input("اسم المستخدم (بالإنجليزي)", max_chars=30)
            password = st.text_input("كلمة المرور (8 أحرف أو أكثر)", type="password", autocomplete="new-password")
            role = st.selectbox("الدور", list(team.ROLES), format_func=team.ROLES.get)
            departments = st.multiselect("الأقسام", list(REPLIES), placeholder="اختر قسم أو أكثر")
            if not st.form_submit_button("أضف العضو", type="primary"):
                return
        if not name.strip() or not username.strip() or len(password) < 8:
            st.warning("اكتب الاسم واسم المستخدم، وكلمة مرور من 8 أحرف أو أكثر.")
            return
        try:
            team.add_person(db, username.strip().lower(), name.strip(), role, departments, password)
        except (IntegrityError, errors.UniqueViolation):
            st.error("اسم المستخدم مأخوذ. اختر اسم ثاني.")
            return
        st.toast("انضاف العضو.")
        st.rerun()
