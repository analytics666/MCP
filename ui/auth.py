"""
Simple login for the Streamlit app.

Users are kept in the secrets, never in the code.

  Streamlit Cloud:  App -> Settings -> Secrets, add this line
      LOGIN_USERS = "admin:MyStrongPass1,rahul:AnotherPass2"
  Local run:        the same line in .streamlit/secrets.toml, or  LOGIN_USERS=...  in .env

    - format is  userid:password  separated by commas
    - a password must not contain a comma
    - if LOGIN_USERS is missing, nobody can log in (there is no default password)

Use in app.py:   require_login()   -> shows the login page and stops the app until the user logs in.
"""

import hmac
import math
import os
import time

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

MAX_TRIES = 5       # wrong passwords allowed ...
LOCK_SECONDS = 60   # ... then the login is blocked for this long


def get_users():
    """Read LOGIN_USERS from the Streamlit secrets (or .env) -> {"admin": "MyStrongPass1", ...}"""
    try:
        raw = st.secrets.get("LOGIN_USERS", "")
    except (FileNotFoundError, KeyError):
        raw = ""
    raw = raw or os.getenv("LOGIN_USERS", "")

    users = {}
    for item in str(raw).split(","):
        if ":" in item:
            user_id, password = item.strip().split(":", 1)
            if user_id.strip() and password:
                users[user_id.strip()] = password
    return users


def check_login(user_id, password, users):
    """True only when the user id exists and the password matches."""
    if user_id not in users:
        return False
    # compare_digest takes the same time for right and wrong passwords
    return hmac.compare_digest(password.encode(), users[user_id].encode())


def require_login(on_logout=None):
    """Show the login page until the user is logged in. Call it once, before the rest of the page."""
    if st.session_state.get("user"):
        with st.sidebar:
            st.write(f"👤 **{st.session_state.user}**")
            if st.button("Logout"):
                if on_logout:
                    on_logout()
                st.session_state.clear()   # also clears the chat, so the next person starts fresh
                st.rerun()
        return

    st.title("Aviro")
    st.subheader("Login")

    users = get_users()
    if not users:
        st.error("No users are set up. Add LOGIN_USERS in the app Secrets (userid:password) and reboot the app.")
        st.stop()

    wait = math.ceil(st.session_state.get("locked_until", 0) - time.time())
    if wait > 0:
        st.error(f"Too many wrong attempts. Try again in {wait} seconds.")
        st.stop()

    with st.form("login"):     # a form lets the Enter key submit
        user_id = st.text_input("User ID")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Login", type="primary")

    if submitted:
        if check_login(user_id.strip(), password, users):
            st.session_state.user = user_id.strip()
            st.session_state.fails = 0
            st.rerun()

        st.session_state.fails = st.session_state.get("fails", 0) + 1
        if st.session_state.fails >= MAX_TRIES:
            st.session_state.fails = 0
            st.session_state.locked_until = time.time() + LOCK_SECONDS
            st.rerun()
        st.error("Wrong User ID or Password.")

    st.stop()   # nothing below the login is shown to a user who is not logged in