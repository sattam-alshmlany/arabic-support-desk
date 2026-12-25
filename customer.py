"""The customer's only page: open a ticket, then follow it and talk to the employee."""
import streamlit as st

import tickets
import views
from shared import get_db, get_model
from triage import choose_category, choose_priority


def page():
    code = st.query_params.get("ticket")
    if not code:
        new_ticket()
    elif tickets.find_ticket(get_db(), code):
        my_ticket(code)
    else:
        st.query_params.clear()
        new_ticket(wrong_code=True)


def new_ticket(wrong_code=False):
    with st.container(key="hero"):
        form, print_out = st.columns(2, gap="large", vertical_alignment="center")
    with form:
        st.title("اكتب مشكلتك وخذ رقمك", anchor=False)
        st.html('<p class="lead">توصل على طول للموظف المختص، وتشوف رده هنا.</p>')
        with st.form("new_ticket"):
            customer = st.text_input("الاسم", max_chars=60)
            message = st.text_area(
                "المشكلة", placeholder="مثال: ما أقدر أدخل حسابي من أمس", max_chars=1000, height=130
            )
            sent = st.form_submit_button("افتح التذكرة", type="primary", width="stretch")
        if sent and customer.strip() and message.strip():
            category, confidence = choose_category(get_model(), message)
            priority = choose_priority(message, category)
            code = tickets.add_ticket(
                get_db(), customer.strip(), message.strip(), category, confidence, priority
            )
            st.session_state.just_sent = True
            show_ticket(code)
        elif sent:
            st.warning("اكتب اسمك والمشكلة، ثم افتح التذكرة.")
    with print_out:
        st.html(views.printed_ticket(None))
        with st.form("find_ticket", border=False):
            box, button = st.columns([3, 1], vertical_alignment="bottom")
            code = box.text_input("عندك تذكرة؟ اكتب رمز المتابعة", max_chars=10)
            if button.form_submit_button("تابعها", width="stretch") and code.strip():
                show_ticket(code.strip().upper())
        if wrong_code:
            st.error("ما فيه تذكرة بهذا الرمز. تأكد من الحروف والأرقام وجرّب مرة ثانية.")


def show_ticket(code):
    st.query_params["ticket"] = code
    st.rerun()


def my_ticket(code):
    talk, print_out = st.columns([7, 5], gap="large")
    with talk:
        with st.container(key="thread"):
            show_progress(code)
            answer_box(code)
    with print_out:
        ticket = tickets.find_ticket(get_db(), code)
        hours = tickets.get_targets(get_db())[ticket["priority"]]
        st.html(views.printed_ticket(ticket, hours, printing=st.session_state.pop("just_sent", False)))
        st.html('<p class="note">احتفظ برمز المتابعة، ترجع فيه لتذكرتك من أي جهاز:</p>')
        st.code(ticket["code"], language=None)
        if st.button("افتح تذكرة جديدة", icon=":material/add:"):
            st.query_params.clear()
            st.rerun()


@st.fragment(run_every="8s")
def show_progress(code):
    """Checks for news every few seconds, so an answer appears without a refresh."""
    ticket = tickets.find_ticket(get_db(), code)
    # When the status changes, the rest of the page has to change too.
    if st.session_state.setdefault("seen_status", ticket["status"]) != ticket["status"]:
        st.session_state.seen_status = ticket["status"]
        st.rerun()
    replies = tickets.list_replies(get_db(), ticket["id"])
    st.html(views.steps(ticket["status"]))
    st.html(views.conversation(ticket, replies))
    if ticket["due"]:
        st.html('<p class="note">رسالتك عند الموظف. خلّ الصفحة مفتوحة ويطلع لك رده هنا.</p>')


def answer_box(code):
    ticket = tickets.find_ticket(get_db(), code)
    solved = ticket["status"] == tickets.SOLVED
    with st.form("answer", border=False, clear_on_submit=True):
        text = st.text_area(
            "ما انحلّت؟ اكتب لنا وترجع تذكرتك لنفس الموظف" if solved else "رد على الموظف أو أضف تفاصيل",
            max_chars=1000,
            height=90,
        )
        if st.form_submit_button("إرسال", type="primary") and text.strip():
            tickets.customer_reply(get_db(), ticket["id"], text.strip())
            st.rerun()
    if ticket["replied_at"] and not solved:
        if st.button("انحلّت مشكلتي", icon=":material/check:"):
            tickets.set_status(get_db(), ticket["id"], tickets.SOLVED)
            st.rerun()
