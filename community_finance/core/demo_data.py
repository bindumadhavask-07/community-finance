"""Demo datasets for Daily-Wage Worker, Household, and Student modes.

All sample datasets are flagged via settings.demo_tag so the UI labels them DEMO DATA.
Timestamps use local ISO dates (without UTC 'Z' midnight shift) so date-bucket
calibration remains exact in IST and every other timezone.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional

from .calculations import add_days, build_dedupe_key, compute_balances, js_round, to_date_str
from .hash_chain import append_help_log_entry
from .models import (
    Account,
    AppState,
    CashCount,
    ConsentEntry,
    Contribution,
    DatedAmount,
    DayLog,
    ExpectedIncome,
    ExpenseSplit,
    HelpGroupMember,
    HelpGroupState,
    HelpPledge,
    HelpRequest,
    Household,
    HouseholdMember,
    Language,
    Obligation,
    ReserveMove,
    TextSize,
    Transaction,
    WageClaim,
    create_empty_state,
)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat()


def build_demo_worker_state(
    language: Language = "en",
    text_size: TextSize = "normal",
    reference_date: Optional[str] = None,
) -> AppState:
    """Build calibrated 28-day worker demo: ₹640 cash, ₹1,100 UPI, 5d amber cover, ₹2,600 owed."""
    ref_date = reference_date or to_date_str(date.today())
    state = create_empty_state(
        mode="worker",
        language=language,
        text_size=text_size,
        cover_target_days=7,
        reserve_target_days=3,
        starting_daily_essential=26000,  # ₹260
        lean_months=[6, 7, 8],
        include_promised_wages_in_cover=False,
        onboarding_completed=True,
        demo_tag="worker",
        consent_log=[
            ConsentEntry(
                timestamp=_now_iso(),
                action="Demo worker data loaded (local SQLite only)",
            )
        ],
    )

    income_pattern_rs = [
        600, 0, 650, 700, 500, 800, 0,
        600, 650, 750, 0, 600, 900, 550,
        600, 650, 0, 700, 600, 800, 500,
        600, 650, 500, 700, 600, 550, 850,
    ]
    essential_pattern_rs = [
        260, 240, 280, 260, 250, 270, 220,
        260, 260, 290, 240, 260, 280, 250,
        260, 250, 240, 260, 270, 260, 250,
        260, 280, 240, 260, 270, 260, 260,
    ]

    transactions: List[Transaction] = []
    tx_counter = 1

    for i in range(28):
        day_offset = -(27 - i)
        d_str = add_days(ref_date, day_offset)
        inc_rs = income_pattern_rs[i]
        ess_rs = essential_pattern_rs[i]

        if inc_rs == 0:
            state.day_logs.append(DayLog(date=d_str, status="no_work"))
        else:
            state.day_logs.append(DayLog(date=d_str, status="worked"))
            acc_id = "acc_upi" if i % 3 == 0 else "acc_cash"
            transactions.append(
                Transaction(
                    id=f"demo_w_tx_{tx_counter}",
                    occurred_at=f"{d_str}T17:30:00",
                    type="income",
                    amount=inc_rs * 100,
                    account_id=acc_id,
                    category_id="wage",
                    source_id="src_wage",
                    is_essential=False,
                    note="Site work",
                    entry_method="tap",
                    dedupe_key=build_dedupe_key("income", acc_id, inc_rs * 100, "Site work"),
                )
            )
            tx_counter += 1

        food_rs = js_round(ess_rs * 0.65)
        travel_rs = ess_rs - food_rs
        food_acc = "acc_upi" if i % 4 == 0 else "acc_cash"

        transactions.append(
            Transaction(
                id=f"demo_w_tx_{tx_counter}",
                occurred_at=f"{d_str}T13:15:00",
                type="expense",
                amount=food_rs * 100,
                account_id=food_acc,
                category_id="food",
                is_essential=True,
                note="Meals and tea",
                entry_method="tap",
                dedupe_key=build_dedupe_key("expense", food_acc, food_rs * 100, "Meals and tea"),
            )
        )
        tx_counter += 1

        transactions.append(
            Transaction(
                id=f"demo_w_tx_{tx_counter}",
                occurred_at=f"{d_str}T08:30:00",
                type="expense",
                amount=travel_rs * 100,
                account_id="acc_cash",
                category_id="travel",
                is_essential=True,
                note="Bus / auto",
                entry_method="tap",
                dedupe_key=build_dedupe_key("expense", "acc_cash", travel_rs * 100, "Bus / auto"),
            )
        )
        tx_counter += 1

        if i in (6, 13, 20):
            transactions.append(
                Transaction(
                    id=f"demo_w_tx_{tx_counter}",
                    occurred_at=f"{d_str}T19:00:00",
                    type="expense",
                    amount=150000,
                    account_id="acc_upi",
                    category_id="family",
                    is_essential=False,
                    note="Sent to family",
                    entry_method="tap",
                    dedupe_key=build_dedupe_key("expense", "acc_upi", 150000, "Sent to family"),
                )
            )
            tx_counter += 1

        if i in (10, 22):
            transactions.append(
                Transaction(
                    id=f"demo_w_tx_{tx_counter}",
                    occurred_at=f"{d_str}T18:10:00",
                    type="expense",
                    amount=80000,
                    account_id="acc_cash",
                    category_id="other",
                    is_essential=False,
                    note="Tools & clothes",
                    entry_method="tap",
                    dedupe_key=build_dedupe_key("expense", "acc_cash", 80000, "Tools & clothes"),
                )
            )
            tx_counter += 1

    state.transactions = transactions

    # Calibrate opening balances so ending Cash = ₹640 and UPI = ₹1,100 (Total A = ₹1,740)
    raw_bal = compute_balances(state.accounts, state.transactions, ref_date)
    state.accounts[0].opening_balance = 64000 - raw_bal.cash
    state.accounts[1].opening_balance = 110000 - raw_bal.upi

    state.obligations = [
        Obligation(
            id="demo_ob_elec",
            title="Electricity bill",
            amount=30000,  # ₹300 due in 5 days
            due_date=add_days(ref_date, 5),
            recurrence="once",
            is_essential=True,
            paid=False,
        ),
        Obligation(
            id="demo_ob_room",
            title="Room rent",
            amount=220000,  # ₹2,200 due in 14 days
            due_date=add_days(ref_date, 14),
            recurrence="monthly",
            is_essential=True,
            paid=False,
        ),
    ]

    state.reserve_moves = [
        ReserveMove(
            id="demo_res_1",
            date=add_days(ref_date, -4),
            amount=15000,
            note="Good day set-aside",
        )
    ]

    state.cash_counts = [
        CashCount(
            id="demo_cc_1",
            date=add_days(ref_date, -2),
            counted=48000,
            expected=51000,
            difference=3000,
            tag="spent",
        )
    ]

    state.wage_claims = [
        WageClaim(
            id="demo_wc_1",
            employer_name="Ramesh Contractor (Site B)",
            rate_per_day=60000,  # ₹600/day
            days_worked=[
                add_days(ref_date, -9),
                add_days(ref_date, -8),
                add_days(ref_date, -7),
                add_days(ref_date, -6),
                add_days(ref_date, -4),
                add_days(ref_date, -3),
            ],
            advances=[DatedAmount(date=add_days(ref_date, -6), amount=100000)],
            payments=[],
            promised_date=add_days(ref_date, -1),
            status="open",
        )
    ]

    hg_log = append_help_log_entry(
        [],
        "GROUP_CREATED",
        {"name": "Site B Friends (DEMO)", "members": 4},
        f"{add_days(ref_date, -5)}T09:00:00.000Z",
    )
    hg_log = append_help_log_entry(
        hg_log,
        "REQUEST_POSTED",
        {"requestId": "demo_req_1", "purpose": "Clinic medicine", "amount": 80000},
        f"{add_days(ref_date, -1)}T10:30:00.000Z",
    )
    hg_log = append_help_log_entry(
        hg_log,
        "PLEDGE_ADDED",
        {"pledgeId": "demo_pl_1", "pledger": "Suresh", "kind": "zero_loan", "amount": 50000},
        f"{add_days(ref_date, -1)}T12:00:00.000Z",
    )

    state.help_group = HelpGroupState(
        name="Site B Friends (DEMO)",
        members=[
            HelpGroupMember(id="hg_me", name="Me", upi_id="worker.demo@upi"),
            HelpGroupMember(id="hg_2", name="Suresh", upi_id="suresh.demo@upi"),
            HelpGroupMember(id="hg_3", name="Kavitha", upi_id="kavitha.demo@upi"),
            HelpGroupMember(id="hg_4", name="Imran", upi_id="imran.demo@upi"),
        ],
        requests=[
            HelpRequest(
                id="demo_req_1",
                requester_id="hg_me",
                requester_name="Me",
                purpose="Clinic medicine",
                amount=80000,
                created_at=f"{add_days(ref_date, -1)}T10:30:00.000Z",
                status="open",
            )
        ],
        pledges=[
            HelpPledge(
                id="demo_pl_1",
                request_id="demo_req_1",
                pledger_id="hg_2",
                pledger_name="Suresh",
                kind="zero_loan",
                amount=50000,
                repay_date=add_days(ref_date, 14),
                status="confirmed",
                created_at=f"{add_days(ref_date, -1)}T12:00:00.000Z",
            ),
            HelpPledge(
                id="demo_pl_2",
                request_id="demo_req_1",
                pledger_id="hg_3",
                pledger_name="Kavitha",
                kind="gift",
                amount=30000,
                status="unconfirmed",
                created_at=f"{ref_date}T08:00:00",
            ),
        ],
        log=hg_log,
    )

    return state


def build_demo_household_state(
    language: Language = "en",
    text_size: TextSize = "normal",
    reference_date: Optional[str] = None,
) -> AppState:
    """Build 14-day family household demo with shared splits, contributions, and budgets."""
    ref_date = reference_date or to_date_str(date.today())
    state = create_empty_state(
        mode="household",
        language=language,
        text_size=text_size,
        cover_target_days=14,
        reserve_target_days=5,
        starting_daily_essential=65000,
        lean_months=[],
        include_promised_wages_in_cover=False,
        onboarding_completed=True,
        demo_tag="household",
        consent_log=[
            ConsentEntry(
                timestamp=_now_iso(),
                action="Demo household data loaded (local SQLite only)",
            )
        ],
    )

    state.accounts = [
        Account(id="acc_cash", type="cash", name="Home Cash", opening_balance=350000, member_id="mem_me"),
        Account(id="acc_upi", type="upi", name="Family UPI", opening_balance=980000, member_id="mem_me"),
        Account(id="acc_bank", type="bank", name="Bank Savings", opening_balance=450000, member_id="mem_2"),
    ]

    state.household = Household(
        members=[
            HouseholdMember(id="mem_me", name="Me (Asha)", role="earner", upi_id="asha.demo@upi"),
            HouseholdMember(id="mem_2", name="Ravi", role="earner", upi_id="ravi.demo@upi"),
            HouseholdMember(id="mem_3", name="Amma", role="member", upi_id="amma.demo@upi"),
        ],
        category_budgets={
            "groceries": 750000,
            "utilities": 280000,
            "school": 350000,
            "medical": 200000,
            "transport": 250000,
            "other": 200000,
        },
    )

    txs: List[Transaction] = []
    c = 1
    txs.append(
        Transaction(
            id=f"hh_tx_{c}",
            occurred_at=f"{add_days(ref_date, -12)}T09:00:00",
            type="income",
            amount=1600000,
            account_id="acc_upi",
            category_id="salary",
            source_id="src_family",
            is_essential=False,
            note="Monthly salary",
            entry_method="tap",
            dedupe_key="hh_sal_1",
            paid_by_member_id="mem_me",
        )
    )
    c += 1
    txs.append(
        Transaction(
            id=f"hh_tx_{c}",
            occurred_at=f"{add_days(ref_date, -10)}T09:00:00",
            type="income",
            amount=1200000,
            account_id="acc_bank",
            category_id="salary",
            source_id="src_family",
            is_essential=False,
            note="Ravi salary share",
            entry_method="tap",
            dedupe_key="hh_sal_2",
            paid_by_member_id="mem_2",
        )
    )
    c += 1

    for i in range(13, -1, -1):
        d_str = add_days(ref_date, -i)
        txs.append(
            Transaction(
                id=f"hh_tx_{c}",
                occurred_at=f"{d_str}T10:30:00",
                type="expense",
                amount=(450 if i % 2 == 0 else 400) * 100,
                account_id="acc_cash",
                category_id="groceries",
                is_essential=True,
                note="Vegetables, milk & ration",
                entry_method="tap",
                dedupe_key=f"hh_g_{i}",
                paid_by_member_id="mem_me",
            )
        )
        c += 1
        txs.append(
            Transaction(
                id=f"hh_tx_{c}",
                occurred_at=f"{d_str}T17:00:00",
                type="expense",
                amount=20000,
                account_id="acc_upi",
                category_id="transport",
                is_essential=True,
                note="Commute",
                entry_method="tap",
                dedupe_key=f"hh_t_{i}",
                paid_by_member_id="mem_2",
            )
        )
        c += 1
        state.day_logs.append(DayLog(date=d_str, status="worked"))

    shared_tx_id = f"hh_tx_{c}"
    txs.append(
        Transaction(
            id=shared_tx_id,
            occurred_at=f"{add_days(ref_date, -2)}T16:00:00",
            type="expense",
            amount=240000,
            account_id="acc_upi",
            category_id="groceries",
            is_essential=True,
            note="Monthly rice & oil",
            entry_method="tap",
            dedupe_key="hh_shared_1",
            paid_by_member_id="mem_me",
        )
    )

    state.transactions = txs
    state.expense_splits = [
        ExpenseSplit(
            id="split_1",
            transaction_id=shared_tx_id,
            member_id="mem_2",
            paid_by_member_id="mem_me",
            share=120000,
            settled=False,
        )
    ]

    state.contributions = [
        Contribution(
            id="cont_1",
            member_id="mem_me",
            date=add_days(ref_date, -11),
            amount=900000,
            purpose="Rent & groceries",
        ),
        Contribution(
            id="cont_2",
            member_id="mem_2",
            date=add_days(ref_date, -9),
            amount=700000,
            purpose="School fees & utilities",
        ),
    ]

    state.obligations = [
        Obligation(
            id="hh_ob_1",
            title="Electricity & Water",
            amount=140000,
            due_date=add_days(ref_date, 3),
            recurrence="monthly",
            is_essential=True,
            paid=False,
        ),
        Obligation(
            id="hh_ob_2",
            title="School bus fee",
            amount=180000,
            due_date=add_days(ref_date, 6),
            recurrence="monthly",
            is_essential=True,
            paid=False,
        ),
        Obligation(
            id="hh_ob_3",
            title="House rent",
            amount=750000,
            due_date=add_days(ref_date, 18),
            recurrence="monthly",
            is_essential=True,
            paid=False,
        ),
    ]

    return state


def build_demo_student_state(
    language: Language = "en",
    text_size: TextSize = "normal",
    reference_date: Optional[str] = None,
) -> AppState:
    """Build 11-day student demo with mess/bus expenses and 30-day expected allowance/scholarship."""
    ref_date = reference_date or to_date_str(date.today())
    state = create_empty_state(
        mode="student",
        language=language,
        text_size=text_size,
        cover_target_days=10,
        reserve_target_days=3,
        starting_daily_essential=18000,
        lean_months=[],
        include_promised_wages_in_cover=False,
        onboarding_completed=True,
        demo_tag="student",
        consent_log=[
            ConsentEntry(
                timestamp=_now_iso(),
                action="Demo student data loaded (local SQLite only)",
            )
        ],
    )

    state.accounts = [
        Account(id="acc_cash", type="cash", name="Cash", opening_balance=120000),
        Account(id="acc_upi", type="upi", name="UPI", opening_balance=340000),
    ]

    state.household = Household(
        members=[HouseholdMember(id="mem_me", name="Me", role="student")],
        category_budgets={
            "food": 350000,
            "transport": 120000,
            "books": 150000,
            "fees": 300000,
            "phone": 40000,
            "other": 100000,
        },
    )

    txs: List[Transaction] = []
    c = 1
    txs.append(
        Transaction(
            id=f"st_tx_{c}",
            occurred_at=f"{add_days(ref_date, -11)}T10:00:00",
            type="income",
            amount=550000,
            account_id="acc_upi",
            category_id="stipend",
            source_id="src_stipend",
            is_essential=False,
            note="Monthly allowance",
            entry_method="tap",
            dedupe_key="st_inc_1",
        )
    )
    c += 1

    for i in range(10, -1, -1):
        d_str = add_days(ref_date, -i)
        txs.append(
            Transaction(
                id=f"st_tx_{c}",
                occurred_at=f"{d_str}T13:00:00",
                type="expense",
                amount=14000,
                account_id="acc_upi",
                category_id="food",
                is_essential=True,
                note="Mess & canteen",
                entry_method="tap",
                dedupe_key=f"st_f_{i}",
            )
        )
        c += 1
        txs.append(
            Transaction(
                id=f"st_tx_{c}",
                occurred_at=f"{d_str}T09:00:00",
                type="expense",
                amount=4000,
                account_id="acc_cash",
                category_id="transport",
                is_essential=True,
                note="Bus ticket",
                entry_method="tap",
                dedupe_key=f"st_t_{i}",
            )
        )
        c += 1
        state.day_logs.append(DayLog(date=d_str, status="worked"))

    state.transactions = txs
    state.obligations = [
        Obligation(
            id="st_ob_1",
            title="Exam registration fee",
            amount=150000,
            due_date=add_days(ref_date, 5),
            recurrence="once",
            is_essential=True,
            paid=False,
        ),
        Obligation(
            id="st_ob_2",
            title="Hostel mess bill",
            amount=220000,
            due_date=add_days(ref_date, 15),
            recurrence="monthly",
            is_essential=True,
            paid=False,
        ),
    ]

    state.expected_incomes = [
        ExpectedIncome(
            id="st_exp_1",
            title="Next month allowance",
            amount=550000,
            expected_date=add_days(ref_date, 12),
            received=False,
        ),
        ExpectedIncome(
            id="st_exp_2",
            title="Post-matric scholarship",
            amount=300000,
            expected_date=add_days(ref_date, 22),
            received=False,
        ),
    ]

    return state
