"""Interactive Inventory Catalog with inline filters and modal Add/Edit/Adjust/Delete CRUD."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import db
import utils
from ui import common

COMMON_UNITS = ["pcs", "box", "kg", "g", "litre", "pack", "ream", "set", "pair", "meter"]


@st.dialog("Add New Product", width="large")
def _dialog_add_product(categories: list[str], actor: str) -> None:
    cat_list = categories or ["Uncategorized"]
    with st.form("dlg_add_product"):
        c1, c2 = st.columns(2)
        with c1:
            sku = st.text_input("SKU *", placeholder="e.g. PRD-003")
            name = st.text_input("Product Name *", placeholder="e.g. Wireless Keyboard")
            category = st.selectbox("Category *", cat_list)
            supplier = st.text_input("Supplier", placeholder="e.g. TechCorp Supplies")
            location = st.text_input("Warehouse / Shelf", placeholder="e.g. Aisle A2")
        with c2:
            quantity = st.number_input("Opening Stock", min_value=0, step=1, value=10)
            price = st.number_input("Selling Price (₹)", min_value=0.0, step=1.0, value=100.0)
            cost_price = st.number_input("Cost Price (₹)", min_value=0.0, step=1.0, value=0.0)
            min_stock = st.number_input("Low Stock Alert Level", min_value=0, step=1, value=5)
            unit = st.selectbox("Unit", COMMON_UNITS, index=0)
        description = st.text_area("Description / Notes", height=70)
        if st.form_submit_button("Create Product", type="primary", width="stretch"):
            ok, msg = db.add_product(
                sku,
                name,
                category,
                int(quantity),
                float(price),
                int(min_stock),
                cost_price=float(cost_price),
                supplier=supplier,
                unit=unit,
                location=location,
                description=description,
                performed_by=actor,
            )
            if ok:
                common.clear_data_cache()
                common.set_flash("success", msg)
                st.rerun()
            else:
                st.error(msg)


@st.dialog("Edit Product", width="large")
def _dialog_edit_product(product: dict, categories: list[str], actor: str) -> None:
    pid = int(product["id"])
    cat_opts = list(categories)
    if product["category"] not in cat_opts:
        cat_opts.append(product["category"])
    unit_opts = list(COMMON_UNITS)
    if product["unit"] not in unit_opts:
        unit_opts.append(product["unit"])

    with st.form(f"dlg_edit_{pid}"):
        c1, c2 = st.columns(2)
        with c1:
            e_sku = st.text_input("SKU *", value=product["sku"])
            e_name = st.text_input("Product Name *", value=product["name"])
            e_cat = st.selectbox("Category *", cat_opts, index=cat_opts.index(product["category"]))
            e_supplier = st.text_input("Supplier", value=product.get("supplier") or "")
            e_location = st.text_input("Warehouse / Shelf", value=product.get("location") or "")
        with c2:
            e_price = st.number_input("Selling Price (₹)", min_value=0.0, step=1.0, value=float(product["price"]))
            e_cost = st.number_input("Cost Price (₹)", min_value=0.0, step=1.0, value=float(product.get("cost_price") or 0.0))
            e_min = st.number_input("Low Stock Alert Level", min_value=0, step=1, value=int(product["min_stock"]))
            e_unit = st.selectbox("Unit", unit_opts, index=unit_opts.index(product["unit"]))
            st.caption(f"Current stock: **{product['quantity']} {product['unit']}** (use Adjust Stock to change qty)")
        e_desc = st.text_area("Description / Notes", value=product.get("description") or "", height=70)
        if st.form_submit_button("Save Changes", type="primary", width="stretch"):
            ok, msg = db.update_product(
                pid,
                sku=e_sku,
                name=e_name,
                category=e_cat,
                price=float(e_price),
                min_stock=int(e_min),
                cost_price=float(e_cost),
                supplier=e_supplier,
                unit=e_unit,
                location=e_location,
                description=e_desc,
                performed_by=actor,
            )
            if ok:
                common.clear_data_cache()
                common.set_flash("success", msg)
                st.rerun()
            else:
                st.error(msg)


@st.dialog("Adjust Stock")
def _dialog_adjust_stock(product: dict, actor: str) -> None:
    pid = int(product["id"])
    cur_qty = int(product["quantity"])
    unit = product["unit"]
    st.markdown(f"**{product['name']}** (`{product['sku']}`)  \nOn hand: **{cur_qty} {unit}**")

    action = st.radio(
        "Movement Type",
        ["Stock In", "Stock Out", "Set Exact Count"],
        horizontal=True,
        key=f"dlg_mv_type_{pid}",
    )
    mtype = {"Stock In": "STOCK_IN", "Stock Out": "STOCK_OUT", "Set Exact Count": "ADJUSTMENT"}[action]
    min_val = 0 if mtype == "ADJUSTMENT" else 1
    default_val = cur_qty if mtype == "ADJUSTMENT" else 1

    amt = st.number_input(
        "Quantity",
        min_value=min_val,
        step=1,
        value=default_val,
        key=f"dlg_adj_qty_{pid}_{mtype}",
    )
    reason = st.text_input(
        "Reason / Reference",
        placeholder="e.g. PO-1024, Sale #44, Cycle count",
        key=f"dlg_adj_reason_{pid}_{mtype}",
    )
    preview = cur_qty + int(amt) if mtype == "STOCK_IN" else (cur_qty - int(amt) if mtype == "STOCK_OUT" else int(amt))
    invalid_stock = preview < 0
    if invalid_stock:
        st.warning(f"Resulting stock cannot be negative ({preview} {unit}).")
    else:
        delta = preview - cur_qty
        st.caption(f"Preview: **{cur_qty}** → **{preview} {unit}** (`{delta:+d}`)")
    if st.button("Apply Stock Update", type="primary", width="stretch", disabled=invalid_stock):
        ok, msg = db.adjust_stock(pid, mtype, int(amt), reason=reason, performed_by=actor)
        if ok:
            common.clear_data_cache()
            common.set_flash("success", msg)
            st.rerun()
        else:
            st.error(msg)


@st.dialog("Confirm Product Deletion")
def _dialog_delete_product(product: dict, actor: str) -> None:
    st.error(
        f"Permanently delete **{product['name']}** (`{product['sku']}`)?  \n"
        f"Current stock of **{product['quantity']} {product['unit']}** will be logged in the audit ledger."
    )
    with st.form(f"dlg_del_{product['id']}"):
        reason = st.text_input("Reason for deletion", placeholder="e.g. Discontinued SKU")
        confirm = st.checkbox(f"I confirm deleting {product['sku']}")
        if st.form_submit_button("Delete Permanently", type="primary", width="stretch"):
            if not confirm:
                st.warning("Please check the confirmation box first.")
            else:
                ok, msg = db.delete_product(int(product["id"]), reason=reason, performed_by=actor)
                if ok:
                    common.clear_data_cache()
                    common.set_flash("warning", msg)
                    st.rerun()
                else:
                    st.error(msg)


def render_inventory_page(df: pd.DataFrame, categories: list[str] | None = None) -> None:
    """Render polished inventory catalog with modal full-CRUD controls."""
    actor = common.current_user().get("username", "system")
    cat_list = categories if categories is not None else db.get_category_names()

    h_col, btn_col = st.columns([4, 1.1])
    with h_col:
        common.render_page_header(
            "Inventory Catalog",
            "Search, filter, inspect stock health, and add/edit/adjust/delete items right here.",
        )
    with btn_col:
        st.write("")
        if st.button("➕ Add Product", type="primary", width="stretch"):
            _dialog_add_product(cat_list, actor)

    if df.empty:
        common.render_empty_state(
            "📦",
            "No products yet",
            "Click 'Add Product' above or upload a spreadsheet from Import / Export to get started.",
        )
        return

    enriched = common.enrich_products_df(df)

    # Compact summary strip
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        common.render_kpi_card("SKUs", f"{len(enriched):,}", tone="blue")
    with m2:
        common.render_kpi_card("Total Units", f"{int(enriched['quantity'].sum()):,}", tone="blue")
    with m3:
        common.render_kpi_card("Catalog Value", utils.format_currency(enriched["stock_value"].sum()), tone="good")
    with m4:
        alerts = int((enriched["status"] != "In Stock").sum())
        common.render_kpi_card("Needs Reorder", f"{alerts:,}", tone="warn" if alerts else "good")

    st.write("")

    # Filter toolbar inside bordered container
    with st.container(border=True):
        f1, f2, f3, f4, f5 = st.columns([2.2, 1.1, 1.1, 1.1, 1.2])
        with f1:
            search = st.text_input(
                "Search",
                placeholder="SKU, name, category, supplier, location...",
                label_visibility="collapsed",
            )
        with f2:
            sel_cat = st.selectbox(
                "Category",
                ["All Categories"] + sorted(enriched["category"].dropna().unique().tolist()),
                label_visibility="collapsed",
            )
        with f3:
            sel_status = st.selectbox(
                "Status",
                ["All Statuses", "In Stock", "Low Stock", "Out of Stock"],
                label_visibility="collapsed",
            )
        with f4:
            suppliers = sorted([s for s in enriched["supplier"].dropna().unique().tolist() if str(s).strip()])
            sel_supplier = st.selectbox(
                "Supplier",
                ["All Suppliers"] + suppliers,
                label_visibility="collapsed",
            )
        with f5:
            sort_choice = st.selectbox(
                "Sort",
                ["Newest Updated", "Name (A–Z)", "Qty (Low → High)", "Value (High → Low)", "SKU (A–Z)"],
                label_visibility="collapsed",
            )

    filtered = enriched
    if sel_cat != "All Categories":
        filtered = filtered[filtered["category"] == sel_cat]
    if sel_status != "All Statuses":
        filtered = filtered[filtered["status"] == sel_status]
    if sel_supplier != "All Suppliers":
        filtered = filtered[filtered["supplier"] == sel_supplier]
    if search.strip():
        needle = search.strip()
        mask = (
            filtered["sku"].astype(str).str.contains(needle, case=False, na=False, regex=False)
            | filtered["name"].astype(str).str.contains(needle, case=False, na=False, regex=False)
            | filtered["category"].astype(str).str.contains(needle, case=False, na=False, regex=False)
            | filtered["supplier"].astype(str).str.contains(needle, case=False, na=False, regex=False)
            | filtered["location"].astype(str).str.contains(needle, case=False, na=False, regex=False)
        )
        filtered = filtered[mask]

    if sort_choice == "Newest Updated":
        filtered = filtered.sort_values("updated_at", ascending=False)
    elif sort_choice == "Name (A–Z)":
        filtered = filtered.sort_values("name", key=lambda s: s.str.lower())
    elif sort_choice == "Qty (Low → High)":
        filtered = filtered.sort_values("quantity", ascending=True)
    elif sort_choice == "Value (High → Low)":
        filtered = filtered.sort_values("stock_value", ascending=False)
    else:
        filtered = filtered.sort_values("sku", key=lambda s: s.str.lower())

    if filtered.empty:
        common.render_empty_state("🔍", "No matching items", "Try adjusting your search or filter criteria.")
        return

    # Table with rich column_config
    table_cols = [
        "sku",
        "name",
        "category",
        "status",
        "quantity",
        "stock_health",
        "min_stock",
        "price",
        "stock_value",
        "supplier",
        "location",
    ]
    table_df = filtered[table_cols].reset_index(drop=True)

    st.caption(
        f"Showing **{len(filtered)}** of **{len(enriched)}** SKU(s) · "
        f"**{int(filtered['quantity'].sum()):,}** units · "
        f"Filtered Value **{utils.format_currency(filtered['stock_value'].sum())}**"
    )

    event = st.dataframe(
        table_df,
        width="stretch",
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "sku": st.column_config.TextColumn("SKU", width="small"),
            "name": st.column_config.TextColumn("Product Name", width="medium"),
            "category": st.column_config.TextColumn("Category", width="small"),
            "status": st.column_config.TextColumn("Status", width="small"),
            "quantity": st.column_config.NumberColumn("Qty", format="%d"),
            "stock_health": st.column_config.ProgressColumn(
                "Stock Health",
                min_value=0.0,
                max_value=1.0,
                format=" ",
                help="On-hand quantity relative to 2× minimum stock threshold",
            ),
            "min_stock": st.column_config.NumberColumn("Min", format="%d"),
            "price": st.column_config.NumberColumn("Price", format="₹%.2f"),
            "stock_value": st.column_config.NumberColumn("Total Value", format="₹%.2f"),
            "supplier": st.column_config.TextColumn("Supplier", width="small"),
            "location": st.column_config.TextColumn("Location", width="small"),
        },
    )

    # Quick Action Bar for selected row (or dropdown fallback)
    selected_rows = event.selection.rows if event and hasattr(event, "selection") else []
    selected_product = None
    if selected_rows:
        idx = selected_rows[0]
        if idx < len(filtered):
            selected_product = filtered.iloc[idx].to_dict()

    with st.container(border=True):
        if selected_product is None:
            a1, a2 = st.columns([3, 1.1])
            with a1:
                st.caption("💡 **Tip:** Select any row in the table above to quickly **Edit**, **Adjust Stock**, or **Delete**.")
            with a2:
                export_cols = [
                    "sku", "name", "category", "status", "quantity", "unit",
                    "min_stock", "cost_price", "price", "stock_value", "supplier",
                    "location", "updated_at", "updated_by",
                ]
                st.download_button(
                    "⬇️ Export CSV",
                    data=utils.df_to_safe_csv(filtered[export_cols]),
                    file_name="inventory_export.csv",
                    mime="text/csv",
                    width="stretch",
                )
        else:
            st_cls = (
                "pill-out" if selected_product["status"] == "Out of Stock"
                else ("pill-low" if selected_product["status"] == "Low Stock" else "pill-ok")
            )
            a_info, a_adj, a_edit, a_del = st.columns([2.6, 1.05, 0.9, 0.9])
            with a_info:
                st.markdown(
                    f"**{selected_product['name']}** (`{selected_product['sku']}`) &nbsp;"
                    f'<span class="status-pill {st_cls}">{selected_product["status"]}</span>  \n'
                    f"<span style='opacity:0.7;font-size:0.82rem;'>"
                    f"{selected_product['quantity']} {selected_product['unit']} on hand · "
                    f"{utils.format_currency(selected_product['price'])} / {selected_product['unit']}"
                    f"</span>",
                    unsafe_allow_html=True,
                )
            with a_adj:
                if st.button("🔄 Adjust Stock", width="stretch"):
                    _dialog_adjust_stock(selected_product, actor)
            with a_edit:
                if st.button("✏️ Edit", width="stretch"):
                    _dialog_edit_product(selected_product, cat_list, actor)
            with a_del:
                if common.is_admin():
                    if st.button("🗑️ Delete", width="stretch"):
                        _dialog_delete_product(selected_product, actor)
                else:
                    st.button("🗑️ Delete", width="stretch", disabled=True, help="Admin access required")
