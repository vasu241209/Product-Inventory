"""Entrypoint for StockFlow — Product Inventory Management System."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import db
from ui import (
    account,
    auth,
    categories,
    common,
    dashboard,
    import_export,
    inventory,
    movements,
    products,
    storage,
)

st.set_page_config(
    page_title="StockFlow — Inventory Management",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def _bootstrap_db(schema_version: int) -> bool:
    """Run schema initialization and migrations once per schema version."""
    del schema_version
    db.init_db()
    return True


def _ensure_db_ready() -> None:
    """Ensure migrations run automatically even after hot-reloads or DB swaps."""
    _bootstrap_db(db.SCHEMA_VERSION)
    if db.get_schema_version() < db.SCHEMA_VERSION:
        db.init_db()
        st.cache_data.clear()


@st.cache_data(ttl=60, show_spinner=False)
def _load_products() -> pd.DataFrame:
    return db.get_all_products()


@st.cache_data(ttl=60, show_spinner=False)
def _load_categories() -> list[str]:
    return db.get_category_names()


def main() -> None:
    _ensure_db_ready()
    if "theme_mode" not in st.session_state:
        st.session_state["theme_mode"] = "light"
    common.inject_styles(st.session_state["theme_mode"])

    if not st.session_state.get("logged_in"):
        storage.try_restore_session()
        storage.flush_pending_browser_ops()
        auth.render_auth_page()
        st.stop()

    # Validate opaque DB-backed session token on every rerun (enforces expiry & revocation)
    token = st.session_state.get("session_token")
    if token:
        valid_session, refreshed_user = db.validate_session_token(token)
        if not valid_session or not refreshed_user:
            common.clear_session()
            storage.queue_clear()
            st.session_state["_skip_ls_restore"] = True
            common.set_flash("warning", "Your session expired or was signed out. Please sign in again.")
            st.rerun()
        st.session_state["user"] = refreshed_user

    # Execute any queued localStorage save (e.g. right after login or password change)
    storage.flush_pending_browser_ops()

    user = common.current_user()
    role = user.get("role", "staff")
    badge_cls = "role-admin" if role == "admin" else "role-staff"

    with st.sidebar:
        st.markdown(
            """
            <div class="sidebar-brand-wrap">
                <div class="sidebar-logo">📦</div>
                <div>
                    <div class="sidebar-brand">StockFlow</div>
                    <div class="sidebar-sub">Inventory Management</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.markdown(
            f"""
            <div class="user-chip">
                <div class="user-chip-name">{user.get('full_name', user.get('username', ''))}</div>
                <div class="user-chip-handle">@{user.get('username', '')}</div>
                <span class="role-badge {badge_cls}">{role}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.write("")

        page = st.radio(
            "Navigation",
            [
                "Dashboard",
                "Inventory",
                "Stock Movements",
                "Manage Products",
                "Categories",
                "Import / Export",
                "Users & Account",
            ],
            label_visibility="collapsed",
        )

        st.divider()
        dark_on = st.toggle(
            "🌙 Dark mode" if st.session_state["theme_mode"] == "dark" else "☀️ Light mode",
            value=(st.session_state["theme_mode"] == "dark"),
            key="_theme_toggle",
        )
        new_mode = "dark" if dark_on else "light"
        if new_mode != st.session_state["theme_mode"]:
            st.session_state["theme_mode"] = new_mode
            st.rerun()

        col_r, col_l = st.columns(2)
        with col_r:
            if st.button("🔄 Refresh", width="stretch"):
                common.clear_data_cache()
                st.rerun()
        with col_l:
            if st.button("🚪 Logout", width="stretch"):
                db.revoke_session_token(
                    st.session_state.get("session_token"),
                    username=user.get("username", ""),
                )
                common.clear_session()
                storage.queue_clear()
                st.session_state["_skip_ls_restore"] = True
                st.rerun()

    common.show_flash()

    if page in ("Dashboard", "Inventory", "Stock Movements", "Manage Products", "Import / Export"):
        products_df = _load_products()
    else:
        products_df = pd.DataFrame()

    if page == "Dashboard":
        dashboard.render_dashboard(products_df)
    elif page == "Inventory":
        inventory.render_inventory_page(products_df, _load_categories())
    elif page == "Stock Movements":
        movements.render_movements_page(products_df)
    elif page == "Manage Products":
        products.render_products_page(products_df, _load_categories())
    elif page == "Categories":
        categories.render_categories_page()
    elif page == "Import / Export":
        import_export.render_import_export_page(products_df)
    elif page == "Users & Account":
        account.render_account_page()


if __name__ == "__main__":
    main()
