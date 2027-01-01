"""Authentication screen (Login & Sign Up) with hashed session tokens and strength feedback."""

from __future__ import annotations

import streamlit as st

import db
import utils
from ui import common, storage


def render_auth_page() -> None:
    """Render centered login / sign-up screen for unauthenticated visitors."""
    _, center, _ = st.columns([1, 1.35, 1])
    with center:
        st.markdown(
            """
            <div style="text-align:center; padding: 1.5rem 0 0.75rem 0;">
                <div style="font-size: 2.2rem;">📦</div>
                <h1 style="margin: 0.25rem 0 0.15rem 0; font-size: 1.85rem;">StockFlow Inventory</h1>
                <p style="opacity: 0.7; margin: 0; font-size: 0.95rem;">
                    Real-time inventory tracking, stock ledger &amp; analytics
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        common.show_flash()

        tab_login, tab_signup = st.tabs(["Sign In", "Create Account"])

        with tab_login:
            with st.form("login_form"):
                username = st.text_input("Username", placeholder="Enter your username")
                password = st.text_input("Password", type="password", placeholder="Enter your password")
                remember = st.checkbox(
                    f"Keep me signed in for {db.SESSION_REMEMBER_DAYS} days (default: 3 hours)",
                    value=False,
                )
                submitted = st.form_submit_button("Sign In", type="primary", width="stretch")

                if submitted:
                    ok, user_info, msg = db.authenticate_user(username, password)
                    if ok and user_info:
                        token, expires_at = db.create_session_token(
                            int(user_info["id"]),
                            remember=remember,
                            device_label="Web Browser",
                        )
                        user_info["session_expires_at"] = expires_at
                        st.session_state["logged_in"] = True
                        st.session_state["user"] = user_info
                        st.session_state["session_token"] = token
                        st.session_state.pop("_skip_ls_restore", None)
                        max_age = (
                            db.SESSION_REMEMBER_DAYS * 86400
                            if remember
                            else db.SESSION_DEFAULT_MINUTES * 60
                        )
                        storage.queue_save(token, expires_at, max_age)
                        common.set_flash("success", f"Welcome back, {user_info['full_name']}!")
                        st.rerun()
                    else:
                        st.error(msg)

        with tab_signup:
            st.caption("Minimum 8 characters with at least one letter and one number.")
            full_name = st.text_input("Full Name", placeholder="e.g. Priya Sharma", key="su_name")
            new_user = st.text_input("Username", placeholder="3–40 chars (letters, numbers, . _ -)", key="su_user")
            new_pass = st.text_input("Password", type="password", key="su_pass")
            if new_pass:
                score, label, tips = utils.password_strength(new_pass)
                st.progress(score / 4, text=f"Password strength: **{label}**")
                if tips and score < 4:
                    st.caption("Tip: " + " · ".join(tips))
            confirm_pass = st.text_input("Confirm Password", type="password", key="su_confirm")
            if st.button("Create Account", type="primary", width="stretch", key="su_submit"):
                if new_pass != confirm_pass:
                    st.error("Passwords do not match.")
                else:
                    ok, msg = db.register_user(new_user, new_pass, full_name=full_name)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)
