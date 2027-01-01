"""Product CRUD page: Add, Edit all fields, and Delete (admin-only with confirmation)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import db
from ui import common

COMMON_UNITS = ["pcs", "box", "kg", "g", "litre", "pack", "ream", "set", "pair", "meter"]


def render_products_page(df: pd.DataFrame, categories: list[str]) -> None:
    """Render tabbed Add / Edit / Delete product workflows."""
    common.render_page_header(
        "Manage Products",
        "Add new SKUs, edit pricing and metadata, or safely retire discontinued products.",
    )

    user = common.current_user()
    actor = user.get("username", "system")

    tab_add, tab_edit, tab_delete = st.tabs(["➕ Add Product", "✏️ Edit Product", "🗑️ Delete Product"])

    # --- TAB 1: ADD ---
    with tab_add:
        if not categories:
            categories = ["Uncategorized"]
        # Use session-managed form values without clear_on_submit so validation errors preserve input
        with st.form("add_product_form"):
            c1, c2 = st.columns(2)
            with c1:
                sku = st.text_input("SKU *", placeholder="e.g. PRD-003")
                name = st.text_input("Product Name *", placeholder="e.g. Wireless Keyboard")
                category = st.selectbox("Category *", categories)
                supplier = st.text_input("Supplier", placeholder="e.g. TechCorp Supplies")
                location = st.text_input("Warehouse / Shelf Location", placeholder="e.g. Aisle A2")
            with c2:
                quantity = st.number_input("Opening Stock Quantity", min_value=0, step=1, value=10)
                price = st.number_input("Selling Price (₹)", min_value=0.0, step=1.0, value=100.0)
                cost_price = st.number_input("Cost Price (₹)", min_value=0.0, step=1.0, value=0.0)
                min_stock = st.number_input("Low Stock Alert Level", min_value=0, step=1, value=5)
                unit = st.selectbox("Unit", COMMON_UNITS, index=0)

            description = st.text_area("Description / Notes", placeholder="Optional product specifications...", height=75)
            submitted = st.form_submit_button("Add Product", type="primary")

            if submitted:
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

    # --- TAB 2: EDIT ---
    with tab_edit:
        if df.empty:
            st.info("No products available to edit.")
        else:
            options = {
                f"{row.sku} — {row.name} (ID: {row.id})": row
                for row in df.itertuples(index=False)
            }
            selected_label = st.selectbox("Select Product to Edit", list(options.keys()), key="edit_select")
            selected = options[selected_label]
            pid = int(selected.id)

            cat_options = list(categories)
            if selected.category not in cat_options:
                cat_options.append(selected.category)
            cat_idx = cat_options.index(selected.category)

            unit_options = list(COMMON_UNITS)
            if selected.unit not in unit_options:
                unit_options.append(selected.unit)
            unit_idx = unit_options.index(selected.unit)

            st.caption(
                f"Current stock: **{selected.quantity} {selected.unit}** · "
                "To change stock quantity with an audit reason, use **Stock Movements**."
            )

            with st.form(f"edit_product_form_{pid}"):
                c1, c2 = st.columns(2)
                with c1:
                    e_sku = st.text_input("SKU *", value=selected.sku, key=f"e_sku_{pid}")
                    e_name = st.text_input("Product Name *", value=selected.name, key=f"e_name_{pid}")
                    e_cat = st.selectbox("Category *", cat_options, index=cat_idx, key=f"e_cat_{pid}")
                    e_supplier = st.text_input("Supplier", value=selected.supplier or "", key=f"e_sup_{pid}")
                    e_location = st.text_input("Location", value=selected.location or "", key=f"e_loc_{pid}")
                with c2:
                    e_price = st.number_input(
                        "Selling Price (₹)", min_value=0.0, step=1.0, value=float(selected.price), key=f"e_price_{pid}"
                    )
                    e_cost = st.number_input(
                        "Cost Price (₹)", min_value=0.0, step=1.0, value=float(selected.cost_price or 0.0), key=f"e_cost_{pid}"
                    )
                    e_min = st.number_input(
                        "Low Stock Alert Level", min_value=0, step=1, value=int(selected.min_stock), key=f"e_min_{pid}"
                    )
                    e_unit = st.selectbox("Unit", unit_options, index=unit_idx, key=f"e_unit_{pid}")

                e_desc = st.text_area(
                    "Description / Notes",
                    value=selected.description or "",
                    height=75,
                    key=f"e_desc_{pid}",
                )
                save_btn = st.form_submit_button("Save Changes", type="primary")
                if save_btn:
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

    # --- TAB 3: DELETE ---
    with tab_delete:
        if not common.is_admin():
            st.warning("Only **admin** accounts can permanently delete products. Ask an administrator if needed.")
            return
        if df.empty:
            st.info("No products available to delete.")
            return

        del_options = {
            f"{row.sku} — {row.name} ({row.quantity} {row.unit})": row
            for row in df.itertuples(index=False)
        }
        del_label = st.selectbox("Select Product to Delete", list(del_options.keys()), key="del_select")
        target = del_options[del_label]
        st.error(
            f"Deleting **{target.name}** (`{target.sku}`) permanently removes it from the catalog. "
            "Its final quantity and deletion event remain preserved in the Stock Movements audit ledger."
        )
        del_reason = st.text_input("Reason for deletion", placeholder="e.g. Discontinued SKU, duplicate entry")
        confirmed = st.checkbox(
            f"I confirm I want to permanently delete {target.sku}",
            key=f"confirm_del_{target.id}",
        )
        if st.button("Delete Product Permanently", type="primary", disabled=not confirmed):
            ok, msg = db.delete_product(int(target.id), reason=del_reason, performed_by=actor)
            if ok:
                common.clear_data_cache()
                common.set_flash("warning", msg)
                st.rerun()
            else:
                st.error(msg)
