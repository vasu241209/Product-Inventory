"""Executive dashboard with KPIs, reorder alerts, and polished Plotly charts."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import db
import utils
from ui import common

DONUT_PALETTE = ["#2563eb", "#10b981", "#f59e0b", "#8b5cf6", "#ec4899", "#06b6d4", "#64748b"]


def _format_short_value(val: float) -> str:
    if val >= 10_000_000:
        return f"₹{val / 10_000_000:.1f}Cr"
    if val >= 100_000:
        return f"₹{val / 100_000:.1f}L"
    if val >= 1_000:
        return f"₹{val / 1_000:.1f}k"
    return f"₹{val:,.0f}"


def render_dashboard(df: pd.DataFrame) -> None:
    """Render the main inventory dashboard."""
    common.render_page_header(
        "Dashboard",
        "Live snapshot of stock levels, valuation, reorder alerts, and recent activity.",
    )

    if df.empty:
        common.render_empty_state(
            "📊",
            "No inventory data yet",
            "Add your first SKU under Manage Products or import a CSV catalog to unlock analytics.",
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
        common.render_kpi_card("Active SKUs", f"{total_skus:,}", f"{enriched['category'].nunique()} categories", tone="blue")
    with c2:
        common.render_kpi_card("Total Units", f"{total_units:,}", "Across all locations", tone="blue")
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
            tone="warn" if len(low_stock_df) else "blue",
        )
    with c5:
        common.render_kpi_card(
            "Out of Stock",
            f"{len(out_of_stock_df):,}",
            "Needs immediate reorder",
            tone="danger" if len(out_of_stock_df) else "blue",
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

    is_dark = common.get_theme_mode() == "dark"
    chart_text = "#e2e8f0" if is_dark else "#1e293b"
    muted_text = "#94a3b8" if is_dark else "#64748b"
    grid_color = "rgba(148,163,184,0.16)" if is_dark else "rgba(15,23,42,0.07)"
    slice_border = "#1e293b" if is_dark else "#ffffff"

    # Interactive Charts Row 1
    col_left, col_right = st.columns([1.4, 1])
    with col_left:
        with st.container(border=True):
            st.markdown("#### Stock Level vs. Minimum Threshold")
            st.caption("Bars turn amber when low stock and red when out of stock.")
            top_n = min(12, len(enriched))
            chart_df = enriched.sort_values("quantity", ascending=True).head(top_n)

            bar_colors = [
                "#ef4444" if s == "Out of Stock" else ("#f59e0b" if s == "Low Stock" else "#2563eb")
                for s in chart_df["status"]
            ]
            max_y = max(int(chart_df["quantity"].max()), int(chart_df["min_stock"].max()), 1)

            fig = go.Figure()
            fig.add_trace(
                go.Bar(
                    name="On Hand",
                    x=chart_df["label"],
                    y=chart_df["quantity"],
                    marker=dict(color=bar_colors, cornerradius=6),
                    text=chart_df["quantity"],
                    textposition="outside",
                    textfont=dict(size=12, color=chart_text),
                    width=0.32 if len(chart_df) <= 4 else None,
                    customdata=chart_df[["category", "status", "min_stock"]],
                    hovertemplate=(
                        "<b>%{x}</b><br>"
                        "On Hand: %{y} units<br>"
                        "Min Level: %{customdata[2]}<br>"
                        "Status: %{customdata[1]}<extra></extra>"
                    ),
                )
            )
            fig.add_trace(
                go.Bar(
                    name="Min Level",
                    x=chart_df["label"],
                    y=chart_df["min_stock"],
                    marker=dict(color="rgba(148,163,184,0.45)", cornerradius=6),
                    text=chart_df["min_stock"],
                    textposition="outside",
                    textfont=dict(size=11, color=muted_text),
                    width=0.32 if len(chart_df) <= 4 else None,
                    hovertemplate="<b>%{x}</b><br>Min Threshold: %{y} units<extra></extra>",
                )
            )
            fig.update_layout(
                barmode="group",
                bargap=0.38,
                bargroupgap=0.14,
                height=340,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color=chart_text, size=12),
                margin=dict(l=16, r=16, t=38, b=24),
                xaxis=dict(
                    title="",
                    automargin=True,
                    showgrid=False,
                    linecolor=grid_color,
                    tickfont=dict(color=chart_text, size=12),
                ),
                yaxis=dict(
                    title=dict(text="Units", standoff=12, font=dict(color=muted_text, size=12)),
                    automargin=True,
                    range=[0, max_y * 1.24],
                    gridcolor=grid_color,
                    zeroline=False,
                    tickfont=dict(color=muted_text, size=11),
                ),
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=1.03,
                    xanchor="right",
                    x=1,
                    font=dict(color=chart_text, size=12),
                ),
            )
            st.plotly_chart(fig, use_container_width=True, theme=None, config={"displayModeBar": False})

    with col_right:
        with st.container(border=True):
            st.markdown("#### Inventory Value by Category")
            st.caption("Share of total selling valuation across categories.")
            cat_val = (
                enriched.groupby("category", as_index=False)["stock_value"]
                .sum()
                .sort_values("stock_value", ascending=False)
            )
            fig_pie = go.Figure(
                data=[
                    go.Pie(
                        labels=cat_val["category"],
                        values=cat_val["stock_value"],
                        hole=0.62,
                        sort=False,
                        marker=dict(
                            colors=DONUT_PALETTE[: len(cat_val)],
                            line=dict(color=slice_border, width=2.5),
                        ),
                        textinfo="percent",
                        textposition="inside",
                        textfont=dict(color="#ffffff", size=12),
                        hovertemplate="<b>%{label}</b><br>Value: ₹%{value:,.2f}<br>Share: %{percent}<extra></extra>",
                    )
                ]
            )
            fig_pie.update_layout(
                height=340,
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color=chart_text, size=12),
                margin=dict(l=16, r=16, t=16, b=36),
                legend=dict(
                    orientation="h",
                    yanchor="top",
                    y=-0.04,
                    xanchor="center",
                    x=0.5,
                    font=dict(color=chart_text, size=12),
                ),
                annotations=[
                    dict(
                        text=(
                            f"<span style='font-size:11px;color:{muted_text}'>TOTAL</span><br>"
                            f"<b style='font-size:18px;color:{chart_text}'>{_format_short_value(total_retail_value)}</b>"
                        ),
                        x=0.5,
                        y=0.5,
                        showarrow=False,
                        align="center",
                    )
                ],
            )
            st.plotly_chart(fig_pie, use_container_width=True, theme=None, config={"displayModeBar": False})

    st.write("")

    # Charts Row 2: Movement Activity + Recent Ledger
    movements = db.get_stock_movements(limit=200)
    col_m1, col_m2 = st.columns([1.25, 1])

    with col_m1:
        with st.container(border=True):
            st.markdown("#### Stock Movement Activity")
            st.caption("Total units added vs. removed per day.")
            if movements.empty:
                st.caption("No stock movements recorded yet.")
            else:
                mv = movements.copy()
                mv["dt"] = pd.to_datetime(mv["created_at"], errors="coerce")
                mv = mv.dropna(subset=["dt"])
                mv_in_out = mv[
                    mv["movement_type"].isin(["INITIAL", "STOCK_IN", "STOCK_OUT", "IMPORT", "ADJUSTMENT"])
                ].copy()
                if mv_in_out.empty:
                    st.caption("No quantity changes recorded yet.")
                else:
                    mv_in_out["day_sort"] = mv_in_out["dt"].dt.normalize()
                    mv_in_out["Added"] = mv_in_out["quantity_change"].clip(lower=0)
                    mv_in_out["Removed"] = (-mv_in_out["quantity_change"]).clip(lower=0)
                    daily = (
                        mv_in_out.groupby("day_sort", as_index=False)[["Added", "Removed"]]
                        .sum()
                        .sort_values("day_sort")
                    )
                    daily = daily[(daily["Added"] > 0) | (daily["Removed"] > 0)]
                    if daily.empty:
                        st.caption("No quantity changes recorded yet.")
                    else:
                        daily["day_label"] = daily["day_sort"].dt.strftime("%d %b")
                        max_mv = max(int(daily["Added"].max()), int(daily["Removed"].max()), 1)
                        bar_w = 0.24 if len(daily) <= 2 else (0.34 if len(daily) <= 5 else None)

                        fig_mv = go.Figure()
                        fig_mv.add_trace(
                            go.Bar(
                                name="Units Added",
                                x=daily["day_label"],
                                y=daily["Added"],
                                marker=dict(color="#10b981", cornerradius=6),
                                text=daily["Added"].apply(lambda v: f"+{int(v)}" if v > 0 else ""),
                                textposition="outside",
                                textfont=dict(size=12, color="#10b981"),
                                width=bar_w,
                                hovertemplate="<b>%{x}</b><br>Added: +%{y} units<extra></extra>",
                            )
                        )
                        fig_mv.add_trace(
                            go.Bar(
                                name="Units Removed",
                                x=daily["day_label"],
                                y=daily["Removed"],
                                marker=dict(color="#ef4444", cornerradius=6),
                                text=daily["Removed"].apply(lambda v: f"-{int(v)}" if v > 0 else ""),
                                textposition="outside",
                                textfont=dict(size=12, color="#ef4444"),
                                width=bar_w,
                                hovertemplate="<b>%{x}</b><br>Removed: -%{y} units<extra></extra>",
                            )
                        )
                        fig_mv.update_layout(
                            barmode="group",
                            bargap=0.42,
                            bargroupgap=0.14,
                            height=290,
                            paper_bgcolor="rgba(0,0,0,0)",
                            plot_bgcolor="rgba(0,0,0,0)",
                            font=dict(color=chart_text, size=12),
                            margin=dict(l=16, r=16, t=34, b=20),
                            xaxis=dict(
                                type="category",
                                title="",
                                automargin=True,
                                showgrid=False,
                                linecolor=grid_color,
                                tickfont=dict(color=chart_text, size=12),
                            ),
                            yaxis=dict(
                                title=dict(text="Units", standoff=12, font=dict(color=muted_text, size=12)),
                                automargin=True,
                                range=[0, max_mv * 1.28],
                                gridcolor=grid_color,
                                zeroline=False,
                                tickfont=dict(color=muted_text, size=11),
                            ),
                            legend=dict(
                                orientation="h",
                                yanchor="bottom",
                                y=1.03,
                                xanchor="right",
                                x=1,
                                font=dict(color=chart_text, size=12),
                            ),
                        )
                        st.plotly_chart(fig_mv, use_container_width=True, theme=None, config={"displayModeBar": False})

    with col_m2:
        with st.container(border=True):
            st.markdown("#### Recent Activity")
            st.caption("Latest audit events across your inventory.")
            if movements.empty:
                st.caption("No audit events yet.")
            else:
                recent = movements.head(8)[
                    ["created_at", "sku", "movement_type", "quantity_change", "performed_by"]
                ].reset_index(drop=True)
                st.dataframe(
                    recent,
                    width="stretch",
                    hide_index=True,
                    height=290,
                    column_config={
                        "created_at": st.column_config.TextColumn("Time (UTC)"),
                        "sku": st.column_config.TextColumn("SKU", width="small"),
                        "movement_type": st.column_config.TextColumn("Action", width="small"),
                        "quantity_change": st.column_config.NumberColumn("Delta", format="%+d"),
                        "performed_by": st.column_config.TextColumn("User", width="small"),
                    },
                )
