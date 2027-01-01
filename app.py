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
)

st.set_page_config(
    page_title="StockFlow — Inventory Management",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def _bootstrap_db() -> bool:
    """Run schema initialization and migrations once per server process."""
    db.init_db()
    return True


@st.cache_data(ttl=60, show_spinner=False)
def _load_products() -> pd.DataFrame:
    return db.get_all_products()


@st.cache_data(ttl=60, show_spinner=False)
def _load_categories() -> list[str]:
    return db.get_category_names()


def main() -> None:
    _bootstrap_db()
    common.inject_styles()

    if not st.session_state.get("logged_in"):
        auth.render_auth_page()
        st.stop()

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
        col_r, col_l = st.columns(2)
        with col_r:
            if st.button("🔄 Refresh", width="stretch"):
                common.clear_data_cache()
                st.rerun()
        with col_l:
            if st.button("🚪 Logout", width="stretch"):
                common.clear_session()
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
