"""Add Entry screen for recording income and expenses."""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

import streamlit as st

from community_finance.core.calculations import (
    compute_balances,
    compute_cover_impact_for_expense,
    find_duplicate_transaction,
    format_rupees,
)
from community_finance.core.models import (
    HOUSEHOLD_EXPENSE_CATEGORIES,
    STUDENT_EXPENSE_CATEGORIES,
    WORKER_EXPENSE_CATEGORIES,
    AppState,
)
from community_finance.core.voice_parser import (
    ParsedVoiceEntry,
    build_spoken_readback,
    detect_voice_yes_no,
    parse_entry_locally,
)
from community_finance.db import FinanceRepository
from community_finance.i18n.translations import t
from ui.components import (
    get_category_label,
    render_browser_mic_helper,
    render_speech_readback_widget,
)
from ui.state import (
    navigate_to,
    rupees_to_paise,
    save_transaction_flow,
    set_toast,
)

INCOME_CATEGORIES = [
    {"id": "wage", "default_essential": False},
    {"id": "gig", "default_essential": False},
    {"id": "salary", "default_essential": False},
    {"id": "stipend", "default_essential": False},
    {"id": "other", "default_essential": False},
]


def _get_expense_categories(mode: str):
    if mode == "household":
        return HOUSEHOLD_EXPENSE_CATEGORIES
    if mode == "student":
        return STUDENT_EXPENSE_CATEGORIES
    return WORKER_EXPENSE_CATEGORIES


def _try_local_audio_transcribe(audio_bytes: bytes) -> Optional[str]:
    """Attempt free local offline speech-to-text if faster_whisper is installed."""
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]
    except ImportError:
        return None
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
        tmp.write(audio_bytes)
        tmp.flush()
        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(tmp.name)
        return " ".join(seg.text.strip() for seg in segments).strip() or None


def _apply_voice_fill_to_form(
    state: AppState, mode: str, parsed: ParsedVoiceEntry
) -> None:
    """Populate manual form state safely before widgets render."""
    mapped_type = "income" if parsed.type == "earned" else "expense"
    st.session_state["add_initial_type"] = mapped_type
    if parsed.amount and parsed.amount > 0:
        st.session_state["add_amount_rs"] = float(parsed.amount)
    if parsed.note:
        st.session_state["add_note_input"] = parsed.note
    if parsed.pot:
        target_acc = next(
            (a.id for a in state.accounts if a.type == parsed.pot), None
        )
        if target_acc:
            st.session_state["add_account_select"] = target_acc
    if parsed.category:
        cat_list = INCOME_CATEGORIES if mapped_type == "income" else _get_expense_categories(mode)
        valid_ids = {str(c["id"]) for c in cat_list}
        if parsed.category in valid_ids:
            st.session_state[f"add_cat_{mode}_{mapped_type}"] = parsed.category
    if mapped_type == "expense" and parsed.essential is not None:
        st.session_state["add_is_essential_cb"] = bool(parsed.essential)


def _render_voice_entry_section(
    repo: FinanceRepository, state: AppState, today_str: str
) -> None:
    """Render offline multilingual voice-assisted entry with manual fallback."""
    lang = state.settings.language
    mode = state.settings.mode

    with st.expander(f"🎙️ {t(lang, 'add_voice_btn')}", expanded=False):
        st.caption(f"{t(lang, 'add_voice_privacy')} {t(lang, 'add_voice_unavailable')}")
        render_browser_mic_helper(lang, t(lang, "add_voice_hint"))

        if hasattr(st, "audio_input"):
            audio_file = st.audio_input(
                "Record voice note (optional offline mic)",
                key="add_voice_audio_input",
            )
            if audio_file is not None:
                raw_audio = audio_file.getvalue()
                if raw_audio:
                    transcript_from_audio = _try_local_audio_transcribe(raw_audio)
                    if transcript_from_audio:
                        st.session_state["voice_transcript_input"] = transcript_from_audio
                    else:
                        st.info(
                            "Audio captured. Offline Whisper STT is not installed in this environment—"
                            "use Browser Mic above or type/paste spoken words below."
                        )

        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            if st.button("EN sample", key="voice_sample_en", use_container_width=True):
                st.session_state["voice_transcript_input"] = "Spent 200 rupees on food in cash"
                st.session_state["_voice_parsed"] = None
                st.rerun()
        with sc2:
            if st.button("HI/Hinglish sample", key="voice_sample_hi", use_container_width=True):
                st.session_state["voice_transcript_input"] = "पाँच सौ रुपये कमाई कैश में"
                st.session_state["_voice_parsed"] = None
                st.rerun()
        with sc3:
            if st.button("KN/Kanglish sample", key="voice_sample_kn", use_container_width=True):
                st.session_state["voice_transcript_input"] = "ಎರಡು ನೂರು ರೂಪಾಯಿ ಆಟೋ ಖರ್ಚು UPI"
                st.session_state["_voice_parsed"] = None
                st.rerun()

        transcript = st.text_input(
            t(lang, "add_voice_hint"),
            placeholder=t(lang, "add_voice_hint"),
            key="voice_transcript_input",
        )

        if st.button(
            t(lang, "add_voice_thinking").replace("...", ""),
            key="voice_parse_btn",
            type="secondary",
        ):
            if not (transcript or "").strip():
                st.warning(t(lang, "add_voice_error_silence"))
            else:
                parsed = parse_entry_locally(transcript)
                st.session_state["_voice_parsed"] = parsed
                st.rerun()

        parsed: Optional[ParsedVoiceEntry] = st.session_state.get("_voice_parsed")
        if parsed is not None:
            cat_id = parsed.category or ("wage" if parsed.type == "earned" else "other")
            cat_label = get_category_label(lang, cat_id)
            pot_label = t(lang, "pot_upi") if parsed.pot == "upi" else t(lang, "pot_cash")
            type_label = (
                t(lang, "btn_i_earned")
                if parsed.type == "earned"
                else (t(lang, "btn_i_spent") if parsed.type == "spent" else "Unknown")
            )
            amt_txt = format_rupees(parsed.amount * 100) if parsed.amount else "Not detected"

            st.info(
                f"**{t(lang, 'add_voice_fallback_local')}**\n\n"
                f"- **Type:** {type_label} | **Amount:** {amt_txt}\n"
                f"- **Category:** {cat_label} | **Pot:** {pot_label} | **Confidence:** {int(parsed.confidence * 100)}%"
            )

            if parsed.amount is None:
                st.warning(t(lang, "add_voice_missing_amount"))
            elif parsed.type is None:
                st.warning(t(lang, "add_voice_missing_type"))
            else:
                readback = build_spoken_readback(lang, parsed, cat_label, pot_label)
                st.write(f"**Readback:** {readback}")
                render_speech_readback_widget(
                    readback, lang, button_label=t(lang, "chat_listen_reply")
                )

            yn_text = st.text_input(
                t(lang, "add_voice_say_yes_no"),
                placeholder="Type yes / haudu / haan or no / illa / nahin",
                key="voice_confirm_yn_input",
            )
            yn_match = detect_voice_yes_no(yn_text) if yn_text else None
            if yn_match == "yes":
                st.success(t(lang, "add_voice_yes_heard"))
            elif yn_match == "no":
                st.warning(t(lang, "add_voice_try_again"))

            vc1, vc2, vc3 = st.columns(3)
            with vc1:
                if st.button(
                    "Fill form below",
                    key="voice_fill_form_btn",
                    use_container_width=True,
                ):
                    st.session_state["_pending_voice_fill"] = parsed
                    st.session_state["_voice_parsed"] = None
                    st.rerun()
            with vc2:
                can_direct_save = parsed.amount is not None and parsed.amount > 0 and parsed.type is not None
                if st.button(
                    t(lang, "add_voice_confirm"),
                    key="voice_direct_save_btn",
                    type="primary",
                    disabled=not can_direct_save,
                    use_container_width=True,
                ):
                    mapped_type = "income" if parsed.type == "earned" else "expense"
                    target_acc = next(
                        (a.id for a in state.accounts if a.type == (parsed.pot or "cash")),
                        state.accounts[0].id,
                    )
                    cat_list = INCOME_CATEGORIES if mapped_type == "income" else _get_expense_categories(mode)
                    valid_ids = {str(c["id"]) for c in cat_list}
                    chosen_cat = cat_id if cat_id in valid_ids else str(cat_list[0]["id"])
                    try:
                        _, saved_tx = save_transaction_flow(
                            repo=repo,
                            state=state,
                            tx_type=mapped_type,
                            amount_paise=int(parsed.amount) * 100,
                            account_id=target_acc,
                            category_id=chosen_cat,
                            is_essential=bool(parsed.essential) if mapped_type == "expense" else False,
                            note=parsed.note or "",
                            occurred_date=today_str,
                            today_str=today_str,
                            entry_method="voice",
                        )
                        st.session_state["_voice_parsed"] = None
                        st.session_state["_reset_add_form"] = True
                        sign = "+" if saved_tx.type == "income" else "-"
                        set_toast(
                            f"Saved voice entry {sign}{format_rupees(saved_tx.amount)} ({get_category_label(lang, saved_tx.category_id)})."
                        )
                        navigate_to("home")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
            with vc3:
                if st.button(
                    t(lang, "add_voice_retry"),
                    key="voice_clear_btn",
                    use_container_width=True,
                ):
                    st.session_state["_voice_parsed"] = None
                    st.rerun()


def render_add_entry_page(
    repo: FinanceRepository, state: AppState, today_str: str
) -> None:
    """Render clean transaction-entry form with validation and duplicate/impact guards."""
    lang = state.settings.language
    mode = state.settings.mode

    pending_fill: Optional[ParsedVoiceEntry] = st.session_state.pop("_pending_voice_fill", None)
    if pending_fill is not None:
        _apply_voice_fill_to_form(state, mode, pending_fill)

    if st.session_state.pop("_reset_add_form", False):
        st.session_state["add_amount_rs"] = 0.0
        st.session_state["add_note_input"] = ""

    initial_type = st.session_state.get("add_initial_type", "expense")
    if initial_type not in ("income", "expense"):
        initial_type = "expense"

    if "add_amount_rs" not in st.session_state:
        st.session_state["add_amount_rs"] = 0.0

    # Voice-assisted multilingual entry (with graceful manual fallback below)
    _render_voice_entry_section(repo, state, today_str)

    # Type Toggle
    st.subheader(
        t(lang, "add_title_earned") if initial_type == "income" else t(lang, "add_title_spent")
    )
    tx_type = st.radio(
        "Type",
        options=["expense", "income"],
        format_func=lambda k: t(lang, "btn_i_spent") if k == "expense" else t(lang, "btn_i_earned"),
        index=1 if initial_type == "income" else 0,
        horizontal=True,
        key="add_tx_type_radio",
        label_visibility="collapsed",
    )
    st.session_state["add_initial_type"] = tx_type

    # Quick rupee amount chips
    chip_cols = st.columns(5)
    for col, inc_rs in zip(chip_cols[:4], (50, 100, 200, 500)):
        with col:
            if st.button(f"+₹{inc_rs}", key=f"chip_{inc_rs}", use_container_width=True):
                st.session_state["add_amount_rs"] = float(
                    st.session_state.get("add_amount_rs", 0.0) + inc_rs
                )
                st.rerun()
    with chip_cols[4]:
        if st.button(t(lang, "add_clear"), key="chip_clear", use_container_width=True):
            st.session_state["add_amount_rs"] = 0.0
            st.rerun()

    amount_rs = st.number_input(
        t(lang, "add_amount_label"),
        min_value=0.0,
        step=10.0,
        key="add_amount_rs",
    )

    # Categories & Accounts
    categories = (
        INCOME_CATEGORIES if tx_type == "income" else _get_expense_categories(mode)
    )
    cat_ids = [str(c["id"]) for c in categories]
    cat_defaults = {str(c["id"]): bool(c["default_essential"]) for c in categories}

    balances = compute_balances(state.accounts, state.transactions, today_str)
    acc_ids = [a.id for a in state.accounts]
    acc_labels = {
        a.id: f"{a.name} ({format_rupees(balances.by_account.get(a.id, a.opening_balance))})"
        for a in state.accounts
    }

    c_cat, c_acc = st.columns(2)
    with c_cat:
        selected_cat = st.selectbox(
            t(lang, "add_category_label"),
            options=cat_ids,
            format_func=lambda cid: get_category_label(lang, cid),
            key=f"add_cat_{mode}_{tx_type}",
        )
    with c_acc:
        selected_acc = st.selectbox(
            t(lang, "add_pot_label"),
            options=acc_ids,
            format_func=lambda aid: acc_labels.get(aid, aid),
            key="add_account_select",
        )

    c_date, c_note = st.columns(2)
    with c_date:
        tx_date = st.date_input(
            "Date",
            value=date.fromisoformat(today_str),
            max_value=date.fromisoformat(today_str),
            key="add_tx_date",
        )
    with c_note:
        note = st.text_input(
            t(lang, "add_note_label"),
            placeholder=t(lang, "add_note_placeholder"),
            key="add_note_input",
        )

    is_essential = False
    if tx_type == "expense":
        default_ess = cat_defaults.get(selected_cat, True)
        if st.session_state.get("_last_cat_for_ess") != f"{mode}:{selected_cat}":
            st.session_state["_last_cat_for_ess"] = f"{mode}:{selected_cat}"
            st.session_state["add_is_essential_cb"] = default_ess
        is_essential = st.checkbox(
            t(lang, "add_essential_toggle"),
            key="add_is_essential_cb",
            help=t(lang, "add_essential_hint"),
        )

    paid_by_member_id: Optional[str] = None
    split_with_member_id: Optional[str] = None
    if mode == "household" and len(state.household.members) > 0:
        member_map = {m.id: m.name for m in state.household.members}
        hc1, hc2 = st.columns(2)
        with hc1:
            paid_by_member_id = st.selectbox(
                t(lang, "add_paid_by"),
                options=[m.id for m in state.household.members],
                format_func=lambda mid: member_map.get(mid, mid),
                key="add_paid_by_select",
            )
        if tx_type == "expense" and len(state.household.members) > 1:
            with hc2:
                other_members = [""] + [
                    m.id for m in state.household.members if m.id != paid_by_member_id
                ]
                split_choice = st.selectbox(
                    t(lang, "add_split_label"),
                    options=other_members,
                    format_func=lambda mid: t(lang, "add_split_none")
                    if not mid
                    else member_map.get(mid, mid),
                    key="add_split_select",
                )
                split_with_member_id = split_choice or None

    # Confirmation guard state (duplicate or cover impact)
    pending_confirm = st.session_state.get("_add_pending_confirm")

    if pending_confirm:
        kind = pending_confirm["kind"]
        if kind == "duplicate":
            st.warning(
                f"**{t(lang, 'dup_title')}** — {t(lang, 'dup_body', amount=pending_confirm['amount_fmt'], note=pending_confirm['note'])}"
            )
        elif kind == "impact":
            st.warning(
                f"**{t(lang, 'impact_title')}** — {t(lang, 'impact_body', before=pending_confirm['before'], after=pending_confirm['after'])}"
            )

        cg1, cg2 = st.columns(2)
        with cg1:
            if st.button(
                t(lang, "impact_continue") if kind == "impact" else t(lang, "dup_add_again"),
                type="primary",
                use_container_width=True,
                key="add_confirm_override",
            ):
                _commit_entry(
                    repo=repo,
                    state=state,
                    tx_type=tx_type,
                    amount_paise=pending_confirm["amount_paise"],
                    account_id=selected_acc,
                    category_id=selected_cat,
                    is_essential=is_essential,
                    note=note,
                    occurred_date=tx_date.isoformat(),
                    today_str=today_str,
                    paid_by_member_id=paid_by_member_id,
                    split_with_member_id=split_with_member_id,
                )
        with cg2:
            if st.button(
                t(lang, "dup_cancel"),
                use_container_width=True,
                key="add_cancel_override",
            ):
                st.session_state["_add_pending_confirm"] = None
                st.rerun()
        return

    if st.button(
        t(lang, "add_save_btn"),
        type="primary",
        use_container_width=True,
        key="add_save_submit",
    ):
        try:
            amount_paise = rupees_to_paise(amount_rs)
        except ValueError as exc:
            st.error(str(exc))
            return

        if amount_paise <= 0:
            st.error("Please enter an amount greater than ₹0.")
            return

        occurred_date_str = tx_date.isoformat()
        check_ts = (
            datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            if occurred_date_str == today_str
            else f"{occurred_date_str}T12:00:00"
        )
        dup = find_duplicate_transaction(
            state.transactions,
            tx_type,
            selected_acc,
            amount_paise,
            note,
            check_ts,
        )
        if dup is not None:
            st.session_state["_add_pending_confirm"] = {
                "kind": "duplicate",
                "amount_paise": amount_paise,
                "amount_fmt": format_rupees(amount_paise),
                "note": note.strip() or get_category_label(lang, selected_cat),
            }
            st.rerun()
            return

        if tx_type == "expense":
            impact = compute_cover_impact_for_expense(state, today_str, amount_paise)
            if impact["after_days"] < impact["before_days"]:
                st.session_state["_add_pending_confirm"] = {
                    "kind": "impact",
                    "amount_paise": amount_paise,
                    "before": impact["before_days"],
                    "after": impact["after_days"],
                }
                st.rerun()
                return

        _commit_entry(
            repo=repo,
            state=state,
            tx_type=tx_type,
            amount_paise=amount_paise,
            account_id=selected_acc,
            category_id=selected_cat,
            is_essential=is_essential,
            note=note,
            occurred_date=occurred_date_str,
            today_str=today_str,
            paid_by_member_id=paid_by_member_id,
            split_with_member_id=split_with_member_id,
        )


def _commit_entry(
    repo: FinanceRepository,
    state: AppState,
    tx_type: str,
    amount_paise: int,
    account_id: str,
    category_id: str,
    is_essential: bool,
    note: str,
    occurred_date: str,
    today_str: str,
    paid_by_member_id: Optional[str],
    split_with_member_id: Optional[str],
) -> None:
    lang = state.settings.language
    try:
        _, tx = save_transaction_flow(
            repo=repo,
            state=state,
            tx_type=tx_type,
            amount_paise=amount_paise,
            account_id=account_id,
            category_id=category_id,
            is_essential=is_essential,
            note=note,
            occurred_date=occurred_date,
            today_str=today_str,
            paid_by_member_id=paid_by_member_id,
            split_with_member_id=split_with_member_id,
        )
    except ValueError as exc:
        st.error(str(exc))
        return

    st.session_state["_add_pending_confirm"] = None
    st.session_state["_reset_add_form"] = True
    sign = "+" if tx.type == "income" else "-"
    set_toast(
        f"Saved {sign}{format_rupees(tx.amount)} ({get_category_label(lang, tx.category_id)})."
    )
    navigate_to("home")
    st.rerun()
