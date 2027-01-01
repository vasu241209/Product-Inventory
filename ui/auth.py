"""Authentication screen (Login & Sign Up)."""

from __future__ import annotations

import streamlit as st

import db
from ui import common


def render_auth_page() -> None:
    """Render centered login / sign-up screen for unauthenticated visitors."""
    left, center, right = st.columns([1, 1.35, 1])
    with center:
        st.markdown(
            """
            <div style="text-align:center; padding: 1.5rem 0 0.75rem 0;">
                <div style="font-size: 2.2rem;">📦</div>
                <h1 style="margin: 0.25rem 0 0.15rem 0; font-size: 1.85rem;">StockFlow Inventory</h1>
                <p style="color: #64748b; margin: 0; font-size: 0.95rem;">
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
                submitted = st.form_submit_button("Sign In", type="primary", width="stretch")

                if submitted:
                    ok, user_info, msg = db.authenticate_user(username, password)
                    if ok and user_info:
                        st.session_state["logged_in"] = True
                        st.session_state["user"] = user_info
                        common.set_flash("success", f"Welcome back, {user_info['full_name']}!")
                        st.rerun()
                    else:
                        st.error(msg)

        with tab_signup:
            st.caption("Password must be at least 8 characters with at least one letter and one number.")
            with st.form("signup_form"):
                full_name = st.text_input("Full Name", placeholder="e.g. Priya Sharma")
                new_user = st.text_input("Username", placeholder="3–40 chars (letters, numbers, . _ -)")
                new_pass = st.text_input("Password", type="password")
                confirm_pass = st.text_input("Confirm Password", type="password")
                signup_btn = st.form_submit_button("Create Account", width="stretch")

                if signup_btn:
                    if new_pass != confirm_pass:
                        st.error("Passwords do not match.")
                    else:
                        ok, msg = db.register_user(new_user, new_pass, full_name=full_name)
                        if ok:
                            st.success(msg)
                        else:
                            st.error(msg)

        st.caption(
            "Security: Passwords are hashed with bcrypt, logins are protected with temporary "
            "lockout after 5 failed attempts, and role-based access controls protect destructive actions."
        )
