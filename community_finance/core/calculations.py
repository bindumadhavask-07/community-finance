"""Pure Python financial calculation engine for Community Finance.

Zero UI / Streamlit / database imports.
All monetary amounts are integer paise (100 paise = ₹1).
All formulas mirror src/core/calculations.ts accurately.
"""

from __future__ import annotations

import calendar
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional, Tuple, Union
from urllib.parse import quote

from .models import (
    Account,
    AppState,
    ExpenseSplit,
    HelpPledge,
    Obligation,
    Settings,
    Transaction,
    WageClaim,
)

PAISE_PER_RUPEE = 100

CoverStatus = Literal["low", "careful", "okay"]
LenderInputMode = Literal["per_100_month", "per_1000_period", "lump_sum"]


def js_round(value: float) -> int:
    """Round half towards +infinity, matching JavaScript Math.round()."""
    return math.floor(value + 0.5)


def to_date_str(dt: Union[date, datetime]) -> str:
    """Format a date or datetime as YYYY-MM-DD in local time."""
    if isinstance(dt, datetime):
        return dt.strftime("%Y-%m-%d")
    return dt.isoformat()


def _parse_iso_datetime(iso_str: str) -> datetime:
    """Parse an ISO-8601 string (supporting trailing 'Z' on Python 3.9+)."""
    normalized = iso_str.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    return datetime.fromisoformat(normalized)


def iso_to_date_str(iso_str: str) -> str:
    """Extract local YYYY-MM-DD from an ISO-8601 date or timestamp string."""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso_str):
        return iso_str
    try:
        dt = _parse_iso_datetime(iso_str)
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.date().isoformat()
    except ValueError:
        return iso_str[:10]


def parse_date_utc(date_str: str) -> date:
    """Parse a YYYY-MM-DD string into a calendar date."""
    parts = [int(p) for p in date_str.split("-")]
    return date(parts[0], parts[1] if len(parts) > 1 else 1, parts[2] if len(parts) > 2 else 1)


def add_days(date_str: str, delta_days: int) -> str:
    """Add delta_days to a YYYY-MM-DD date string."""
    return (parse_date_utc(date_str) + timedelta(days=delta_days)).isoformat()


def add_months(date_str: str, delta_months: int) -> str:
    """Add delta_months to a YYYY-MM-DD string, clamping to the month's last day."""
    dt = parse_date_utc(date_str)
    total_months = dt.year * 12 + (dt.month - 1) + delta_months
    target_year = total_months // 12
    target_month = (total_months % 12) + 1
    last_day = calendar.monthrange(target_year, target_month)[1]
    return date(target_year, target_month, min(dt.day, last_day)).isoformat()


def diff_days(from_date_str: str, to_date_str_val: str) -> int:
    """Return signed whole-day difference (to_date - from_date)."""
    a = parse_date_utc(from_date_str)
    b = parse_date_utc(to_date_str_val)
    return (b - a).days


def get_weekday_index(date_str: str) -> int:
    """Return weekday index matching JS Date.getUTCDay(): 0=Sun..6=Sat."""
    dt = parse_date_utc(date_str)
    return (dt.weekday() + 1) % 7


def get_month_number(date_str: str) -> int:
    """Return 1-based month number (1..12)."""
    return parse_date_utc(date_str).month


def percentile(values: List[int], p: float) -> int:
    """Linearly interpolated percentile matching JS calculations.ts."""
    if not values:
        return 0
    sorted_vals = sorted(values)
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = (len(sorted_vals) - 1) * p
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return sorted_vals[lo]
    weight = idx - lo
    return js_round(sorted_vals[lo] * (1.0 - weight) + sorted_vals[hi] * weight)


def median(values: List[int]) -> int:
    """Return median (50th percentile) of integer values."""
    return percentile(values, 0.5)


@dataclass
class BalanceSummary:
    by_account: Dict[str, int]
    cash: int
    upi: int
    bank: int
    total_a: int


def compute_balances(
    accounts: List[Account],
    transactions: List[Transaction],
    as_of_date: Optional[str] = None,
) -> BalanceSummary:
    """Compute per-account and pot balances (Cash, UPI, Bank, Total A) in paise."""
    by_account: Dict[str, int] = {acc.id: acc.opening_balance for acc in accounts}

    for tx in transactions:
        if as_of_date and iso_to_date_str(tx.occurred_at) > as_of_date:
            continue
        if tx.account_id not in by_account:
            by_account[tx.account_id] = 0
        if tx.type == "income":
            by_account[tx.account_id] += tx.amount
        elif tx.type == "expense":
            by_account[tx.account_id] -= tx.amount
        elif tx.type == "adjustment":
            by_account[tx.account_id] += tx.amount

    cash = 0
    upi = 0
    bank = 0
    for acc in accounts:
        bal = by_account.get(acc.id, 0)
        if acc.type == "cash":
            cash += bal
        elif acc.type == "upi":
            upi += bal
        else:
            bank += bal

    return BalanceSummary(
        by_account=by_account,
        cash=cash,
        upi=upi,
        bank=bank,
        total_a=cash + upi + bank,
    )


@dataclass
class DailyEssentialResult:
    daily_essential: int  # integer paise
    is_first_estimate: bool
    days_with_data: int
    window_values: List[int]


def compute_daily_essential_spend(
    transactions: List[Transaction],
    day_logs: List,
    starting_daily_essential: int,
    reference_date: str,
) -> DailyEssentialResult:
    """Compute daily essential spend E (starting estimate if <7 days, else 14-day median)."""
    active_dates = set()
    for tx in transactions:
        d = iso_to_date_str(tx.occurred_at)
        if d <= reference_date:
            active_dates.add(d)
    for log in day_logs:
        if log.date <= reference_date and log.status != "unknown":
            active_dates.add(log.date)

    days_with_data = len(active_dates)
    if days_with_data < 7:
        return DailyEssentialResult(
            daily_essential=max(0, js_round(starting_daily_essential)),
            is_first_estimate=True,
            days_with_data=days_with_data,
            window_values=[],
        )

    daily_totals: Dict[str, int] = {add_days(reference_date, -i): 0 for i in range(14)}
    for tx in transactions:
        if tx.type != "expense" or not tx.is_essential:
            continue
        d = iso_to_date_str(tx.occurred_at)
        if d in daily_totals:
            daily_totals[d] += tx.amount

    window_values = list(daily_totals.values())
    return DailyEssentialResult(
        daily_essential=median(window_values),
        is_first_estimate=False,
        days_with_data=days_with_data,
        window_values=window_values,
    )


@dataclass
class IncomeStats:
    median_i: int
    p25: int
    p75: int
    today_income: int


def compute_income_stats(transactions: List[Transaction], reference_date: str) -> IncomeStats:
    """Compute 28-day daily income median, 25th/75th percentiles, and today's income."""
    daily_totals: Dict[str, int] = {add_days(reference_date, -i): 0 for i in range(28)}
    today_income = 0

    for tx in transactions:
        if tx.type != "income":
            continue
        d = iso_to_date_str(tx.occurred_at)
        if d == reference_date:
            today_income += tx.amount
        if d in daily_totals:
            daily_totals[d] += tx.amount

    values = list(daily_totals.values())
    return IncomeStats(
        median_i=median(values),
        p25=percentile(values, 0.25),
        p75=percentile(values, 0.75),
        today_income=today_income,
    )


def compute_obligations_due_by_day(
    obligations: List[Obligation],
    reference_date: str,
    t_days: int,
) -> int:
    """D(t) = essential unpaid obligations due on or before referenceDate + t_days."""
    horizon_date = add_days(reference_date, t_days)
    total = 0

    for ob in obligations:
        if not ob.is_essential or ob.paid:
            continue
        if ob.due_date > horizon_date:
            continue

        if ob.recurrence == "once":
            total += ob.amount
        elif ob.recurrence == "weekly":
            curr = ob.due_date
            guard = 0
            while curr <= horizon_date and guard < 104:
                total += ob.amount
                curr = add_days(curr, 7)
                guard += 1
        elif ob.recurrence == "monthly":
            curr = ob.due_date
            guard = 0
            while curr <= horizon_date and guard < 24:
                total += ob.amount
                curr = add_months(curr, 1)
                guard += 1

    return total


def compute_bad_day_cover_days(
    available_paise: int,
    daily_essential_paise: int,
    obligations: List[Obligation],
    reference_date: str,
    max_days: int = 365,
) -> int:
    """Bad-Day Cover = largest whole t >= 0 such that A - t*E - D(t) >= 0."""
    d0 = compute_obligations_due_by_day(obligations, reference_date, 0)
    if available_paise - d0 < 0:
        return 0

    best = 0
    for t_val in range(max_days + 1):
        dt = compute_obligations_due_by_day(obligations, reference_date, t_val)
        if available_paise - t_val * daily_essential_paise - dt >= 0:
            best = t_val
        else:
            break
    return best


def get_effective_cover_target(settings: Settings, reference_date: str) -> Tuple[int, bool]:
    """Return (target_days, is_lean_month), adding +3 days during slow/lean months."""
    month = get_month_number(reference_date)
    is_lean_month = month in settings.lean_months
    target_days = settings.cover_target_days + (3 if is_lean_month else 0)
    return target_days, is_lean_month


def get_cover_status(
    cover_days: int,
    target_days: int,
    is_first_estimate: bool,
) -> CoverStatus:
    """Return 'low' (<3d), 'okay' (>=target and not first estimate), else 'careful'."""
    if cover_days < 3:
        return "low"
    if cover_days >= target_days and not is_first_estimate:
        return "okay"
    return "careful"


@dataclass
class SafeToSpendResult:
    surplus: int  # integer paise
    safe_today: int  # integer paise
    essentials_only: bool
    d7: int
    reserve_buffer: int


def compute_safe_to_spend_today(
    available_paise: int,
    daily_essential_paise: int,
    obligations: List[Obligation],
    reference_date: str,
    reserve_target_days: int = 3,
) -> SafeToSpendResult:
    """Compute today's safe-to-spend amount after reserving 7+reserveTargetDays of E and D(7)."""
    d7 = compute_obligations_due_by_day(obligations, reference_date, 7)
    reserve_buffer = (7 + reserve_target_days) * daily_essential_paise
    surplus = available_paise - d7 - reserve_buffer
    if surplus < 0:
        return SafeToSpendResult(
            surplus=surplus,
            safe_today=daily_essential_paise,
            essentials_only=True,
            d7=d7,
            reserve_buffer=reserve_buffer,
        )
    return SafeToSpendResult(
        surplus=surplus,
        safe_today=daily_essential_paise + (surplus // 7),
        essentials_only=False,
        d7=d7,
        reserve_buffer=reserve_buffer,
    )


@dataclass
class GoodDaySetAsideSuggestion:
    suggested_amount: int  # integer paise, rounded to ₹10 (1000 paise)
    today_income: int
    median_i: int


def compute_good_day_set_aside(
    today_income: int,
    median_i: int,
    cover_days: int,
    target_days: int,
    already_set_aside_today: int = 0,
) -> Optional[GoodDaySetAsideSuggestion]:
    """Suggest setting aside half of above-median income (rounded to ₹10) when below cover goal."""
    if median_i <= 0:
        return None
    if today_income <= 1.25 * median_i:
        return None
    if cover_days >= target_days:
        return None

    raw = 0.5 * (today_income - median_i)
    rounded_to_10rs = js_round(raw / 1000.0) * 1000
    remaining = rounded_to_10rs - already_set_aside_today
    if remaining < 1000:
        return None

    return GoodDaySetAsideSuggestion(
        suggested_amount=remaining,
        today_income=today_income,
        median_i=median_i,
    )


@dataclass
class CashCountDiffResult:
    difference: int  # expected - counted
    adjustment_amount: int  # counted - expected
    direction: Literal["unaccounted", "extra", "match"]


def compute_cash_count_difference(
    expected_cash_paise: int,
    counted_cash_paise: int,
) -> CashCountDiffResult:
    """Compute cash reconciliation variance and signed adjustment transaction amount."""
    difference = expected_cash_paise - counted_cash_paise
    adjustment_amount = counted_cash_paise - expected_cash_paise
    direction: Literal["unaccounted", "extra", "match"] = "match"
    if difference > 0:
        direction = "unaccounted"
    elif difference < 0:
        direction = "extra"
    return CashCountDiffResult(
        difference=difference,
        adjustment_amount=adjustment_amount,
        direction=direction,
    )


def normalize_note(note: str) -> str:
    """Trim, lowercase, and collapse internal whitespace."""
    return re.sub(r"\s+", " ", note.strip().lower())


def build_dedupe_key(
    tx_type: str,
    account_id: str,
    amount: int,
    note: str,
) -> str:
    """Build deterministic deduplication signature string."""
    return f"{tx_type}|{account_id}|{amount}|{normalize_note(note)}"


def _to_epoch_ms(iso_str: str) -> float:
    dt = _parse_iso_datetime(iso_str)
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.timestamp() * 1000.0


def find_duplicate_transaction(
    existing: List[Transaction],
    tx_type: str,
    account_id: str,
    amount: int,
    note: str,
    occurred_at: str,
) -> Optional[Transaction]:
    """Duplicate guard:
    - same type + account + amount + note within 2 minutes, OR
    - same amount + note within 10 minutes.
    """
    cand_time = _to_epoch_ms(occurred_at)
    cand_note = normalize_note(note)

    for tx in reversed(existing):
        tx_time = _to_epoch_ms(tx.occurred_at)
        diff_ms = abs(cand_time - tx_time)
        tx_note = normalize_note(tx.note)

        if not (tx.amount == amount and tx_note == cand_note):
            continue

        if (
            diff_ms <= 2 * 60 * 1000
            and tx.type == tx_type
            and tx.account_id == account_id
        ):
            return tx

        if diff_ms <= 10 * 60 * 1000:
            return tx

    return None


@dataclass
class WageClaimTotals:
    gross_earned: int
    total_advances: int
    total_payments: int
    owed: int  # never below 0


def compute_wage_claim_owed(claim: WageClaim) -> WageClaimTotals:
    """Compute gross earned, advances, payments, and remaining unpaid balance."""
    gross_earned = len(claim.days_worked) * claim.rate_per_day
    total_advances = sum(a.amount for a in claim.advances)
    total_payments = sum(p.amount for p in claim.payments)
    owed = max(0, gross_earned - total_advances - total_payments)
    return WageClaimTotals(
        gross_earned=gross_earned,
        total_advances=total_advances,
        total_payments=total_payments,
        owed=owed,
    )


def compute_promised_wages_adjustment(
    wage_claims: List[WageClaim],
    reference_date: str,
    include_promised_wages_in_cover: bool,
) -> int:
    """Credit 50% of open overdue/due unpaid wages when toggle is enabled."""
    if not include_promised_wages_in_cover:
        return 0
    extra = 0
    for claim in wage_claims:
        if claim.status != "open":
            continue
        if not claim.promised_date or claim.promised_date > reference_date:
            continue
        totals = compute_wage_claim_owed(claim)
        extra += math.floor(totals.owed * 0.5)
    return extra


@dataclass
class CoverSnapshot:
    balances: BalanceSummary
    effective_available: int
    promised_wages_credit: int
    daily_essential: int
    is_first_estimate: bool
    days_with_data: int
    income_stats: IncomeStats
    cover_days: int
    target_days: int
    is_lean_month: bool
    status: CoverStatus
    safe_to_spend: SafeToSpendResult
    good_day_set_aside: Optional[GoodDaySetAsideSuggestion]
    total_reserved_label: int
    obligations_due_7_days: int


def compute_cover_snapshot(state: AppState, reference_date: str) -> CoverSnapshot:
    """Compute the full daily resilience snapshot as of reference_date."""
    balances = compute_balances(state.accounts, state.transactions, reference_date)
    promised_wages_credit = compute_promised_wages_adjustment(
        state.wage_claims,
        reference_date,
        state.settings.include_promised_wages_in_cover,
    )
    effective_available = balances.total_a + promised_wages_credit

    essential_info = compute_daily_essential_spend(
        state.transactions,
        state.day_logs,
        state.settings.starting_daily_essential,
        reference_date,
    )
    effective_e = essential_info.daily_essential
    income_stats = compute_income_stats(state.transactions, reference_date)
    target_days, is_lean_month = get_effective_cover_target(state.settings, reference_date)

    cover_days = compute_bad_day_cover_days(
        effective_available,
        effective_e,
        state.obligations,
        reference_date,
    )
    status = get_cover_status(cover_days, target_days, essential_info.is_first_estimate)
    safe_to_spend = compute_safe_to_spend_today(
        effective_available,
        effective_e,
        state.obligations,
        reference_date,
        state.settings.reserve_target_days,
    )

    already_set_aside_today = sum(
        r.amount for r in state.reserve_moves if r.date == reference_date
    )
    good_day_set_aside = compute_good_day_set_aside(
        income_stats.today_income,
        income_stats.median_i,
        cover_days,
        target_days,
        already_set_aside_today,
    )
    total_reserved_label = sum(r.amount for r in state.reserve_moves)

    return CoverSnapshot(
        balances=balances,
        effective_available=effective_available,
        promised_wages_credit=promised_wages_credit,
        daily_essential=effective_e,
        is_first_estimate=essential_info.is_first_estimate,
        days_with_data=essential_info.days_with_data,
        income_stats=income_stats,
        cover_days=cover_days,
        target_days=target_days,
        is_lean_month=is_lean_month,
        status=status,
        safe_to_spend=safe_to_spend,
        good_day_set_aside=good_day_set_aside,
        total_reserved_label=total_reserved_label,
        obligations_due_7_days=safe_to_spend.d7,
    )


def compute_cover_delta_for_extra_cash(
    state: AppState,
    reference_date: str,
    extra_amount_paise: int,
) -> Dict[str, int]:
    """Compute Bad-Day Cover change if extra_amount_paise were received today."""
    snap = compute_cover_snapshot(state, reference_date)
    after_days = compute_bad_day_cover_days(
        snap.effective_available + extra_amount_paise,
        snap.daily_essential,
        state.obligations,
        reference_date,
    )
    return {
        "before_days": snap.cover_days,
        "after_days": after_days,
        "delta_days": after_days - snap.cover_days,
    }


def compute_cover_impact_for_expense(
    state: AppState,
    reference_date: str,
    expense_amount_paise: int,
) -> Dict[str, int]:
    """Compute Bad-Day Cover before and after a prospective expense."""
    snap = compute_cover_snapshot(state, reference_date)
    after_days = compute_bad_day_cover_days(
        snap.effective_available - expense_amount_paise,
        snap.daily_essential,
        state.obligations,
        reference_date,
    )
    return {"before_days": snap.cover_days, "after_days": after_days}


def compute_cover_impact_for_obligations(
    state: AppState,
    reference_date: str,
    additional_obligations: List[Obligation],
) -> Dict[str, int]:
    """Compute Bad-Day Cover before and after adding prospective obligations."""
    snap = compute_cover_snapshot(state, reference_date)
    after_days = compute_bad_day_cover_days(
        snap.effective_available,
        snap.daily_essential,
        [*state.obligations, *additional_obligations],
        reference_date,
    )
    return {"before_days": snap.cover_days, "after_days": after_days}


@dataclass
class LenderCheckInput:
    mode: LenderInputMode
    principal_paise: int
    upfront_deduction_paise: int = 0
    rupees_per_100_per_month: float = 0.0
    duration_months: int = 1
    rupees_per_1000: float = 0.0
    period_unit: Literal["day", "week"] = "week"
    period_count: int = 1
    repay_paise: Optional[int] = None
    lump_duration_count: int = 30
    lump_duration_unit: Literal["day", "week", "month"] = "day"


@dataclass
class LenderCheckResult:
    valid: bool
    net_received_paise: int
    total_repay_paise: int
    total_interest_paise: int
    duration_days: int
    monthly_rate_pct: float
    yearly_rate_pct: float
    is_very_high: bool  # > 36% a year
    cover_before: int
    cover_after: int
    repayment_obligations: List[Obligation]


def compute_lender_check(
    inp: LenderCheckInput,
    state: AppState,
    reference_date: str,
) -> LenderCheckResult:
    """Compute true 30-day monthly and 360-day compounded annual IRR + Bad-Day Cover impact."""
    snap = compute_cover_snapshot(state, reference_date)
    principal = max(0, js_round(inp.principal_paise))
    upfront = max(0, js_round(inp.upfront_deduction_paise or 0))
    net_received = principal - upfront

    total_repay = 0
    duration_days = 30
    repayments: List[Tuple[int, int]] = []  # (day_offset, amount_paise)

    if inp.mode == "per_100_month":
        rate_per_100 = max(0.0, float(inp.rupees_per_100_per_month or 0.0))
        months = max(1, js_round(inp.duration_months or 1))
        duration_days = months * 30
        monthly_interest = js_round((principal * rate_per_100) / 100.0)
        total_repay = principal + monthly_interest * months
        for m in range(1, months + 1):
            amt = monthly_interest + principal if m == months else monthly_interest
            if amt > 0:
                repayments.append((m * 30, amt))
    elif inp.mode == "per_1000_period":
        rate_per_1000 = max(0.0, float(inp.rupees_per_1000 or 0.0))
        count = max(1, js_round(inp.period_count or 1))
        unit_days = 1 if inp.period_unit == "day" else 7
        duration_days = count * unit_days
        period_interest = js_round((principal * rate_per_1000) / 1000.0)
        total_repay = principal + period_interest * count
        repayments.append((duration_days, total_repay))
    else:
        unit = inp.lump_duration_unit or "day"
        count = max(1, js_round(inp.lump_duration_count or 30))
        mult = 1 if unit == "day" else 7 if unit == "week" else 30
        duration_days = count * mult
        total_repay = max(
            0, js_round(inp.repay_paise if inp.repay_paise is not None else principal)
        )
        repayments.append((duration_days, total_repay))

    if net_received <= 0 or total_repay <= 0 or duration_days <= 0:
        return LenderCheckResult(
            valid=False,
            net_received_paise=net_received,
            total_repay_paise=total_repay,
            total_interest_paise=max(0, total_repay - net_received),
            duration_days=duration_days,
            monthly_rate_pct=0.0,
            yearly_rate_pct=0.0,
            is_very_high=False,
            cover_before=snap.cover_days,
            cover_after=snap.cover_days,
            repayment_obligations=[],
        )

    if len(repayments) == 1:
        day_off, amt = repayments[0]
        ratio = amt / float(net_received)
        daily_rate = math.pow(ratio, 1.0 / day_off) - 1.0
    else:
        def npv(r: float) -> float:
            return (
                sum(amt / math.pow(1.0 + r, day_off) for day_off, amt in repayments)
                - net_received
            )

        lo = -0.5
        hi = 2.0
        while npv(hi) > 0 and hi < 100.0:
            hi *= 2.0
        for _ in range(80):
            mid = (lo + hi) / 2.0
            if npv(mid) > 0:
                lo = mid
            else:
                hi = mid
        daily_rate = (lo + hi) / 2.0

    monthly_rate = math.pow(1.0 + daily_rate, 30) - 1.0
    yearly_rate = math.pow(1.0 + daily_rate, 360) - 1.0

    repayment_obligations = [
        Obligation(
            id=f"lender_preview_{idx}",
            title="Loan repayment",
            amount=amt,
            due_date=add_days(reference_date, day_off),
            recurrence="once",
            is_essential=True,
            paid=False,
        )
        for idx, (day_off, amt) in enumerate(repayments)
    ]

    cover_impact = compute_cover_impact_for_obligations(
        state, reference_date, repayment_obligations
    )

    return LenderCheckResult(
        valid=True,
        net_received_paise=net_received,
        total_repay_paise=total_repay,
        total_interest_paise=max(0, total_repay - net_received),
        duration_days=duration_days,
        monthly_rate_pct=monthly_rate * 100.0,
        yearly_rate_pct=yearly_rate * 100.0,
        is_very_high=yearly_rate > 0.36,
        cover_before=cover_impact["before_days"],
        cover_after=cover_impact["after_days"],
        repayment_obligations=repayment_obligations,
    )


@dataclass
class WeekDayBar:
    date: str
    weekday_index: int  # 0=Sun..6=Sat
    earned: int
    spent: int
    is_no_work: bool


@dataclass
class WeekdayPatternRow:
    weekday_index: int
    avg_earned: int
    avg_spent: int
    sample_count: int


@dataclass
class WeekSummary:
    days: List[WeekDayBar]
    total_earned: int
    total_spent: int
    best_day: Optional[WeekDayBar]
    worst_day: Optional[WeekDayBar]
    amount_set_aside: int
    cash_count_weekly_diff: int
    cover_start_of_week: int
    cover_now: int
    weekday_pattern_available: bool
    weekday_pattern: List[WeekdayPatternRow]


def compute_week_summary(state: AppState, reference_date: str) -> WeekSummary:
    """Compute 7-day earned/spent summary, cover change, and 7-weekday pattern."""
    days: List[WeekDayBar] = []
    no_work_set = {log.date for log in state.day_logs if log.status == "no_work"}

    for offset in range(-6, 1):
        d_str = add_days(reference_date, offset)
        earned = 0
        spent = 0
        for tx in state.transactions:
            if iso_to_date_str(tx.occurred_at) != d_str:
                continue
            if tx.type == "income":
                earned += tx.amount
            elif tx.type == "expense":
                spent += tx.amount
        days.append(
            WeekDayBar(
                date=d_str,
                weekday_index=get_weekday_index(d_str),
                earned=earned,
                spent=spent,
                is_no_work=d_str in no_work_set,
            )
        )

    total_earned = sum(d.earned for d in days)
    total_spent = sum(d.spent for d in days)

    best_day: Optional[WeekDayBar] = None
    worst_day: Optional[WeekDayBar] = None
    for d in days:
        if best_day is None or d.earned > best_day.earned:
            best_day = d
        if worst_day is None or d.earned < worst_day.earned:
            worst_day = d

    week_start_date = add_days(reference_date, -6)
    amount_set_aside = sum(
        r.amount
        for r in state.reserve_moves
        if week_start_date <= r.date <= reference_date
    )
    cash_count_weekly_diff = sum(
        c.difference
        for c in state.cash_counts
        if week_start_date <= c.date <= reference_date
    )

    snap_now = compute_cover_snapshot(state, reference_date)
    snap_start = compute_cover_snapshot(state, add_days(reference_date, -7))

    by_date: Dict[str, Dict[str, int]] = {}
    for tx in state.transactions:
        d = iso_to_date_str(tx.occurred_at)
        if d > reference_date:
            continue
        cur = by_date.setdefault(d, {"earned": 0, "spent": 0})
        if tx.type == "income":
            cur["earned"] += tx.amount
        elif tx.type == "expense":
            cur["spent"] += tx.amount

    for log in state.day_logs:
        if log.date <= reference_date and log.status != "unknown" and log.date not in by_date:
            by_date[log.date] = {"earned": 0, "spent": 0}

    buckets = [{"earned_sum": 0, "spent_sum": 0, "count": 0} for _ in range(7)]
    for d_str, vals in by_date.items():
        wd = get_weekday_index(d_str)
        buckets[wd]["earned_sum"] += vals["earned"]
        buckets[wd]["spent_sum"] += vals["spent"]
        buckets[wd]["count"] += 1

    weekday_pattern_available = all(b["count"] >= 3 for b in buckets)
    weekday_pattern = [
        WeekdayPatternRow(
            weekday_index=idx,
            avg_earned=js_round(b["earned_sum"] / b["count"]) if b["count"] > 0 else 0,
            avg_spent=js_round(b["spent_sum"] / b["count"]) if b["count"] > 0 else 0,
            sample_count=b["count"],
        )
        for idx, b in enumerate(buckets)
    ]

    return WeekSummary(
        days=days,
        total_earned=total_earned,
        total_spent=total_spent,
        best_day=best_day,
        worst_day=worst_day,
        amount_set_aside=amount_set_aside,
        cash_count_weekly_diff=cash_count_weekly_diff,
        cover_start_of_week=snap_start.cover_days,
        cover_now=snap_now.cover_days,
        weekday_pattern_available=weekday_pattern_available,
        weekday_pattern=weekday_pattern,
    )


@dataclass
class SettlementPair:
    from_member_id: str
    to_member_id: str
    amount: int  # integer paise


def compute_shared_expense_balances(splits: List[ExpenseSplit]) -> List[SettlementPair]:
    """Greedy minimum-transfer settlement among household members."""
    net: Dict[str, int] = {}
    for s in splits:
        if s.settled or s.member_id == s.paid_by_member_id:
            continue
        net[s.paid_by_member_id] = net.get(s.paid_by_member_id, 0) + s.share
        net[s.member_id] = net.get(s.member_id, 0) - s.share

    debtors = [{"id": mid, "amt": -val} for mid, val in net.items() if val < -1]
    creditors = [{"id": mid, "amt": val} for mid, val in net.items() if val > 1]

    debtors.sort(key=lambda x: x["amt"], reverse=True)
    creditors.sort(key=lambda x: x["amt"], reverse=True)

    pairs: List[SettlementPair] = []
    i = 0
    j = 0
    while i < len(debtors) and j < len(creditors):
        pay = min(debtors[i]["amt"], creditors[j]["amt"])
        if pay > 0:
            pairs.append(
                SettlementPair(
                    from_member_id=str(debtors[i]["id"]),
                    to_member_id=str(creditors[j]["id"]),
                    amount=int(pay),
                )
            )
        debtors[i]["amt"] -= pay
        creditors[j]["amt"] -= pay
        if debtors[i]["amt"] <= 0:
            i += 1
        if creditors[j]["amt"] <= 0:
            j += 1
    return pairs


@dataclass
class HouseholdSummary:
    left_this_month: int
    month_income: int
    month_expense: int
    bills_due_7_days: List[Obligation]
    bills_due_7_days_total: int
    weekly_envelope_limit: int
    weekly_essential_spent: int
    category_spent_this_month: Dict[str, int]
    settlements: List[SettlementPair]


def compute_household_summary(state: AppState, reference_date: str) -> HouseholdSummary:
    """Compute monthly household left-to-spend, weekly envelope, budgets, and splits."""
    month_prefix = reference_date[:7]
    week_start = add_days(reference_date, -6)
    horizon_7 = add_days(reference_date, 7)

    month_income = 0
    month_expense = 0
    weekly_essential_spent = 0
    category_spent_this_month: Dict[str, int] = {}

    for tx in state.transactions:
        d = iso_to_date_str(tx.occurred_at)
        if d > reference_date:
            continue
        if d.startswith(month_prefix):
            if tx.type == "income":
                month_income += tx.amount
            elif tx.type == "expense":
                month_expense += tx.amount
                category_spent_this_month[tx.category_id] = (
                    category_spent_this_month.get(tx.category_id, 0) + tx.amount
                )
        if tx.type == "expense" and tx.is_essential and week_start <= d <= reference_date:
            weekly_essential_spent += tx.amount

    bills_due_7_days = [
        o for o in state.obligations if not o.paid and o.due_date <= horizon_7
    ]
    bills_due_7_days_total = sum(o.amount for o in bills_due_7_days)

    snap = compute_cover_snapshot(state, reference_date)
    unpaid_month_bills = sum(
        o.amount
        for o in state.obligations
        if not o.paid and o.due_date.startswith(month_prefix)
    )
    left_this_month = snap.balances.total_a - unpaid_month_bills
    weekly_envelope_limit = snap.daily_essential * 7

    return HouseholdSummary(
        left_this_month=left_this_month,
        month_income=month_income,
        month_expense=month_expense,
        bills_due_7_days=bills_due_7_days,
        bills_due_7_days_total=bills_due_7_days_total,
        weekly_envelope_limit=weekly_envelope_limit,
        weekly_essential_spent=weekly_essential_spent,
        category_spent_this_month=category_spent_this_month,
        settlements=compute_shared_expense_balances(state.expense_splits),
    )


@dataclass
class StudentProjectionPoint:
    date: str
    label: str
    projected_balance: int


@dataclass
class StudentProjectionResult:
    end_balance: int
    min_balance: int
    min_balance_date: str
    events: List[StudentProjectionPoint]
    daily_series: List[Tuple[str, int]]  # (date, projected_balance) for plotting


def compute_student_projection(
    available_paise: int,
    daily_essential_paise: int,
    obligations: List[Obligation],
    expected_incomes: List,
    reference_date: str,
    days_ahead: int = 30,
) -> StudentProjectionResult:
    """Project day-by-day student cashflow over the next days_ahead days."""
    bal = available_paise
    min_balance = bal
    min_balance_date = reference_date
    events: List[StudentProjectionPoint] = []
    daily_series: List[Tuple[str, int]] = [(reference_date, bal)]

    for t_val in range(1, days_ahead + 1):
        d_str = add_days(reference_date, t_val)
        bal -= daily_essential_paise

        for inc in expected_incomes:
            if not inc.received and inc.expected_date == d_str:
                bal += inc.amount
                events.append(
                    StudentProjectionPoint(
                        date=d_str, label=f"+ {inc.title}", projected_balance=bal
                    )
                )
        for ob in obligations:
            if not ob.paid and ob.due_date == d_str:
                bal -= ob.amount
                events.append(
                    StudentProjectionPoint(
                        date=d_str, label=f"- {ob.title}", projected_balance=bal
                    )
                )

        daily_series.append((d_str, bal))
        if bal < min_balance:
            min_balance = bal
            min_balance_date = d_str

    return StudentProjectionResult(
        end_balance=bal,
        min_balance=min_balance,
        min_balance_date=min_balance_date,
        events=events,
        daily_series=daily_series,
    )


def compute_help_pledges_effective_value(pledges: List[HelpPledge]) -> Dict[str, int]:
    """Help Group pledges: 100% once confirmed, 50% while unconfirmed, 0 for received."""
    confirmed_paise = 0
    unconfirmed_weighted_paise = 0
    for p in pledges:
        if p.status == "confirmed":
            confirmed_paise += p.amount
        elif p.status == "unconfirmed":
            unconfirmed_weighted_paise += math.floor(p.amount * 0.5)
    return {
        "confirmed_paise": confirmed_paise,
        "unconfirmed_weighted_paise": unconfirmed_weighted_paise,
        "total_weighted_paise": confirmed_paise + unconfirmed_weighted_paise,
    }


def build_upi_pay_link(
    name: str,
    amount_paise: int,
    note: str,
    upi_id: Optional[str] = None,
) -> str:
    """Build standard UPI deep-link URI without holding or moving money."""
    pa = quote((upi_id or "").strip() or "recipient@upi", safe="")
    pn = quote(name.strip() or "Member", safe="")
    am = f"{amount_paise / 100.0:.2f}"
    tn = quote(note[:50], safe="")
    return f"upi://pay?pa={pa}&pn={pn}&am={am}&cu=INR&tn={tn}"


def _format_indian_integer(num: int) -> str:
    """Format non-negative integer using Indian lakh/crore grouping (e.g., 1,23,456)."""
    s = str(num)
    if len(s) <= 3:
        return s
    last3 = s[-3:]
    rest = s[:-3]
    groups: List[str] = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    groups.reverse()
    return ",".join(groups) + "," + last3


def format_rupees(paise: int, show_decimals_if_non_zero: bool = False) -> str:
    """Format integer paise as Indian Rupee display string (e.g. ₹1,740 or -₹500)."""
    negative = paise < 0
    abs_paise = abs(paise)
    has_decimals = show_decimals_if_non_zero and (abs_paise % 100 != 0)
    if has_decimals:
        whole = abs_paise // 100
        frac = abs_paise % 100
        formatted = f"{_format_indian_integer(whole)}.{frac:02d}"
    else:
        rupees = js_round(abs_paise / 100.0)
        formatted = _format_indian_integer(rupees)
    return f"{'-' if negative else ''}₹{formatted}"


def should_show_backup_reminder(state: AppState, reference_date: str) -> bool:
    """Show backup banner if data exists and no backup in the past 7 days."""
    if not state.transactions and not state.wage_claims:
        return False
    if not state.settings.last_backup_at:
        return True
    last_date = iso_to_date_str(state.settings.last_backup_at)
    return diff_days(last_date, reference_date) >= 7
