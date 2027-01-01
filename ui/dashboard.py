"""Executive dashboard with KPIs, reorder alerts, and interactive Plotly charts."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import db
import utils
from ui import common


def render_dashboard(df: pd.DataFrame) -> None:
    """Render the main inventory dashboard."""
    common.render_page_header(
        "Dashboard",
        "Live snapshot of stock levels, valuation, reorder alerts, and recent activity.",
    )

    if df.empty:
        st.info(
            "Your inventory is currently empty. Use **Manage Products** to add your first SKU "
            "or **Import / Export** to upload a CSV catalog."
        )
        return

    enriched = common.enrich_products_df(df)
    total_skus = len(enriched)
    total_units = int(enriched["quantity"].sum())
    total_retail_value = float(enriched["stock_value"].sum())
    total_cost_value = float(enriched["cost_value"].sum())
    has_cost = (enriched["cost_price"] > 0).any()
    est_profit = total_retail_value - total_cost_value if has_cost else None

    low_stock_df = enriched[enriched["status"] == "Low Stock"]
    out_of_stock_df = enriched[enriched["status"] == "Out of Stock"]
    alert_df = enriched[enriched["status"].isin(["Out of Stock", "Low Stock"])].sort_values(
        ["quantity", "name"]
    )

    # KPI Row
    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        common.render_kpi_card("Active SKUs", f"{total_skus:,}", f"{enriched['category'].nunique()} categories")
    with c2:
        common.render_kpi_card("Total Units", f"{total_units:,}", "Across all locations")
    with c3:
        sub = (
            f"Est. margin {utils.format_currency(est_profit)}"
            if est_profit is not None
            else "Add cost prices for margin"
        )
        common.render_kpi_card("Inventory Value", utils.format_currency(total_retail_value), sub, tone="good")
    with c4:
        common.render_kpi_card(
            "Low Stock",
            f"{len(low_stock_df):,}",
            "At or below min level",
            tone="warn" if len(low_stock_df) else "",
        )
    with c5:
        common.render_kpi_card(
            "Out of Stock",
            f"{len(out_of_stock_df):,}",
            "Needs immediate reorder",
            tone="danger" if len(out_of_stock_df) else "",
        )

    st.write("")

    # Reorder Alerts Section
    if not alert_df.empty:
        with st.expander(f"⚠️ Reorder Alerts — {len(alert_df)} item(s) need attention", expanded=True):
            display_alert = alert_df[
                ["sku", "name", "category", "supplier", "quantity", "min_stock", "reorder_qty", "status"]
            ].rename(
                columns={
                    "sku": "SKU",
                    "name": "Product",
                    "category": "Category",
                    "supplier": "Supplier",
                    "quantity": "On Hand",
                    "min_stock": "Min Level",
                    "reorder_qty": "Suggested Reorder",
                    "status": "Status",
                }
            )
            st.dataframe(display_alert, width="stretch", hide_index=True)
            st.download_button(
                "⬇️ Download Reorder List (CSV)",
                data=utils.df_to_safe_csv(display_alert),
                file_name="reorder_alerts.csv",
                mime="text/csv",
            )

    # Interactive Charts Row 1
    col_left, col_right = st.columns([1.35, 1])
    with col_left:
        st.subheader("Stock Level vs. Minimum Threshold")
        top_n = min(15, len(enriched))
        chart_df = enriched.sort_values("quantity", ascending=True).head(top_n)
        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                name="On Hand",
                x=chart_df["label"],
                y=chart_df["quantity"],
                marker_color="#2563eb",
            )
        )
        fig.add_trace(
            go.Bar(
                name="Min Stock",
                x=chart_df["label"],
                y=chart_df["min_stock"],
                marker_color="#f59e0b",
            )
        )
        fig.update_layout(
            barmode="group",
            height=340,
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            margin=dict(l=10, r=10, t=24, b=10),
            xaxis_title="",
            yaxis_title="Units",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

    with col_right:
        st.subheader("Inventory Value by Category")
        cat_val = (
            enriched.groupby("category", as_index=False)["stock_value"]
            .sum()
            .sort_values("stock_value", ascending=False)
        )
        fig_pie = px.pie(
            cat_val,
            names="category",
            values="stock_value",
            hole=0.48,
            color_discrete_sequence=px.colors.qualitative.Safe,
        )
        fig_pie.update_traces(
            textposition="inside",
            textinfo="percent+label",
            textfont=dict(color="#ffffff", size=12),
        )
        fig_pie.update_layout(
            height=340,
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            margin=dict(l=10, r=10, t=20, b=10),
            showlegend=False,
        )
        st.plotly_chart(fig_pie, use_container_width=True, config={"displayModeBar": False})

    # Charts Row 2: Movement Activity + Recent Ledger
    movements = db.get_stock_movements(limit=200)
    col_m1, col_m2 = st.columns([1.2, 1])

    with col_m1:
        st.subheader("Stock Movement Activity")
        if movements.empty:
            st.caption("No stock movements recorded yet.")
        else:
            mv = movements.copy()
            mv["date"] = pd.to_datetime(mv["created_at"], errors="coerce").dt.date
            mv_in_out = mv[mv["movement_type"].isin(["INITIAL", "STOCK_IN", "STOCK_OUT", "IMPORT", "ADJUSTMENT"])].copy()
            if mv_in_out.empty:
                st.caption("No quantity changes recorded yet.")
            else:
                mv_in_out["direction"] = mv_in_out["quantity_change"].apply(
                    lambda x: "Added" if x > 0 else ("Removed" if x < 0 else "No Change")
                )
                mv_in_out["abs_qty"] = mv_in_out["quantity_change"].abs()
                daily = (
                    mv_in_out[mv_in_out["direction"] != "No Change"]
                    .groupby(["date", "direction"], as_index=False)["abs_qty"]
                    .sum()
                )
                if daily.empty:
                    st.caption("No quantity changes recorded yet.")
                else:
                    fig_mv = px.bar(
                        daily,
                        x="date",
                        y="abs_qty",
                        color="direction",
                        barmode="group",
                        color_discrete_map={"Added": "#10b981", "Removed": "#ef4444"},
                        labels={"date": "Date", "abs_qty": "Units", "direction": "Type"},
                    )
                    fig_mv.update_layout(
                        height=300,
                        paper_bgcolor="rgba(0,0,0,0)",
                        plot_bgcolor="rgba(0,0,0,0)",
                        margin=dict(l=10, r=10, t=20, b=10),
                        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                    )
                    st.plotly_chart(fig_mv, use_container_width=True, config={"displayModeBar": False})

    with col_m2:
        st.subheader("Recent Activity")
        if movements.empty:
            st.caption("No audit events yet.")
        else:
            recent = movements.head(8)[["created_at", "sku", "movement_type", "quantity_change", "performed_by"]].rename(
                columns={
                    "created_at": "Time (UTC)",
                    "sku": "SKU",
                    "movement_type": "Action",
                    "quantity_change": "Delta",
                    "performed_by": "User",
                }
            )
            st.dataframe(recent, width="stretch", hide_index=True)
