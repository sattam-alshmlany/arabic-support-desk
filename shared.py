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

# Streamlit's free host hides cookies from the app, so the browser keeps the session in its own
# storage and hands it over when the page opens.
browser_memory = st.components.v2.component(
    "browser_memory",
    js="""
    export default function ({ data, setStateValue }) {
      const name = "wasl_session";
      if (data.save === null) setStateValue("token", localStorage.getItem(name) || "");
      else if (data.save) localStorage.setItem(name, data.save);
      else localStorage.removeItem(name);
    }
    """,
)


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


def remember_sign_in():
    """Get the session kept by the browser. Returns False until the browser has answered."""
    if "token" not in st.session_state:
        answer = browser_memory(
            data={"save": None}, default={"token": None}, on_token_change=lambda: None, key="read_memory"
        )
        if answer.token is None:
            return False
        st.session_state.token = answer.token
    return True


def current_person():
    """Read again on every run, so a change to the account applies at once."""
    token = st.session_state.get("token")
    return team.find_session(get_db(), token) if token else None


def sign_in(person):
    st.session_state.token = team.start_session(get_db(), person["id"])
    st.session_state.save_token = True


def sign_out():
    team.end_session(get_db(), st.session_state.token)
    st.session_state.clear()
    st.session_state.token = ""
    st.session_state.save_token = True


def save_sign_in():
    """Tell the browser to keep the new session, or to forget it after signing out."""
    if st.session_state.get("save_token"):
        browser_memory(data={"save": st.session_state.token}, key=f"save_memory_{bool(st.session_state.token)}")


def covered_button(html, label, key):
    """A piece of HTML with an invisible button over all of it."""
    with st.container(key=key):
        st.html(html)
        return st.button(label, key=f"press_{key}")
