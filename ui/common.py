"""Shared styling, flash notifications, KPI cards, and reusable UI helpers."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import utils

APP_CSS = """
<style>
    /* Global layout refinement (theme-aware for Light & Dark modes) */
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2.5rem;
        max-width: 1320px;
    }
    h1 {
        font-size: 1.8rem !important;
        font-weight: 700 !important;
        letter-spacing: -0.02em;
        color: var(--text-color) !important;
        margin-bottom: 0.15rem !important;
    }
    h2, h3 {
        letter-spacing: -0.015em;
        color: var(--text-color) !important;
    }
    /* Sidebar polish — respects Streamlit active theme */
    section[data-testid="stSidebar"] {
        background-color: var(--secondary-background-color) !important;
        border-right: 1px solid rgba(148, 163, 184, 0.22);
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label {
        padding: 0.5rem 0.75rem;
        border-radius: 8px;
        margin-bottom: 0.18rem;
        border: 1px solid transparent;
        transition: background-color 0.15s ease, border-color 0.15s ease;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label p {
        color: var(--text-color) !important;
        font-size: 0.92rem;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
        background-color: rgba(59, 130, 246, 0.10);
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) {
        background-color: rgba(59, 130, 246, 0.16);
        border-color: rgba(59, 130, 246, 0.45);
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) p {
        font-weight: 600 !important;
    }
    section[data-testid="stSidebar"] .stButton > button {
        white-space: nowrap !important;
        font-size: 0.85rem !important;
        padding: 0.4rem 0.55rem !important;
    }
    .sidebar-brand-wrap {
        display: flex;
        align-items: center;
        gap: 0.6rem;
        margin-bottom: 0.85rem;
    }
    .sidebar-logo {
        width: 38px;
        height: 38px;
        border-radius: 10px;
        background: linear-gradient(135deg, #2563eb, #1d4ed8);
        color: #ffffff;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.15rem;
        font-weight: 700;
        flex-shrink: 0;
        box-shadow: 0 2px 8px rgba(37, 99, 235, 0.35);
    }
    .sidebar-brand {
        font-size: 1.1rem;
        font-weight: 700;
        color: var(--text-color);
        line-height: 1.15;
    }
    .sidebar-sub {
        font-size: 0.74rem;
        color: var(--text-color);
        opacity: 0.65;
    }
    .user-chip {
        background: rgba(148, 163, 184, 0.10);
        border: 1px solid rgba(148, 163, 184, 0.24);
        border-radius: 10px;
        padding: 0.65rem 0.78rem;
        margin-bottom: 0.35rem;
    }
    .user-chip-name {
        font-weight: 600;
        font-size: 0.9rem;
        color: var(--text-color);
        line-height: 1.2;
    }
    .user-chip-handle {
        font-size: 0.75rem;
        color: var(--text-color);
        opacity: 0.65;
        margin-bottom: 0.3rem;
    }
    /* KPI Cards — theme-aware surface */
    .kpi-card {
        background: var(--secondary-background-color);
        border: 1px solid rgba(148, 163, 184, 0.22);
        border-radius: 12px;
        padding: 1rem 1.1rem;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
        transition: border-color 0.15s ease, transform 0.15s ease;
    }
    .kpi-card:hover {
        border-color: rgba(59, 130, 246, 0.45);
        transform: translateY(-1px);
    }
    .kpi-label {
        color: var(--text-color);
        opacity: 0.68;
        font-size: 0.73rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.045em;
        margin-bottom: 0.3rem;
    }
    .kpi-value {
        color: var(--text-color);
        font-size: 1.52rem;
        font-weight: 700;
        line-height: 1.18;
    }
    .kpi-sub {
        color: var(--text-color);
        opacity: 0.65;
        font-size: 0.76rem;
        margin-top: 0.3rem;
    }
    .kpi-accent-blue { border-top: 3px solid #3b82f6; }
    .kpi-accent-green { border-top: 3px solid #10b981; }
    .kpi-accent-amber { border-top: 3px solid #f59e0b; }
    .kpi-accent-red { border-top: 3px solid #ef4444; }
    .kpi-warn .kpi-value { color: #f59e0b; }
    .kpi-danger .kpi-value { color: #ef4444; }
    .kpi-good .kpi-value { color: #10b981; }
    /* Badges */
    .role-badge {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 999px;
        font-size: 0.67rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        text-transform: uppercase;
    }
    .role-admin {
        background: rgba(59, 130, 246, 0.20);
        color: #60a5fa;
        border: 1px solid rgba(59, 130, 246, 0.35);
    }
    .role-staff {
        background: rgba(148, 163, 184, 0.20);
        color: var(--text-color);
        border: 1px solid rgba(148, 163, 184, 0.35);
    }
    .status-pill {
        display: inline-block;
        padding: 2px 9px;
        border-radius: 999px;
        font-size: 0.72rem;
        font-weight: 600;
    }
    .pill-ok {
        background: rgba(16, 185, 129, 0.18);
        color: #10b981;
        border: 1px solid rgba(16, 185, 129, 0.35);
    }
    .pill-low {
        background: rgba(245, 158, 11, 0.18);
        color: #f59e0b;
        border: 1px solid rgba(245, 158, 11, 0.35);
    }
    .pill-out {
        background: rgba(239, 68, 68, 0.18);
        color: #ef4444;
        border: 1px solid rgba(239, 68, 68, 0.35);
    }
    .section-subtitle {
        color: var(--text-color);
        opacity: 0.68;
        font-size: 0.92rem;
        margin-top: -0.25rem;
        margin-bottom: 1.1rem;
    }
    /* Surface containers */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        background-color: var(--secondary-background-color);
        border-color: rgba(148, 163, 184, 0.22) !important;
        border-radius: 12px !important;
    }
    div[data-testid="stForm"] {
        background-color: var(--secondary-background-color);
        border: 1px solid rgba(148, 163, 184, 0.22);
        border-radius: 12px;
        padding: 1.1rem 1.25rem;
    }
    .stButton > button, .stDownloadButton > button {
        border-radius: 8px;
        font-weight: 500;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.35rem;
        border-bottom: 1px solid rgba(148, 163, 184, 0.22);
    }
    .stTabs [data-baseweb="tab"] {
        padding: 0.5rem 0.95rem;
        border-radius: 8px 8px 0 0;
        font-weight: 500;
    }
    .empty-state {
        text-align: center;
        padding: 2.5rem 1rem;
        background: var(--secondary-background-color);
        border: 1px dashed rgba(148, 163, 184, 0.38);
        border-radius: 12px;
        color: var(--text-color);
        opacity: 0.85;
    }
    .empty-state-title {
        font-size: 1.05rem;
        font-weight: 600;
        color: var(--text-color);
        margin-top: 0.35rem;
    }
    /* Hide Streamlit default footer/menu noise */
    #MainMenu { visibility: hidden; }
    footer { visibility: hidden; }
</style>
"""


def get_theme_mode() -> str:
    """Return active UI theme mode ('light' or 'dark')."""
    return st.session_state.get("theme_mode", "light")


def inject_styles(theme_mode: str | None = None) -> None:
    """Inject clean, modern SaaS styling with explicit Light/Dark theme override."""
    mode = theme_mode or get_theme_mode()
    if mode == "dark":
        theme_vars = """
        :root, [data-testid="stAppViewContainer"], [data-testid="stApp"] {
            --sf-bg: #0f172a;
            --sf-surface: #1e293b;
            --sf-text: #f1f5f9;
            --sf-muted: #94a3b8;
            --sf-border: rgba(148, 163, 184, 0.22);
            --sf-input-bg: #0f172a;
            color-scheme: dark;
        }
        [data-testid="stAppViewContainer"],
        [data-testid="stApp"],
        [data-testid="stHeader"] {
            background-color: var(--sf-bg) !important;
            color: var(--sf-text) !important;
        }
        section[data-testid="stSidebar"] {
            background-color: #111827 !important;
            border-right: 1px solid var(--sf-border) !important;
        }
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li,
        [data-testid="stMarkdownContainer"] span,
        label, .stCaption, [data-testid="stCaptionContainer"] {
            color: var(--sf-text) !important;
        }
        /* Expanders (e.g. Reorder Alerts) */
        [data-testid="stExpander"],
        [data-testid="stExpander"] > details {
            background-color: var(--sf-surface) !important;
            border: 1px solid var(--sf-border) !important;
            border-radius: 12px !important;
        }
        [data-testid="stExpander"] summary,
        [data-testid="stExpander"] summary:hover,
        [data-testid="stExpander"] summary p,
        [data-testid="stExpander"] summary span,
        [data-testid="stExpander"] summary svg {
            background-color: var(--sf-surface) !important;
            color: var(--sf-text) !important;
            fill: var(--sf-text) !important;
        }
        [data-testid="stExpanderDetails"] {
            background-color: var(--sf-surface) !important;
            border-top: 1px solid var(--sf-border) !important;
        }
        /* Modal dialogs & dropdown popovers */
        div[role="dialog"],
        div[data-baseweb="popover"],
        div[data-baseweb="menu"],
        ul[role="listbox"] {
            background-color: var(--sf-surface) !important;
            color: var(--sf-text) !important;
            border-color: var(--sf-border) !important;
        }
        li[role="option"] {
            background-color: var(--sf-surface) !important;
            color: var(--sf-text) !important;
        }
        li[role="option"]:hover,
        li[role="option"][aria-selected="true"] {
            background-color: rgba(59, 130, 246, 0.20) !important;
        }
        /* Inputs & number steppers */
        input, textarea, div[data-baseweb="select"] > div, div[data-baseweb="input"] > div {
            background-color: var(--sf-input-bg) !important;
            color: var(--sf-text) !important;
            border-color: var(--sf-border) !important;
        }
        [data-testid="stNumberInput"] button {
            background-color: var(--sf-surface) !important;
            color: var(--sf-text) !important;
            border-color: var(--sf-border) !important;
        }
        /* DataFrame wrapper tint in dark mode */
        [data-testid="stDataFrame"] {
            filter: invert(0.90) hue-rotate(180deg);
            border-radius: 10px;
            overflow: hidden;
        }
        .stButton > button:not([kind="primary"]),
        .stDownloadButton > button {
            background-color: var(--sf-surface) !important;
            color: var(--sf-text) !important;
            border-color: var(--sf-border) !important;
        }
        .stTabs [data-baseweb="tab"] {
            color: var(--sf-muted) !important;
        }
        .stTabs [aria-selected="true"] {
            color: #60a5fa !important;
        }
        """
    else:
        theme_vars = """
        :root, [data-testid="stAppViewContainer"], [data-testid="stApp"] {
            --sf-bg: #f8fafc;
            --sf-surface: #ffffff;
            --sf-text: #0f172a;
            --sf-muted: #64748b;
            --sf-border: #e2e8f0;
            --sf-input-bg: #ffffff;
            color-scheme: light;
        }
        [data-testid="stAppViewContainer"],
        [data-testid="stApp"],
        [data-testid="stHeader"] {
            background-color: var(--sf-bg) !important;
            color: var(--sf-text) !important;
        }
        section[data-testid="stSidebar"] {
            background-color: var(--sf-surface) !important;
            border-right: 1px solid var(--sf-border) !important;
        }
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li,
        label {
            color: var(--sf-text) !important;
        }
        input, textarea, div[data-baseweb="select"] > div, div[data-baseweb="input"] > div {
            background-color: var(--sf-input-bg) !important;
            color: var(--sf-text) !important;
            border-color: var(--sf-border) !important;
        }
        .stButton > button:not([kind="primary"]),
        .stDownloadButton > button {
            background-color: var(--sf-surface) !important;
            color: var(--sf-text) !important;
            border-color: var(--sf-border) !important;
        }
        """

    # Override legacy var references in APP_CSS so every card/header follows active theme
    css = (
        APP_CSS.replace("var(--secondary-background-color)", "var(--sf-surface)")
        .replace("var(--text-color)", "var(--sf-text)")
    )
    st.markdown(f"<style>{theme_vars}</style>{css}", unsafe_allow_html=True)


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
    """Clear authentication and page state on logout while preserving UI theme preference."""
    saved_theme = st.session_state.get("theme_mode", "light")
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.session_state["theme_mode"] = saved_theme
