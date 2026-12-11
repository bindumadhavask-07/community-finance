"""First-launch 3-step onboarding wizard."""

from __future__ import annotations

import html

import streamlit as st

from community_finance.core.models import AppMode, AppState, Language, TextSize
from community_finance.db import FinanceRepository
from community_finance.i18n.translations import t
from ui.state import (
    complete_onboarding_custom,
    complete_onboarding_empty,
    load_demo_mode,
    refresh_app_state,
    rupees_to_paise,
    set_toast,
)


def render_onboarding(repo: FinanceRepository, state: AppState) -> None:
    """Render 3-step onboarding (Language & accessibility -> Mode -> Initial setup)."""
    lang: Language = st.session_state.get("ob_lang", state.settings.language)
    text_size: TextSize = st.session_state.get("ob_text_size", state.settings.text_size)
    step: int = int(st.session_state.get("onboarding_step", 1))
    selected_mode: AppMode = st.session_state.get("ob_mode", state.settings.mode)

    # Top wordmark & step indicator
    st.markdown(
        f"""
        <div class="cf-header-bar">
          <div class="cf-brand">
            <div class="cf-logo-box">CF</div>
            <div>
              <div style="font-weight:800;font-size:1.1rem;">{html.escape(t(lang, "app_name"))}</div>
              <div style="font-size:0.8rem;color:#475E5B;">{html.escape(t(lang, "offline_ready"))}</div>
            </div>
          </div>
          <span class="cf-pill cf-pill-teal">{step} / 3</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.progress(step / 3.0)

    if step == 1:
        st.markdown(
            f"""
            <div class="cf-card">
              <h2 style="margin:0 0 0.35rem 0;font-size:1.45rem;font-weight:800;">{html.escape(t(lang, "ob_welcome"))}</h2>
              <p style="margin:0;color:#475E5B;">{html.escape(t(lang, "ob_subtitle"))}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.subheader(t(lang, "ob_step1_title"))
        col_lang, col_text = st.columns(2)

        with col_lang:
            st.markdown(f"**{t(lang, 'ob_language')}**")
            lang_options = [("en", "English"), ("kn", "ಕನ್ನಡ"), ("hi", "हिन्दी")]
            lang_idx = [c for c, _ in lang_options].index(lang)
            chosen_lang = st.radio(
                t(lang, "ob_language"),
                options=[c for c, _ in lang_options],
                format_func=lambda c: dict(lang_options)[c],
                index=lang_idx,
                key="ob_lang_radio",
                label_visibility="collapsed",
            )
            if chosen_lang != lang:
                st.session_state["ob_lang"] = chosen_lang
                repo.update_settings(language=chosen_lang)
                refresh_app_state(repo)
                st.rerun()

        with col_text:
            st.markdown(f"**{t(lang, 'ob_text_size')}**")
            size_options = [
                ("normal", t(lang, "ob_text_normal")),
                ("large", t(lang, "ob_text_large")),
            ]
            size_idx = 1 if text_size == "large" else 0
            chosen_size = st.radio(
                t(lang, "ob_text_size"),
                options=[c for c, _ in size_options],
                format_func=lambda c: dict(size_options)[c],
                index=size_idx,
                key="ob_size_radio",
                label_visibility="collapsed",
            )
            if chosen_size != text_size:
                st.session_state["ob_text_size"] = chosen_size
                repo.update_settings(text_size=chosen_size)
                refresh_app_state(repo)
                st.rerun()

        st.markdown(
            f'<div class="cf-notice-banner">{html.escape(t(lang, "records_only_banner"))}</div>',
            unsafe_allow_html=True,
        )

        if st.button(t(lang, "ob_next"), type="primary", use_container_width=True, key="ob_step1_next"):
            st.session_state["onboarding_step"] = 2
            st.rerun()

    elif step == 2:
        st.subheader("Choose your financial mode")
        modes = [
            (
                "worker",
                t(lang, "mode_worker"),
                "For daily-wage workers and people with irregular income.",
            ),
            (
                "household",
                t(lang, "mode_household"),
                "For families managing shared income, expenses and contributions.",
            ),
            (
                "student",
                t(lang, "mode_student"),
                "For students managing allowances, stipends and expenses.",
            ),
        ]

        cols = st.columns(3)
        for col, (m_id, m_title, m_desc) in zip(cols, modes):
            with col:
                is_active = selected_mode == m_id
                active_cls = "cf-mode-card-active" if is_active else ""
                st.markdown(
                    f"""
                    <div class="cf-mode-card {active_cls}">
                      <div style="font-weight:800;font-size:1.05rem;margin-bottom:0.35rem;">{html.escape(m_title)}</div>
                      <div style="font-size:0.86rem;color:#475E5B;line-height:1.4;">{html.escape(m_desc)}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                btn_type = "primary" if is_active else "secondary"
                btn_label = f"Selected: {m_title}" if is_active else m_title
                if st.button(btn_label, key=f"ob_pick_{m_id}", type=btn_type, use_container_width=True):
                    st.session_state["ob_mode"] = m_id
                    # Set mode-appropriate starting essential default
                    default_ess = 250.0 if m_id == "worker" else 600.0 if m_id == "household" else 180.0
                    st.session_state["ob_essential_default"] = default_ess
                    st.rerun()

        st.write("")
        col_back, col_next = st.columns(2)
        with col_back:
            if st.button(t(lang, "ob_back"), use_container_width=True, key="ob_step2_back"):
                st.session_state["onboarding_step"] = 1
                st.rerun()
        with col_next:
            if st.button(t(lang, "ob_next"), type="primary", use_container_width=True, key="ob_step2_next"):
                st.session_state["ob_mode"] = selected_mode
                st.session_state["onboarding_step"] = 3
                st.rerun()

    else:
        st.subheader(t(lang, "ob_step3_title"))
        mode_name = {
            "worker": t(lang, "mode_worker"),
            "household": t(lang, "mode_household"),
            "student": t(lang, "mode_student"),
        }[selected_mode]
        st.caption(t(lang, "ob_mode_detected", mode=mode_name))

        default_ess = float(
            st.session_state.get(
                "ob_essential_default",
                250.0 if selected_mode == "worker" else 600.0 if selected_mode == "household" else 180.0,
            )
        )

        col1, col2 = st.columns(2)
        with col1:
            cash_rs = st.number_input(
                t(lang, "ob_starting_cash"),
                min_value=0.0,
                value=500.0,
                step=50.0,
                key="ob_cash_input",
            )
        with col2:
            upi_rs = st.number_input(
                t(lang, "ob_starting_upi"),
                min_value=0.0,
                value=1000.0,
                step=50.0,
                key="ob_upi_input",
            )

        essential_rs = st.number_input(
            t(lang, "ob_starting_essential"),
            min_value=0.0,
            value=default_ess,
            step=25.0,
            key="ob_essential_input",
        )

        col_start, col_empty, col_demo = st.columns(3)
        with col_start:
            if st.button(
                t(lang, "ob_start_with_values"),
                type="primary",
                use_container_width=True,
                key="ob_finish_custom",
            ):
                try:
                    complete_onboarding_custom(
                        repo,
                        mode=selected_mode,
                        language=lang,
                        text_size=text_size,
                        cash_paise=rupees_to_paise(cash_rs),
                        upi_paise=rupees_to_paise(upi_rs),
                        starting_daily_essential_paise=rupees_to_paise(essential_rs),
                    )
                    st.session_state["active_page"] = "home"
                    set_toast(f"{mode_name} ready.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

        with col_empty:
            if st.button(
                t(lang, "ob_start_empty"),
                use_container_width=True,
                key="ob_finish_empty",
            ):
                complete_onboarding_empty(
                    repo, mode=selected_mode, language=lang, text_size=text_size
                )
                st.session_state["active_page"] = "home"
                set_toast(f"{mode_name} started empty.")
                st.rerun()

        with col_demo:
            if st.button(
                t(lang, "ob_load_demo"),
                use_container_width=True,
                key="ob_finish_demo",
            ):
                load_demo_mode(repo, mode=selected_mode, language=lang, text_size=text_size)
                st.session_state["active_page"] = "home"
                set_toast(f"{t(lang, 'demo_data_badge')}: {mode_name}")
                st.rerun()

        if st.button(t(lang, "ob_back"), key="ob_step3_back"):
            st.session_state["onboarding_step"] = 2
            st.rerun()
