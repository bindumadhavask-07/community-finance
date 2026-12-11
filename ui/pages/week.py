"""Weekly financial overview screen with Plotly 7-day chart."""

from __future__ import annotations

import html

import plotly.graph_objects as go
import streamlit as st

from community_finance.core.calculations import compute_week_summary, format_rupees
from community_finance.core.models import AppState
from community_finance.core.reports import generate_financial_activity_pdf
from community_finance.db import FinanceRepository
from community_finance.i18n.translations import get_weekday_label, t
from ui.components import render_stat_tile, render_transactions_list
from ui.state import delete_transaction_flow, navigate_to, set_toast


def render_week_page(repo: FinanceRepository, state: AppState, today_str: str) -> None:
    """Render 7-day financial summary, Plotly bar chart, weekday pattern, and recent entries."""
    lang = state.settings.language
    week = compute_week_summary(state, today_str)

    st.subheader(t(lang, "week_title"))

    has_week_activity = week.total_earned > 0 or week.total_spent > 0
    has_any_tx = len(state.transactions) > 0

    # Key weekly metrics (always computed from Stage 1 WeekSummary)
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_stat_tile(
            t(lang, "week_earned"),
            format_rupees(week.total_earned),
            accent_color="#0D6E6E",
        )
    with c2:
        render_stat_tile(
            t(lang, "week_spent"),
            format_rupees(week.total_spent),
        )
    with c3:
        render_stat_tile(
            t(lang, "week_set_aside"),
            format_rupees(week.amount_set_aside),
        )
    with c4:
        render_stat_tile(
            t(lang, "week_cover_change"),
            f"{week.cover_now} d",
            subtext=t(
                lang,
                "week_cover_vs",
                start=week.cover_start_of_week,
                now=week.cover_now,
            ),
            accent_color="#0D6E6E",
        )

    if not has_any_tx and not has_week_activity:
        st.markdown(
            f'<div class="cf-notice-banner">{html.escape(t(lang, "week_no_entries"))}</div>',
            unsafe_allow_html=True,
        )
        if st.button(
            t(lang, "week_add_today_btn"),
            type="primary",
            key="week_add_today_btn",
        ):
            navigate_to("add", add_initial_type="expense")
            st.rerun()

    # Seven-day Income vs Expense Plotly grouped bar chart (safe even on empty datasets)
    st.markdown(f"**{t(lang, 'week_chart_title')}**")
    x_labels = [
        f"{get_weekday_label(lang, d.weekday_index)} {d.date[8:]}"
        for d in week.days
    ]
    earned_rs = [round(d.earned / 100.0, 2) for d in week.days]
    spent_rs = [round(d.spent / 100.0, 2) for d in week.days]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            name=t(lang, "week_earned"),
            x=x_labels,
            y=earned_rs,
            marker_color="#0D6E6E",
            hovertemplate="%{x}<br>" + t(lang, "week_earned") + ": ₹%{y:,.0f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            name=t(lang, "week_spent"),
            x=x_labels,
            y=spent_rs,
            marker_color="#D97706",
            hovertemplate="%{x}<br>" + t(lang, "week_spent") + ": ₹%{y:,.0f}<extra></extra>",
        )
    )
    fig.update_layout(
        barmode="group",
        height=300,
        margin={"l": 12, "r": 12, "t": 20, "b": 24},
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        yaxis_title="₹",
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1},
        xaxis={"showgrid": False},
        yaxis={"gridcolor": "#E2E8F0", "rangemode": "tozero"},
    )
    st.plotly_chart(fig, use_container_width=True)

    # Highlights row
    has_earnings = any(d.earned > 0 for d in week.days)
    h1, h2, h3 = st.columns(3)
    with h1:
        if has_earnings and week.best_day and week.best_day.earned > 0:
            render_stat_tile(
                t(lang, "week_best_day"),
                format_rupees(week.best_day.earned),
                subtext=get_weekday_label(lang, week.best_day.weekday_index),
                accent_color="#0D6E6E",
            )
    with h2:
        if has_earnings and week.worst_day:
            render_stat_tile(
                t(lang, "week_worst_day"),
                format_rupees(week.worst_day.earned),
                subtext=get_weekday_label(lang, week.worst_day.weekday_index),
            )
    with h3:
        render_stat_tile(
            t(lang, "week_cash_count_total"),
            format_rupees(week.cash_count_weekly_diff),
        )

    # Weekday pattern
    st.subheader(t(lang, "week_pattern_title"))
    if not week.weekday_pattern_available:
        st.markdown(
            f'<div class="cf-notice-banner">{html.escape(t(lang, "week_pattern_locked"))}</div>',
            unsafe_allow_html=True,
        )
    else:
        cols = st.columns(7)
        for col, row in zip(cols, week.weekday_pattern):
            with col:
                render_stat_tile(
                    get_weekday_label(lang, row.weekday_index),
                    f"+{format_rupees(row.avg_earned)}",
                    subtext=f"-{format_rupees(row.avg_spent)}",
                    accent_color="#0D6E6E",
                )

    # Recent activity + Printable Financial Activity PDF Report
    hdr_col, pdf_col = st.columns([3, 1])
    with hdr_col:
        st.subheader(t(lang, "week_recent_tx"))
    with pdf_col:
        pdf_bytes = generate_financial_activity_pdf(state, today_str)
        st.download_button(
            "Download Activity PDF",
            data=pdf_bytes,
            file_name=f"community-finance-activity-{today_str}.pdf",
            mime="application/pdf",
            key="week_download_activity_pdf",
            use_container_width=True,
        )
    render_transactions_list(
        state,
        state.transactions,
        limit=20,
        key_prefix="week_page",
        on_delete=lambda tx_id: _delete_tx(repo, tx_id),
    )


def _delete_tx(repo: FinanceRepository, tx_id: str) -> None:
    delete_transaction_flow(repo, tx_id)
    set_toast("Entry deleted.")
    st.rerun()
