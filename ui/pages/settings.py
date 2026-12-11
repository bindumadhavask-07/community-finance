"""Settings, Backup/Restore, Privacy, Bills, and Demo Controls screen."""

from __future__ import annotations

import html
from datetime import date

import streamlit as st

from community_finance.core.calculations import format_rupees
from community_finance.core.models import AppMode, AppState, Language, TextSize
from community_finance.core.self_tests import run_all_self_tests
from community_finance.db import CURRENT_SCHEMA_VERSION, FinanceRepository, parse_imported_backup
from community_finance.i18n.translations import t
from ui.components import get_mode_label
from ui.state import (
    add_obligation_flow,
    import_backup_flow,
    load_demo_mode,
    refresh_app_state,
    reset_all_data_flow,
    rupees_to_paise,
    set_toast,
    update_settings_flow,
)


def render_settings_page(
    repo: FinanceRepository, state: AppState, today_str: str
) -> None:
    """Render Settings, Bills, Backup/Restore, Privacy, Demo Data, and App Info."""
    lang = state.settings.language
    st.subheader(t(lang, "more_title"))

    # 1. Language, Text Size & Financial Mode
    st.markdown(f"### {t(lang, 'more_settings')}")
    col_l, col_t, col_m = st.columns(3)

    with col_l:
        lang_opts = ["en", "kn", "hi"]
        lang_labels = {"en": "English", "kn": "ಕನ್ನಡ", "hi": "हिन्दी"}
        new_lang: Language = st.selectbox(  # type: ignore[assignment]
            t(lang, "ob_language"),
            options=lang_opts,
            format_func=lambda c: lang_labels[c],
            index=lang_opts.index(state.settings.language),
            key="settings_lang_select",
        )
        if new_lang != state.settings.language:
            update_settings_flow(repo, language=new_lang)
            st.session_state["ob_lang"] = new_lang
            set_toast(f"Language updated to {lang_labels[new_lang]}.")
            st.rerun()

    with col_t:
        size_opts = ["normal", "large"]
        size_labels = {
            "normal": t(lang, "ob_text_normal"),
            "large": t(lang, "ob_text_large"),
        }
        new_size: TextSize = st.selectbox(  # type: ignore[assignment]
            t(lang, "ob_text_size"),
            options=size_opts,
            format_func=lambda c: size_labels[c],
            index=size_opts.index(state.settings.text_size),
            key="settings_size_select",
        )
        if new_size != state.settings.text_size:
            update_settings_flow(repo, text_size=new_size)
            st.session_state["ob_text_size"] = new_size
            st.rerun()

    with col_m:
        mode_opts = ["worker", "household", "student"]
        new_mode: AppMode = st.selectbox(  # type: ignore[assignment]
            t(lang, "settings_mode_label"),
            options=mode_opts,
            format_func=lambda m: get_mode_label(lang, m),  # type: ignore[arg-type]
            index=mode_opts.index(state.settings.mode),
            key="settings_mode_select",
        )
        if new_mode != state.settings.mode:
            update_settings_flow(repo, mode=new_mode)
            set_toast(f"Mode switched to {get_mode_label(lang, new_mode)}.")
            st.rerun()

    # Goal & Slow Months
    with st.expander(f"{t(lang, 'settings_cover_target')} & {t(lang, 'more_lean_season')}"):
        g1, g2 = st.columns(2)
        with g1:
            target_days = st.number_input(
                t(lang, "settings_cover_target"),
                min_value=1,
                max_value=90,
                value=int(state.settings.cover_target_days),
                step=1,
                key="settings_target_days",
            )
        with g2:
            ess_rs = st.number_input(
                t(lang, "settings_starting_essential"),
                min_value=0.0,
                value=float(round(state.settings.starting_daily_essential / 100.0, 2)),
                step=10.0,
                key="settings_start_ess_rs",
            )

        st.caption(t(lang, "lean_subtitle"))
        month_nums = list(range(1, 13))
        selected_lean = st.multiselect(
            t(lang, "more_lean_season"),
            options=month_nums,
            default=[m for m in state.settings.lean_months if 1 <= m <= 12],
            format_func=lambda m: t(lang, f"month_{m}"),
            key="settings_lean_months",
        )
        if st.button("Save goal settings", type="primary", key="settings_save_goals"):
            update_settings_flow(
                repo,
                cover_target_days=int(target_days),
                starting_daily_essential=rupees_to_paise(ess_rs),
                lean_months=sorted(selected_lean),
            )
            set_toast("Goal settings saved.")
            st.rerun()

    # 2. Bills / Obligations
    with st.expander(t(lang, "more_obligations")):
        if not state.obligations:
            st.caption(t(lang, "ob_empty"))
        else:
            for ob in state.obligations:
                oc1, oc2, oc3 = st.columns([3, 1, 1])
                with oc1:
                    paid_label = f" ({t(lang, 'ob_paid')})" if ob.paid else ""
                    st.write(
                        f"**{ob.title}**{paid_label} — {format_rupees(ob.amount)} · {ob.due_date} ({t(lang, f'ob_rec_{ob.recurrence}')})"
                    )
                with oc2:
                    if not ob.paid and st.button(
                        t(lang, "ob_mark_paid"), key=f"ob_paid_{ob.id}", use_container_width=True
                    ):
                        repo.mark_obligation_paid(ob.id, True)
                        refresh_app_state(repo)
                        st.rerun()
                with oc3:
                    if st.button(
                        t(lang, "week_delete_tx"), key=f"ob_del_{ob.id}", use_container_width=True
                    ):
                        repo.delete_obligation(ob.id)
                        refresh_app_state(repo)
                        st.rerun()

        st.divider()
        st.markdown(f"**{t(lang, 'ob_add_btn')}**")
        ob1, ob2 = st.columns(2)
        with ob1:
            ob_title = st.text_input(t(lang, "ob_title_label"), key="ob_new_title")
            ob_due = st.date_input(
                t(lang, "ob_due_date"),
                value=date.fromisoformat(today_str),
                key="ob_new_due",
            )
        with ob2:
            ob_amt = st.number_input(
                t(lang, "add_amount_label"),
                min_value=0.0,
                value=300.0,
                step=50.0,
                key="ob_new_amt",
            )
            ob_rec = st.selectbox(
                t(lang, "ob_recurrence"),
                options=["once", "weekly", "monthly"],
                format_func=lambda r: t(lang, f"ob_rec_{r}"),
                key="ob_new_rec",
            )
        ob_ess = st.checkbox("Essential bill", value=True, key="ob_new_ess")
        if st.button(t(lang, "ob_add_btn"), key="ob_new_save"):
            try:
                add_obligation_flow(
                    repo,
                    title=ob_title,
                    amount_paise=rupees_to_paise(ob_amt),
                    due_date=ob_due.isoformat(),
                    recurrence=ob_rec,
                    is_essential=ob_ess,
                )
                set_toast("Bill added.")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    # 3. Backup Export & Restore
    st.markdown(f"### {t(lang, 'more_backup')}")
    col_exp, col_imp = st.columns(2)

    with col_exp:
        st.markdown(
            f'<div class="cf-card"><strong>{html.escape(t(lang, "backup_export_btn"))}</strong><br><span style="font-size:0.84rem;color:#475E5B;">Last backup: {html.escape(state.settings.last_backup_at or "Never")}</span></div>',
            unsafe_allow_html=True,
        )
        export_json_str = repo.export_backup_json(record_timestamp=False)
        st.download_button(
            label=t(lang, "backup_export_btn"),
            data=export_json_str,
            file_name=f"community-finance-backup-{today_str}.json",
            mime="application/json",
            use_container_width=True,
            on_click=lambda: _mark_exported(repo),
            key="settings_download_backup",
        )

    with col_imp:
        st.markdown(
            f'<div class="cf-card"><strong>{html.escape(t(lang, "backup_import_btn"))}</strong><br><span style="font-size:0.84rem;color:#475E5B;">Supports Python &amp; legacy React AppState JSON backups.</span></div>',
            unsafe_allow_html=True,
        )
        uploaded = st.file_uploader(
            "Choose JSON backup",
            type=["json"],
            key="settings_restore_uploader",
            label_visibility="collapsed",
        )
        if uploaded is not None:
            raw_text = uploaded.getvalue().decode("utf-8", errors="replace")
            try:
                preview_state, preview_checklists = parse_imported_backup(raw_text)
                st.info(
                    f"Backup valid: **{get_mode_label(lang, preview_state.settings.mode)}**, "
                    f"**{len(preview_state.accounts)}** accounts, "
                    f"**{len(preview_state.transactions)}** transactions, "
                    f"**{len(preview_checklists)}** checklist items."
                )
                confirm_restore = st.checkbox(
                    "I confirm replacing my current device data with this backup.",
                    key="settings_confirm_restore_cb",
                )
                if st.button(
                    t(lang, "backup_import_btn"),
                    type="primary",
                    disabled=not confirm_restore,
                    use_container_width=True,
                    key="settings_confirm_restore_btn",
                ):
                    import_backup_flow(repo, raw_text, mark_backup_restored=True)
                    set_toast(t(lang, "backup_imported"))
                    st.rerun()
            except ValueError as exc:
                st.error(f"{t(lang, 'backup_import_error')} ({exc})")

    # 4. Demo Data & Reset Controls (with confirmation)
    st.markdown(f"### {t(lang, 'settings_demo_section')} & Reset")
    demo_confirm = st.checkbox(
        "Confirm replacing current data when loading demo data or resetting",
        key="settings_confirm_demo_reset",
    )

    dc1, dc2, dc3, dc4 = st.columns(4)
    with dc1:
        if st.button(
            t(lang, "settings_demo_worker"),
            disabled=not demo_confirm,
            use_container_width=True,
            key="settings_load_demo_worker",
        ):
            load_demo_mode(repo, "worker", state.settings.language, state.settings.text_size, today_str)
            set_toast("Loaded Worker demo data.")
            st.rerun()
    with dc2:
        if st.button(
            t(lang, "settings_demo_household"),
            disabled=not demo_confirm,
            use_container_width=True,
            key="settings_load_demo_hh",
        ):
            load_demo_mode(repo, "household", state.settings.language, state.settings.text_size, today_str)
            set_toast("Loaded Household demo data.")
            st.rerun()
    with dc3:
        if st.button(
            t(lang, "settings_demo_student"),
            disabled=not demo_confirm,
            use_container_width=True,
            key="settings_load_demo_st",
        ):
            load_demo_mode(repo, "student", state.settings.language, state.settings.text_size, today_str)
            set_toast("Loaded Student demo data.")
            st.rerun()
    with dc4:
        if st.button(
            t(lang, "backup_delete_btn"),
            disabled=not demo_confirm,
            use_container_width=True,
            key="settings_delete_all",
        ):
            reset_all_data_flow(repo)
            set_toast(t(lang, "backup_deleted"))
            st.rerun()

    # 5. Privacy & Consent Info
    with st.expander(t(lang, "more_privacy")):
        st.markdown(f"**{t(lang, 'privacy_heading')}**")
        st.write(f"- {t(lang, 'privacy_p1')}")
        st.write(f"- {t(lang, 'privacy_p2')}")
        st.write(f"- {t(lang, 'privacy_p3')}")
        st.write(f"- {t(lang, 'privacy_p4')}")
        if state.settings.consent_log:
            st.markdown(f"**{t(lang, 'privacy_consent_title')}**")
            for entry in reversed(state.settings.consent_log[-10:]):
                st.caption(f"{entry.timestamp} — {entry.action}")

    # 6. Application Information & Self-Tests
    with st.expander(f"Application Info & {t(lang, 'more_tests')}"):
        st.write(f"- **App:** {t(lang, 'app_name')} (Python / Streamlit Stage 3)")
        st.write(f"- **SQLite Schema Version:** v{CURRENT_SCHEMA_VERSION}")
        st.write(f"- **Database Path:** `{repo.db_path}`")
        st.write(f"- **Active Mode:** {get_mode_label(lang, state.settings.mode)}")
        if st.button(t(lang, "tests_run_btn"), key="settings_run_self_tests"):
            results = run_all_self_tests()
            passed = sum(1 for r in results if r.passed)
            st.success(t(lang, "tests_summary", passed=passed, total=len(results)))
            for r in results:
                badge = t(lang, "tests_pass") if r.passed else t(lang, "tests_fail")
                st.caption(f"[{badge}] {r.name} — {r.detail}")


def _mark_exported(repo: FinanceRepository) -> None:
    repo.export_backup_json(record_timestamp=True)
    refresh_app_state(repo)
