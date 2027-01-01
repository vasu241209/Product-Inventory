"""Persistent category management page with full modal CRUD."""

from __future__ import annotations

import streamlit as st

import db
from ui import common


@st.dialog("Add Category")
def _dialog_add_category() -> None:
    with st.form("dlg_add_cat"):
        name = st.text_input("Category Name *", placeholder="e.g. Furniture")
        description = st.text_area("Description", placeholder="Optional description for this category...", height=75)
        if st.form_submit_button("Create Category", type="primary", width="stretch"):
            ok, msg, canonical = db.add_category(name, description=description)
            if ok:
                common.clear_data_cache()
                common.set_flash("success", msg)
                st.rerun()
            else:
                st.info(msg) if canonical else st.error(msg)


@st.dialog("Edit Category")
def _dialog_edit_category(cat: dict, actor: str) -> None:
    is_fallback = cat["name"].lower() == "uncategorized"
    with st.form(f"dlg_edit_cat_{cat['id']}"):
        new_name = st.text_input("Category Name *", value=cat["name"], disabled=is_fallback)
        new_desc = st.text_area("Description", value=cat.get("description") or "", height=75)
        if is_fallback:
            st.caption("'Uncategorized' is the system fallback bucket; you can edit its description only.")
        if st.form_submit_button("Save Changes", type="primary", width="stretch"):
            ok, msg = db.update_category(
                int(cat["id"]),
                cat["name"] if is_fallback else new_name,
                description=new_desc,
                performed_by=actor,
            )
            if ok:
                common.clear_data_cache()
                common.set_flash("success", msg)
                st.rerun()
            else:
                st.error(msg)


@st.dialog("Delete Category")
def _dialog_delete_category(cat: dict, actor: str) -> None:
    st.warning(
        f"Delete category **{cat['name']}**?  \n"
        f"**{cat['product_count']}** product(s) will be reassigned to **Uncategorized**."
    )
    with st.form(f"dlg_del_cat_{cat['id']}"):
        confirm = st.checkbox(f"I confirm deleting '{cat['name']}'")
        if st.form_submit_button("Delete Category", type="primary", width="stretch"):
            if not confirm:
                st.warning("Please confirm before deleting.")
            else:
                ok, msg = db.delete_category(cat["name"], performed_by=actor)
                if ok:
                    common.clear_data_cache()
                    common.set_flash("warning", msg)
                    st.rerun()
                else:
                    st.error(msg)


def render_categories_page() -> None:
    """Render database-backed category table with modal Create / Edit / Delete."""
    actor = common.current_user().get("username", "system")

    h_col, b_col = st.columns([4, 1.1])
    with h_col:
        common.render_page_header(
            "Categories",
            "Organize products into persistent categories with descriptions and live counts.",
        )
    with b_col:
        st.write("")
        if st.button("➕ Add Category", type="primary", width="stretch"):
            _dialog_add_category()

    cat_df = db.get_categories_df()
    if cat_df.empty:
        common.render_empty_state("🏷️", "No categories yet", "Click 'Add Category' to create your first category.")
        return

    c1, c2, c3 = st.columns(3)
    with c1:
        common.render_kpi_card("Total Categories", f"{len(cat_df):,}", tone="blue")
    with c2:
        common.render_kpi_card("Assigned SKUs", f"{int(cat_df['product_count'].sum()):,}", tone="good")
    with c3:
        unused = int((cat_df["product_count"] == 0).sum())
        common.render_kpi_card("Empty Categories", f"{unused:,}", tone="warn" if unused else "good")

    st.write("")

    table_df = cat_df[["name", "description", "product_count", "total_units", "created_at"]].reset_index(drop=True)
    event = st.dataframe(
        table_df,
        width="stretch",
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        column_config={
            "name": st.column_config.TextColumn("Category", width="medium"),
            "description": st.column_config.TextColumn("Description", width="large"),
            "product_count": st.column_config.NumberColumn("SKUs", format="%d"),
            "total_units": st.column_config.NumberColumn("Total Units", format="%d"),
            "created_at": st.column_config.TextColumn("Created (UTC)"),
        },
    )

    sel_rows = event.selection.rows if event and hasattr(event, "selection") else []
    with st.container(border=True):
        if not sel_rows:
            st.caption("💡 Select any category row above to **Edit** (rename/description) or **Delete**.")
        else:
            cat = cat_df.iloc[sel_rows[0]].to_dict()
            is_fallback = cat["name"].lower() == "uncategorized"
            a1, a2, a3 = st.columns([3, 1, 1])
            with a1:
                st.markdown(
                    f"**{cat['name']}** · {cat['product_count']} SKU(s), {cat['total_units']} units  \n"
                    f"<span style='color:#64748b;font-size:0.82rem;'>{cat['description'] or 'No description'}</span>",
                    unsafe_allow_html=True,
                )
            with a2:
                if st.button("✏️ Edit", width="stretch"):
                    _dialog_edit_category(cat, actor)
            with a3:
                if is_fallback:
                    st.button("🗑️ Delete", width="stretch", disabled=True, help="System fallback cannot be deleted")
                elif not common.is_admin():
                    st.button("🗑️ Delete", width="stretch", disabled=True, help="Admin access required")
                else:
                    if st.button("🗑️ Delete", width="stretch"):
                        _dialog_delete_category(cat, actor)
