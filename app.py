"""The frame around every page. Which pages exist depends on who is signed in."""
from html import escape
from pathlib import Path

import streamlit as st
from psycopg import OperationalError

import customer
import staff
import supervisor
import team
from shared import DEMO, current_person, remember_sign_in, save_sign_in, sign_out

# The staff pages each person may open. The first is where they start.
ALLOWED = {
    None: ["sign_in"],
    team.EMPLOYEE: ["inbox"],
    team.SUPERVISOR: ["dashboard", "inbox", "team"],
    team.VIEWER: ["dashboard", "inbox"],
}
# Pages opened from another page, so they are not in the bar.
INSIDE = {"member": "dashboard"}


def main():
    browser_answered = remember_sign_in()
    person = current_person()
    pages = {
        "customer": st.Page(customer.page, title="وصل", url_path="home", default=True),
        "sign_in": st.Page(staff.sign_in_page, title="دخول الفريق", url_path="staff"),
        "dashboard": st.Page(supervisor.dashboard_page, title="لوحة التحكم", url_path="dashboard"),
        "inbox": st.Page(staff.inbox_page, title="التذاكر", url_path="inbox"),
        "team": st.Page(supervisor.team_page, title="الفريق", url_path="team"),
        "member": st.Page(supervisor.member_page, title="صفحة الموظف", url_path="member"),
        "account": st.Page(staff.account_page, title="حسابي", url_path="account"),
    }
    st.session_state.pages = pages
    page = st.navigation(list(pages.values()), position="hidden")
    allowed = ALLOWED[person["role"] if person else None]
    if person and st.session_state.pop("just_signed_in", False):
        st.switch_page(pages[allowed[0]])
    if person and not person["is_demo"]:
        allowed = [*allowed, "account"]
    current = next(name for name, each in pages.items() if each == page)
    if current != "customer" and not browser_answered:
        return
    if current != "customer" and INSIDE.get(current, current) not in allowed:
        # Not signed in, or a page for another role.
        st.switch_page(pages[allowed[0]])

    if current == "customer":
        customer_bar(pages, person)
    else:
        staff_bar(pages, current, person)
    save_sign_in()
    page.run()


def brand():
    st.html('<div class="brand"><i></i><b>وصل</b></div>', width="content")


def customer_bar(pages, person):
    with st.container(key="topbar", horizontal=True, vertical_alignment="center", gap="small"):
        brand()
        if person is None:
            st.page_link(pages["sign_in"], label="دخول فريق الدعم", width="content")
        else:
            st.page_link(pages["inbox"], label="ارجع لبوابة الفريق", width="content")


def staff_bar(pages, current, person):
    current = INSIDE.get(current, current)
    with st.container(key="staffbar", horizontal=True, vertical_alignment="center", gap="small"):
        brand()
        if person is None:
            st.page_link(pages["customer"], label="صفحة العميل", width="content")
            return
        for name in ALLOWED[person["role"]]:
            with st.container(key=f"{'current' if name == current else 'link'}_{name}", width="content"):
                st.page_link(pages[name], width="content")
        role = team.ROLES.get(person["role"], "مشاهدة فقط")
        st.html(f'<p class="who">{escape(person["name"])}، {role}</p>', width="content")
        if not person["is_demo"]:
            with st.container(key=f"{'current' if current == 'account' else 'link'}_account", width="content"):
                st.page_link(pages["account"], width="content")
        if st.button("تسجيل الخروج"):
            sign_out()
            st.switch_page(pages["sign_in"])


st.set_page_config(page_title="وصل | نظام الدعم الفني", page_icon="🎫", layout="wide")
st.html(f"<style>{Path(__file__).with_name('style.css').read_text(encoding='utf-8')}</style>")
try:
    main()
except OperationalError:
    st.error("ما قدرنا نوصل لقاعدة البيانات. جرّب تحدّث الصفحة بعد دقيقة.")
if DEMO:
    st.html('<p class="demo">نسخة تجريبية مشتركة: أي زائر يشوف التذاكر، فلا تكتب بيانات حقيقية.</p>')
