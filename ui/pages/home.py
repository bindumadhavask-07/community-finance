"""Mode-adaptive Home screen (Worker, Household, Student)."""

from __future__ import annotations

import html

import plotly.graph_objects as go
import streamlit as st

from community_finance.core.assistant import answer_support_question, build_live_account_summary
from community_finance.core.calculations import (
    CoverSnapshot,
    compute_cash_count_difference,
    compute_cover_snapshot,
    compute_household_summary,
    compute_student_projection,
    format_rupees,
    iso_to_date_str,
)
from community_finance.core.models import (
    HOUSEHOLD_EXPENSE_CATEGORIES,
    STUDENT_EXPENSE_CATEGORIES,
    AppState,
    CashCountTag,
)
from community_finance.db import FinanceRepository
from community_finance.i18n.translations import t
from ui.components import (
    get_category_label,
    render_cover_hero_card,
    render_stat_tile,
    render_transactions_list,
)
from ui.state import (
    accept_set_aside_flow,
    add_contribution_flow,
    add_expected_income_flow,
    delete_transaction_flow,
    mark_expected_income_received_flow,
    navigate_to,
    rupees_to_paise,
    save_cash_count_flow,
    set_toast,
    settle_split_pair_flow,
    toggle_no_work_today_flow,
)


def _render_worker_home(
    repo: FinanceRepository,
    state: AppState,
    snapshot: CoverSnapshot,
    today_str: str,
) -> None:
    lang = state.settings.language

    # 1. Bad-Day Cover Hero Card
    render_cover_hero_card(state, snapshot)

    # 2. Quick Action Row (I earned / I spent / No work today)
    today_log = next((d for d in state.day_logs if d.date == today_str), None)
    is_no_work = today_log is not None and today_log.status == "no_work"

    col_earn, col_spend, col_nowork = st.columns(3)
    with col_earn:
        st.button(
            t(lang, "btn_i_earned"),
            type="primary",
            use_container_width=True,
            key="home_btn_earned",
            on_click=navigate_to,
            args=("add", "income"),
        )
    with col_spend:
        st.button(
            t(lang, "btn_i_spent"),
            use_container_width=True,
            key="home_btn_spent",
            on_click=navigate_to,
            args=("add", "expense"),
        )
    with col_nowork:
        nowork_label = (
            t(lang, "no_work_already") if is_no_work else t(lang, "btn_no_work")
        )
        if st.button(nowork_label, use_container_width=True, key="home_btn_nowork"):
            _, now_marked = toggle_no_work_today_flow(repo, state, today_str)
            set_toast(
                t(lang, "no_work_logged") if now_marked else t(lang, "no_work_undo")
            )
            st.rerun()

    # 3. Balances & Safe-to-Spend
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_stat_tile(t(lang, "pot_cash"), format_rupees(snapshot.balances.cash))
    with c2:
        render_stat_tile(t(lang, "pot_upi"), format_rupees(snapshot.balances.upi))
    with c3:
        render_stat_tile(
            t(lang, "pot_total"),
            format_rupees(snapshot.balances.total_a),
            accent_color="#0D6E6E",
        )
    with c4:
        safe_sub = (
            t(lang, "safe_essentials_only")
            if snapshot.safe_to_spend.essentials_only
            else ""
        )
        render_stat_tile(
            t(lang, "safe_to_spend_label"),
            format_rupees(snapshot.safe_to_spend.safe_today),
            subtext=safe_sub,
            accent_color="#B45309" if snapshot.safe_to_spend.essentials_only else "#0D6E6E",
        )

    # 4. Today's Income & Expenses + Set-Aside Summary
    today_income = snapshot.income_stats.today_income
    today_expense = sum(
        tx.amount
        for tx in state.transactions
        if tx.type == "expense" and iso_to_date_str(tx.occurred_at) == today_str
    )

    tc1, tc2, tc3 = st.columns(3)
    with tc1:
        render_stat_tile(
            f"Today · {t(lang, 'week_earned')}",
            format_rupees(today_income),
            accent_color="#0D6E6E",
        )
    with tc2:
        render_stat_tile(
            f"Today · {t(lang, 'week_spent')}",
            format_rupees(today_expense),
        )
    with tc3:
        render_stat_tile(
            t(lang, "why_reserve_label"),
            format_rupees(snapshot.total_reserved_label),
            subtext=f"Median daily income: {format_rupees(snapshot.income_stats.median_i)}",
        )

    # 5. Good-Day Set-Aside Suggestion Card
    if snapshot.good_day_set_aside and not st.session_state.get(
        f"dismiss_sa_{today_str}"
    ):
        sug_amt = snapshot.good_day_set_aside.suggested_amount
        amt_fmt = format_rupees(sug_amt)
        st.markdown(
            f"""
            <div class="cf-hero-card cf-hero-okay">
              <div style="font-weight:800;font-size:1.05rem;">{html.escape(t(lang, "sa_card_title", amount=amt_fmt))}</div>
              <div style="font-size:0.9rem;color:#334155;margin-top:0.25rem;">{html.escape(t(lang, "sa_card_body", amount=amt_fmt))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        sa1, sa2 = st.columns(2)
        with sa1:
            if st.button(
                t(lang, "sa_accept_btn", amount=amt_fmt),
                type="primary",
                use_container_width=True,
                key="home_accept_set_aside",
            ):
                accept_set_aside_flow(repo, sug_amt, today_str)
                set_toast(t(lang, "sa_done_toast", amount=amt_fmt))
                st.rerun()
        with sa2:
            if st.button(
                t(lang, "sa_dismiss_btn"),
                use_container_width=True,
                key="home_dismiss_set_aside",
            ):
                st.session_state[f"dismiss_sa_{today_str}"] = True
                st.rerun()

    # 6. Evening Cash Count + "Why this number?" details
    col_cc, col_why = st.columns(2)
    with col_cc:
        with st.expander(f"{t(lang, 'cc_card_title')} — {t(lang, 'cc_open_btn')}"):
            st.caption(t(lang, "cc_card_subtitle"))
            st.write(
                f"**{t(lang, 'cc_expected_label')}:** {format_rupees(snapshot.balances.cash)}"
            )
            default_cash_rs = max(0.0, round(snapshot.balances.cash / 100.0, 2))
            counted_rs = st.number_input(
                t(lang, "cc_counted_label"),
                min_value=0.0,
                value=float(default_cash_rs),
                step=10.0,
                key="cc_counted_rs",
            )
            counted_paise = rupees_to_paise(counted_rs)
            diff = compute_cash_count_difference(snapshot.balances.cash, counted_paise)
            if diff.direction == "unaccounted":
                st.warning(
                    t(lang, "cc_diff_unaccounted", amount=format_rupees(diff.difference))
                )
                tag_choices = ["spent", "gave", "lost", "skip"]
            elif diff.direction == "extra":
                st.info(
                    t(lang, "cc_diff_extra", amount=format_rupees(abs(diff.difference)))
                )
                tag_choices = ["income", "skip"]
            else:
                st.success(t(lang, "cc_diff_exact"))
                tag_choices = ["skip"]

            chosen_tag: CashCountTag = st.selectbox(  # type: ignore[assignment]
                t(lang, "cc_pick_tag"),
                options=tag_choices,
                format_func=lambda k: t(lang, f"cc_tag_{k}"),
                key="cc_tag_select",
            )
            if st.button(
                t(lang, "cc_save_btn"),
                type="primary",
                use_container_width=True,
                key="cc_save_btn",
            ):
                save_cash_count_flow(repo, state, today_str, counted_paise, chosen_tag)
                set_toast(t(lang, "cc_saved_toast"))
                st.rerun()

    with col_why:
        with st.expander(t(lang, "why_this_number")):
            st.write(
                f"- **{t(lang, 'why_total_money')}:** {format_rupees(snapshot.balances.total_a)}"
            )
            st.write(
                f"- **{t(lang, 'why_daily_essential')}:** {format_rupees(snapshot.daily_essential)}"
            )
            st.write(
                f"- **{t(lang, 'why_bills_7d')}:** {format_rupees(snapshot.obligations_due_7_days)}"
            )
            st.write(
                f"- **{t(lang, 'why_income_range')}:** {format_rupees(snapshot.income_stats.p25)} – {format_rupees(snapshot.income_stats.p75)}"
            )
            if snapshot.promised_wages_credit > 0:
                st.write(
                    f"- **{t(lang, 'why_promised_wages')}:** +{format_rupees(snapshot.promised_wages_credit)}"
                )

    # 7. Recent Transactions
    st.subheader(t(lang, "week_recent_tx"))
    render_transactions_list(
        state,
        state.transactions,
        limit=8,
        key_prefix="worker_home",
        on_delete=lambda tx_id: _handle_delete_tx(repo, tx_id),
    )


def _render_household_home(
    repo: FinanceRepository,
    state: AppState,
    snapshot: CoverSnapshot,
    today_str: str,
) -> None:
    lang = state.settings.language
    hh = compute_household_summary(state, today_str)

    # Top row: Left This Month + Family Cover
    c_left, c_cov = st.columns(2)
    with c_left:
        render_stat_tile(
            t(lang, "hh_left_this_month"),
            format_rupees(hh.left_this_month),
            subtext=f"{t(lang, 'pot_total')}: {format_rupees(snapshot.balances.total_a)} · {t(lang, 'hh_bills_7d')}: {format_rupees(hh.bills_due_7_days_total)}",
            accent_color="#0D6E6E",
        )
    with c_cov:
        render_cover_hero_card(state, snapshot)

    # Quick actions
    qa1, qa2 = st.columns(2)
    with qa1:
        if st.button(
            t(lang, "btn_i_earned"),
            type="primary",
            use_container_width=True,
            key="hh_btn_earned",
        ):
            navigate_to("add", add_initial_type="income")
            st.rerun()
    with qa2:
        if st.button(
            t(lang, "btn_i_spent"),
            use_container_width=True,
            key="hh_btn_spent",
        ):
            navigate_to("add", add_initial_type="expense")
            st.rerun()

    # Balances & Monthly Income/Expense
    b1, b2, b3, b4, b5 = st.columns(5)
    with b1:
        render_stat_tile(t(lang, "pot_cash"), format_rupees(snapshot.balances.cash))
    with b2:
        render_stat_tile(t(lang, "pot_upi"), format_rupees(snapshot.balances.upi))
    with b3:
        render_stat_tile(t(lang, "pot_bank"), format_rupees(snapshot.balances.bank))
    with b4:
        render_stat_tile(
            t(lang, "week_earned"),
            format_rupees(hh.month_income),
            subtext="This month",
            accent_color="#0D6E6E",
        )
    with b5:
        render_stat_tile(
            t(lang, "week_spent"),
            format_rupees(hh.month_expense),
            subtext="This month",
        )

    # Weekly Must-Have Budget Envelope
    pct = (
        min(100, round((hh.weekly_essential_spent / hh.weekly_envelope_limit) * 100))
        if hh.weekly_envelope_limit > 0
        else 0
    )
    bar_color = "#B91C1C" if pct > 95 else "#D97706" if pct > 75 else "#0D6E6E"
    st.markdown(
        f"""
        <div class="cf-card">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span style="font-weight:800;">{html.escape(t(lang, "hh_weekly_envelope"))}</span>
            <span class="tabular-nums" style="font-weight:700;color:#475E5B;">
              {html.escape(t(lang, "hh_spent_of", spent=format_rupees(hh.weekly_essential_spent), limit=format_rupees(hh.weekly_envelope_limit)))}
            </span>
          </div>
          <div class="cf-progress-track">
            <div class="cf-progress-fill" style="width:{pct}%;background:{bar_color};"></div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Category Budget Overview + Settlements & Contributions
    col_cat, col_settle = st.columns(2)
    with col_cat:
        st.subheader(t(lang, "hh_month_budget"))
        for cat in HOUSEHOLD_EXPENSE_CATEGORIES:
            cat_id = str(cat["id"])
            spent = hh.category_spent_this_month.get(cat_id, 0)
            budget = state.household.category_budgets.get(cat_id, 0)
            cat_pct = min(100, round((spent / budget) * 100)) if budget > 0 else 0
            c_color = "#B91C1C" if cat_pct > 95 else "#0D6E6E"
            st.markdown(
                f"""
                <div class="cf-stat-tile" style="padding:0.75rem 0.9rem;">
                  <div style="display:flex;justify-content:space-between;font-size:0.88rem;font-weight:700;">
                    <span>{html.escape(get_category_label(lang, cat_id))}</span>
                    <span class="tabular-nums">{html.escape(format_rupees(spent))} / {html.escape(format_rupees(budget))}</span>
                  </div>
                  <div class="cf-progress-track" style="height:8px;">
                    <div class="cf-progress-fill" style="width:{cat_pct}%;background:{c_color};"></div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with col_settle:
        member_map = {m.id: m.name for m in state.household.members}
        st.subheader(t(lang, "hh_shared_balances"))
        if not hh.settlements:
            st.markdown(
                f'<div class="cf-notice-banner">{html.escape(t(lang, "hh_no_shared"))}</div>',
                unsafe_allow_html=True,
            )
        else:
            for idx, pair in enumerate(hh.settlements):
                from_name = member_map.get(pair.from_member_id, pair.from_member_id)
                to_name = member_map.get(pair.to_member_id, pair.to_member_id)
                sc1, sc2 = st.columns([3, 1])
                with sc1:
                    owes_label = html.escape(
                        t(lang, "hh_owes", **{"from": from_name, "to": to_name})
                    )
                    st.markdown(
                        f"""
                        <div class="cf-tx-row">
                          <span style="font-weight:700;">{owes_label}</span>
                          <span class="tabular-nums" style="font-weight:800;color:#0D6E6E;">{html.escape(format_rupees(pair.amount))}</span>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with sc2:
                    if st.button(
                        t(lang, "hh_mark_settled"),
                        key=f"hh_settle_{idx}",
                        use_container_width=True,
                    ):
                        settle_split_pair_flow(repo, pair.from_member_id, pair.to_member_id)
                        st.rerun()

        st.subheader(t(lang, "hh_contributions"))
        if state.contributions:
            for ct in reversed(state.contributions[-5:]):
                m_name = member_map.get(ct.member_id, ct.member_id)
                st.markdown(
                    f"""
                    <div class="cf-tx-row">
                      <div>
                        <div style="font-weight:700;">{html.escape(m_name)} · {html.escape(ct.purpose)}</div>
                        <div style="font-size:0.78rem;color:#475E5B;">{html.escape(ct.date)}</div>
                      </div>
                      <div class="tabular-nums" style="font-weight:800;color:#0D6E6E;">{html.escape(format_rupees(ct.amount))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        with st.expander(t(lang, "hh_add_contribution")):
            if state.household.members:
                sel_member = st.selectbox(
                    "Member",
                    options=[m.id for m in state.household.members],
                    format_func=lambda mid: member_map.get(mid, mid),
                    key="hh_contrib_member",
                )
                c_amt_rs = st.number_input(
                    t(lang, "add_amount_label"),
                    min_value=0.0,
                    value=1000.0,
                    step=100.0,
                    key="hh_contrib_amt",
                )
                c_purpose = st.text_input(
                    t(lang, "hh_contrib_purpose"),
                    key="hh_contrib_purpose",
                )
                if st.button(
                    t(lang, "wages_save"),
                    type="primary",
                    key="hh_save_contrib",
                ):
                    try:
                        add_contribution_flow(
                            repo,
                            sel_member,
                            rupees_to_paise(c_amt_rs),
                            c_purpose,
                            today_str,
                        )
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

    # Recent Transactions
    st.subheader(t(lang, "week_recent_tx"))
    render_transactions_list(
        state,
        state.transactions,
        limit=8,
        key_prefix="hh_home",
        on_delete=lambda tx_id: _handle_delete_tx(repo, tx_id),
    )


def _render_student_home(
    repo: FinanceRepository,
    state: AppState,
    snapshot: CoverSnapshot,
    today_str: str,
) -> None:
    lang = state.settings.language
    hh = compute_household_summary(state, today_str)
    proj = compute_student_projection(
        snapshot.balances.total_a,
        snapshot.daily_essential,
        state.obligations,
        state.expected_incomes,
        today_str,
        days_ahead=30,
    )

    # Hero Row
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_stat_tile(
            t(lang, "pot_total"),
            format_rupees(snapshot.balances.total_a),
            subtext=f"{t(lang, 'pot_cash')}: {format_rupees(snapshot.balances.cash)} · {t(lang, 'pot_upi')}: {format_rupees(snapshot.balances.upi)}",
            accent_color="#0D6E6E",
        )
    with c2:
        render_stat_tile(
            t(lang, "week_spent"),
            format_rupees(hh.month_expense),
            subtext="This month",
        )
    with c3:
        render_stat_tile(
            t(lang, "home_cover_unit_days", days=snapshot.cover_days),
            t(lang, f"cover_status_{snapshot.status}"),
            subtext=t(lang, "cover_target_note", target=snapshot.target_days),
            accent_color="#0D6E6E" if snapshot.status == "okay" else "#B45309",
        )
    with c4:
        render_stat_tile(
            t(lang, "student_min_balance"),
            format_rupees(proj.min_balance),
            subtext=proj.min_balance_date,
            accent_color="#B91C1C" if proj.min_balance < 0 else "#0D6E6E",
        )

    # Quick actions
    qa1, qa2 = st.columns(2)
    with qa1:
        if st.button(
            t(lang, "btn_i_earned"),
            type="primary",
            use_container_width=True,
            key="st_btn_earned",
        ):
            navigate_to("add", add_initial_type="income")
            st.rerun()
    with qa2:
        if st.button(
            t(lang, "btn_i_spent"),
            use_container_width=True,
            key="st_btn_spent",
        ):
            navigate_to("add", add_initial_type="expense")
            st.rerun()

    # 30-day Projection Chart
    st.subheader(t(lang, "student_projection_title"))
    dates = [pt[0] for pt in proj.daily_series]
    vals_rs = [round(pt[1] / 100.0, 2) for pt in proj.daily_series]
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=dates,
            y=vals_rs,
            mode="lines+markers",
            line={"color": "#0D6E6E", "width": 3},
            marker={"size": 5},
            name=t(lang, "pot_total"),
            hovertemplate="%{x}<br>₹%{y:,.0f}<extra></extra>",
        )
    )
    fig.update_layout(
        margin={"l": 10, "r": 10, "t": 16, "b": 20},
        height=260,
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        yaxis_title="₹",
        xaxis={"showgrid": False},
        yaxis={"gridcolor": "#E2E8F0", "zerolinecolor": "#B91C1C"},
    )
    st.plotly_chart(fig, use_container_width=True)

    # Category-wise expenses & Expected Income
    col_cats, col_exp = st.columns(2)
    with col_cats:
        st.subheader(t(lang, "hh_month_budget"))
        for cat in STUDENT_EXPENSE_CATEGORIES:
            cat_id = str(cat["id"])
            spent = hh.category_spent_this_month.get(cat_id, 0)
            st.markdown(
                f"""
                <div class="cf-tx-row">
                  <span style="font-weight:700;">{html.escape(get_category_label(lang, cat_id))}</span>
                  <span class="tabular-nums" style="font-weight:800;">{html.escape(format_rupees(spent))}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

    with col_exp:
        st.subheader(t(lang, "student_expected_income"))
        if not state.expected_incomes:
            st.markdown(
                f'<div class="cf-notice-banner">{html.escape(t(lang, "ob_empty"))}</div>',
                unsafe_allow_html=True,
            )
        else:
            for ei in state.expected_incomes:
                ec1, ec2 = st.columns([3, 1])
                with ec1:
                    status_tag = " (Received)" if ei.received else ""
                    st.markdown(
                        f"""
                        <div class="cf-tx-row">
                          <div>
                            <div style="font-weight:700;">{html.escape(ei.title)}{html.escape(status_tag)}</div>
                            <div style="font-size:0.78rem;color:#475E5B;">{html.escape(ei.expected_date)}</div>
                          </div>
                          <div class="tabular-nums" style="font-weight:800;color:#0D6E6E;">{html.escape(format_rupees(ei.amount))}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with ec2:
                    if not ei.received:
                        if st.button(
                            t(lang, "student_mark_received"),
                            key=f"st_ei_rec_{ei.id}",
                            use_container_width=True,
                        ):
                            mark_expected_income_received_flow(repo, ei.id, True)
                            st.rerun()

        with st.expander(t(lang, "student_add_expected")):
            ei_title = st.text_input("Title", key="st_new_ei_title")
            ei_amt_rs = st.number_input(
                t(lang, "add_amount_label"),
                min_value=0.0,
                value=3000.0,
                step=100.0,
                key="st_new_ei_amt",
            )
            ei_date = st.date_input("Expected date", key="st_new_ei_date")
            if st.button(t(lang, "wages_save"), type="primary", key="st_save_ei"):
                try:
                    add_expected_income_flow(
                        repo,
                        ei_title,
                        rupees_to_paise(ei_amt_rs),
                        ei_date.isoformat(),
                    )
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    # Recent Transactions
    st.subheader(t(lang, "week_recent_tx"))
    render_transactions_list(
        state,
        state.transactions,
        limit=8,
        key_prefix="st_home",
        on_delete=lambda tx_id: _handle_delete_tx(repo, tx_id),
    )


def _handle_delete_tx(repo: FinanceRepository, tx_id: str) -> None:
    delete_transaction_flow(repo, tx_id)
    set_toast("Entry deleted.")
    st.rerun()


def render_home_page(repo: FinanceRepository, state: AppState, today_str: str) -> None:
    """Render Worker, Household, or Student Home based on active mode."""
    snapshot = compute_cover_snapshot(state, today_str)
    mode = state.settings.mode
    if mode == "household":
        _render_household_home(repo, state, snapshot, today_str)
    elif mode == "student":
        _render_student_home(repo, state, snapshot, today_str)
    else:
        _render_worker_home(repo, state, snapshot, today_str)

    # Compact Stage 4 Tools & Offline Support Assistant footer on Home
    lang = state.settings.language
    live = build_live_account_summary(state, today_str)
    if live["open_wages_paise"] > 0 or live["pledges_weighted_paise"] > 0:
        parts = []
        if live["open_wages_paise"] > 0:
            parts.append(
                f"{t(lang, 'wages_title')}: {format_rupees(live['open_wages_paise'])}"
            )
        if live["pledges_weighted_paise"] > 0:
            parts.append(
                f"{t(lang, 'hg_title')}: {format_rupees(live['pledges_weighted_paise'])}"
            )
        q_col1, q_col2 = st.columns([3, 1])
        with q_col1:
            st.info(" · ".join(parts))
        with q_col2:
            st.button(
                t(lang, "help_title"),
                key="home_open_help_tools",
                use_container_width=True,
                on_click=navigate_to,
                args=("help",),
            )

    with st.expander(f"💬 {t(lang, 'chat_title')} — {t(lang, 'chat_subtitle')}"):
        q = st.text_input(
            t(lang, "chat_placeholder"),
            key="home_assistant_input",
            label_visibility="collapsed",
            placeholder=t(lang, "chat_placeholder"),
        )
        if st.button(t(lang, "chat_send"), key="home_assistant_send"):
            reply = answer_support_question(q, state, today_str)
            st.session_state["home_assistant_last_reply"] = reply.answer
        if st.session_state.get("home_assistant_last_reply"):
            st.info(st.session_state["home_assistant_last_reply"])
