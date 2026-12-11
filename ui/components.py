"""Reusable UI components for Community Finance."""

from __future__ import annotations

import html
import json
from typing import Callable, List, Optional

import streamlit as st
import streamlit.components.v1 as components

from community_finance.core.calculations import (
    CoverSnapshot,
    format_rupees,
    iso_to_date_str,
    should_show_backup_reminder,
)
from community_finance.core.models import AppMode, AppState, Language, Transaction
from community_finance.i18n.translations import get_speech_locale, t


def get_mode_label(lang: Language, mode: AppMode) -> str:
    if mode == "household":
        return t(lang, "mode_household")
    if mode == "student":
        return t(lang, "mode_student")
    return t(lang, "mode_worker")


def get_language_display(lang: Language) -> str:
    return {"en": "English", "kn": "ಕನ್ನಡ", "hi": "हिन्दी"}.get(lang, "English")


def get_category_label(lang: Language, category_id: str) -> str:
    key = f"cat_{category_id}"
    translated = t(lang, key)
    return translated if translated != key else category_id.replace("_", " ").title()


def render_top_header(state: AppState, today_str: str) -> None:
    """Render compact app header with branding, mode, language, and demo/offline badges."""
    lang = state.settings.language
    mode_label = html.escape(get_mode_label(lang, state.settings.mode))
    lang_label = html.escape(get_language_display(lang))
    app_name = html.escape(t(lang, "app_name"))
    offline_txt = html.escape(t(lang, "offline_ready"))

    demo_pill = ""
    if state.settings.demo_tag:
        demo_pill = (
            f'<span class="cf-pill cf-pill-demo">{html.escape(t(lang, "demo_data_badge"))}</span>'
        )

    st.markdown(
        f"""
        <div class="cf-header-bar">
          <div class="cf-brand">
            <div class="cf-logo-box">CF</div>
            <div>
              <div style="font-weight:800;font-size:1.05rem;line-height:1.2;">{app_name}</div>
              <div style="font-size:0.78rem;color:#475E5B;font-weight:600;">{offline_txt}</div>
            </div>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:0.4rem;align-items:center;">
            {demo_pill}
            <span class="cf-pill cf-pill-teal">{mode_label}</span>
            <span class="cf-pill">{lang_label}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if state.settings.demo_tag:
        st.markdown(
            f'<div class="cf-demo-banner">{html.escape(t(lang, "demo_data_badge"))} — {html.escape(t(lang, "records_only_banner"))}</div>',
            unsafe_allow_html=True,
        )

    if (
        should_show_backup_reminder(state, today_str)
        and not st.session_state.get("backup_banner_dismissed")
    ):
        with st.container():
            col_msg, col_btn = st.columns([4, 1])
            with col_msg:
                st.info(
                    f"**{t(lang, 'backup_reminder_title')}** — {t(lang, 'backup_reminder_body')}"
                )
            with col_btn:
                if st.button("OK", key="dismiss_backup_banner", use_container_width=True):
                    st.session_state["backup_banner_dismissed"] = True
                    st.rerun()


def render_stat_tile(label: str, value: str, subtext: str = "", accent_color: str = "#0F2422") -> None:
    """Render a crisp rounded metric tile."""
    sub_html = (
        f'<div style="font-size:0.78rem;color:#475E5B;margin-top:0.2rem;">{html.escape(subtext)}</div>'
        if subtext
        else ""
    )
    st.markdown(
        f"""
        <div class="cf-stat-tile">
          <div class="cf-stat-label">{html.escape(label)}</div>
          <div class="cf-stat-value" style="color:{accent_color};">{html.escape(value)}</div>
          {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_cover_hero_card(state: AppState, snapshot: CoverSnapshot) -> None:
    """Render the Bad-Day Cover hero status card using Stage 1 CoverSnapshot."""
    lang = state.settings.language
    status = snapshot.status
    hero_cls = f"cf-hero-{status}"
    badge_cls = f"cf-badge-{status}"
    status_word = t(lang, f"cover_status_{status}")
    num_color = (
        "#991B1B" if status == "low" else "#0D6E6E" if status == "okay" else "#92400E"
    )

    notes: List[str] = [t(lang, "cover_target_note", target=snapshot.target_days)]
    if snapshot.is_lean_month:
        notes.append(t(lang, "cover_lean_note"))
    if snapshot.is_first_estimate:
        notes.append(t(lang, "first_estimate_label"))
    notes_html = " &nbsp;·&nbsp; ".join(html.escape(n) for n in notes)

    st.markdown(
        f"""
        <div class="cf-hero-card {hero_cls}">
          <span class="cf-status-badge {badge_cls}">{html.escape(status_word)}</span>
          <div class="cf-hero-number" style="color:{num_color};">{snapshot.cover_days}</div>
          <div class="cf-hero-title">{html.escape(t(lang, 'home_cover_sentence', days=snapshot.cover_days))}</div>
          <div style="font-size:0.86rem;font-weight:700;color:#334155;margin-top:0.35rem;">{notes_html}</div>
          <div style="font-size:0.82rem;color:#475E5B;margin-top:0.45rem;">{html.escape(t(lang, 'estimate_disclaimer'))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_transactions_list(
    state: AppState,
    transactions: List[Transaction],
    limit: int = 8,
    key_prefix: str = "tx",
    on_delete: Optional[Callable[[str], None]] = None,
) -> None:
    """Render recent transactions cleanly with optional delete action."""
    lang = state.settings.language
    if not transactions:
        st.markdown(
            f'<div class="cf-notice-banner">{html.escape(t(lang, "week_no_entries"))}</div>',
            unsafe_allow_html=True,
        )
        return

    acc_map = {a.id: a.name for a in state.accounts}
    sorted_txs = sorted(transactions, key=lambda item: item.occurred_at, reverse=True)[:limit]

    for idx, tx in enumerate(sorted_txs):
        d_str = iso_to_date_str(tx.occurred_at)
        acc_name = acc_map.get(tx.account_id, tx.account_id)
        cat_label = get_category_label(lang, tx.category_id)
        note_part = f" · {tx.note}" if tx.note else ""

        if tx.type == "income":
            sign = "+"
            amt_color = "#0D6E6E"
        elif tx.type == "expense":
            sign = "-"
            amt_color = "#0F2422"
        else:
            sign = "+" if tx.amount >= 0 else "-"
            amt_color = "#B45309"

        amt_str = f"{sign}{format_rupees(abs(tx.amount))}"

        if on_delete is not None:
            col_info, col_del = st.columns([5, 1])
            with col_info:
                st.markdown(
                    f"""
                    <div class="cf-tx-row">
                      <div>
                        <div style="font-weight:700;font-size:0.95rem;">{html.escape(cat_label)}{html.escape(note_part)}</div>
                        <div style="font-size:0.8rem;color:#475E5B;">{html.escape(d_str)} · {html.escape(acc_name)}</div>
                      </div>
                      <div class="tabular-nums" style="font-weight:800;font-size:1rem;color:{amt_color};">{html.escape(amt_str)}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with col_del:
                if st.button(
                    t(lang, "week_delete_tx"),
                    key=f"{key_prefix}_del_{tx.id}_{idx}",
                    use_container_width=True,
                ):
                    on_delete(tx.id)
        else:
            st.markdown(
                f"""
                <div class="cf-tx-row">
                  <div>
                    <div style="font-weight:700;font-size:0.95rem;">{html.escape(cat_label)}{html.escape(note_part)}</div>
                    <div style="font-size:0.8rem;color:#475E5B;">{html.escape(d_str)} · {html.escape(acc_name)}</div>
                  </div>
                  <div class="tabular-nums" style="font-weight:800;font-size:1rem;color:{amt_color};">{html.escape(amt_str)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_speech_readback_widget(
    text: str, lang: Language, button_label: str = "Listen"
) -> None:
    """Render an offline browser speechSynthesis readback button with graceful fallback."""
    locale = get_speech_locale(lang)
    safe_text = json.dumps(text)
    safe_locale = json.dumps(locale)
    safe_label = html.escape(button_label)
    components.html(
        f"""
        <div style="font-family:sans-serif;display:flex;align-items:center;gap:8px;">
          <button id="cf-speak-btn" type="button"
            style="background:#0D6E6E;color:#fff;border:none;border-radius:10px;padding:7px 14px;font-weight:700;cursor:pointer;font-size:13px;">
            🔊 {safe_label}
          </button>
          <span id="cf-speak-status" style="font-size:12px;color:#475E5B;"></span>
        </div>
        <script>
          (function() {{
            const btn = document.getElementById('cf-speak-btn');
            const status = document.getElementById('cf-speak-status');
            if (!('speechSynthesis' in window)) {{
              btn.disabled = true;
              btn.style.opacity = '0.5';
              status.textContent = 'Browser speech readback not supported on this device.';
              return;
            }}
            btn.addEventListener('click', function() {{
              try {{
                window.speechSynthesis.cancel();
                const u = new SpeechSynthesisUtterance({safe_text});
                u.lang = {safe_locale};
                u.rate = 0.95;
                window.speechSynthesis.speak(u);
                status.textContent = 'Speaking...';
                u.onend = function() {{ status.textContent = ''; }};
              }} catch (e) {{
                status.textContent = 'Speech unavailable.';
              }}
            }});
          }})();
        </script>
        """,
        height=44,
    )


def render_browser_mic_helper(lang: Language, hint_text: str) -> None:
    """Render a browser Web Speech API microphone helper with manual copy fallback."""
    locale = get_speech_locale(lang)
    safe_locale = json.dumps(locale)
    safe_hint = html.escape(hint_text)
    components.html(
        f"""
        <div style="font-family:sans-serif;background:#F6F8F7;border:1px solid #CBD5E1;border-radius:12px;padding:10px;">
          <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;">
            <button id="cf-mic-btn" type="button"
              style="background:#0D6E6E;color:#fff;border:none;border-radius:10px;padding:7px 14px;font-weight:700;cursor:pointer;font-size:13px;">
              🎙️ Browser Mic ({html.escape(locale)})
            </button>
            <button id="cf-copy-btn" type="button" style="display:none;background:#fff;color:#0D6E6E;border:1px solid #0D6E6E;border-radius:10px;padding:6px 12px;font-weight:700;cursor:pointer;font-size:12px;">
              Copy transcript
            </button>
            <span id="cf-mic-status" style="font-size:12px;color:#475E5B;">{safe_hint}</span>
          </div>
          <div id="cf-mic-out" style="margin-top:6px;font-size:13px;font-weight:700;color:#0F2422;"></div>
        </div>
        <script>
          (function() {{
            const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
            const btn = document.getElementById('cf-mic-btn');
            const copyBtn = document.getElementById('cf-copy-btn');
            const status = document.getElementById('cf-mic-status');
            const out = document.getElementById('cf-mic-out');
            if (!SR) {{
              btn.disabled = true;
              btn.style.opacity = '0.55';
              status.textContent = 'Browser mic unavailable here — type or speak below.';
              return;
            }}
            let lastText = '';
            btn.addEventListener('click', function() {{
              try {{
                const rec = new SR();
                rec.lang = {safe_locale};
                rec.interimResults = false;
                rec.maxAlternatives = 1;
                status.textContent = 'Listening... speak clearly';
                rec.onresult = function(ev) {{
                  const txt = ev.results[0][0].transcript;
                  lastText = txt;
                  out.textContent = 'Heard: "' + txt + '" (paste into Voice box below)';
                  copyBtn.style.display = 'inline-block';
                  status.textContent = 'Captured!';
                }};
                rec.onerror = function() {{
                  status.textContent = 'Mic blocked or silent — use manual/voice text box below.';
                }};
                rec.start();
              }} catch (e) {{
                status.textContent = 'Mic unavailable — type in the Voice box below.';
              }}
            }});
            copyBtn.addEventListener('click', function() {{
              if (lastText && navigator.clipboard) {{
                navigator.clipboard.writeText(lastText);
                status.textContent = 'Copied to clipboard!';
              }}
            }});
          }})();
        </script>
        """,
        height=92,
    )
