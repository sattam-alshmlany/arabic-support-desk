"""Pages for the support team: signing in, and the inbox."""
from datetime import timedelta
from html import escape

import streamlit as st

import team
import tickets
import views
from database import now, time_text
from replies import REPLIES
from shared import DEMO, covered_button, current_person, get_db, sign_in
from triage import PRIORITIES, UNSURE

CATEGORIES = [*REPLIES, UNSURE]
ALL = "الكل"
NOBODY = "بدون موظف"
OPEN, WAITING, LATE, SOLVED = "مفتوحة", "تنتظر الرد", "متأخرة", "محلولة"
VIEWS = {
    OPEN: lambda ticket: ticket["status"] != tickets.SOLVED,
    WAITING: lambda ticket: ticket["due"] is not None,
    LATE: lambda ticket: ticket["late"],
    SOLVED: lambda ticket: ticket["status"] == tickets.SOLVED,
    ALL: lambda ticket: True,
}
PERIODS = {
    "آخر ساعة": timedelta(hours=1),
    "24 ساعة": timedelta(days=1),
    "7 أيام": timedelta(days=7),
    "30 يوم": timedelta(days=30),
}
MAX_TRIES = 5


@st.cache_resource
def failed_tries():
    """Wrong passwords for each username, forgotten after a while."""
    return {}


def sign_in_page():
    welcome, form = st.columns(2, gap="large", vertical_alignment="top")
    with welcome:
        st.title("بوابة فريق الدعم", anchor=False)
        st.html(
            '<p class="lead">كل تذكرة توصل للموظف المختص الأقل ضغطاً، ولها موعد رد.'
            " والمشرف يشوف وين التأخير ويتصرف.</p>"
        )
    with form:
        if DEMO:
            demo_accounts()
        with st.form("sign_in"):
            st.subheader("تسجيل الدخول", anchor=False)
            username = st.text_input("اسم المستخدم", autocomplete="username")
            password = st.text_input("كلمة المرور", type="password", autocomplete="current-password")
            sent = st.form_submit_button("دخول", type="primary", width="stretch")
        if sent:
            check(username.strip().lower(), password)


def demo_accounts():
    people = [person for person in team.list_team(get_db()) if person["is_demo"]]
    viewer = next((person for person in people if person["role"] == team.VIEWER), None)
    with st.container(border=True, key="demo_accounts"):
        st.subheader("جرّب النظام بحساب تجريبي", anchor=False)
        if viewer:
            st.html('<p class="note">للمشاهدة فقط، بدون تغيير</p>')
            if st.button("شوف لوحة المشرف", icon=":material/visibility:", type="primary", width="stretch"):
                sign_in(viewer)
                st.rerun()
        st.html('<p class="note">أو ادخل كأحد الموظفين</p>')
        with st.container(horizontal=True, gap="small"):
            for person in people:
                if person["role"] == team.EMPLOYEE and st.button(person["name"], width="stretch"):
                    sign_in(person)
                    st.rerun()


def right_password(username, password, wrong_message):
    """The person, or None after saying what is wrong."""
    tries = [time for time in failed_tries().get(username, []) if time > now() - timedelta(minutes=5)]
    if len(tries) >= MAX_TRIES:
        st.error("محاولات كثيرة. جرّب بعد 5 دقائق.")
        return None
    person = team.check_password(get_db(), username, password)
    if person is None:
        failed_tries()[username] = [*tries, now()]
        st.error(wrong_message)
    return person


def check(username, password):
    person = right_password(username, password, "اسم المستخدم أو كلمة المرور غلط.")
    if person:
        sign_in(person)
        st.rerun()


# ---------- The person's own account ----------


def account_page():
    person, db = current_person(), get_db()
    st.title("حسابي", anchor=False)
    details, password = st.columns(2, gap="large")
    with details.container(border=True, key="account_details"):
        st.subheader("بياناتي", anchor=False)
        st.html(f'<p class="note">اسم المستخدم: <b class="code">{escape(person["username"])}</b></p>')
        with st.form("name", border=False):
            name = st.text_input("الاسم اللي يظهر للفريق والعملاء", person["name"], max_chars=40)
            if st.form_submit_button("احفظ الاسم") and name.strip():
                team.set_name(db, person["id"], name.strip())
                st.session_state.account_saved = "انحفظ الاسم."
                st.rerun()
    with password.container(border=True, key="account_password"):
        st.subheader("تغيير كلمة المرور", anchor=False)
        with st.form("password", border=False, clear_on_submit=True):
            old = st.text_input("كلمة المرور الحالية", type="password", autocomplete="current-password")
            new = st.text_input("كلمة المرور الجديدة (8 أحرف أو أكثر)", type="password", autocomplete="new-password")
            again = st.text_input("اكتب الجديدة مرة ثانية", type="password", autocomplete="new-password")
            sent = st.form_submit_button("غيّر كلمة المرور", type="primary")
        if sent:
            change_password(person, old, new, again)
    if message := st.session_state.pop("account_saved", None):
        st.success(message, icon=":material/check_circle:")


def change_password(person, old, new, again):
    if len(new) < team.SHORTEST_PASSWORD:
        st.error("كلمة المرور الجديدة قصيرة. اكتب 8 أحرف أو أكثر.")
    elif new != again:
        st.error("الكلمتان الجديدتان مو متطابقتين. اكتبهم مرة ثانية.")
    elif right_password(person["username"], old, "كلمة المرور الحالية غلط."):
        team.set_password(get_db(), person["id"], new, keep_token=st.session_state.token)
        st.session_state.account_saved = "تغيرت كلمة المرور. القديمة ما عادت تشتغل، وانقفل حسابك من الأجهزة الثانية."
        st.rerun()


# ---------- Inbox ----------


def visible_tickets(person):
    """An employee sees only their own tickets. The supervisor sees all of them."""
    everything = tickets.by_urgency(tickets.list_tickets(get_db()))
    if person["role"] != team.EMPLOYEE:
        return everything
    return [ticket for ticket in everything if ticket["assignee"] == person["id"]]


def inbox_page():
    person = current_person()
    mine = visible_tickets(person)
    if not mine:
        st.title("ما عندك تذاكر", anchor=False)
        st.html('<p class="lead">أول تذكرة توصلك تطلع هنا لحالها.</p>')
        wait_for_first_ticket()
        return
    ticket = next((each for each in mine if each["id"] == st.session_state.get("opened")), mine[0])
    st.session_state.opened = ticket["id"]

    side, thread, details = st.columns([4, 5, 2.6], gap="medium")
    with side:
        ticket_list()
    with thread.container(key="thread"):
        messages(ticket["id"])
        confirm_department(ticket, person)
        if person["role"] != team.VIEWER:
            reply_box(ticket, person)
    with details:
        if person["role"] == team.VIEWER:
            st.html(views.model_guess(ticket))
            st.html(views.ticket_facts(ticket))
        else:
            ticket_details(ticket, person)


@st.fragment(run_every="8s")
def wait_for_first_ticket():
    if visible_tickets(current_person()):
        st.rerun()


@st.fragment(run_every="8s")
def messages(ticket_id):
    ticket = next(each for each in tickets.list_tickets(get_db()) if each["id"] == ticket_id)
    # With the code, a viewer could write in the customer's name.
    st.html(views.ticket_head(ticket, with_code=current_person()["role"] != team.VIEWER))
    replies = tickets.list_replies(get_db(), ticket_id, with_notes=True)
    st.html(views.conversation(ticket, replies))


def matches(ticket, search):
    return (
        search.upper() in (str(ticket["id"]), ticket["code"])
        or search in ticket["customer"]
        or search in ticket["message"]
    )


@st.fragment(run_every="8s")
def ticket_list():
    """Checks for new tickets every few seconds, without touching the reply being typed."""
    person = current_person()
    if person is None:
        st.rerun()
    sees_all = person["role"] != team.EMPLOYEE
    st.session_state.setdefault("inbox_view", OPEN)
    search = st.text_input(
        "بحث", placeholder="ابحث بالاسم أو الرقم أو رمز المتابعة", label_visibility="collapsed", icon=":material/search:"
    ).strip()
    view = st.segmented_control(
        "العرض", list(VIEWS), key="inbox_view", label_visibility="collapsed", width="stretch"
    )
    left, right = st.columns(2)
    category = left.selectbox("القسم", [ALL, *CATEGORIES], key="inbox_category")
    if sees_all:
        names = [each["name"] for each in team.list_team(get_db()) if each["role"] == team.EMPLOYEE]
        employee = right.selectbox("الموظف", [ALL, *names, NOBODY], key="inbox_employee")
        period = st.selectbox("المدة", [ALL, *PERIODS], key="inbox_period")
    else:
        employee = ALL
        period = right.selectbox("المدة", [ALL, *PERIODS], key="inbox_period")

    start = time_text(now() - PERIODS[period]) if period != ALL else ""
    time_field = "solved_at" if view == SOLVED else "created_at"
    shown = [
        ticket
        for ticket in visible_tickets(person)
        if VIEWS[view or ALL](ticket)
        and category in (ALL, ticket["category"])
        and employee in (ALL, ticket["employee"] or NOBODY)
        and ticket[time_field] > start
        and matches(ticket, search)
    ]
    if not shown:
        st.info("ما فيه تذاكر هنا. غيّر العرض أو الفلاتر.")
        return
    with st.container(height=520, key="list", border=False):
        for ticket in shown:
            number = ticket["id"]
            row = views.ticket_row(ticket, number == st.session_state.get("opened"), sees_all)
            if covered_button(row, f"افتح تذكرة {number}", f"row_{number}"):
                st.session_state.opened = number
                st.session_state.pop("saved", None)
                st.rerun()


def confirm_department(ticket, person):
    """Shown to an employee who got the ticket because a colleague changed its department."""
    move, _ = tickets.ticket_moves(get_db(), ticket["id"])
    if move is None or person["id"] != ticket["assignee"]:
        return
    names = {each["id"]: each["name"] for each in team.list_team(get_db())}
    with st.container(border=True, key="confirm_department"):
        st.html(
            f'<p class="typed">وصلتك من <b>{escape(names[move["from_employee"]])}</b> بعد تغيير القسم'
            f" من <b>{move['old_category']}</b> إلى <b>{move['new_category']}</b>."
            " إذا كان القسم الأول هو الصحيح، رجّعها.</p>"
        )
        if st.button("القسم كان صحيح، رجّعها", icon=":material/undo:", width="stretch"):
            tickets.return_ticket(get_db(), ticket["id"], person["id"])
            st.toast(f"رجعت التذكرة {ticket['id']} إلى {names[move['from_employee']]}.")
            st.rerun()


def reply_box(ticket, person):
    number = ticket["id"]
    first = ticket["replied_at"] is None
    replies = len(tickets.list_replies(get_db(), number))
    text = st.text_area(
        "رد مقترح، عدّله قبل الإرسال" if first else "ردك",
        REPLIES.get(ticket["category"], "") if first else "",
        height=120,
        key=f"reply-{number}-{ticket['category'] if first else ''}-{replies}",
    )
    send, send_and_close = st.columns(2)
    sent = send.button("إرسال الرد", type="primary", width="stretch")
    closed = send_and_close.button("إرسال وإغلاق التذكرة", width="stretch")
    if not (sent or closed):
        return
    if not text.strip():
        st.warning("اكتب الرد أول.")
        return
    tickets.staff_reply(get_db(), number, text.strip(), person["name"], close=closed)
    st.toast("انرسل الرد وانغلقت التذكرة." if closed else "انرسل الرد. التذكرة تنتظر العميل.")
    if closed:
        # Go straight to the next ticket that needs an answer.
        st.session_state.opened = next(
            (each["id"] for each in visible_tickets(person) if each["due"]), number
        )
    st.rerun()


def ticket_details(ticket, person):
    db, number = get_db(), ticket["id"]
    st.html(views.model_guess(ticket))
    _, refused = tickets.ticket_moves(db, number)
    is_supervisor = person["role"] == team.SUPERVISOR
    locked = refused and not is_supervisor
    if locked:
        st.html('<p class="note">زميلك أكد إن القسم صحيح. لو تشوفه غلط، المشرف يقدر يغيّره.</p>')
    else:
        st.html('<p class="note">التصنيف غلط؟ غيّر القسم، وتنتقل للمختص على طول.</p>')

    # The ticket's value is part of each key, so the box follows a change made elsewhere.
    def box(label, options, value, save, disabled=False):
        key = f"{label}-{number}-{value}"

        def change():
            st.session_state.saved = (number, save(st.session_state[key]) or f"انحفظ التغيير: {label}")

        st.selectbox(label, options, options.index(value), key=key, on_change=change, disabled=disabled)

    def save_category(category):
        tickets.set_category(db, number, category, person["id"])
        after = next(each for each in tickets.list_tickets(db) if each["id"] == number)
        if after["assignee"] != ticket["assignee"]:
            message = f"انحفظ القسم، وانتقلت التذكرة إلى {after['employee']}"
            st.toast(message)  # The ticket may leave this person's list, so say it here too.
            return message

    # A person cannot move a ticket to "not sorted", only out of it.
    categories = [each for each in CATEGORIES if each != UNSURE or ticket["category"] == UNSURE]
    box("القسم", categories, ticket["category"], save_category, disabled=locked)
    box("الأولوية", PRIORITIES, ticket["priority"], lambda value: tickets.set_priority(db, number, value))
    box("الحالة", tickets.STATUSES, ticket["status"], lambda value: tickets.set_status(db, number, value))
    transfer_box(ticket, person)
    saved_number, message = st.session_state.get("saved", (None, None))
    if saved_number == number:
        st.success(message, icon=":material/check_circle:")


def transfer_box(ticket, person):
    """An employee can pass a ticket on because of the workload only after keeping it for a while."""
    opens = tickets.transfer_opens_at(ticket, tickets.get_transfer_wait(get_db()))
    if ticket["status"] == tickets.SOLVED:
        return
    if person["role"] != team.SUPERVISOR and opens > now():
        countdown(opens)
        return
    db, number = get_db(), ticket["id"]
    colleagues = {
        each["id"]: each
        for each in team.list_team(db)
        if each["role"] == team.EMPLOYEE and each["available"] and each["id"] != ticket["assignee"]
    }

    def describe(colleague):
        knows = ticket["category"] in colleagues[colleague]["departments"]
        return colleagues[colleague]["name"] + (f"، يعرف {ticket['category']}" if knows else "")

    # Those who know the department come first.
    choices = sorted(colleagues, key=lambda each: ticket["category"] not in colleagues[each]["departments"])
    with st.popover("حوّل التذكرة لزميل", icon=":material/forward:", width="stretch"):
        if not choices:
            st.html('<p class="note">ما فيه زميل متاح الآن.</p>')
            return
        with st.form(f"transfer-{number}-{ticket['assignee']}", border=False):
            colleague = st.selectbox("الزميل", choices, format_func=describe)
            reason = st.text_area("سبب التحويل (يشوفه الفريق والمشرف، مو العميل)", max_chars=300, height=90)
            sent = st.form_submit_button("حوّل التذكرة", type="primary", width="stretch")
        if sent and not reason.strip():
            st.warning("اكتب السبب، عشان زميلك يعرف وش المطلوب.")
        elif sent:
            name = colleagues[colleague]["name"]
            is_supervisor = person["role"] == team.SUPERVISOR
            tickets.transfer(db, number, colleague, reason.strip(), person["id"], is_supervisor)
            st.session_state.saved = (number, f"انتقلت التذكرة إلى {name}")
            st.toast(f"انتقلت التذكرة {number} إلى {name}.")
            st.rerun()


@st.fragment(run_every="5s")
def countdown(opens):
    seconds = (opens - now()).total_seconds()
    if seconds <= 0:
        st.rerun()
    st.button("حوّل التذكرة لزميل", icon=":material/lock_clock:", disabled=True, width="stretch")
    st.html(f'<p class="note">التحويل بسبب الضغط يتفتح بعد {views.duration(seconds / 3600)}.</p>')
