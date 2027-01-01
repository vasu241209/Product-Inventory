"""Shared styling, flash notifications, KPI cards, and reusable UI helpers."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import utils

APP_CSS = """
<style>
    /* Global layout refinement */
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2.5rem;
        max-width: 1320px;
    }
    h1 {
        font-size: 1.75rem !important;
        font-weight: 700 !important;
        letter-spacing: -0.02em;
        color: #0f172a;
        margin-bottom: 0.15rem !important;
    }
    h2, h3 {
        letter-spacing: -0.015em;
        color: #0f172a;
    }
    /* Sidebar polish */
    section[data-testid="stSidebar"] {
        background-color: #ffffff;
        border-right: 1px solid #e2e8f0;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label {
        padding: 0.48rem 0.75rem;
        border-radius: 8px;
        margin-bottom: 0.15rem;
        transition: background-color 0.15s ease;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
        background-color: #f1f5f9;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) {
        background-color: #eff6ff;
        border: 1px solid #bfdbfe;
        font-weight: 600;
    }
    .sidebar-brand-wrap {
        display: flex;
        align-items: center;
        gap: 0.55rem;
        margin-bottom: 0.85rem;
    }
    .sidebar-logo {
        width: 36px;
        height: 36px;
        border-radius: 10px;
        background: linear-gradient(135deg, #2563eb, #1d4ed8);
        color: #ffffff;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.15rem;
        font-weight: 700;
        box-shadow: 0 2px 6px rgba(37, 99, 235, 0.28);
    }
    .sidebar-brand {
        font-size: 1.08rem;
        font-weight: 700;
        color: #0f172a;
        line-height: 1.15;
    }
    .sidebar-sub {
        font-size: 0.73rem;
        color: #64748b;
    }
    .user-chip {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 0.6rem 0.75rem;
        margin-bottom: 0.35rem;
    }
    .user-chip-name {
        font-weight: 600;
        font-size: 0.88rem;
        color: #0f172a;
        line-height: 1.2;
    }
    .user-chip-handle {
        font-size: 0.74rem;
        color: #64748b;
        margin-bottom: 0.25rem;
    }
    /* KPI Cards */
    .kpi-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1rem 1.1rem;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        transition: border-color 0.15s ease, box-shadow 0.15s ease;
    }
    .kpi-card:hover {
        border-color: #cbd5e1;
        box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06);
    }
    .kpi-label {
        color: #64748b;
        font-size: 0.74rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.045em;
        margin-bottom: 0.3rem;
    }
    .kpi-value {
        color: #0f172a;
        font-size: 1.5rem;
        font-weight: 700;
        line-height: 1.18;
    }
    .kpi-sub {
        color: #64748b;
        font-size: 0.76rem;
        margin-top: 0.3rem;
    }
    .kpi-accent-blue { border-top: 3px solid #2563eb; }
    .kpi-accent-green { border-top: 3px solid #10b981; }
    .kpi-accent-amber { border-top: 3px solid #f59e0b; }
    .kpi-accent-red { border-top: 3px solid #ef4444; }
    .kpi-warn .kpi-value { color: #b45309; }
    .kpi-danger .kpi-value { color: #b91c1c; }
    .kpi-good .kpi-value { color: #047857; }
    /* Badges */
    .role-badge {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 999px;
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        text-transform: uppercase;
    }
    .role-admin { background: #dbeafe; color: #1d4ed8; }
    .role-staff { background: #e2e8f0; color: #334155; }
    .status-pill {
        display: inline-block;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 0.72rem;
        font-weight: 600;
    }
    .pill-ok { background: #dcfce7; color: #166534; }
    .pill-low { background: #fef3c7; color: #92400e; }
    .pill-out { background: #fee2e2; color: #991b1b; }
    .section-subtitle {
        color: #64748b;
        font-size: 0.92rem;
        margin-top: -0.25rem;
        margin-bottom: 1.1rem;
    }
    /* Surface containers */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        background-color: #ffffff;
        border-color: #e2e8f0 !important;
        border-radius: 12px !important;
    }
    div[data-testid="stForm"] {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1.1rem 1.25rem;
    }
    .stButton > button, .stDownloadButton > button {
        border-radius: 8px;
        font-weight: 500;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.35rem;
        border-bottom: 1px solid #e2e8f0;
    }
    .stTabs [data-baseweb="tab"] {
        padding: 0.5rem 0.95rem;
        border-radius: 8px 8px 0 0;
        font-weight: 500;
    }
    .empty-state {
        text-align: center;
        padding: 2.5rem 1rem;
        background: #ffffff;
        border: 1px dashed #cbd5e1;
        border-radius: 12px;
        color: #64748b;
    }
    .empty-state-title {
        font-size: 1.05rem;
        font-weight: 600;
        color: #1e293b;
        margin-top: 0.35rem;
    }
    /* Hide Streamlit default footer/menu noise */
    #MainMenu { visibility: hidden; }
    footer { visibility: hidden; }
</style>
"""


def inject_styles() -> None:
    """Inject clean, modern SaaS styling."""
    st.markdown(APP_CSS, unsafe_allow_html=True)


def set_flash(level: str, message: str) -> None:
    """Queue a one-shot notification that survives st.rerun()."""
    st.session_state["_flash"] = (level, message)


def show_flash() -> None:
    """Render and clear any queued flash notification."""
    flash = st.session_state.pop("_flash", None)
    if not flash:
        return
    level, message = flash
    icons = {"success": "✅", "warning": "⚠️", "error": "⛔", "info": "ℹ️"}
    icon = icons.get(level, "ℹ️")
    if level == "success":
        st.success(message, icon=icon)
    elif level == "warning":
        st.warning(message, icon=icon)
    elif level == "error":
        st.error(message, icon=icon)
    else:
        st.info(message, icon=icon)


def render_page_header(title: str, subtitle: str = "") -> None:
    """Render a consistent page title and optional subtitle."""
    st.title(title)
    if subtitle:
        st.markdown(f'<p class="section-subtitle">{subtitle}</p>', unsafe_allow_html=True)


def render_empty_state(icon: str, title: str, message: str) -> None:
    """Render a clean dashed empty-state card."""
    st.markdown(
        f"""
        <div class="empty-state">
            <div style="font-size: 2rem;">{icon}</div>
            <div class="empty-state-title">{title}</div>
            <div style="font-size: 0.88rem; margin-top: 0.2rem;">{message}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, sub: str = "", tone: str = "") -> None:
    """Render a styled KPI metric card with subtle top accent."""
    accent_map = {
        "good": "kpi-good kpi-accent-green",
        "warn": "kpi-warn kpi-accent-amber",
        "danger": "kpi-danger kpi-accent-red",
        "blue": "kpi-accent-blue",
    }
    cls = accent_map.get(tone, "kpi-accent-blue")
    sub_html = f'<div class="kpi-sub">{sub}</div>' if sub else ""
    st.markdown(
        f"""
        <div class="kpi-card {cls}">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def enrich_products_df(df: pd.DataFrame) -> pd.DataFrame:
    """Add derived display columns using vectorized operations (no row-wise apply)."""
    if df.empty:
        return df.copy()
    out = df.copy()
    qty = out["quantity"].astype("int64")
    min_s = out["min_stock"].astype("int64")
    price = out["price"].astype("float64")
    cost = out["cost_price"].astype("float64")

    out["stock_value"] = (qty * price).round(2)
    out["cost_value"] = (qty * cost).round(2)
    out["margin_per_unit"] = (price - cost).round(2)

    low_mask = (qty > 0) & (qty <= min_s)
    out_mask = qty <= 0
    out["status"] = "In Stock"
    out.loc[low_mask, "status"] = "Low Stock"
    out.loc[out_mask, "status"] = "Out of Stock"

    needs_reorder = qty <= min_s
    out["reorder_qty"] = (min_s * 2 - qty).clip(lower=0).where(needs_reorder, 0)
    out["stock_health"] = (qty / (min_s.clip(lower=1) * 2)).clip(lower=0.0, upper=1.0)
    out["label"] = out["name"].astype(str) + " (" + out["sku"].astype(str) + ")"
    return out


def clear_data_cache() -> None:
    """Invalidate cached database reads after any mutation."""
    st.cache_data.clear()


def current_user() -> dict:
    """Return the signed-in user dict from session state."""
    return st.session_state.get("user", {})


def is_admin() -> bool:
    """Return True if the signed-in user has the admin role."""
    return current_user().get("role") == "admin"


def clear_session() -> None:
    """Clear all authentication and page state on logout."""
    for key in list(st.session_state.keys()):
        del st.session_state[key]
