"""The support team: accounts, signing in, and who is available."""
import hashlib
import hmac
import secrets
from datetime import timedelta

from database import now, time_text
from tickets import share_out

EMPLOYEE, SUPERVISOR = "employee", "supervisor"
VIEWER = "viewer"  # sees what the supervisor sees, and changes nothing. Only in the demo
ROLES = {EMPLOYEE: "موظف", SUPERVISOR: "مشرف"}
SIGN_IN_LASTS = timedelta(days=7)
SHORTEST_PASSWORD = 8
ADMIN_NAME = "فيصل"  # to start with. It can be changed in the app


def hash_password(password, salt=None):
    """Passwords are never saved, only a hash that cannot be turned back."""
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{key.hex()}"


def _person(row):
    if row is None:
        return None
    person = dict(row)
    person["departments"] = [name for name in person["departments"].split("|") if name]
    # Accounts without a password are for visitors of the demo.
    person["is_demo"] = person.pop("password") is None
    return person


def add_person(db, username, name, role, departments=(), password=None, share=True):
    with db.transaction() as run:
        run(
            "INSERT INTO users (username, name, role, departments, password) VALUES (%s,%s,%s,%s,%s)",
            (username, name, role, "|".join(departments), password and hash_password(password)),
        )
    if share:
        share_out(db)


def prepare_admin(db, password):
    """Create the account, or give it a password again if the saved one was emptied in the database."""
    with db.transaction() as run:
        row = run("SELECT id, password FROM users WHERE username = 'admin'").fetchone()
        # The first version called this account by its role. Any other name was chosen by its owner.
        run("UPDATE users SET name = %s WHERE username = 'admin' AND name = 'المشرف'", (ADMIN_NAME,))
    if row is None:
        add_person(db, "admin", ADMIN_NAME, SUPERVISOR, password=password)
    elif row["password"] == "":
        set_password(db, row["id"], password)


def set_password(db, person_id, password, keep_token=None):
    """Works from the next sign-in, and signs the person out everywhere except `keep_token`."""
    with db.transaction() as run:
        run("UPDATE users SET password = %s WHERE id = %s", (hash_password(password), person_id))
        run(
            "DELETE FROM sessions WHERE user_id = %s AND token != %s",
            (person_id, _hash_token(keep_token) if keep_token else ""),
        )


def set_name(db, person_id, name):
    with db.transaction() as run:
        run("UPDATE users SET name = %s WHERE id = %s", (name, person_id))


def list_team(db):
    with db.transaction() as run:
        return [_person(row) for row in run("SELECT * FROM users ORDER BY id").fetchall()]


def set_departments(db, person_id, departments):
    with db.transaction() as run:
        run("UPDATE users SET departments = %s WHERE id = %s", ("|".join(departments), person_id))


def set_available(db, person_id, available):
    """An employee who leaves passes on the unsolved tickets. Returns how many moved."""
    with db.transaction() as run:
        run("UPDATE users SET available = %s WHERE id = %s", (int(available), person_id))
    return share_out(db, leaving=None if available else person_id)


# ---------- Signing in ----------


def check_password(db, username, password):
    with db.transaction() as run:
        row = run("SELECT * FROM users WHERE username = %s", (username.strip().lower(),)).fetchone()
    # A wrong name takes as long as a wrong password, so it gives nothing away.
    saved = (row and row["password"]) or hash_password(secrets.token_hex())
    salt = bytes.fromhex(saved.split(":")[0])
    return _person(row) if hmac.compare_digest(hash_password(password, salt), saved) else None


def _hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db, person_id):
    """Returns a secret for the visitor's browser, so a page refresh does not sign them out."""
    token = secrets.token_urlsafe(32)
    with db.transaction() as run:
        run("DELETE FROM sessions WHERE expires_at < %s", (time_text(),))
        run(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (%s,%s,%s)",
            (_hash_token(token), person_id, time_text(now() + SIGN_IN_LASTS)),
        )
    return token


def find_session(db, token):
    with db.transaction() as run:
        row = run(
            "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id"
            " WHERE token = %s AND expires_at > %s",
            (_hash_token(token), time_text()),
        ).fetchone()
    return _person(row)


def end_session(db, token):
    with db.transaction() as run:
        run("DELETE FROM sessions WHERE token = %s", (_hash_token(token),))
