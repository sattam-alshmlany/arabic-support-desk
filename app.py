import html
import os
import tempfile

import altair as alt
import pandas as pd
import streamlit as st

import database
import demo_data
from classifier import load_data, train
from replies import REPLIES
from triage import PRIORITIES, UNSURE, choose_category, choose_priority

# Set TICKETS_DB to use the app for real. Without it, the app is a demo with made-up tickets.
TICKETS_DB = os.environ.get("TICKETS_DB")
DEMO_DB = os.path.join(tempfile.gettempdir(), "support_desk.db")
NEWEST, BY_PRIORITY = "الأحدث أولاً", "الأولوية الأعلى أولاً"
CATEGORIES = [*REPLIES, UNSURE]
STYLE = """<style>
.stMain, .stSidebar, .stTextArea textarea, .stTextInput input {direction: rtl; text-align: right;}
.stMain [data-testid="stMarkdownContainer"], .stMain [data-testid="stCaptionContainer"], .stMain h1, .stMain h2, .stMain h3 {text-align: right;}
.stMain .stMarkdown, .stMain .stHeading, .stMain [data-testid="stCaptionContainer"], .stMain .stElementContainer {width: 100%;}
[data-testid="stMetricValue"], [data-testid="stMetricLabel"] {text-align: right;}
.stVegaLiteChart {direction: ltr;}
.typed {margin: 0; white-space: pre-wrap; overflow-wrap: anywhere;}
.tickets {max-height: 340px; overflow: auto; border: 1px solid #d5dcdb; border-radius: 8px;}
.tickets table {width: 100%; border-collapse: collapse;}
.tickets th, .tickets td {padding: 8px 12px; text-align: right; white-space: nowrap;}
.tickets th {position: sticky; top: 0; background: #f1f5f4; font-weight: 600;}
.tickets td {border-top: 1px solid #e6ebea;}
</style>"""


@st.cache_resource
def get_model():
    return train(load_data())


@st.cache_resource
def prepare_database():
    """Run once when the app starts: add the made-up tickets if the demo is empty."""
    db = database.connect(TICKETS_DB or DEMO_DB)
    if not TICKETS_DB and not database.list_tickets(db):
        demo_data.fill(db, get_model())
    db.close()


def get_db():
    """Everyone uses the same file, so a new ticket reaches the employee right away."""
    if "db" not in st.session_state:
        prepare_database()
        st.session_state.db = database.connect(TICKETS_DB or DEMO_DB)
    return st.session_state.db


def show_time(text):
    return text.replace("T", " ")[:16]


def show_text(text):
    """Show what people typed as it is: no links, images or formatting."""
    st.html(f'<p class="typed">{html.escape(text)}</p>')


def new_ticket_page():
    st.title("افتح تذكرة دعم", anchor=False)
    st.write("اكتب مشكلتك، والنظام يحوّلها للقسم المناسب ويعطيك رمز متابعة.")
    # A new form after each ticket empties the boxes, so it is not sent twice by mistake.
    with st.form(f"new_ticket_{st.session_state.get('sent_count', 0)}"):
        customer = st.text_input("الاسم", max_chars=60)
        message = st.text_area(
            "المشكلة", placeholder="مثال: ما أقدر أدخل حسابي من أمس", max_chars=1000
        )
        sent = st.form_submit_button("إرسال", type="primary")
    if sent and customer.strip() and message.strip():
        category, confidence = choose_category(get_model(), message)
        priority = choose_priority(message, category)
        ticket = database.add_ticket(
            get_db(), customer.strip(), message.strip(), category, confidence, priority
        )
        st.session_state.last_code = ticket["code"]
        st.session_state.sent_count = st.session_state.get("sent_count", 0) + 1
        st.rerun()
    elif sent:
        st.warning("اكتب اسمك والمشكلة.")
    elif "last_code" in st.session_state:
        show_confirmation(database.find_ticket(get_db(), st.session_state.last_code))


def show_confirmation(ticket):
    st.success(f"وصلتنا تذكرتك رقم {ticket['id']}. احتفظ برمز المتابعة:")
    st.code(ticket["code"], language=None)
    if ticket["category"] == UNSURE:
        st.info("النظام غير متأكد من نوع المشكلة، وبيحددها موظف.")
    else:
        st.info(f"القسم: {ticket['category']} · الأولوية: {ticket['priority']}")


def follow_page():
    st.title("تابع تذكرتك", anchor=False)
    code = st.text_input("رمز المتابعة", st.session_state.get("last_code", ""))
    if not code.strip():
        return
    ticket = database.find_ticket(get_db(), code)
    if ticket is None:
        st.error("ما لقينا تذكرة بهذا الرمز. تأكد منه وجرّب مرة ثانية.")
        return
    st.subheader(f"تذكرة {ticket['id']} · {ticket['status']}", anchor=False)
    st.caption(f"القسم: {ticket['category']} · فُتحت {show_time(ticket['created_at'])}")
    with st.chat_message("user"):
        show_text(ticket["message"])
    if not show_replies(ticket):
        st.info("ما فيه رد إلى الآن.")


def show_replies(ticket):
    replies = database.list_replies(get_db(), ticket["id"])
    for reply in replies:
        with st.chat_message("assistant"):
            show_text(reply["text"])
            st.caption(show_time(reply["created_at"]))
    return len(replies)


def staff_page():
    st.title("تذاكر الدعم", anchor=False)
    boxes = st.columns(3)
    status = boxes[0].selectbox("الحالة", ["الكل", *database.STATUSES])
    category = boxes[1].selectbox("القسم", ["الكل", *CATEGORIES])
    order = boxes[2].selectbox("الترتيب", [NEWEST, BY_PRIORITY])
    st.button("تحديث القائمة", icon=":material/refresh:")

    tickets = [
        ticket
        for ticket in database.list_tickets(get_db())
        if status in ("الكل", ticket["status"]) and category in ("الكل", ticket["category"])
    ]
    if order == BY_PRIORITY:
        tickets.sort(key=lambda ticket: PRIORITIES.index(ticket["priority"]))
    if not tickets:
        st.info("ما فيه تذاكر بهذا الفلتر.")
        return

    table = pd.DataFrame(
        {
            "رقم": ticket["id"],
            "العميل": ticket["customer"][:20],
            "المشكلة": ticket["message"][:50],
            "القسم": ticket["category"],
            "الأولوية": ticket["priority"],
            "الحالة": ticket["status"],
            "وقت الفتح": show_time(ticket["created_at"]),
        }
        for ticket in tickets
    )
    # to_html escapes the text, so nothing typed by a visitor runs in the page.
    st.html(f'<div class="tickets">{table.to_html(index=False, border=0)}</div>')

    by_id = {ticket["id"]: ticket for ticket in tickets}
    numbers = list(by_id)
    opened = st.session_state.get("opened_ticket")
    st.session_state.opened_ticket = st.selectbox(
        "افتح تذكرة",
        numbers,
        # Stay on the same ticket when the list changes.
        index=numbers.index(opened) if opened in by_id else 0,
        format_func=lambda number: f"{number} - {by_id[number]['customer']}: {by_id[number]['message'][:60]}",
    )
    show_ticket(by_id[st.session_state.opened_ticket])


def show_ticket(ticket):
    number = ticket["id"]
    with st.container(border=True):
        st.subheader(f"تذكرة {number}", anchor=False)
        show_text(f"{ticket['customer']}: {ticket['message']}")
        st.caption(
            f"فُتحت {show_time(ticket['created_at'])} · رمز المتابعة {ticket['code']}"
            f" · توقع النموذج: {ticket['predicted']} · الثقة {ticket['confidence']:.0%}"
        )
        reply_count = show_replies(ticket)

        # The ticket's values are part of the keys, so the boxes follow a change made elsewhere.
        state = f"{number}-{ticket['category']}-{ticket['priority']}-{ticket['status']}"
        boxes = st.columns(3)
        category = boxes[0].selectbox(
            "القسم", CATEGORIES, CATEGORIES.index(ticket["category"]), key=f"category-{state}"
        )
        priority = boxes[1].selectbox(
            "الأولوية", PRIORITIES, PRIORITIES.index(ticket["priority"]), key=f"priority-{state}"
        )
        status = boxes[2].selectbox(
            "الحالة", database.STATUSES, database.STATUSES.index(ticket["status"]), key=f"status-{state}"
        )
        if st.button("حفظ التعديل"):
            database.update_ticket(get_db(), number, category, priority, status)
            st.toast("انحفظ التعديل.")
            st.rerun()

        text = st.text_area(
            "الرد" if reply_count else "الرد (اقتراح جاهز، عدّله قبل الإرسال)",
            "" if reply_count else REPLIES.get(category, ""),
            height=120,
            key=f"reply-{number}-{category}-{reply_count}",
        )
        if st.button("إرسال الرد", type="primary"):
            if text.strip():
                # Save the boxes too, so a change made before replying is not lost.
                database.update_ticket(get_db(), number, category, priority, status)
                database.add_reply(get_db(), number, text.strip())
                st.toast("انرسل الرد.")
                st.rerun()
            else:
                st.warning("اكتب الرد أول.")


def bar_chart(counts, title):
    st.subheader(title, anchor=False)
    data = counts.rename_axis("الاسم").reset_index(name="العدد")
    bars = alt.Chart(data).encode(
        x=alt.X("العدد:Q", axis=None, sort="descending"),
        y=alt.Y("الاسم:N", sort="-x", title=None, axis=alt.Axis(labelFontSize=14, labelOverlap=False, orient="right", ticks=False, domain=False)),
    )
    st.altair_chart(
        bars.mark_bar(color="#0f766e", cornerRadius=3, height=20)
        + bars.mark_text(align="right", dx=-6, fontSize=14).encode(text="العدد:Q"),
        width="stretch",
        height=40 * len(data) + 20,
    )


def dashboard_page():
    st.title("لوحة المتابعة", anchor=False)
    numbers = database.statistics(get_db())
    if not numbers["total"]:
        st.info("ما فيه تذاكر إلى الآن.")
        return
    hours = numbers["average_hours"]
    boxes = st.columns(4)
    boxes[0].metric("كل التذاكر", numbers["total"])
    boxes[1].metric("غير محلولة", numbers["unsolved"])
    boxes[2].metric("أولوية عالية وغير محلولة", numbers["urgent"])
    boxes[3].metric("متوسط وقت الحل", "-" if hours is None else f"{hours:.1f} ساعة")

    tickets = pd.DataFrame([dict(ticket) for ticket in database.list_tickets(get_db())])
    left, right = st.columns(2)
    with left:
        bar_chart(tickets["category"].value_counts(), "حسب القسم")
    with right:
        bar_chart(tickets["status"].value_counts(), "حسب الحالة")


st.set_page_config(page_title="Arabic Support Desk", page_icon="🎫", layout="wide")
st.markdown(STYLE, unsafe_allow_html=True)
page = st.navigation(
    {
        "العميل": [
            st.Page(new_ticket_page, title="تذكرة جديدة", icon=":material/add_circle:", url_path="new", default=True),
            st.Page(follow_page, title="متابعة تذكرة", icon=":material/search:", url_path="follow"),
        ],
        "الموظف": [
            st.Page(staff_page, title="التذاكر", icon=":material/inbox:", url_path="tickets"),
            st.Page(dashboard_page, title="لوحة المتابعة", icon=":material/bar_chart:", url_path="dashboard"),
        ],
    }
)
if not TICKETS_DB:
    st.sidebar.caption("نسخة تجريبية مشتركة: أي زائر يشوف التذاكر، فلا تكتب بيانات حقيقية.")
page.run()
