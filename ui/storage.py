"""Persistent browser session helper using Cookie (read via st.context.cookies) + localStorage.

Why both?
- Streamlit 1.50's iframe sandbox allows `allow-same-origin` and `allow-scripts` (so both
  `window.parent.document.cookie` and `window.parent.localStorage` work), while blocking
  `window.parent.location.replace` (no `allow-top-navigation`).
- Writing the opaque session token to a cookie lets Streamlit read it natively on the server
  via `st.context.cookies` on every refresh (F5), new tab, or browser restart — with ZERO
  redirects, ZERO URL query params, and ZERO reloads.
- The token is mirrored in `localStorage` for visibility and cleared from both on logout,
  expiry, password change, or revocation.
- Only the random CSPRNG session token (stored SHA-256 hashed in SQLite `user_sessions`)
  and its UTC expiry are stored — NEVER passwords or password hashes.
"""

from __future__ import annotations

import json

import streamlit as st
import streamlit.components.v1 as components

import db
from ui import common

STORAGE_KEY = "stockflow_session"
COOKIE_NAME = "stockflow_session"


def queue_save(token: str, expires_at_utc: str, max_age_seconds: int) -> None:
    """Schedule saving the session token to cookie + localStorage on next render."""
    st.session_state["_pending_ls_save"] = {
        "token": token,
        "expires_at": expires_at_utc,
        "max_age": int(max_age_seconds),
    }
    st.session_state.pop("_pending_ls_clear", None)


def queue_clear() -> None:
    """Schedule removing the session token from cookie + localStorage on next render."""
    st.session_state["_pending_ls_clear"] = True
    st.session_state.pop("_pending_ls_save", None)


def flush_pending_browser_ops() -> None:
    """Execute any queued cookie + localStorage save/clear script in the active DOM."""
    save_payload = st.session_state.pop("_pending_ls_save", None)
    should_clear = st.session_state.pop("_pending_ls_clear", False)

    if save_payload:
        token_js = json.dumps(save_payload["token"])
        key_js = json.dumps(STORAGE_KEY)
        cookie_js = json.dumps(COOKIE_NAME)
        ls_obj_js = json.dumps(
            {"token": save_payload["token"], "expires_at": save_payload["expires_at"]}
        )
        max_age = int(save_payload["max_age"])
        components.html(
            f"""
            <script>
            (function() {{
                const isHttps = window.parent.location.protocol === "https:";
                const sec = isHttps ? "; Secure" : "";
                try {{
                    window.parent.document.cookie =
                        {cookie_js} + "=" + encodeURIComponent({token_js}) +
                        "; path=/; max-age={max_age}; SameSite=Lax" + sec;
                }} catch (e) {{
                    console.warn("StockFlow cookie save failed:", e);
                }}
                try {{
                    window.parent.localStorage.setItem({key_js}, JSON.stringify({ls_obj_js}));
                }} catch (e) {{
                    console.warn("StockFlow localStorage save failed:", e);
                }}
            }})();
            </script>
            """,
            height=0,
            width=0,
        )
    elif should_clear:
        key_js = json.dumps(STORAGE_KEY)
        cookie_js = json.dumps(COOKIE_NAME)
        components.html(
            f"""
            <script>
            (function() {{
                try {{
                    window.parent.document.cookie = {cookie_js} + "=; path=/; max-age=0; SameSite=Lax";
                }} catch (e) {{
                    console.warn("StockFlow cookie clear failed:", e);
                }}
                try {{
                    window.parent.localStorage.removeItem({key_js});
                }} catch (e) {{
                    console.warn("StockFlow localStorage clear failed:", e);
                }}
            }})();
            </script>
            """,
            height=0,
            width=0,
        )


def try_restore_session() -> bool:
    """Restore a valid DB-backed session natively from `st.context.cookies` on page refresh.

    Returns True if restored and `st.rerun()` was triggered.
    """
    if st.session_state.get("logged_in"):
        return False

    if st.session_state.get("_skip_ls_restore") or st.session_state.get("_pending_ls_clear"):
        return False

    # Read cookie sent natively by the browser in the HTTP request headers
    cookie_token = None
    try:
        cookie_token = st.context.cookies.get(COOKIE_NAME)
    except Exception:
        cookie_token = None

    if not cookie_token:
        return False

    ok, user_info = db.validate_session_token(cookie_token)
    if ok and user_info:
        st.session_state["logged_in"] = True
        st.session_state["user"] = user_info
        st.session_state["session_token"] = cookie_token
        st.session_state.pop("_skip_ls_restore", None)
        st.rerun()
        return True

    # Cookie holds an expired or revoked token — clear cookie + localStorage once
    queue_clear()
    st.session_state["_skip_ls_restore"] = True
    common.set_flash("warning", "Your saved session has expired. Please sign in again.")
    return False
