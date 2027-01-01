"""Stock In / Stock Out / Adjustment workflow and full-CRUD audit ledger."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import db
import utils
from ui import common

ACTION_MAP = {
    "Stock In (Receive)": "STOCK_IN",
    "Stock Out (Sale / Issue)": "STOCK_OUT",
    "Stock Adjustment (Set Exact Count)": "ADJUSTMENT",
}


@st.dialog("Edit Movement Note")
def _dialog_edit_movement(mv: dict) -> None:
    st.caption(f"Movement #{mv['id']} · **{mv['sku']}** ({mv['movement_type']}, Δ {mv['quantity_change']})")
    with st.form(f"edit_mv_{mv['id']}"):
        new_reason = st.text_input("Reason / Reference", value=mv.get("reason") or "")
        if st.form_submit_button("Save Note", type="primary", width="stretch"):
            ok, msg = db.update_movement_reason(int(mv["id"]), new_reason)
            if ok:
                common.clear_data_cache()
                common.set_flash("success", msg)
                st.rerun()
            else:
                st.error(msg)


@st.dialog("Delete Movement Entry")
def _dialog_delete_movement(mv: dict, actor: str) -> None:
    delta = int(mv["quantity_change"])
    st.warning(
        f"Delete movement **#{mv['id']}** (`{mv['sku']}`, {mv['movement_type']}, Δ {delta})?"
    )
    with st.form(f"del_mv_{mv['id']}"):
        reverse = False
        if delta != 0 and mv["movement_type"] in ("STOCK_IN", "STOCK_OUT", "ADJUSTMENT", "INITIAL", "IMPORT"):
            reverse = st.checkbox(
                f"Also reverse stock delta ({-delta:+d} units) on the product",
                value=False,
            )
        confirm = st.checkbox("I confirm deleting this ledger record")
        if st.form_submit_button("Delete Entry", type="primary", width="stretch"):
            if not confirm:
                st.warning("Please confirm before deleting.")
            else:
                ok, msg = db.delete_movement(int(mv["id"]), reverse_stock=reverse, performed_by=actor)
                if ok:
                    common.clear_data_cache()
                    common.set_flash("warning", msg)
                    st.rerun()
                else:
                    st.error(msg)


def render_movements_page(df: pd.DataFrame) -> None:
    """Render stock movement entry form and searchable full-CRUD audit ledger."""
    common.render_page_header(
        "Stock Movements & Audit Ledger",
        "Record receipts, sales, and adjustments; edit notes or safely reverse mistaken entries (admin).",
    )

    actor = common.current_user().get("username", "system")

    if df.empty:
        common.render_empty_state("🔄", "No products to move", "Add products first before recording stock movements.")
    else:
        with st.container(border=True):
            st.subheader("Record a Stock Movement")
            options = {
                f"{row.sku} — {row.name} ({row.quantity} {row.unit} on hand)": row
                for row in df.itertuples(index=False)
            }
            c1, c2 = st.columns([1.6, 1])
            with c1:
                selected_label = st.selectbox("Select Product", list(options.keys()))
            with c2:
                action_label = st.selectbox("Movement Type", list(ACTION_MAP.keys()))

            selected = options[selected_label]
            mtype = ACTION_MAP[action_label]
            pid = int(selected.id)
            current_qty = int(selected.quantity)
            unit = selected.unit
            nonce = st.session_state.get("_mv_nonce", 0)

            m1, m2 = st.columns([1, 2])
            with m1:
                min_val = 0 if mtype == "ADJUSTMENT" else 1
                default_val = current_qty if mtype == "ADJUSTMENT" else 1
                amount = st.number_input(
                    "New Exact Quantity" if mtype == "ADJUSTMENT" else f"Quantity ({unit})",
                    min_value=min_val,
                    step=1,
                    value=default_val,
                    key=f"mv_qty_{pid}_{mtype}_{nonce}",
                )
            with m2:
                reason = st.text_input(
                    "Reason / Reference",
                    placeholder="e.g. PO-2026-014, Invoice #882, Physical count correction",
                    key=f"mv_reason_{pid}_{mtype}_{nonce}",
                )

            preview_qty = (
                current_qty + int(amount)
                if mtype == "STOCK_IN"
                else (current_qty - int(amount) if mtype == "STOCK_OUT" else int(amount))
            )
            invalid_stock = preview_qty < 0
            if invalid_stock:
                st.warning(f"Resulting stock would be negative ({preview_qty} {unit}). Reduce quantity.")
            else:
                delta = preview_qty - current_qty
                st.caption(f"Preview: **{current_qty}** → **{preview_qty} {unit}** (`{delta:+d}`)")

            if st.button("Record Movement", type="primary", disabled=invalid_stock):
                ok, msg = db.adjust_stock(
                    pid,
                    mtype,
                    int(amount),
                    reason=reason,
                    performed_by=actor,
                )
                if ok:
                    st.session_state["_mv_nonce"] = nonce + 1
                    common.clear_data_cache()
                    common.set_flash("success", msg)
                    st.rerun()
                else:
                    st.error(msg)

    st.write("")
    st.subheader("Movement History")

    movements = db.get_stock_movements(limit=500)
    if movements.empty:
        common.render_empty_state("📋", "No movements logged yet", "Every product creation, edit, and adjustment appears here.")
        return

    with st.container(border=True):
        f1, f2, f3 = st.columns([2, 1.1, 1.1])
        with f1:
            q = st.text_input("Filter history", placeholder="SKU, product name, reason, or user...", label_visibility="collapsed")
        with f2:
            sel_type = st.selectbox("Action Type", ["All Actions"] + sorted(movements["movement_type"].unique().tolist()), label_visibility="collapsed")
        with f3:
            sel_user = st.selectbox("Performed By", ["All Users"] + sorted(movements["performed_by"].unique().tolist()), label_visibility="collapsed")

    filtered = movements
    if sel_type != "All Actions":
        filtered = filtered[filtered["movement_type"] == sel_type]
    if sel_user != "All Users":
        filtered = filtered[filtered["performed_by"] == sel_user]
    if q.strip():
        needle = q.strip()
        mask = (
            filtered["sku"].astype(str).str.contains(needle, case=False, na=False, regex=False)
            | filtered["product_name"].astype(str).str.contains(needle, case=False, na=False, regex=False)
            | filtered["reason"].astype(str).str.contains(needle, case=False, na=False, regex=False)
            | filtered["performed_by"].astype(str).str.contains(needle, case=False, na=False, regex=False)
        )
        filtered = filtered[mask]

    table_df = filtered.drop(columns=["id"]).reset_index(drop=True)
    event = st.dataframe(
        table_df,
        width="stretch",
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "created_at": st.column_config.TextColumn("Time (UTC)"),
            "sku": st.column_config.TextColumn("SKU", width="small"),
            "product_name": st.column_config.TextColumn("Product"),
            "movement_type": st.column_config.TextColumn("Action", width="small"),
            "quantity_change": st.column_config.NumberColumn("Delta", format="%+d"),
            "previous_qty": st.column_config.NumberColumn("Before", format="%d"),
            "new_qty": st.column_config.NumberColumn("After", format="%d"),
            "unit_price": st.column_config.NumberColumn("Price", format="₹%.2f"),
            "reason": st.column_config.TextColumn("Reason / Ref", width="medium"),
            "performed_by": st.column_config.TextColumn("User", width="small"),
        },
    )

    sel_rows = event.selection.rows if event and hasattr(event, "selection") else []
    with st.container(border=True):
        if not sel_rows:
            a1, a2 = st.columns([3, 1.1])
            with a1:
                st.caption("💡 Select any ledger row to **Edit Note** or (admin) **Delete / Reverse**.")
            with a2:
                st.download_button(
                    "⬇️ Export CSV",
                    data=utils.df_to_safe_csv(filtered),
                    file_name="stock_movements.csv",
                    mime="text/csv",
                    width="stretch",
                )
        else:
            mv = filtered.iloc[sel_rows[0]].to_dict()
            a1, a2, a3 = st.columns([3, 1, 1.1])
            with a1:
                st.markdown(
                    f"Movement **#{mv['id']}** · `{mv['sku']}` · **{mv['movement_type']}** "
                    f"(Δ `{int(mv['quantity_change']):+d}`)  \n"
                    f"<span style='opacity:0.7;font-size:0.82rem;'>Note: {mv['reason'] or '—'}</span>",
                    unsafe_allow_html=True,
                )
            with a2:
                if st.button("✏️ Edit Note", width="stretch"):
                    _dialog_edit_movement(mv)
            with a3:
                if common.is_admin():
                    if st.button("🗑️ Delete", width="stretch"):
                        _dialog_delete_movement(mv, actor)
                else:
                    st.button("🗑️ Delete", width="stretch", disabled=True, help="Admin access required")
