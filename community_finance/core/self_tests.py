"""Shared 14-check self-test suite used by both CLI tests and Settings -> Self-Tests UI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

from .calculations import (
    LenderCheckInput,
    build_dedupe_key,
    compute_bad_day_cover_days,
    compute_balances,
    compute_cash_count_difference,
    compute_cover_snapshot,
    compute_good_day_set_aside,
    compute_lender_check,
    compute_safe_to_spend_today,
    compute_wage_claim_owed,
    find_duplicate_transaction,
    get_cover_status,
)
from .demo_data import build_demo_worker_state
from .hash_chain import append_help_log_entry, verify_help_log_chain
from .models import DatedAmount, Obligation, Transaction, WageClaim, create_empty_state
from .voice_parser import (
    detect_voice_yes_no,
    extract_amount_from_speech,
    parse_entry_locally,
    parse_wage_locally,
)


@dataclass
class SelfTestResult:
    id: str
    name: str
    passed: bool
    detail: str


def run_all_self_tests() -> List[SelfTestResult]:
    """Execute all 14 core verification checks and return structured results."""
    results: List[SelfTestResult] = []
    ref_date = "2026-06-15"

    # 1. Cover with zero income
    cover = compute_bad_day_cover_days(130000, 26000, [], ref_date)
    results.append(
        SelfTestResult(
            id="cover_zero_income",
            name="Cover with zero income (₹1,300 / ₹260 = 5 days)",
            passed=cover == 5,
            detail=f"Expected 5 days, got {cover} days",
        )
    )

    # 2. Cover with a dated bill
    obligations = [
        Obligation(
            id="ob_elec",
            title="Electricity",
            amount=30000,
            due_date="2026-06-20",
            recurrence="once",
            is_essential=True,
            paid=False,
        )
    ]
    cover_bill = compute_bad_day_cover_days(174000, 26000, obligations, ref_date)
    results.append(
        SelfTestResult(
            id="cover_dated_bill",
            name="Cover with dated bill (₹1,740, ₹260/day, ₹300 due in 5d = 5 days)",
            passed=cover_bill == 5,
            detail=f"Expected 5 days, got {cover_bill} days",
        )
    )

    # 3. Safe-to-spend with negative surplus
    safe_res = compute_safe_to_spend_today(174000, 26000, [], ref_date, 3)
    results.append(
        SelfTestResult(
            id="safe_spend_negative_surplus",
            name="Safe-to-spend flags essentials only when surplus < 0",
            passed=safe_res.essentials_only is True and safe_res.surplus < 0,
            detail=f"essentialsOnly={safe_res.essentials_only}, surplus=₹{round(safe_res.surplus / 100)}",
        )
    )

    # 4. Never green on first estimate
    status_first = get_cover_status(15, 7, True)
    status_after = get_cover_status(15, 7, False)
    results.append(
        SelfTestResult(
            id="never_green_first_estimate",
            name="Never green on first estimate (capped to amber Careful)",
            passed=status_first != "okay" and status_first == "careful" and status_after == "okay",
            detail=f"firstEstimate={status_first}, established={status_after}",
        )
    )

    # 5. Good-Day Set-Aside rule
    sug = compute_good_day_set_aside(90000, 50000, 4, 7, 0)
    no_sug = compute_good_day_set_aside(90000, 50000, 8, 7, 0)
    results.append(
        SelfTestResult(
            id="set_aside_rule",
            name="Good-Day Set-Aside (₹900 vs ₹500 median -> ₹200 suggestion)",
            passed=sug is not None and sug.suggested_amount == 20000 and no_sug is None,
            detail=f"suggested=₹{sug.suggested_amount / 100 if sug else 0}, atTarget={'none' if no_sug is None else 'unexpected'}",
        )
    )

    # 6. Evening Cash Count difference and adjustment
    # Note: Uses local timestamp (without 'Z') to avoid UTC+05:30 midnight rollover bug.
    cc_state = create_empty_state()
    cc_state.accounts[0].opening_balance = 100000  # ₹1,000 expected cash
    counted = 82000  # ₹820 counted
    diff = compute_cash_count_difference(100000, counted)
    adj_tx = Transaction(
        id="tx_adj",
        occurred_at=f"{ref_date}T19:00:00",
        type="adjustment",
        amount=diff.adjustment_amount,
        account_id="acc_cash",
        category_id="other",
        is_essential=False,
        note="Cash count",
        entry_method="cashcount",
        dedupe_key="adj",
    )
    after_bal = compute_balances(cc_state.accounts, [adj_tx], ref_date)
    results.append(
        SelfTestResult(
            id="cash_count_adjustment",
            name="Cash count difference (+₹180) and adjustment brings cash to ₹820",
            passed=(
                diff.difference == 18000
                and diff.direction == "unaccounted"
                and after_bal.cash == counted
            ),
            detail=f"diff=₹{diff.difference / 100}, postCash=₹{after_bal.cash / 100}",
        )
    )

    # 7. Duplicate guard
    base_tx = Transaction(
        id="tx_1",
        occurred_at="2026-06-15T10:00:00.000Z",
        type="expense",
        amount=12000,
        account_id="acc_cash",
        category_id="food",
        is_essential=True,
        note="Tea and lunch",
        entry_method="tap",
        dedupe_key=build_dedupe_key("expense", "acc_cash", 12000, "Tea and lunch"),
    )
    dup_2m = find_duplicate_transaction(
        [base_tx], "expense", "acc_cash", 12000, "tea and lunch", "2026-06-15T10:01:30.000Z"
    )
    dup_10m = find_duplicate_transaction(
        [base_tx], "expense", "acc_upi", 12000, "Tea and lunch", "2026-06-15T10:08:00.000Z"
    )
    not_dup_15m = find_duplicate_transaction(
        [base_tx], "expense", "acc_cash", 12000, "Tea and lunch", "2026-06-15T10:15:00.000Z"
    )
    results.append(
        SelfTestResult(
            id="duplicate_guard",
            name="Duplicate guard (2 min exact, 10 min amount+note, clear after 15 min)",
            passed=dup_2m is not None and dup_10m is not None and not_dup_15m is None,
            detail=f"2m={dup_2m is not None}, 10m={dup_10m is not None}, 15m={not_dup_15m is None}",
        )
    )

    # 8. Wages owed arithmetic
    claim = WageClaim(
        id="wc_1",
        employer_name="Contractor",
        rate_per_day=60000,
        days_worked=[
            "2026-06-01",
            "2026-06-02",
            "2026-06-03",
            "2026-06-04",
            "2026-06-05",
            "2026-06-06",
        ],
        advances=[DatedAmount(date="2026-06-03", amount=100000)],
        payments=[],
        status="open",
    )
    wage_res = compute_wage_claim_owed(claim)
    overpaid_claim = WageClaim(
        id=claim.id,
        employer_name=claim.employer_name,
        rate_per_day=claim.rate_per_day,
        days_worked=claim.days_worked,
        advances=claim.advances,
        payments=[DatedAmount(date="2026-06-07", amount=500000)],
        status="open",
    )
    overpaid_res = compute_wage_claim_owed(overpaid_claim)
    results.append(
        SelfTestResult(
            id="wages_owed_arithmetic",
            name="Wages owed (6d × ₹600 − ₹1,000 = ₹2,600; never below 0)",
            passed=wage_res.owed == 260000 and overpaid_res.owed == 0,
            detail=f"owed=₹{wage_res.owed / 100}, floor=₹{overpaid_res.owed / 100}",
        )
    )

    # 9. Lender IRR (₹1,100 on ₹1,000 after 30 days ≈ 10%/mo, ≈ 214%/yr compounded)
    lender_state = create_empty_state()
    lender_state.accounts[0].opening_balance = 200000
    lender_res = compute_lender_check(
        LenderCheckInput(
            mode="lump_sum",
            principal_paise=100000,
            upfront_deduction_paise=0,
            repay_paise=110000,
            lump_duration_count=30,
            lump_duration_unit="day",
        ),
        lender_state,
        ref_date,
    )
    monthly_ok = abs(lender_res.monthly_rate_pct - 10.0) < 0.2
    yearly_ok = 210.0 <= lender_res.yearly_rate_pct <= 220.0
    results.append(
        SelfTestResult(
            id="lender_irr_compounded",
            name="Lender IRR (₹1,100 on ₹1,000 in 30d ≈ 10%/mo, ~214%/yr)",
            passed=lender_res.valid and monthly_ok and yearly_ok and lender_res.is_very_high,
            detail=f"monthly={lender_res.monthly_rate_pct:.1f}%, yearly={lender_res.yearly_rate_pct:.1f}%, veryHigh={lender_res.is_very_high}",
        )
    )

    # 10. Help Group SHA-256 hash chain verification
    hg_log = append_help_log_entry([], "CREATE_REQUEST", {"amount": 50000}, "2026-06-15T09:00:00.000Z")
    hg_log = append_help_log_entry(hg_log, "ADD_PLEDGE", {"amount": 25000}, "2026-06-15T10:00:00.000Z")
    clean_check = verify_help_log_chain(hg_log)
    tampered_log = [*hg_log]
    tampered_log[0] = type(hg_log[0])(
        seq=hg_log[0].seq,
        timestamp=hg_log[0].timestamp,
        action=hg_log[0].action,
        payload='{"amount":99999}',
        prev_hash=hg_log[0].prev_hash,
        hash=hg_log[0].hash,
    )
    tamper_check = verify_help_log_chain(tampered_log)
    results.append(
        SelfTestResult(
            id="help_group_hash_chain",
            name="Help Group SHA-256 append-only log verification catches tampering",
            passed=(
                clean_check["valid"] is True
                and tamper_check["valid"] is False
                and tamper_check["broken_at_seq"] == 1
            ),
            detail=f"clean={clean_check['valid']}, tamperedCaught={not tamper_check['valid']}",
        )
    )

    # 11. First estimate snapshot check
    snap_state = create_empty_state(starting_daily_essential=25000)
    snap_state.accounts[0].opening_balance = 250000
    snap = compute_cover_snapshot(snap_state, ref_date)
    results.append(
        SelfTestResult(
            id="snapshot_first_estimate",
            name="Snapshot uses startingDailyEssential & blocks green under 7 days",
            passed=snap.is_first_estimate is True and snap.cover_days == 10 and snap.status == "careful",
            detail=f"cover={snap.cover_days}d, status={snap.status}, firstEstimate={snap.is_first_estimate}",
        )
    )

    # 12. Demo worker calibration
    demo = build_demo_worker_state("en", "normal", ref_date)
    demo_snap = compute_cover_snapshot(demo, ref_date)
    claim_owed = compute_wage_claim_owed(demo.wage_claims[0]).owed
    results.append(
        SelfTestResult(
            id="demo_worker_calibration",
            name="Demo worker ends at ₹640 cash, ₹1,100 UPI, 5d amber cover, ₹2,600 owed",
            passed=(
                demo_snap.balances.cash == 64000
                and demo_snap.balances.upi == 110000
                and demo_snap.daily_essential == 26000
                and demo_snap.cover_days == 5
                and demo_snap.status == "careful"
                and claim_owed == 260000
            ),
            detail=(
                f"cash=₹{demo_snap.balances.cash / 100}, upi=₹{demo_snap.balances.upi / 100}, "
                f"E=₹{demo_snap.daily_essential / 100}, cover={demo_snap.cover_days}d ({demo_snap.status}), "
                f"owed=₹{claim_owed / 100}"
            ),
        )
    )

    # 13. Voice parser: multilingual spoken numbers & yes/no confirmation
    n1 = extract_amount_from_speech("spent five hundred on food")
    n2 = extract_amount_from_speech("ಊಟಕ್ಕೆ ಐನೂರು ರೂಪಾಯಿ ಖರ್ಚು")
    n3 = extract_amount_from_speech("पाँच सौ रुपये खाने पर")
    n4 = extract_amount_from_speech("paanch sau khana cash")
    n5 = extract_amount_from_speech("earned do hazaar upi")
    n6 = extract_amount_from_speech("dedh sau auto")
    parsed_entry = parse_entry_locally("paanch sau khana cash")
    yes_no_ok = (
        detect_voice_yes_no("haudu") == "yes"
        and detect_voice_yes_no("illa") == "no"
        and detect_voice_yes_no("haan") == "yes"
        and detect_voice_yes_no("nahin") == "no"
    )
    results.append(
        SelfTestResult(
            id="voice_parser_multilingual",
            name="Voice parser handles EN/KN/HI/Hinglish numbers (500, 2000, 150) & yes/no",
            passed=(
                n1 == 500
                and n2 == 500
                and n3 == 500
                and n4 == 500
                and n5 == 2000
                and n6 == 150
                and parsed_entry.amount == 500
                and parsed_entry.category == "food"
                and parsed_entry.pot == "cash"
                and yes_no_ok
            ),
            detail=f"en={n1}, kn={n2}, hi={n3}, hinglish={n4}/{n5}/{n6}, yesNo={yes_no_ok}",
        )
    )

    # 14. Voice wage record extraction
    wage = parse_wage_locally("Ramesh 5 days 600 per day 500 advance")
    results.append(
        SelfTestResult(
            id="voice_wage_extraction",
            name="Voice wage fill extracts employer, days, rate, and advance",
            passed=(
                wage.employer_name == "Ramesh"
                and wage.days_worked == 5
                and wage.rate_per_day == 600
                and wage.advance_taken == 500
            ),
            detail=f"employer={wage.employer_name}, days={wage.days_worked}, rate={wage.rate_per_day}, adv={wage.advance_taken}",
        )
    )

    return results
