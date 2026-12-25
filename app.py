import os
import tempfile
from collections import Counter
from datetime import timedelta
from pathlib import Path

import streamlit as st
from psycopg import OperationalError

import database
import demo_data
import views
from classifier import load_data, train
from replies import REPLIES
from triage import PRIORITIES, UNSURE, choose_category, choose_priority

# Where to save the tickets: a PostgreSQL link, or the path of a file.
st.secrets.load_if_toml_exists()
DATABASE_URL = os.environ.get("DATABASE_URL") or os.path.join(tempfile.gettempdir(), "support_desk.db")
# A demo starts with made-up tickets. Set DEMO=no to use the app for real.
DEMO = os.environ.get("DEMO") != "no"
ALL = "الكل"
NEWEST, BY_PRIORITY = "الأحدث أولاً", "الأولوية الأعلى أولاً"
CATEGORIES = [*REPLIES, UNSURE]


@st.cache_resource
def get_model():
    return train(load_data())


@st.cache_resource(show_spinner="نجهّز التذاكر...")
def get_db():
    """Everyone shares the same database, so a new ticket reaches the employee right away."""
    db = database.connect(DATABASE_URL)
    if DEMO and not database.list_tickets(db):
        demo_data.fill(db, get_model())
    return db


# ---------- Customer ----------


def new_ticket_page():
    with st.container(key="hero"):
        form, print_out = st.columns(2, gap="large", vertical_alignment="center")
    with form:
        st.title("اكتب مشكلتك وخذ رقمك", anchor=False)
        st.html('<p class="lead">نحوّلها للقسم المناسب على طول، وتتابع الرد برمز خاص فيك.</p>')
        # A new form after each ticket empties the boxes, so it is not sent twice by mistake.
        with st.form(f"new_ticket_{st.session_state.get('sent_count', 0)}"):
            customer = st.text_input("الاسم", max_chars=60)
            message = st.text_area(
                "المشكلة", placeholder="مثال: ما أقدر أدخل حسابي من أمس", max_chars=1000, height=150
            )
            sent = st.form_submit_button("افتح التذكرة", type="primary", width="stretch")
        if sent and customer.strip() and message.strip():
            open_ticket(customer.strip(), message.strip())
        elif sent:
            st.warning("اكتب اسمك والمشكلة، ثم افتح التذكرة.")
    with print_out:
        code = st.session_state.get("last_code")
        ticket = database.find_ticket(get_db(), code) if code else None
        st.html(views.printed_ticket(ticket, printing=st.session_state.pop("just_sent", False)))
        if ticket:
            st.html('<p class="note">احتفظ بالرمز، تحتاجه عشان تشوف الرد:</p>')
            st.code(ticket["code"], language=None)


def open_ticket(customer, message):
    category, confidence = choose_category(get_model(), message)
    priority = choose_priority(message, category)
    ticket = database.add_ticket(get_db(), customer, message, category, confidence, priority)
    st.session_state.last_code = ticket["code"]
    st.session_state.just_sent = True
    st.session_state.sent_count = st.session_state.get("sent_count", 0) + 1
    st.rerun()


def follow_page():
    st.title("وين وصلت تذكرتك؟", anchor=False)
    with st.container(key="code"):
        code = st.text_input(
            "رمز المتابعة", st.session_state.get("last_code", ""), placeholder="6 حروف وأرقام"
        )
    if code.strip():
        show_progress(code)


@st.fragment(run_every="10s")
def show_progress(code):
    """Checks for news every 10 seconds, so a reply appears without a refresh."""
    ticket = database.find_ticket(get_db(), code)
    if ticket is None:
        st.error("ما فيه تذكرة بهذا الرمز. تأكد من الحروف والأرقام وجرّب مرة ثانية.")
        return
    talk, print_out = st.columns([7, 5], gap="large")
    with talk:
        st.html(views.steps(ticket["status"]))
        replies = database.list_replies(get_db(), ticket["id"])
        st.html(views.conversation(ticket, replies))
        if not replies:
            st.html('<p class="note">ما وصل رد إلى الآن. خلّ الصفحة مفتوحة ويطلع لك هنا.</p>')
    print_out.html(views.printed_ticket(ticket))


# ---------- Employee ----------


def inbox_page():
    tickets = database.list_tickets(get_db())
    if not tickets:
        st.title("صندوق التذاكر", anchor=False)
        st.info("ما فيه تذاكر إلى الآن. أول تذكرة يفتحها عميل تطلع هنا.")
        return
    # Keep the same ticket open when new ones arrive.
    st.session_state.setdefault("opened", tickets[0]["id"])
    ticket = next((t for t in tickets if t["id"] == st.session_state.opened), tickets[0])

    side, thread, details = st.columns([4, 5, 2.6], gap="medium")
    with side:
        ticket_list()
    with thread.container(key="thread"):
        st.html(views.ticket_head(ticket))
        replies = database.list_replies(get_db(), ticket["id"])
        st.html(views.conversation(ticket, replies))
        reply_box(ticket, len(replies))
    with details:
        ticket_details(ticket)


@st.fragment(run_every="10s")
def ticket_list():
    """Checks for new tickets every 10 seconds, without touching the reply being typed."""
    tickets = database.list_tickets(get_db())
    search = st.text_input(
        "بحث", placeholder="ابحث بالاسم أو الرقم أو النص", label_visibility="collapsed", icon=":material/search:"
    ).strip()
    status = st.segmented_control(
        "الحالة", [ALL, *database.STATUSES], default=ALL, label_visibility="collapsed", width="stretch"
    )
    left, right = st.columns(2)
    category = left.selectbox("القسم", [ALL, *CATEGORIES])
    order = right.selectbox("الترتيب", [NEWEST, BY_PRIORITY])

    shown = [
        ticket
        for ticket in tickets
        if status in (ALL, None, ticket["status"])
        and category in (ALL, ticket["category"])
        and (search == str(ticket["id"]) or search in ticket["customer"] or search in ticket["message"])
    ]
    if order == BY_PRIORITY:
        shown.sort(key=lambda ticket: PRIORITIES.index(ticket["priority"]))
    if not shown:
        st.info("ما فيه تذاكر تطابق البحث. غيّر الحالة أو القسم.")
        return
    with st.container(height=560, key="list", border=False):
        for ticket in shown:
            number = ticket["id"]
            with st.container(key=f"row_{number}"):
                st.html(views.ticket_row(ticket, number == st.session_state.opened))
                # An invisible button covers the whole row.
                if st.button(f"افتح تذكرة {number}", key=f"open_{number}"):
                    st.session_state.opened = number
                    st.rerun()


def reply_box(ticket, reply_count):
    number = ticket["id"]
    text = st.text_area(
        "ردك" if reply_count else "رد مقترح، عدّله قبل الإرسال",
        "" if reply_count else REPLIES.get(ticket["category"], ""),
        height=130,
        key=f"reply-{number}-{ticket['category']}-{reply_count}",
    )
    send, send_and_close = st.columns(2)
    sent = send.button("إرسال الرد", type="primary", width="stretch")
    closed = send_and_close.button("إرسال وإغلاق التذكرة", width="stretch")
    if not (sent or closed):
        return
    if not text.strip():
        st.warning("اكتب الرد أول.")
        return
    database.add_reply(get_db(), number, text.strip())
    if closed:
        database.update_ticket(
            get_db(), number, ticket["category"], ticket["priority"], database.SOLVED
        )
    st.toast("انرسل الرد وانغلقت التذكرة." if closed else "انرسل الرد.")
    st.rerun()


def ticket_details(ticket):
    st.html(views.model_guess(ticket))
    # The ticket's values are part of the keys, so the boxes follow a change made elsewhere.
    state = f"{ticket['id']}-{ticket['category']}-{ticket['priority']}-{ticket['status']}"
    keys = [f"{name}-{state}" for name in ("category", "priority", "status")]

    def save():
        database.update_ticket(get_db(), ticket["id"], *(st.session_state[key] for key in keys))
        st.toast("انحفظ التعديل.")

    fields = zip(("القسم", "الأولوية", "الحالة"), (CATEGORIES, PRIORITIES, database.STATUSES), keys)
    for (label, options, key), value in zip(
        fields, (ticket["category"], ticket["priority"], ticket["status"])
    ):
        st.selectbox(label, options, options.index(value), key=key, on_change=save)


def dashboard_page():
    tickets = database.list_tickets(get_db())
    if not tickets:
        st.title("لوحة المتابعة", anchor=False)
        st.info("ما فيه تذاكر إلى الآن. الأرقام تطلع بعد أول تذكرة.")
        return
    numbers = database.statistics(tickets)
    st.title(headline(numbers["unsolved"], numbers["urgent"]), anchor=False)
    sorted_by_model = sum(ticket["predicted"] != UNSURE for ticket in tickets) / len(tickets)
    st.html(
        views.figures(
            {
                "كل التذاكر": numbers["total"],
                "متوسط أول رد": views.duration(numbers["average_reply_hours"]),
                "متوسط وقت الحل": views.duration(numbers["average_hours"]),
                "صنّفها النظام لحاله": f"{sorted_by_model:.0%}",
            }
        )
    )
    right, left = st.columns([7, 5], gap="medium")
    right.html(views.days_chart(last_days(tickets, 14)))
    left.html(views.departments_chart(dict(Counter(t["category"] for t in tickets).most_common())))
    waiting = [t for t in reversed(tickets) if t["status"] != database.SOLVED]
    st.html(views.waiting_list(waiting[:4]))


def headline(unsolved, urgent):
    if not unsolved:
        return "كل التذاكر انحلّت"
    text = views.counted(unsolved, "تذكرة وحدة", "تذكرتين", "تذاكر", "تذكرة") + " تنتظر الحل"
    if urgent:
        text += "، منها " + views.counted(urgent, "وحدة", "ثنتين", "تذاكر", "تذكرة") + " بأولوية عالية"
    return text


def last_days(tickets, count):
    opened = Counter(ticket["created_at"][:10] for ticket in tickets)
    solved = Counter(ticket["solved_at"][:10] for ticket in tickets if ticket["solved_at"])
    days = [database.now().date() - timedelta(days=back) for back in reversed(range(count))]
    return [(f"{day.day}/{day.month}", opened[str(day)], solved[str(day)]) for day in days]


# ---------- Frame around every page ----------

st.set_page_config(page_title="وصل | نظام الدعم الفني", page_icon="🎫", layout="wide")
st.html(f"<style>{Path(__file__).with_name('style.css').read_text(encoding='utf-8')}</style>")
PAGES = [
    st.Page(new_ticket_page, title="افتح تذكرة", url_path="new", default=True),
    st.Page(follow_page, title="تابع تذكرتك", url_path="follow"),
    st.Page(inbox_page, title="صندوق الموظف", url_path="tickets"),
    st.Page(dashboard_page, title="لوحة المتابعة", url_path="dashboard"),
]
page = st.navigation(PAGES, position="hidden")
with st.container(key="topbar", horizontal=True, vertical_alignment="center", gap="small"):
    st.html('<div class="brand"><i></i><b>وصل</b></div>', width="content")
    for number, link in enumerate(PAGES):
        with st.container(key=f"{'current' if link == page else 'link'}_{number}", width="content"):
            st.page_link(link, width="content")
try:
    get_db()
    page.run()
except OperationalError:
    st.error("ما قدرنا نوصل لقاعدة البيانات. جرّب تحدّث الصفحة بعد دقيقة.")
if DEMO:
    st.html('<p class="demo">نسخة تجريبية مشتركة: أي زائر يشوف التذاكر، فلا تكتب بيانات حقيقية.</p>')
