import os
import secrets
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
DEMO_DB = os.path.join(tempfile.gettempdir(), "support_desk_demo.db")
CATEGORIES = [*REPLIES, UNSURE]
STYLE = """<style>
.stMain, .stSidebar, .stTextArea textarea, .stTextInput input {direction: rtl; text-align: right;}
.stMain [data-testid="stMarkdownContainer"], .stMain [data-testid="stCaptionContainer"], .stMain h1, .stMain h2, .stMain h3 {text-align: right;}
.stMain .stMarkdown, .stMain .stHeading, .stMain [data-testid="stCaptionContainer"], .stMain .stElementContainer {width: 100%;}
[data-testid="stMetricValue"], [data-testid="stMetricLabel"] {text-align: right;}
.stVegaLiteChart, .stDataFrame {direction: ltr;}
</style>"""


@st.cache_resource
def get_model():
    return train(load_data())


def get_db():
    """Tickets are saved in a file, so they survive a page refresh."""
    if "db" not in st.session_state:
        st.session_state.db = database.connect(TICKETS_DB or DEMO_DB)
    return st.session_state.db


def get_workspace():
    """In the demo, each visitor works on separate tickets. The address bar remembers which."""
    if TICKETS_DB:
        return "main"
    if "workspace" not in st.session_state:
        st.session_state.workspace = st.query_params.get("visitor") or secrets.token_urlsafe(8)
        if not database.list_tickets(get_db(), st.session_state.workspace):
            demo_data.fill(get_db(), st.session_state.workspace, get_model())
    st.query_params["visitor"] = st.session_state.workspace
    return st.session_state.workspace


def show_time(text):
    return text.replace("T", " ")[:16]


def new_ticket_page():
    st.title("افتح تذكرة دعم", anchor=False)
    st.write("اكتب مشكلتك، والنظام يحوّلها للقسم المناسب ويعطيك رمز متابعة.")
    with st.form("new_ticket"):
        customer = st.text_input("الاسم", max_chars=60)
        message = st.text_area(
            "المشكلة", placeholder="مثال: ما أقدر أدخل حسابي من أمس", max_chars=1000
        )
        sent = st.form_submit_button("إرسال", type="primary")
    if not sent:
        return
    if not customer.strip() or not message.strip():
        st.warning("اكتب اسمك والمشكلة.")
        return
    category, confidence = choose_category(get_model(), message)
    priority = choose_priority(message, category)
    code = database.add_ticket(
        get_db(), get_workspace(), customer.strip(), message.strip(),
        category, confidence, priority,
    )
    st.success("وصلتنا تذكرتك. احتفظ برمز المتابعة:")
    st.code(code, language=None)
    if category == UNSURE:
        st.info("النظام غير متأكد من نوع المشكلة، وبيحددها موظف.")
    else:
        st.info(f"القسم: {category} · الأولوية: {priority}")


def follow_page():
    st.title("تابع تذكرتك", anchor=False)
    code = st.text_input("رمز المتابعة", max_chars=10)
    if not code.strip():
        return
    ticket = database.find_ticket(get_db(), code)
    if ticket is None:
        st.error("ما لقينا تذكرة بهذا الرمز. تأكد منه وجرّب مرة ثانية.")
        return
    st.subheader(f"الحالة: {ticket['status']}", anchor=False)
    st.caption(f"القسم: {ticket['category']} · فُتحت {show_time(ticket['created_at'])}")
    with st.chat_message("user"):
        st.write(ticket["message"])
    replies = database.list_replies(get_db(), ticket["id"])
    for reply in replies:
        with st.chat_message("assistant"):
            st.write(reply["text"])
            st.caption(show_time(reply["created_at"]))
    if not replies:
        st.info("ما فيه رد إلى الآن.")


def staff_page():
    st.title("تذاكر الدعم", anchor=False)
    left, right = st.columns(2)
    statuses = left.multiselect(
        "الحالة", database.STATUSES, default=[database.NEW, database.WORKING], placeholder="الكل"
    )
    categories = right.multiselect("القسم", CATEGORIES, placeholder="الكل")
    tickets = [
        ticket
        for ticket in database.list_tickets(get_db(), get_workspace())
        if (not statuses or ticket["status"] in statuses)
        and (not categories or ticket["category"] in categories)
    ]
    if not tickets:
        st.info("ما فيه تذاكر بهذا الفلتر.")
        return

    by_id = {ticket["id"]: ticket for ticket in tickets}
    # Columns are listed left to right, so the table reads right to left.
    st.dataframe(
        pd.DataFrame(
            {
                "الحالة": ticket["status"],
                "الأولوية": ticket["priority"],
                "القسم": ticket["category"],
                "المشكلة": ticket["message"],
                "العميل": ticket["customer"],
                "رقم": ticket["id"],
            }
            for ticket in tickets
        ),
        hide_index=True,
        width="stretch",
        column_config={"المشكلة": st.column_config.TextColumn(width="medium")},
    )
    ticket_id = st.selectbox(
        "افتح تذكرة",
        list(by_id),
        format_func=lambda number: f"{number} - {by_id[number]['customer']}: {by_id[number]['message'][:60]}",
    )
    show_ticket(by_id[ticket_id])


def show_ticket(ticket):
    number = ticket["id"]
    with st.container(border=True):
        st.subheader(f"تذكرة {number} · {ticket['customer']}", anchor=False)
        st.write(ticket["message"])
        st.caption(
            f"فُتحت {show_time(ticket['created_at'])} · رمز المتابعة {ticket['code']} · توقع النموذج: {ticket['predicted']}"
            f" · الثقة {ticket['confidence']:.0%}"
        )
        for reply in database.list_replies(get_db(), number):
            with st.chat_message("assistant"):
                st.write(reply["text"])
                st.caption(show_time(reply["created_at"]))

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

        count = len(database.list_replies(get_db(), number))
        text = st.text_area(
            "الرد (اقتراح جاهز، عدّله قبل الإرسال)",
            "" if count else REPLIES.get(ticket["category"], ""),
            height=120,
            key=f"reply-{number}-{ticket['category']}-{count}",
        )
        if st.button("إرسال الرد", type="primary"):
            if text.strip():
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
    numbers = database.statistics(get_db(), get_workspace())
    if not numbers["total"]:
        st.info("ما فيه تذاكر إلى الآن.")
        return
    hours = numbers["average_hours"]
    boxes = st.columns(4)
    boxes[0].metric("كل التذاكر", numbers["total"])
    boxes[1].metric("غير محلولة", numbers["unsolved"])
    boxes[2].metric("عاجلة غير محلولة", numbers["urgent"])
    boxes[3].metric("متوسط وقت الحل", "-" if hours is None else f"{hours:.1f} ساعة")

    tickets = pd.DataFrame([dict(ticket) for ticket in database.list_tickets(get_db(), get_workspace())])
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
get_workspace()
if not TICKETS_DB:
    st.sidebar.caption("نسخة تجريبية، لا تكتب فيها بيانات حقيقية. تذكرتك محفوظة برمزها، وقد تنمسح إذا أُعيد تشغيل الموقع.")
page.run()
