"""What every page needs: the database, the signed-in person, and small helpers."""
import os
import tempfile

import streamlit as st

import database
import demo_data
import team
from classifier import load_data, train

# Where to save the tickets: a PostgreSQL link, or the path of a file.
st.secrets.load_if_toml_exists()
DATABASE_URL = os.environ.get("DATABASE_URL") or os.path.join(tempfile.gettempdir(), "wasl.db")
# A demo has a made-up team and tickets, open to visitors. Set DEMO=no to use the app for real.
DEMO = os.environ.get("DEMO") != "no"
# The password of the first supervisor account, whose username is "admin".
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
COOKIE = "wasl_session"


@st.cache_resource(show_spinner=False)
def get_model():
    return train(load_data())


@st.cache_resource(show_spinner="نجهّز التذاكر...")
def _connect():
    db = database.connect(DATABASE_URL)
    if ADMIN_PASSWORD and not any(person["username"] == "admin" for person in team.list_team(db)):
        team.add_person(db, "admin", "المشرف", team.SUPERVISOR, password=ADMIN_PASSWORD)
    return db


@st.cache_resource(ttl="1h", show_spinner=False)
def _keep_demo_fresh():
    demo_data.prepare(_connect(), get_model())
    return True


def get_db():
    """Everyone shares the same database, so a new ticket reaches its employee right away."""
    if DEMO:
        _keep_demo_fresh()
    return _connect()


# ---------- The signed-in person ----------


def current_person():
    """Read again on every run, so a change to the account applies at once."""
    token = st.session_state.get("token") or st.context.cookies.get(COOKIE)
    if not token or st.session_state.get("signed_out"):
        return None
    person = team.find_session(get_db(), token)
    if person:
        st.session_state.token = token
    return person


def sign_in(person):
    st.session_state.token = team.start_session(get_db(), person["id"])
    st.session_state.signed_out = False
    st.session_state.save_cookie = True


def sign_out():
    team.end_session(get_db(), st.session_state.token)
    for key in list(st.session_state):
        del st.session_state[key]
    st.session_state.signed_out = True
    st.session_state.save_cookie = True


def save_cookie():
    """Tell the browser to remember or forget the session. The token has only safe characters."""
    if not st.session_state.pop("save_cookie", False):
        return
    token = st.session_state.get("token", "")
    age = int(team.SIGN_IN_LASTS.total_seconds()) if token else 0
    st.html(
        f"<script>document.cookie = '{COOKIE}={token}; path=/; max-age={age}; SameSite=Lax'"
        " + (location.protocol === 'https:' ? '; Secure' : '')</script>",
        unsafe_allow_javascript=True,
    )


def covered_button(html, label, key):
    """A piece of HTML with an invisible button over all of it."""
    with st.container(key=key):
        st.html(html)
        return st.button(label, key=f"press_{key}")
