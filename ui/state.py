"""Session state management and UI-to-repository business flows for Community Finance."""

from __future__ import annotations

import math
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, List, Optional, Tuple, Union

import streamlit as st

from community_finance.core.calculations import (
    build_dedupe_key,
    compute_balances,
    compute_cash_count_difference,
    js_round,
    to_date_str,
)
from community_finance.core.demo_data import (
    build_demo_household_state,
    build_demo_student_state,
    build_demo_worker_state,
)
from community_finance.core.models import (
    AppMode,
    AppState,
    CashCount,
    CashCountTag,
    ConsentEntry,
    Contribution,
    DayLog,
    ExpectedIncome,
    ExpenseSplit,
    Language,
    Obligation,
    ReserveMove,
    TextSize,
    Transaction,
    WageClaim,
    create_empty_state,
)
from community_finance.db import FinanceRepository

NAV_PAGES = ("home", "add", "week", "help", "settings")


def get_today_str() -> str:
    """Return current local calendar date as YYYY-MM-DD."""
    return to_date_str(date.today())


def rupees_to_paise(amount_rupees: float) -> int:
    """Convert non-negative rupee amount to exact integer paise."""
    if isinstance(amount_rupees, bool) or not math.isfinite(amount_rupees):
        raise ValueError("Invalid rupee amount.")
    if amount_rupees < 0:
        raise ValueError("Amount cannot be negative.")
    return js_round(amount_rupees * 100.0)


def get_repository(db_path: Optional[Union[str, Path]] = None) -> FinanceRepository:
    """Return a cached FinanceRepository instance inside st.session_state."""
    repo: Optional[FinanceRepository] = st.session_state.get("_cf_repo")
    target_str = str(db_path) if db_path is not None else None
    if repo is None or (target_str is not None and str(repo.db_path) != target_str):
        if repo is not None:
            repo.close()
        repo = FinanceRepository(db_path=db_path)
        st.session_state["_cf_repo"] = repo
    return repo


def get_app_state(repo: FinanceRepository) -> AppState:
    """Return cached AppState from session_state, loading from SQLite if absent."""
    state: Optional[AppState] = st.session_state.get("app_state")
    if state is None:
        state = repo.load_app_state()
        st.session_state["app_state"] = state
    return state


def refresh_app_state(repo: FinanceRepository) -> AppState:
    """Reload AppState from SQLite and update session_state cache."""
    state = repo.load_app_state()
    st.session_state["app_state"] = state
    return state


def init_navigation_defaults() -> None:
    """Ensure core navigation keys exist in st.session_state."""
    if "active_page" not in st.session_state or st.session_state["active_page"] not in NAV_PAGES:
        st.session_state["active_page"] = "home"
    if "add_initial_type" not in st.session_state:
        st.session_state["add_initial_type"] = "expense"
    if "onboarding_step" not in st.session_state:
        st.session_state["onboarding_step"] = 1
    if "toast_message" not in st.session_state:
        st.session_state["toast_message"] = None


def navigate_to(page: str, add_initial_type: Optional[str] = None) -> None:
    """Switch active page without touching persisted data."""
    if page not in NAV_PAGES:
        raise ValueError(f"Unsupported page: {page!r}")
    st.session_state["active_page"] = page
    if add_initial_type in ("income", "expense"):
        st.session_state["add_initial_type"] = add_initial_type


def set_toast(message: str) -> None:
    st.session_state["toast_message"] = message


def consume_toast() -> Optional[str]:
    msg = st.session_state.get("toast_message")
    if msg:
        st.session_state["toast_message"] = None
    return msg


# ------------------------------------------------------------------
# Onboarding & Demo Flows
# ------------------------------------------------------------------


def complete_onboarding_custom(
    repo: FinanceRepository,
    mode: AppMode,
    language: Language,
    text_size: TextSize,
    cash_paise: int,
    upi_paise: int,
    starting_daily_essential_paise: int,
) -> AppState:
    """Persist custom initial balances and mark onboarding completed."""
    if cash_paise < 0 or upi_paise < 0 or starting_daily_essential_paise < 0:
        raise ValueError("Starting balances and daily essential spend cannot be negative.")

    state = create_empty_state(
        mode=mode,
        language=language,
        text_size=text_size,
        starting_daily_essential=starting_daily_essential_paise,
        onboarding_completed=True,
        demo_tag=None,
        consent_log=[
            ConsentEntry(
                timestamp=datetime.now(timezone.utc).isoformat(),
                action=f"Onboarding completed ({mode}, local SQLite only)",
            )
        ],
    )
    if mode == "household":
        state.settings.cover_target_days = 14
        state.settings.reserve_target_days = 5
    elif mode == "student":
        state.settings.cover_target_days = 10
        state.household.members[0].role = "student"

    state.accounts[0].opening_balance = int(cash_paise)
    state.accounts[1].opening_balance = int(upi_paise)
    repo.save_app_state(state)
    return refresh_app_state(repo)


def complete_onboarding_empty(
    repo: FinanceRepository,
    mode: AppMode,
    language: Language,
    text_size: TextSize,
) -> AppState:
    """Start with an empty zero-balance account and mark onboarding completed."""
    return complete_onboarding_custom(
        repo=repo,
        mode=mode,
        language=language,
        text_size=text_size,
        cash_paise=0,
        upi_paise=0,
        starting_daily_essential_paise=25000,
    )


def load_demo_mode(
    repo: FinanceRepository,
    mode: AppMode,
    language: Language,
    text_size: TextSize,
    reference_date: Optional[str] = None,
) -> AppState:
    """Load calibrated demo dataset for Worker, Household, or Student mode."""
    ref = reference_date or get_today_str()
    if mode == "household":
        demo = build_demo_household_state(language=language, text_size=text_size, reference_date=ref)
    elif mode == "student":
        demo = build_demo_student_state(language=language, text_size=text_size, reference_date=ref)
    else:
        demo = build_demo_worker_state(language=language, text_size=text_size, reference_date=ref)
    repo.save_app_state(demo)
    return refresh_app_state(repo)


# ------------------------------------------------------------------
# Transaction & Home Screen Flows
# ------------------------------------------------------------------


def save_transaction_flow(
    repo: FinanceRepository,
    state: AppState,
    tx_type: str,
    amount_paise: int,
    account_id: str,
    category_id: str,
    is_essential: bool,
    note: str,
    occurred_date: str,
    today_str: Optional[str] = None,
    paid_by_member_id: Optional[str] = None,
    split_with_member_id: Optional[str] = None,
    entry_method: str = "tap",
) -> Tuple[AppState, Transaction]:
    """Validate and persist a new income or expense entry via FinanceRepository."""
    if tx_type not in ("income", "expense"):
        raise ValueError(f"Invalid transaction type: {tx_type!r}")
    if isinstance(amount_paise, bool) or amount_paise <= 0:
        raise ValueError("Amount must be greater than zero.")
    valid_account_ids = {acc.id for acc in state.accounts}
    if account_id not in valid_account_ids:
        raise ValueError(f"Unknown payment account: {account_id!r}")

    ref_today = today_str or get_today_str()
    if occurred_date == ref_today:
        occurred_at = f"{occurred_date}T{datetime.now().strftime('%H:%M:%S')}"
    else:
        occurred_at = f"{occurred_date}T12:00:00"

    clean_note = (note or "").strip()
    tx_id = f"tx_{uuid.uuid4().hex[:10]}"
    tx = Transaction(
        id=tx_id,
        occurred_at=occurred_at,
        type=tx_type,  # type: ignore[arg-type]
        amount=int(amount_paise),
        account_id=account_id,
        category_id=category_id,
        source_id=f"src_{category_id}" if tx_type == "income" and any(
            s.id == f"src_{category_id}" for s in state.income_sources
        ) else None,
        is_essential=bool(is_essential) if tx_type == "expense" else False,
        note=clean_note,
        entry_method="voice" if entry_method == "voice" else "tap",
        dedupe_key=build_dedupe_key(tx_type, account_id, int(amount_paise), clean_note),
        paid_by_member_id=paid_by_member_id if state.settings.mode == "household" else None,
    )

    day_log: Optional[DayLog] = None
    if tx_type == "income":
        day_log = DayLog(date=occurred_date, status="worked")

    expense_split: Optional[ExpenseSplit] = None
    if (
        tx_type == "expense"
        and state.settings.mode == "household"
        and split_with_member_id
        and paid_by_member_id
        and split_with_member_id != paid_by_member_id
    ):
        expense_split = ExpenseSplit(
            id=f"sp_{uuid.uuid4().hex[:10]}",
            transaction_id=tx_id,
            member_id=split_with_member_id,
            paid_by_member_id=paid_by_member_id,
            share=int(amount_paise) // 2,
            settled=False,
        )

    repo.record_entry_atomically(tx, day_log=day_log, expense_split=expense_split)
    updated_state = refresh_app_state(repo)
    return updated_state, tx


def delete_transaction_flow(repo: FinanceRepository, tx_id: str) -> AppState:
    repo.delete_transaction(tx_id)
    return refresh_app_state(repo)


def toggle_no_work_today_flow(
    repo: FinanceRepository, state: AppState, today_str: str
) -> Tuple[AppState, bool]:
    """Toggle today's DayLog between 'no_work' and cleared. Returns (state, is_now_no_work)."""
    existing = next((d for d in state.day_logs if d.date == today_str), None)
    if existing and existing.status == "no_work":
        repo.delete_day_log(today_str)
        return refresh_app_state(repo), False
    repo.upsert_day_log(DayLog(date=today_str, status="no_work"))
    return refresh_app_state(repo), True


def save_cash_count_flow(
    repo: FinanceRepository,
    state: AppState,
    today_str: str,
    counted_paise: int,
    tag: CashCountTag,
) -> AppState:
    """Reconcile pocket cash against expected Cash balance and persist atomically."""
    if counted_paise < 0:
        raise ValueError("Counted cash cannot be negative.")
    balances = compute_balances(state.accounts, state.transactions, today_str)
    diff = compute_cash_count_difference(balances.cash, int(counted_paise))

    cc = CashCount(
        id=f"cc_{uuid.uuid4().hex[:10]}",
        date=today_str,
        counted=int(counted_paise),
        expected=balances.cash,
        difference=diff.difference,
        tag=tag,
    )

    adj_tx: Optional[Transaction] = None
    if diff.adjustment_amount != 0:
        cash_acc = next((a for a in state.accounts if a.type == "cash"), state.accounts[0])
        adj_tx = Transaction(
            id=f"tx_cc_{uuid.uuid4().hex[:8]}",
            occurred_at=f"{today_str}T{datetime.now().strftime('%H:%M:%S')}",
            type="adjustment",
            amount=diff.adjustment_amount,
            account_id=cash_acc.id,
            category_id="cash_adjustment",
            is_essential=False,
            note=f"Cash count ({tag})",
            entry_method="cashcount",
            dedupe_key=build_dedupe_key("adjustment", cash_acc.id, diff.adjustment_amount, tag),
        )

    repo.record_cash_count_with_adjustment(cc, adj_tx)
    return refresh_app_state(repo)


def accept_set_aside_flow(
    repo: FinanceRepository, amount_paise: int, today_str: str
) -> AppState:
    if amount_paise <= 0:
        raise ValueError("Set-aside amount must be positive.")
    move = ReserveMove(
        id=f"res_{uuid.uuid4().hex[:10]}",
        date=today_str,
        amount=int(amount_paise),
        note="Good day set-aside",
    )
    repo.create_reserve_move(move)
    return refresh_app_state(repo)


def add_contribution_flow(
    repo: FinanceRepository,
    member_id: str,
    amount_paise: int,
    purpose: str,
    today_str: str,
) -> AppState:
    if amount_paise <= 0 or not purpose.strip():
        raise ValueError("Contribution needs a valid amount and purpose.")
    repo.create_contribution(
        Contribution(
            id=f"ct_{uuid.uuid4().hex[:10]}",
            member_id=member_id,
            date=today_str,
            amount=int(amount_paise),
            purpose=purpose.strip(),
        )
    )
    return refresh_app_state(repo)


def settle_split_pair_flow(
    repo: FinanceRepository, from_member_id: str, to_member_id: str
) -> AppState:
    repo.settle_split_pair(from_member_id, to_member_id)
    return refresh_app_state(repo)


def add_expected_income_flow(
    repo: FinanceRepository, title: str, amount_paise: int, expected_date: str
) -> AppState:
    if amount_paise <= 0 or not title.strip():
        raise ValueError("Expected income needs a title and positive amount.")
    repo.create_expected_income(
        ExpectedIncome(
            id=f"ei_{uuid.uuid4().hex[:10]}",
            title=title.strip(),
            amount=int(amount_paise),
            expected_date=expected_date,
            received=False,
        )
    )
    return refresh_app_state(repo)


def mark_expected_income_received_flow(
    repo: FinanceRepository, income_id: str, received: bool = True
) -> AppState:
    repo.mark_expected_income_received(income_id, received=received)
    return refresh_app_state(repo)


def add_wage_claim_flow(
    repo: FinanceRepository,
    employer_name: str,
    rate_per_day_paise: int,
    days_worked: List[str],
    advance_paise: int = 0,
    promised_date: Optional[str] = None,
    today_str: Optional[str] = None,
) -> AppState:
    if not employer_name.strip() or rate_per_day_paise <= 0 or not days_worked:
        raise ValueError("Employer name, daily rate, and at least one work day are required.")
    from community_finance.core.models import DatedAmount

    ref_today = today_str or get_today_str()
    advances = (
        [DatedAmount(date=ref_today, amount=int(advance_paise))]
        if advance_paise > 0
        else []
    )
    claim = WageClaim(
        id=f"wc_{uuid.uuid4().hex[:10]}",
        employer_name=employer_name.strip(),
        rate_per_day=int(rate_per_day_paise),
        days_worked=sorted(set(days_worked)),
        advances=advances,
        payments=[],
        promised_date=promised_date or None,
        status="open",
    )
    repo.create_wage_claim(claim)
    return refresh_app_state(repo)


def add_obligation_flow(
    repo: FinanceRepository,
    title: str,
    amount_paise: int,
    due_date: str,
    recurrence: str = "once",
    is_essential: bool = True,
) -> AppState:
    if not title.strip() or amount_paise <= 0:
        raise ValueError("Bill title and positive amount are required.")
    repo.create_obligation(
        Obligation(
            id=f"ob_{uuid.uuid4().hex[:10]}",
            title=title.strip(),
            amount=int(amount_paise),
            due_date=due_date,
            recurrence=recurrence,  # type: ignore[arg-type]
            is_essential=is_essential,
            paid=False,
        )
    )
    return refresh_app_state(repo)


def update_settings_flow(repo: FinanceRepository, **fields: Any) -> AppState:
    repo.update_settings(**fields)
    return refresh_app_state(repo)


def import_backup_flow(
    repo: FinanceRepository, json_text: str, mark_backup_restored: bool = True
) -> AppState:
    repo.import_backup_json(json_text, mark_backup_restored=mark_backup_restored)
    return refresh_app_state(repo)


def reset_all_data_flow(repo: FinanceRepository) -> AppState:
    repo.delete_all_data()
    st.session_state["onboarding_step"] = 1
    st.session_state["active_page"] = "home"
    return refresh_app_state(repo)


# ------------------------------------------------------------------
# Stage 4: Wage Claim & Help Group Flows
# ------------------------------------------------------------------


def add_wage_entry_flow(
    repo: FinanceRepository,
    claim_id: str,
    entry_type: str,
    amount_paise: int,
    entry_date: str,
) -> AppState:
    """Record an advance or payment received on a wage claim."""
    if entry_type not in ("advance", "payment"):
        raise ValueError("Invalid wage entry type.")
    if isinstance(amount_paise, bool) or amount_paise <= 0:
        raise ValueError("Amount must be greater than zero.")
    from community_finance.core.models import DatedAmount

    repo.add_wage_claim_entry(
        claim_id,
        entry_type,  # type: ignore[arg-type]
        DatedAmount(date=entry_date, amount=int(amount_paise)),
    )
    return refresh_app_state(repo)


def settle_wage_claim_flow(repo: FinanceRepository, claim: WageClaim) -> AppState:
    claim.status = "settled"
    repo.update_wage_claim(claim)
    return refresh_app_state(repo)


def set_help_group_name_flow(repo: FinanceRepository, name: str) -> AppState:
    cleaned = (name or "").strip()
    if not cleaned:
        raise ValueError("Group name cannot be empty.")
    repo.set_help_group_name(cleaned)
    repo.append_help_log("group_renamed", {"name": cleaned})
    return refresh_app_state(repo)


def add_help_group_member_flow(
    repo: FinanceRepository,
    state: AppState,
    name: str,
    upi_id: str = "",
) -> AppState:
    from community_finance.core.models import HelpGroupMember
    from community_finance.core.reports import validate_upi_id

    cleaned_name = (name or "").strip()
    if not cleaned_name:
        raise ValueError("Member name is required.")
    if len(state.help_group.members) >= 8:
        raise ValueError("Help Group supports up to 8 trusted members.")

    cleaned_upi: Optional[str] = None
    if (upi_id or "").strip():
        ok, res = validate_upi_id(upi_id)
        if not ok:
            raise ValueError(res)
        cleaned_upi = res

    member = HelpGroupMember(
        id=f"hg_{uuid.uuid4().hex[:8]}",
        name=cleaned_name,
        upi_id=cleaned_upi,
    )
    repo.upsert_help_group_member(member)
    repo.append_help_log(
        "member_added",
        {"id": member.id, "name": member.name, "has_upi": bool(member.upi_id)},
    )
    return refresh_app_state(repo)


def post_help_request_flow(
    repo: FinanceRepository,
    state: AppState,
    requester_id: str,
    purpose: str,
    amount_paise: int,
) -> AppState:
    from community_finance.core.models import HelpRequest

    cleaned_purpose = (purpose or "").strip()
    if not cleaned_purpose:
        raise ValueError("Purpose is required for a support request.")
    if isinstance(amount_paise, bool) or amount_paise <= 0:
        raise ValueError("Requested amount must be greater than zero.")

    member = next((m for m in state.help_group.members if m.id == requester_id), None)
    requester_name = member.name if member else "Me"
    req_id = f"req_{uuid.uuid4().hex[:8]}"
    req = HelpRequest(
        id=req_id,
        requester_id=member.id if member else requester_id,
        requester_name=requester_name,
        purpose=cleaned_purpose,
        amount=int(amount_paise),
        created_at=datetime.now(timezone.utc).isoformat(),
        status="open",
    )
    repo.create_help_request(req)
    repo.append_help_log(
        "request_posted",
        {"id": req.id, "requester": req.requester_name, "amount": req.amount, "purpose": req.purpose},
    )
    return refresh_app_state(repo)


def add_help_pledge_flow(
    repo: FinanceRepository,
    state: AppState,
    request_id: str,
    pledger_id: str,
    kind: str,
    amount_paise: int,
    repay_date: Optional[str] = None,
) -> AppState:
    from community_finance.core.models import HelpPledge

    if kind not in ("gift", "zero_loan"):
        raise ValueError("Pledge kind must be gift or zero_loan.")
    if isinstance(amount_paise, bool) or amount_paise <= 0:
        raise ValueError("Pledge amount must be greater than zero.")

    pledger = next((m for m in state.help_group.members if m.id == pledger_id), None)
    pledger_name = pledger.name if pledger else "Member"
    pledge = HelpPledge(
        id=f"pl_{uuid.uuid4().hex[:8]}",
        request_id=request_id,
        pledger_id=pledger.id if pledger else pledger_id,
        pledger_name=pledger_name,
        kind=kind,  # type: ignore[arg-type]
        amount=int(amount_paise),
        status="unconfirmed",
        created_at=datetime.now(timezone.utc).isoformat(),
        repay_date=(repay_date or None) if kind == "zero_loan" else None,
    )
    repo.create_help_pledge(pledge)
    repo.append_help_log(
        "pledge_added",
        {
            "id": pledge.id,
            "request_id": pledge.request_id,
            "pledger": pledge.pledger_name,
            "kind": pledge.kind,
            "amount": pledge.amount,
            "status": pledge.status,
        },
    )
    return refresh_app_state(repo)


def update_help_pledge_status_flow(
    repo: FinanceRepository,
    state: AppState,
    pledge_id: str,
    new_status: str,
) -> AppState:
    if new_status not in ("unconfirmed", "confirmed", "received"):
        raise ValueError("Invalid pledge status.")
    pledge = next((p for p in state.help_group.pledges if p.id == pledge_id), None)
    if pledge is None:
        raise ValueError("Pledge not found.")
    pledge.status = new_status  # type: ignore[assignment]
    repo.update_help_pledge(pledge)
    repo.append_help_log(
        "pledge_status_updated",
        {"id": pledge.id, "status": new_status, "amount": pledge.amount},
    )
    return refresh_app_state(repo)


def close_help_request_flow(repo: FinanceRepository, request_id: str) -> AppState:
    req = repo.get_help_request(request_id)
    if req is None:
        raise ValueError("Support request not found.")
    req.status = "closed"
    repo.update_help_request(req)
    repo.append_help_log("request_closed", {"id": req.id})
    return refresh_app_state(repo)
