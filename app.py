"""Streamlit application entry point for Community Finance (Stage 3)."""

from __future__ import annotations

import os
from typing import Dict

import streamlit as st

from community_finance.i18n.translations import t
from ui.components import get_language_display, get_mode_label, render_top_header
from ui.pages import (
    render_add_entry_page,
    render_help_tools_page,
    render_home_page,
    render_onboarding,
    render_settings_page,
    render_week_page,
)
from ui.state import (
    NAV_PAGES,
    consume_toast,
    get_app_state,
    get_repository,
    get_today_str,
    init_navigation_defaults,
    navigate_to,
)
from ui.styles import inject_custom_css

st.set_page_config(
    page_title="Community Finance",
    page_icon="🌿",
    layout="wide",
    initial_sidebar_state="auto",
)


def _nav_labels(lang: str) -> Dict[str, str]:
    return {
        "home": t(lang, "tab_home"),  # type: ignore[arg-type]
        "add": "Add Entry" if lang == "en" else t(lang, "tab_add"),  # type: ignore[arg-type]
        "week": t(lang, "tab_week"),  # type: ignore[arg-type]
        "help": t(lang, "help_title"),  # type: ignore[arg-type]
        "settings": t(lang, "more_settings"),  # type: ignore[arg-type]
    }


def main() -> None:
    db_override = os.environ.get("COMMUNITY_FINANCE_DB_PATH")
    repo = get_repository(db_path=db_override)
    state = get_app_state(repo)
    init_navigation_defaults()
    inject_custom_css(state.settings.text_size)

    if not state.settings.onboarding_completed:
        render_onboarding(repo, state)
        return

    today_str = get_today_str()
    lang = state.settings.language
    labels = _nav_labels(lang)
    active_page = st.session_state["active_page"]

    # Sidebar navigation (desktop) + mode/language summary
    with st.sidebar:
        st.markdown(f"## {t(lang, 'app_name')}")
        st.caption(
            f"{get_mode_label(lang, state.settings.mode)} · {get_language_display(lang)}"
        )
        if state.settings.demo_tag:
            st.warning(t(lang, "demo_data_badge"))
        st.divider()
        for page_id in NAV_PAGES:
            btn_type = "primary" if active_page == page_id else "secondary"
            if st.button(
                labels[page_id],
                key=f"sidebar_nav_{page_id}",
                type=btn_type,
                use_container_width=True,
                on_click=navigate_to,
                args=(page_id,),
            ):
                navigate_to(page_id)
                st.rerun()
        st.divider()
        st.caption(t(lang, "records_only_banner"))

    # Main content shell
    render_top_header(state, today_str)

    # Compact horizontal navigation bar (mobile-friendly)
    nav_cols = st.columns(len(NAV_PAGES))
    for col, page_id in zip(nav_cols, NAV_PAGES):
        with col:
            btn_type = "primary" if active_page == page_id else "secondary"
            if st.button(
                labels[page_id],
                key=f"top_nav_{page_id}",
                type=btn_type,
                use_container_width=True,
                on_click=navigate_to,
                args=(page_id,),
            ):
                navigate_to(page_id)
                st.rerun()

    toast_msg = consume_toast()
    if toast_msg:
        st.success(toast_msg)

    if active_page == "home":
        render_home_page(repo, state, today_str)
    elif active_page == "add":
        render_add_entry_page(repo, state, today_str)
    elif active_page == "week":
        render_week_page(repo, state, today_str)
    elif active_page == "help":
        render_help_tools_page(repo, state, today_str)
    else:
        render_settings_page(repo, state, today_str)

    st.divider()
    st.caption(f"{t(lang, 'offline_ready')} · {t(lang, 'records_only_banner')}")


if __name__ == "__main__":
    main()
