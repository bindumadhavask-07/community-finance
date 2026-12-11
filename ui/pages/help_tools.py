"""Help & Tools screen (Stage 4 complete): Wages Owed, Lender Check, Schemes, Help Group, and Offline App Helper."""

from __future__ import annotations

import html
from datetime import date, timedelta
from typing import Optional

import streamlit as st

from community_finance.core.assistant import (
    answer_support_question,
    build_live_account_summary,
    get_faq_items,
)
from community_finance.core.calculations import (
    LenderCheckInput,
    compute_cover_delta_for_extra_cash,
    compute_help_pledges_effective_value,
    compute_lender_check,
    compute_wage_claim_owed,
    format_rupees,
)
from community_finance.core.hash_chain import verify_help_log_chain
from community_finance.core.models import AppState, Obligation
from community_finance.core.reports import (
    build_validated_upi_qr_png,
    generate_help_group_pdf,
    generate_wage_summary_pdf,
)
from community_finance.core.schemes_data import DEMO_WORKER_SCHEMES
from community_finance.core.voice_parser import ParsedVoiceWage, parse_wage_locally
from community_finance.db import FinanceRepository
from community_finance.i18n.translations import t
from ui.components import render_speech_readback_widget, render_stat_tile
from ui.state import (
    add_help_group_member_flow,
    add_help_pledge_flow,
    add_wage_claim_flow,
    add_wage_entry_flow,
    close_help_request_flow,
    post_help_request_flow,
    refresh_app_state,
    rupees_to_paise,
    set_help_group_name_flow,
    set_toast,
    settle_wage_claim_flow,
    update_help_pledge_status_flow,
    update_settings_flow,
)


def _render_wages_card(repo: FinanceRepository, state: AppState, today_str: str) -> None:
    lang = state.settings.language

    # Pre-apply voice wage fill BEFORE widgets render to avoid StreamlitAPIException
    pending_wage: Optional[ParsedVoiceWage] = st.session_state.pop("_pending_wage_voice_fill", None)
    if pending_wage is not None:
        if pending_wage.employer_name:
            st.session_state["wc_new_emp"] = pending_wage.employer_name
        if pending_wage.days_worked and pending_wage.days_worked > 0:
            st.session_state["wc_new_days"] = min(31, int(pending_wage.days_worked))
        if pending_wage.rate_per_day and pending_wage.rate_per_day > 0:
            st.session_state["wc_new_rate"] = float(pending_wage.rate_per_day)
        elif pending_wage.amount_promised and pending_wage.days_worked:
            st.session_state["wc_new_rate"] = float(
                round(pending_wage.amount_promised / max(1, pending_wage.days_worked))
            )
        if pending_wage.advance_taken and pending_wage.advance_taken > 0:
            st.session_state["wc_new_adv"] = float(pending_wage.advance_taken)

    st.markdown(
        f"""
        <div class="cf-card">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">
            <span style="font-weight:800;font-size:1.1rem;">{html.escape(t(lang, "wages_title"))}</span>
            <span class="cf-pill cf-pill-teal">SQLite + PDF + Voice Fill</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    toggle_val = st.checkbox(
        t(lang, "wages_toggle_50pct"),
        value=state.settings.include_promised_wages_in_cover,
        key="wages_include_50pct_cb",
    )
    if toggle_val != state.settings.include_promised_wages_in_cover:
        update_settings_flow(repo, include_promised_wages_in_cover=toggle_val)
        st.rerun()

    if not state.wage_claims:
        st.markdown(
            f'<div class="cf-notice-banner">{html.escape(t(lang, "wages_empty"))}</div>',
            unsafe_allow_html=True,
        )
    else:
        for claim in state.wage_claims:
            totals = compute_wage_claim_owed(claim)
            delta = compute_cover_delta_for_extra_cash(state, today_str, totals.owed)
            promised_part = (
                f" · Promised: {claim.promised_date}" if claim.promised_date else ""
            )
            st.markdown(
                f"""
                <div class="cf-card">
                  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">
                    <div>
                      <div style="font-weight:800;font-size:1rem;">{html.escape(claim.employer_name)}</div>
                      <div style="font-size:0.84rem;color:#475E5B;">
                        {html.escape(t(lang, "wages_days_count", count=len(claim.days_worked), rate=format_rupees(claim.rate_per_day)))}
                        · Status: {html.escape(claim.status.upper())}{html.escape(promised_part)}
                      </div>
                    </div>
                    <div style="text-align:right;">
                      <div style="font-size:0.78rem;color:#475E5B;font-weight:700;">{html.escape(t(lang, "wages_owed_label"))}</div>
                      <div class="tabular-nums" style="font-size:1.25rem;font-weight:800;color:#0D6E6E;">{html.escape(format_rupees(totals.owed))}</div>
                    </div>
                  </div>
                  <div style="font-size:0.82rem;color:#475E5B;margin-top:0.45rem;">
                    Gross: {html.escape(format_rupees(totals.gross_earned))}
                    · {html.escape(t(lang, "wages_advances_label"))}: {html.escape(format_rupees(totals.total_advances))}
                    · {html.escape(t(lang, "wages_payments_label"))}: {html.escape(format_rupees(totals.total_payments))}
                    · {html.escape(t(lang, "wages_if_paid", days=delta["delta_days"]))}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # History, Reminder & Printable 1-Page PDF Summary
            hist_col, pdf_col = st.columns([2, 1])
            with hist_col:
                with st.expander(f"Payment history & reminder ({claim.employer_name})"):
                    if claim.days_worked:
                        st.caption(f"Days worked: {', '.join(sorted(claim.days_worked))}")
                    if claim.advances:
                        for adv in claim.advances:
                            st.write(f"- Advance on `{adv.date}`: **{format_rupees(adv.amount)}**")
                    if claim.payments:
                        for pay in claim.payments:
                            st.write(f"- Payment received on `{pay.date}`: **{format_rupees(pay.amount)}**")
                    if not claim.advances and not claim.payments:
                        st.caption("No advances or payments recorded yet.")
                    received_total = totals.total_advances + totals.total_payments
                    reminder_txt = t(
                        lang,
                        "wages_reminder_template",
                        employer=claim.employer_name,
                        days=len(claim.days_worked),
                        rate=format_rupees(claim.rate_per_day),
                        dates=", ".join(sorted(claim.days_worked)),
                        received=format_rupees(received_total),
                        owed=format_rupees(totals.owed),
                    )
                    st.text_area(
                        t(lang, "wages_send_reminder"),
                        value=reminder_txt,
                        height=84,
                        key=f"wc_rem_{claim.id}",
                    )
            with pdf_col:
                wage_pdf = generate_wage_summary_pdf(claim, state, today_str)
                st.download_button(
                    t(lang, "wages_print_btn"),
                    data=wage_pdf,
                    file_name=f"wage-summary-{claim.id}.pdf",
                    mime="application/pdf",
                    key=f"wc_pdf_{claim.id}",
                    use_container_width=True,
                )

            if claim.status == "open":
                wc1, wc2, wc3 = st.columns(3)
                with wc1:
                    with st.expander(t(lang, "wages_add_payment")):
                        pay_rs = st.number_input(
                            t(lang, "wages_amount_prompt"),
                            min_value=0.0,
                            value=500.0,
                            step=50.0,
                            key=f"wc_pay_amt_{claim.id}",
                        )
                        pay_dt = st.date_input(
                            "Payment date",
                            value=date.fromisoformat(today_str),
                            key=f"wc_pay_dt_{claim.id}",
                        )
                        if st.button(
                            t(lang, "wages_save"),
                            key=f"wc_pay_save_{claim.id}",
                        ):
                            try:
                                add_wage_entry_flow(
                                    repo,
                                    claim.id,
                                    "payment",
                                    rupees_to_paise(pay_rs),
                                    pay_dt.isoformat(),
                                )
                                set_toast("Wage payment recorded.")
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))
                with wc2:
                    with st.expander(t(lang, "wages_add_advance")):
                        adv_entry_rs = st.number_input(
                            t(lang, "wages_amount_prompt"),
                            min_value=0.0,
                            value=200.0,
                            step=50.0,
                            key=f"wc_adv_amt_{claim.id}",
                        )
                        adv_dt = st.date_input(
                            "Advance date",
                            value=date.fromisoformat(today_str),
                            key=f"wc_adv_dt_{claim.id}",
                        )
                        if st.button(
                            t(lang, "wages_save"),
                            key=f"wc_adv_save_{claim.id}",
                        ):
                            try:
                                add_wage_entry_flow(
                                    repo,
                                    claim.id,
                                    "advance",
                                    rupees_to_paise(adv_entry_rs),
                                    adv_dt.isoformat(),
                                )
                                set_toast("Wage advance recorded.")
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))
                with wc3:
                    if st.button(
                        t(lang, "wages_mark_settled"),
                        key=f"wc_settle_{claim.id}",
                        use_container_width=True,
                    ):
                        settle_wage_claim_flow(repo, claim)
                        set_toast("Wage record marked settled.")
                        st.rerun()

    with st.expander(t(lang, "wages_add_btn")):
        # Optional offline multilingual voice fill
        vw_txt = st.text_input(
            f"🎙️ {t(lang, 'wages_voice_fill_btn')}",
            placeholder=t(lang, "wages_voice_hint"),
            key="wc_voice_phrase_input",
        )
        if st.button("Fill from spoken phrase", key="wc_voice_parse_btn"):
            if (vw_txt or "").strip():
                st.session_state["_pending_wage_voice_fill"] = parse_wage_locally(vw_txt)
                set_toast(t(lang, "wages_voice_filled"))
                st.rerun()

        emp_name = st.text_input(t(lang, "wages_employer"), key="wc_new_emp")
        rate_rs = st.number_input(
            t(lang, "wages_rate"), min_value=0.0, value=600.0, step=50.0, key="wc_new_rate"
        )
        days_count = st.number_input(
            "Number of days worked", min_value=1, max_value=31, value=3, step=1, key="wc_new_days"
        )
        adv_rs = st.number_input(
            t(lang, "wages_advance_optional"),
            min_value=0.0,
            value=0.0,
            step=50.0,
            key="wc_new_adv",
        )
        has_promised = st.checkbox(
            t(lang, "wages_promised_date"), value=False, key="wc_new_has_promised"
        )
        promised_dt_val: Optional[str] = None
        if has_promised:
            promised_dt = st.date_input(
                "Promised date",
                value=date.fromisoformat(today_str),
                key="wc_new_promised_date",
            )
            promised_dt_val = promised_dt.isoformat()

        if st.button(t(lang, "wages_save_claim"), type="primary", key="wc_new_save"):
            try:
                ref = date.fromisoformat(today_str)
                work_days = [
                    (ref - timedelta(days=i)).isoformat()
                    for i in range(int(days_count) - 1, -1, -1)
                ]
                add_wage_claim_flow(
                    repo,
                    employer_name=emp_name,
                    rate_per_day_paise=rupees_to_paise(rate_rs),
                    days_worked=work_days,
                    advance_paise=rupees_to_paise(adv_rs),
                    promised_date=promised_dt_val,
                    today_str=today_str,
                )
                set_toast("Wage record saved.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    st.caption(t(lang, "wages_footer_notice"))


def _render_lender_card(repo: FinanceRepository, state: AppState, today_str: str) -> None:
    lang = state.settings.language
    st.markdown(
        f"""
        <div class="cf-card">
          <div style="font-weight:800;font-size:1.1rem;">{html.escape(t(lang, "lender_title"))}</div>
          <div style="font-size:0.88rem;color:#475E5B;">{html.escape(t(lang, "lender_subtitle"))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    mode_map = {
        "per_100_month": t(lang, "lender_mode_100"),
        "per_1000_period": t(lang, "lender_mode_1000"),
        "lump_sum": t(lang, "lender_mode_lump"),
    }
    lender_mode = st.radio(
        "Calculation mode",
        options=["per_100_month", "per_1000_period", "lump_sum"],
        format_func=lambda k: mode_map[k],
        horizontal=True,
        key="lender_mode_radio",
        label_visibility="collapsed",
    )

    c1, c2 = st.columns(2)
    with c1:
        principal_rs = st.number_input(
            t(lang, "lender_principal"),
            min_value=1.0,
            value=5000.0,
            step=500.0,
            key="lender_principal_rs",
        )
    with c2:
        upfront_rs = st.number_input(
            t(lang, "lender_upfront"),
            min_value=0.0,
            value=0.0,
            step=100.0,
            key="lender_upfront_rs",
        )

    repay_freq_label = "Monthly"
    if lender_mode == "per_100_month":
        lc1, lc2 = st.columns(2)
        with lc1:
            r100 = st.number_input(
                t(lang, "lender_rate_100"),
                min_value=0.0,
                value=5.0,
                step=0.5,
                key="lender_r100",
            )
        with lc2:
            months = st.number_input(
                t(lang, "lender_months"),
                min_value=1,
                max_value=60,
                value=3,
                step=1,
                key="lender_months",
            )
        repay_freq_label = f"Monthly ({int(months)} months)"
        inp = LenderCheckInput(
            mode="per_100_month",
            principal_paise=rupees_to_paise(principal_rs),
            upfront_deduction_paise=rupees_to_paise(upfront_rs),
            rupees_per_100_per_month=float(r100),
            duration_months=int(months),
        )
    elif lender_mode == "per_1000_period":
        lc1, lc2, lc3 = st.columns(3)
        with lc1:
            r1000 = st.number_input(
                t(lang, "lender_rate_1000"),
                min_value=0.0,
                value=50.0,
                step=10.0,
                key="lender_r1000",
            )
        with lc2:
            p_unit = st.selectbox(
                t(lang, "lender_period_unit"),
                options=["week", "day"],
                format_func=lambda u: t(lang, "lender_unit_week")
                if u == "week"
                else t(lang, "lender_unit_day"),
                key="lender_p_unit",
            )
        with lc3:
            p_count = st.number_input(
                t(lang, "lender_duration"),
                min_value=1,
                max_value=365,
                value=4,
                step=1,
                key="lender_p_count",
            )
        repay_freq_label = f"Every {p_unit} ({int(p_count)} {p_unit}s)"
        inp = LenderCheckInput(
            mode="per_1000_period",
            principal_paise=rupees_to_paise(principal_rs),
            upfront_deduction_paise=rupees_to_paise(upfront_rs),
            rupees_per_1000=float(r1000),
            period_unit=p_unit,  # type: ignore[arg-type]
            period_count=int(p_count),
        )
    else:
        lc1, lc2, lc3 = st.columns(3)
        with lc1:
            repay_rs = st.number_input(
                t(lang, "lender_repay_total"),
                min_value=1.0,
                value=5500.0,
                step=100.0,
                key="lender_repay_rs",
            )
        with lc2:
            l_count = st.number_input(
                t(lang, "lender_duration"),
                min_value=1,
                max_value=365,
                value=30,
                step=1,
                key="lender_lump_count",
            )
        with lc3:
            l_unit = st.selectbox(
                "Unit",
                options=["day", "week", "month"],
                format_func=lambda u: t(lang, f"lender_unit_{u}"),
                key="lender_lump_unit",
            )
        repay_freq_label = f"Lump sum after {int(l_count)} {l_unit}(s)"
        inp = LenderCheckInput(
            mode="lump_sum",
            principal_paise=rupees_to_paise(principal_rs),
            upfront_deduction_paise=rupees_to_paise(upfront_rs),
            repay_paise=rupees_to_paise(repay_rs),
            lump_duration_count=int(l_count),
            lump_duration_unit=l_unit,  # type: ignore[arg-type]
        )

    res = compute_lender_check(inp, state, today_str)
    if not res.valid:
        st.error("Net cash received and repayment must be greater than ₹0.")
        return

    if res.is_very_high:
        st.error(
            f"**{t(lang, 'lender_very_high_title')}** — {t(lang, 'lender_very_high_body')}"
        )

    borrowing_cost_paise = res.total_interest_paise
    upfront_paise = rupees_to_paise(upfront_rs)

    r1, r2, r3, r4 = st.columns(4)
    with r1:
        render_stat_tile(
            t(lang, "lender_result_yearly"),
            f"{res.yearly_rate_pct:.1f}%",
            subtext=f"Duration: {res.duration_days} days",
            accent_color="#B91C1C" if res.is_very_high else "#0D6E6E",
        )
    with r2:
        render_stat_tile(
            t(lang, "lender_result_monthly"),
            f"{res.monthly_rate_pct:.1f}%",
            subtext=f"Frequency: {repay_freq_label}",
        )
    with r3:
        render_stat_tile(
            t(lang, "lender_result_net"),
            format_rupees(res.net_received_paise),
            subtext=f"Upfront cut: {format_rupees(upfront_paise)} | Cost: {format_rupees(borrowing_cost_paise)}",
        )
    with r4:
        render_stat_tile(
            t(lang, "lender_result_cover"),
            f"{res.cover_before} → {res.cover_after} d",
            subtext=f"{t(lang, 'lender_result_repay')}: {format_rupees(res.total_repay_paise)}",
            accent_color="#B45309" if res.cover_after < res.cover_before else "#0D6E6E",
        )

    if res.repayment_obligations:
        with st.expander(f"Repayment schedule ({len(res.repayment_obligations)} installments)"):
            for ob in res.repayment_obligations:
                st.write(f"- `{ob.due_date}` · {ob.title}: **{format_rupees(ob.amount)}**")

        if st.button(
            t(lang, "lender_add_obligation_btn"),
            key="lender_add_to_bills",
            use_container_width=True,
        ):
            for idx, ob in enumerate(res.repayment_obligations):
                repo.create_obligation(
                    Obligation(
                        id=f"ob_lender_{today_str}_{idx}_{ob.amount}",
                        title=ob.title,
                        amount=ob.amount,
                        due_date=ob.due_date,
                        recurrence="once",
                        is_essential=True,
                        paid=False,
                    )
                )
            refresh_app_state(repo)
            set_toast(t(lang, "lender_added_toast"))
            st.rerun()


def _render_schemes_card(repo: FinanceRepository, state: AppState) -> None:
    lang = state.settings.language
    st.markdown(
        f"""
        <div class="cf-card">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">
            <span style="font-weight:800;font-size:1.1rem;">{html.escape(t(lang, "schemes_title"))}</span>
            <span class="cf-pill cf-pill-demo">SAMPLE GUIDANCE (NOT OFFICIAL)</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.warning(
        f"**Sample Guidance Only:** {t(lang, 'schemes_verify_notice')} "
        "This app stores only document-name checklists locally (no Aadhaar/ID numbers or photos)."
    )
    st.caption(t(lang, "schemes_checklist_heading"))

    for scheme in DEMO_WORKER_SCHEMES:
        saved = repo.get_scheme_checklist(scheme.id)
        checked_count = sum(1 for k in scheme.document_names_keys if saved.get(k, False))
        total_docs = len(scheme.document_names_keys)
        header_label = (
            f"{t(lang, scheme.title_key)} · ({scheme.official_portal_label}) — "
            f"{checked_count}/{total_docs} docs"
        )
        with st.expander(header_label):
            st.markdown(
                f"**Sample Eligibility Guidance (verify on `{scheme.official_portal_label}`):** "
                f"{t(lang, scheme.who_key)}"
            )
            st.write(t(lang, scheme.what_key))
            if scheme.id == "pmjjby_pmsby":
                st.caption(
                    "Includes both **PMJJBY** (Pradhan Mantri Jeevan Jyoti Bima Yojana — life cover) "
                    "and **PMSBY** (Pradhan Mantri Suraksha Bima Yojana — accidental cover) via bank/post office."
                )
            st.markdown("**Required Documents Checklist:**")
            for doc_key in scheme.document_names_keys:
                checked = bool(saved.get(doc_key, False))
                new_val = st.checkbox(
                    t(lang, doc_key),
                    value=checked,
                    key=f"scheme_cb_{scheme.id}_{doc_key}",
                )
                if new_val != checked:
                    repo.set_scheme_doc_checked(scheme.id, doc_key, new_val)
                    st.rerun()

            st.markdown("**Application Steps (Sample Checklist):**")
            st.caption(
                f"1. Gather the {total_docs} documents above.  \n"
                f"2. Verify current age, income & state rules at `{scheme.official_portal_label}` or a CSC center.  \n"
                "3. Never pay unverified middlemen or share OTPs."
            )


def _render_help_group_card(
    repo: FinanceRepository, state: AppState, today_str: str
) -> None:
    lang = state.settings.language
    hg = state.help_group

    st.markdown(
        f"""
        <div class="cf-card">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">
            <span style="font-weight:800;font-size:1.1rem;">{html.escape(hg.name or t(lang, "hg_title"))}</span>
            <span class="cf-pill cf-pill-teal">{html.escape(t(lang, "hg_members_count", count=len(hg.members)))}</span>
          </div>
          <div style="font-size:0.86rem;color:#475E5B;margin-top:0.35rem;">{html.escape(t(lang, "hg_rules_note"))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.info(
        f"**{t(lang, 'records_only_banner')}** A pledge or UPI QR code only records intent or "
        "initiates a UPI app payment—it never guarantees funds or confirms payment completion."
    )

    # Effective weighted support summary + PDF export
    active_pledges = [p for p in hg.pledges if p.status != "received"]
    eff = compute_help_pledges_effective_value(active_pledges)
    delta = compute_cover_delta_for_extra_cash(state, today_str, eff["total_weighted_paise"])

    m1, m2, m3 = st.columns(3)
    with m1:
        render_stat_tile(
            t(lang, "hg_status_confirmed"),
            format_rupees(eff["confirmed_paise"]),
            accent_color="#0D6E6E",
        )
    with m2:
        render_stat_tile(
            t(lang, "hg_status_unconfirmed"),
            format_rupees(eff["unconfirmed_weighted_paise"]),
            subtext="Weighted at 50% until confirmed",
        )
    with m3:
        render_stat_tile(
            "Cover impact",
            f"+{delta['delta_days']} d",
            subtext=t(lang, "hg_pledges_impact", days=delta["delta_days"]),
            accent_color="#0D6E6E",
        )

    hg_pdf = generate_help_group_pdf(state, today_str)
    st.download_button(
        "Download Help Group Summary (PDF)",
        data=hg_pdf,
        file_name=f"help-group-summary-{today_str}.pdf",
        mime="application/pdf",
        key="hg_download_pdf",
    )

    # Manage Group Name & Members (up to 8)
    with st.expander(f"Members ({len(hg.members)} / 8) & Group Name"):
        gname_col, gbtn_col = st.columns([3, 1])
        with gname_col:
            new_gname = st.text_input(
                "Group name", value=hg.name or "Trusted Help Group", key="hg_group_name_input"
            )
        with gbtn_col:
            st.markdown("<div style='height:1.7rem'></div>", unsafe_allow_html=True)
            if st.button("Save name", key="hg_save_name_btn", use_container_width=True):
                try:
                    set_help_group_name_flow(repo, new_gname)
                    set_toast("Help Group name updated.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

        if hg.members:
            for member in hg.members:
                upi_display = f" · UPI: `{member.upi_id}`" if member.upi_id else ""
                st.write(f"- **{member.name}**{upi_display}")
        else:
            st.caption("No members added yet.")

        if len(hg.members) < 8:
            st.markdown("---")
            mc1, mc2 = st.columns(2)
            with mc1:
                m_name = st.text_input(t(lang, "hg_member_name"), key="hg_new_member_name")
            with mc2:
                m_upi = st.text_input(
                    t(lang, "hg_member_upi"),
                    placeholder="e.g. name@okaxis",
                    key="hg_new_member_upi",
                )
            if st.button(t(lang, "hg_add_member"), key="hg_add_member_btn"):
                try:
                    add_help_group_member_flow(repo, state, m_name, m_upi)
                    set_toast("Group member added.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
        else:
            st.caption("Maximum of 8 trusted members reached.")

    # Post Emergency Support Request
    with st.expander(t(lang, "hg_post_request")):
        requester_opts = [m.id for m in hg.members] or ["hg_me"]
        member_labels = {m.id: m.name for m in hg.members}
        req_by = st.selectbox(
            "Requester",
            options=requester_opts,
            format_func=lambda mid: member_labels.get(mid, "Me"),
            key="hg_req_member_select",
        )
        req_purpose = st.text_input(t(lang, "hg_purpose"), key="hg_req_purpose_input")
        req_amt_rs = st.number_input(
            t(lang, "hg_amount"),
            min_value=1.0,
            value=500.0,
            step=100.0,
            key="hg_req_amount_rs",
        )
        if st.button(t(lang, "hg_post_request"), type="primary", key="hg_post_req_btn"):
            try:
                post_help_request_flow(
                    repo, state, req_by, req_purpose, rupees_to_paise(req_amt_rs)
                )
                set_toast("Emergency support request posted.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    # Active Requests & Pledges
    if not hg.requests:
        st.markdown(
            f'<div class="cf-notice-banner">{html.escape(t(lang, "hg_empty_requests"))}</div>',
            unsafe_allow_html=True,
        )
    else:
        for req in hg.requests:
            req_pledges = [p for p in hg.pledges if p.request_id == req.id]
            req_eff = compute_help_pledges_effective_value(
                [p for p in req_pledges if p.status != "received"]
            )
            received_sum = sum(p.amount for p in req_pledges if p.status == "received")
            st.markdown(
                f"""
                <div class="cf-card">
                  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">
                    <div>
                      <div style="font-weight:800;">{html.escape(req.requester_name)} · {html.escape(req.purpose)}</div>
                      <div style="font-size:0.82rem;color:#475E5B;">
                        Status: {html.escape(req.status.upper())}
                        · Received: {html.escape(format_rupees(received_sum))}
                      </div>
                    </div>
                    <div class="tabular-nums" style="font-weight:800;color:#0D6E6E;">
                      {html.escape(format_rupees(req_eff["total_weighted_paise"]))} / {html.escape(format_rupees(req.amount))}
                    </div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Pledges under this request
            for p in req_pledges:
                kind_lbl = t(lang, "hg_pledge_gift") if p.kind == "gift" else t(lang, "hg_pledge_loan")
                status_lbl = (
                    t(lang, "hg_status_confirmed")
                    if p.status == "confirmed"
                    else (
                        t(lang, "hg_status_received")
                        if p.status == "received"
                        else t(lang, "hg_status_unconfirmed")
                    )
                )
                repay_note = f" · {t(lang, 'hg_repay_date')}: {p.repay_date}" if p.repay_date else ""
                pc1, pc2 = st.columns([3, 2])
                with pc1:
                    st.write(
                        f"**{p.pledger_name}** — {format_rupees(p.amount)} ({kind_lbl}) · "
                        f"`{status_lbl}`{repay_note}"
                    )
                with pc2:
                    if p.status == "unconfirmed":
                        if st.button(
                            t(lang, "hg_confirm_pledge"),
                            key=f"hg_conf_{p.id}",
                            use_container_width=True,
                        ):
                            update_help_pledge_status_flow(repo, state, p.id, "confirmed")
                            set_toast("Pledge confirmed (100% weight).")
                            st.rerun()
                    elif p.status == "confirmed":
                        if st.button(
                            t(lang, "hg_confirm_receipt"),
                            key=f"hg_recv_{p.id}",
                            use_container_width=True,
                        ):
                            update_help_pledge_status_flow(repo, state, p.id, "received")
                            set_toast("Receipt marked in log.")
                            st.rerun()

            # UPI QR Generator for this request (if requester has UPI or user enters valid UPI)
            requester_member = next((m for m in hg.members if m.id == req.requester_id), None)
            default_upi = (requester_member.upi_id if requester_member else "") or ""
            with st.expander(f"📱 {t(lang, 'hg_show_qr')} ({req.requester_name})"):
                qr_upi = st.text_input(
                    "Recipient UPI ID",
                    value=default_upi,
                    placeholder="member@upi",
                    key=f"hg_qr_upi_{req.id}",
                )
                qr_amt_rs = st.number_input(
                    "QR Amount (₹)",
                    min_value=1.0,
                    value=max(1.0, req.amount / 100.0),
                    step=50.0,
                    key=f"hg_qr_amt_{req.id}",
                )
                if st.button("Generate UPI QR", key=f"hg_qr_btn_{req.id}"):
                    try:
                        upi_url, png_bytes = build_validated_upi_qr_png(
                            name=req.requester_name,
                            amount_paise=rupees_to_paise(qr_amt_rs),
                            note=req.purpose,
                            upi_id=qr_upi,
                        )
                        st.image(png_bytes, width=220, caption=f"UPI Intent: {upi_url}")
                        st.caption(
                            "⚠️ Scanning this QR only opens/initiates payment in a UPI app. "
                            "It does NOT verify that payment was completed—only mark 'Confirm receipt' "
                            "after money actually arrives."
                        )
                    except ValueError as exc:
                        st.error(str(exc))

            if req.status == "open":
                act1, act2 = st.columns([3, 1])
                with act1:
                    with st.expander(f"+ {t(lang, 'hg_pledge_btn')} ({req.purpose})"):
                        pledger_opts = [m.id for m in hg.members] or ["hg_me"]
                        member_labels = {m.id: m.name for m in hg.members}
                        pl_member = st.selectbox(
                            "Pledger",
                            options=pledger_opts,
                            format_func=lambda mid: member_labels.get(mid, "Member"),
                            key=f"hg_pl_mem_{req.id}",
                        )
                        pl_kind = st.radio(
                            "Kind",
                            options=["zero_loan", "gift"],
                            format_func=lambda k: t(lang, "hg_pledge_loan")
                            if k == "zero_loan"
                            else t(lang, "hg_pledge_gift"),
                            horizontal=True,
                            key=f"hg_pl_kind_{req.id}",
                        )
                        pl_amt = st.number_input(
                            "Pledge amount (₹)",
                            min_value=1.0,
                            value=300.0,
                            step=50.0,
                            key=f"hg_pl_amt_{req.id}",
                        )
                        pl_repay: Optional[str] = None
                        if pl_kind == "zero_loan":
                            repay_dt = st.date_input(
                                t(lang, "hg_repay_date"),
                                value=date.fromisoformat(today_str) + timedelta(days=14),
                                key=f"hg_pl_repay_{req.id}",
                            )
                            pl_repay = repay_dt.isoformat()
                        if st.button(
                            t(lang, "hg_pledge_btn"),
                            type="primary",
                            key=f"hg_pl_save_{req.id}",
                        ):
                            try:
                                add_help_pledge_flow(
                                    repo,
                                    state,
                                    request_id=req.id,
                                    pledger_id=pl_member,
                                    kind=pl_kind,
                                    amount_paise=rupees_to_paise(pl_amt),
                                    repay_date=pl_repay,
                                )
                                set_toast("Pledge recorded (unconfirmed, 50% weight).")
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))
                with act2:
                    if st.button("Close request", key=f"hg_close_{req.id}", use_container_width=True):
                        close_help_request_flow(repo, req.id)
                        set_toast("Support request closed.")
                        st.rerun()

    # SHA-256 Event Log & Integrity Verification
    with st.expander(f"🔐 {t(lang, 'hg_log_title')} ({len(hg.log)} entries)"):
        if not hg.log:
            st.caption("No Help Group audit log entries yet.")
        else:
            ok = verify_help_log_chain(hg.log)
            if ok:
                st.success(t(lang, "hg_log_verified", count=len(hg.log)))
            else:
                st.error("Help Group audit hash-chain mismatch detected.")
            for entry in reversed(hg.log[-10:]):
                st.caption(
                    f"#{entry.seq} `{entry.timestamp[:19]}` · **{entry.action}** · "
                    f"hash `{entry.hash[:12]}...` (prev `{entry.prev_hash[:10]}...`)"
                )


def _render_assistant_card(state: AppState, today_str: str) -> None:
    lang = state.settings.language
    summary = build_live_account_summary(state, today_str)

    st.markdown(
        f"""
        <div class="cf-card">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">
            <span style="font-weight:800;font-size:1.1rem;">{html.escape(t(lang, "chat_title"))}</span>
            <span class="cf-pill cf-pill-teal">100% Offline Rule-Based</span>
          </div>
          <div style="font-size:0.86rem;color:#475E5B;margin-top:0.25rem;">{html.escape(t(lang, "chat_offline_banner"))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if "support_chat_history" not in st.session_state:
        st.session_state["support_chat_history"] = [
            {"role": "assistant", "text": t(lang, "chat_welcome")}
        ]

    # Quick question chips
    qc1, qc2, qc3 = st.columns(3)
    quick_questions = [
        t(lang, "chat_quick_1"),
        t(lang, "chat_quick_2", days=summary["cover_days"]),
        t(lang, "chat_quick_3"),
    ]
    for idx, (col, q_text) in enumerate(zip((qc1, qc2, qc3), quick_questions)):
        with col:
            if st.button(q_text, key=f"assistant_quick_{idx}", use_container_width=True):
                reply = answer_support_question(q_text, state, today_str)
                st.session_state["support_chat_history"].append(
                    {"role": "user", "text": q_text}
                )
                st.session_state["support_chat_history"].append(
                    {"role": "assistant", "text": reply.answer}
                )
                st.rerun()

    user_q = st.text_input(
        t(lang, "chat_subtitle"),
        placeholder=t(lang, "chat_placeholder"),
        key="assistant_question_input",
    )
    ac1, ac2 = st.columns([3, 1])
    with ac1:
        if st.button(t(lang, "chat_send"), type="primary", key="assistant_send_btn"):
            if (user_q or "").strip():
                reply = answer_support_question(user_q, state, today_str)
                st.session_state["support_chat_history"].append(
                    {"role": "user", "text": user_q.strip()}
                )
                st.session_state["support_chat_history"].append(
                    {"role": "assistant", "text": reply.answer}
                )
                st.rerun()
    with ac2:
        if st.button("Clear chat", key="assistant_clear_btn", use_container_width=True):
            st.session_state["support_chat_history"] = [
                {"role": "assistant", "text": t(lang, "chat_welcome")}
            ]
            st.rerun()

    history = st.session_state.get("support_chat_history", [])
    latest_assistant_text = ""
    for msg in history[-8:]:
        if msg["role"] == "user":
            st.markdown(f"**You:** {msg['text']}")
        else:
            latest_assistant_text = msg["text"]
            st.info(msg["text"])

    if latest_assistant_text:
        render_speech_readback_widget(
            latest_assistant_text, lang, button_label=t(lang, "chat_listen_reply")
        )

    st.markdown(f"**{t(lang, 'chat_faq_heading')}**")
    for idx, (faq_q, faq_a) in enumerate(get_faq_items(lang), start=1):
        with st.expander(f"{idx}. {faq_q}"):
            st.write(faq_a)


def render_help_tools_page(
    repo: FinanceRepository, state: AppState, today_str: str
) -> None:
    """Render Help & Tools screen with 5 complete offline-first tool tabs."""
    lang = state.settings.language
    st.subheader(t(lang, "help_title"))

    tabs = st.tabs(
        [
            t(lang, "help_sub_wages"),
            t(lang, "help_sub_lender"),
            t(lang, "help_sub_schemes"),
            t(lang, "help_sub_group"),
            t(lang, "chat_title"),
        ]
    )

    with tabs[0]:
        _render_wages_card(repo, state, today_str)
    with tabs[1]:
        _render_lender_card(repo, state, today_str)
    with tabs[2]:
        _render_schemes_card(repo, state)
    with tabs[3]:
        _render_help_group_card(repo, state, today_str)
    with tabs[4]:
        _render_assistant_card(state, today_str)
