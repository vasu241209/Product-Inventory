"""Bulk CSV Import with row validation preview and SQLite backup downloads."""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import streamlit as st

import db
import utils
from ui import common


def render_import_export_page(df: pd.DataFrame) -> None:
    """Render bulk CSV import and backup/export tools."""
    common.render_page_header(
        "Import / Export & Backups",
        "Bulk-load products from CSV with strict validation, export safe reports, or download a database snapshot.",
    )

    actor = common.current_user().get("username", "system")

    tab_import, tab_export = st.tabs(["📥 Bulk CSV Import", "📤 Export & Backup"])

    with tab_import:
        st.markdown(
            "**Required columns:** `sku`, `name`, `category`, `quantity`, `price`  \n"
            "**Optional columns:** `cost_price`, `min_stock`, `supplier`, `unit`, `location`, `description`"
        )
        st.download_button(
            "⬇️ Download Sample CSV Template",
            data=utils.build_import_template_csv(),
            file_name="inventory_import_template.csv",
            mime="text/csv",
        )

        uploaded = st.file_uploader("Upload Product CSV", type=["csv"])
        if uploaded is not None:
            valid_rows, errors = utils.parse_import_csv(uploaded.getvalue())

            if errors:
                with st.expander(f"⚠️ {len(errors)} validation issue(s) found", expanded=True):
                    for err in errors:
                        st.write(f"- {err}")

            if valid_rows:
                st.success(f"Validated **{len(valid_rows)}** row(s) ready to import.")
                preview_df = pd.DataFrame(valid_rows)
                st.dataframe(preview_df, width="stretch", hide_index=True)

                dup_mode = st.radio(
                    "If a SKU already exists in the database:",
                    ["Skip existing SKUs", "Update existing SKUs with CSV values"],
                    horizontal=True,
                )
                on_duplicate = "skip" if dup_mode.startswith("Skip") else "update"

                if st.button(f"Import {len(valid_rows)} Row(s)", type="primary"):
                    summary = db.bulk_import_products(
                        valid_rows,
                        on_duplicate=on_duplicate,
                        performed_by=actor,
                    )
                    common.clear_data_cache()
                    parts = [
                        f"Added: **{summary['added']}**",
                        f"Updated: **{summary['updated']}**",
                        f"Skipped: **{summary['skipped']}**",
                    ]
                    if summary["errors"]:
                        st.error("Some rows failed: " + "; ".join(summary["errors"]))
                    common.set_flash("success", "Import complete — " + " · ".join(parts))
                    st.rerun()
            elif not errors:
                st.warning("No valid rows found to import.")

    with tab_export:
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("CSV Exports")
            if df.empty:
                st.caption("No inventory data to export yet.")
            else:
                enriched = common.enrich_products_df(df)
                st.download_button(
                    "⬇️ Full Inventory CSV",
                    data=utils.df_to_safe_csv(enriched),
                    file_name="inventory_full_export.csv",
                    mime="text/csv",
                    width="stretch",
                )
            movements = db.get_stock_movements(limit=1000)
            if not movements.empty:
                st.download_button(
                    "⬇️ Stock Movement Audit Log CSV",
                    data=utils.df_to_safe_csv(movements),
                    file_name="stock_movements_audit.csv",
                    mime="text/csv",
                    width="stretch",
                )

        with c2:
            st.subheader("SQLite Database Backup")
            if common.is_admin():
                st.caption("Generates a consistent point-in-time snapshot using SQLite's online backup API.")
                stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
                if st.button("Prepare Standard Backup (.db)", width="stretch"):
                    st.session_state["_db_backup"] = (
                        f"inventory_backup_{stamp}.db",
                        db.create_database_backup_bytes(),
                    )
                    db.log_security_event(actor, "BACKUP_CREATED", "Prepared unencrypted SQLite backup")
                backup = st.session_state.get("_db_backup")
                if backup:
                    fname, payload = backup
                    st.download_button(
                        f"⬇️ Download {fname}",
                        data=payload,
                        file_name=fname,
                        mime="application/octet-stream",
                        width="stretch",
                    )

                st.divider()
                st.caption("🔒 **Encrypted Backup (PBKDF2-HMAC-SHA256 + Fernet)**")
                if utils.has_cryptography():
                    with st.form("enc_backup_form"):
                        enc_pw = st.text_input("Backup Passphrase (min 8 chars)", type="password")
                        if st.form_submit_button("Prepare Encrypted Backup (.enc)", width="stretch"):
                            if len(enc_pw) < 8:
                                st.error("Passphrase must be at least 8 characters long.")
                            else:
                                raw_db = db.create_database_backup_bytes()
                                encrypted = utils.encrypt_bytes_with_passphrase(raw_db, enc_pw)
                                st.session_state["_db_enc_backup"] = (
                                    f"inventory_backup_{stamp}.db.enc",
                                    encrypted,
                                )
                                db.log_security_event(actor, "BACKUP_CREATED", "Prepared encrypted SQLite backup")
                    enc_backup = st.session_state.get("_db_enc_backup")
                    if enc_backup:
                        ename, epayload = enc_backup
                        st.download_button(
                            f"⬇️ Download {ename}",
                            data=epayload,
                            file_name=ename,
                            mime="application/octet-stream",
                            width="stretch",
                        )
                else:
                    st.info("Install `cryptography` (`pip install cryptography`) to enable password-protected `.db.enc` backups.")
            else:
                st.warning("Only **admin** accounts can download raw database backups.")
