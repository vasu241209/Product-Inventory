"""Account profile/password settings and full-CRUD Admin User Management."""

from __future__ import annotations

import streamlit as st

import db
from ui import common


@st.dialog("Create Team Account")
def _dialog_create_user() -> None:
    with st.form("dlg_create_user"):
        full_name = st.text_input("Full Name *", placeholder="e.g. Rohan Verma")
        username = st.text_input("Username *", placeholder="3–40 chars (letters, numbers, . _ -)")
        role = st.selectbox("Role", ["staff", "admin"])
        pw = st.text_input("Temporary Password *", type="password", help="Min 8 chars with letter + number")
        if st.form_submit_button("Create Account", type="primary", width="stretch"):
            ok, msg = db.register_user(username, pw, full_name=full_name, role=role)
            if ok:
                common.set_flash("success", msg)
                st.rerun()
            else:
                st.error(msg)


@st.dialog("Edit Team User")
def _dialog_edit_user(target: dict, actor_id: int) -> None:
    tid = int(target["id"])
    with st.form(f"dlg_edit_user_{tid}"):
        full_name = st.text_input("Full Name *", value=target.get("full_name") or target["username"])
        username = st.text_input("Username *", value=target["username"])
        role = st.selectbox("Role", ["staff", "admin"], index=0 if target["role"] == "staff" else 1)
        is_active = st.checkbox("Account Active", value=bool(target["is_active"]))
        new_pw = st.text_input("Reset Password (leave blank to keep current)", type="password")
        if st.form_submit_button("Save Changes", type="primary", width="stretch"):
            ok1, msg1 = db.update_user_profile(tid, full_name, username=username)
            if not ok1:
                st.error(msg1)
                return
            if role != target["role"] or bool(is_active) != bool(target["is_active"]):
                ok2, msg2 = db.update_user_role_or_status(tid, role=role, is_active=is_active, actor_id=actor_id)
                if not ok2:
                    st.error(msg2)
                    return
            if new_pw:
                ok3, msg3 = db.admin_reset_password(tid, new_pw)
                if not ok3:
                    st.error(msg3)
                    return
            if tid == actor_id:
                st.session_state["user"]["full_name"] = full_name.strip()
                st.session_state["user"]["username"] = username.strip()
            common.set_flash("success", f"Updated user '{username.strip()}'.")
            st.rerun()


@st.dialog("Delete User Account")
def _dialog_delete_user(target: dict, actor_id: int) -> None:
    st.error(f"Permanently delete user **{target['full_name']}** (`{target['username']}`)?")
    with st.form(f"dlg_del_user_{target['id']}"):
        confirm = st.checkbox(f"I confirm deleting '{target['username']}'")
        if st.form_submit_button("Delete Permanently", type="primary", width="stretch"):
            if not confirm:
                st.warning("Please confirm before deleting.")
            else:
                ok, msg = db.delete_user(int(target["id"]), actor_id=actor_id)
                if ok:
                    common.set_flash("warning", msg)
                    st.rerun()
                else:
                    st.error(msg)


def render_account_page() -> None:
    """Render user profile/password settings and full-CRUD Admin User Management."""
    common.render_page_header(
        "Users & Account",
        "Update your profile, change your password, or manage team access and roles.",
    )

    user = common.current_user()
    uid = int(user.get("id", 0))

    tabs = ["My Profile & Security"]
    if common.is_admin():
        tabs.append("Team Management (Admin)")
    selected_tabs = st.tabs(tabs)

    with selected_tabs[0]:
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Profile Details")
            with st.form("self_profile_form"):
                st.caption(f"Role: **`{user.get('role', 'staff').upper()}`**")
                full_name = st.text_input("Full Name", value=user.get("full_name", ""))
                username = st.text_input("Username", value=user.get("username", ""))
                if st.form_submit_button("Save Profile", type="primary", width="stretch"):
                    ok, msg = db.update_user_profile(uid, full_name, username=username)
                    if ok:
                        st.session_state["user"]["full_name"] = full_name.strip()
                        st.session_state["user"]["username"] = username.strip()
                        common.set_flash("success", msg)
                        st.rerun()
                    else:
                        st.error(msg)

        with c2:
            st.subheader("Change Password")
            with st.form("change_pw_form"):
                cur_pw = st.text_input("Current Password", type="password")
                new_pw = st.text_input("New Password", type="password", help="Min 8 chars, letter + number")
                confirm_pw = st.text_input("Confirm New Password", type="password")
                if st.form_submit_button("Update Password", width="stretch"):
                    if new_pw != confirm_pw:
                        st.error("New passwords do not match.")
                    else:
                        ok, msg = db.change_password(uid, cur_pw, new_pw)
                        if ok:
                            st.success(msg)
                        else:
                            st.error(msg)

    if common.is_admin():
        with selected_tabs[1]:
            users_df = db.get_all_users()
            h_col, b_col = st.columns([3.5, 1.2])
            with h_col:
                st.subheader(f"Team Directory ({len(users_df)})")
            with b_col:
                if st.button("➕ Create User", type="primary", width="stretch"):
                    _dialog_create_user()

            display = users_df.copy()
            display["status"] = display["is_active"].map({1: "Active", 0: "Inactive"})
            table_df = display[["username", "full_name", "role", "status", "created_at", "last_login_at"]].reset_index(drop=True)

            event = st.dataframe(
                table_df,
                width="stretch",
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                column_config={
                    "username": st.column_config.TextColumn("Username", width="small"),
                    "full_name": st.column_config.TextColumn("Full Name", width="medium"),
                    "role": st.column_config.TextColumn("Role", width="small"),
                    "status": st.column_config.TextColumn("Status", width="small"),
                    "created_at": st.column_config.TextColumn("Created (UTC)"),
                    "last_login_at": st.column_config.TextColumn("Last Login (UTC)"),
                },
            )

            sel_rows = event.selection.rows if event and hasattr(event, "selection") else []
            with st.container(border=True):
                if not sel_rows:
                    st.caption("💡 Select any user row above to **Edit**, reset password, toggle status, or **Delete**.")
                else:
                    picked = users_df.iloc[sel_rows[0]].to_dict()
                    a1, a2, a3 = st.columns([3, 1, 1])
                    with a1:
                        badge = "role-admin" if picked["role"] == "admin" else "role-staff"
                        st.markdown(
                            f"**{picked['full_name']}** (`{picked['username']}`) &nbsp;"
                            f'<span class="role-badge {badge}">{picked["role"]}</span>',
                            unsafe_allow_html=True,
                        )
                    with a2:
                        if st.button("✏️ Edit", width="stretch"):
                            _dialog_edit_user(picked, uid)
                    with a3:
                        if int(picked["id"]) == uid:
                            st.button("🗑️ Delete", width="stretch", disabled=True, help="Cannot delete your own account")
                        else:
                            if st.button("🗑️ Delete", width="stretch"):
                                _dialog_delete_user(picked, uid)
