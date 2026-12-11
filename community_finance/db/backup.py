"""JSON backup export and import compatible with the original React AppState format.

React export format (see src/core/storage.ts):
{
  "exportedAt": "2026-12-11T...",
  "app": "Community Finance",
  "data": { ...camelCase AppState... }
}

All monetary values are serialized and validated as integer paise (100 paise = ₹1).
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ..core.models import (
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
    HelpLogEntry,
    HelpPledge,
    HelpRequest,
    Household,
    HouseholdMember,
    IncomeSource,
    Obligation,
    ReserveMove,
    Settings,
    Transaction,
    WageClaim,
    create_empty_state,
)


def _require_int_paise(
    value: Any,
    field_name: str,
    default: Optional[int] = None,
    min_value: Optional[int] = None,
) -> int:
    """Validate that a monetary field is an exact integer paise value (never float drift)."""
    if value is None and default is not None:
        result = default
    elif isinstance(value, bool):
        raise ValueError(f"Invalid boolean for paise field '{field_name}'")
    elif isinstance(value, int):
        result = value
    elif isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError(f"Non-integer paise value {value!r} for '{field_name}'")
        result = int(value)
    else:
        raise ValueError(f"Invalid paise value {value!r} for '{field_name}'")

    if min_value is not None and result < min_value:
        raise ValueError(f"Negative/out-of-range paise value {result!r} for '{field_name}'")
    return result


def _require_int(value: Any, field_name: str, default: Optional[int] = None) -> int:
    """Validate an integer field (rejecting booleans, floats, and unparseable values)."""
    if value is None and default is not None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Invalid integer value {value!r} for '{field_name}'")
    return value


def _require_str(mapping: Dict[str, Any], key: str, context: str, allow_empty: bool = False) -> str:
    """Extract a required string field from a JSON object or raise ValueError."""
    if key not in mapping or mapping[key] is None:
        raise ValueError(f"Missing required field '{context}.{key}'.")
    val = mapping[key]
    if not isinstance(val, (str, int, float)) or isinstance(val, bool):
        raise ValueError(f"Invalid string value for '{context}.{key}'.")
    s = str(val)
    if not allow_empty and not s.strip():
        raise ValueError(f"Empty value for required field '{context}.{key}'.")
    return s


def _safe_str(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def _optional_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    return s if s else None


def state_to_react_dict(state: AppState) -> Dict[str, Any]:
    """Serialize AppState to exact camelCase JSON dictionary matching React models.ts."""
    return {
        "version": state.version,
        "accounts": [
            {
                "id": a.id,
                "type": a.type,
                "name": a.name,
                "openingBalance": int(a.opening_balance),
                **({"memberId": a.member_id} if a.member_id else {}),
            }
            for a in state.accounts
        ],
        "transactions": [
            {
                "id": tx.id,
                "occurredAt": tx.occurred_at,
                "type": tx.type,
                "amount": int(tx.amount),
                "accountId": tx.account_id,
                "categoryId": tx.category_id,
                **({"sourceId": tx.source_id} if tx.source_id else {}),
                "isEssential": bool(tx.is_essential),
                "note": tx.note,
                "entryMethod": tx.entry_method,
                "dedupeKey": tx.dedupe_key,
                **({"paidByMemberId": tx.paid_by_member_id} if tx.paid_by_member_id else {}),
            }
            for tx in state.transactions
        ],
        "incomeSources": [
            {"id": s.id, "name": s.name, "kind": s.kind}
            for s in state.income_sources
        ],
        "dayLogs": [{"date": d.date, "status": d.status} for d in state.day_logs],
        "cashCounts": [
            {
                "id": c.id,
                "date": c.date,
                "counted": int(c.counted),
                "expected": int(c.expected),
                "difference": int(c.difference),
                "tag": c.tag,
            }
            for c in state.cash_counts
        ],
        "reserveMoves": [
            {"id": r.id, "date": r.date, "amount": int(r.amount), "note": r.note}
            for r in state.reserve_moves
        ],
        "obligations": [
            {
                "id": o.id,
                "title": o.title,
                "amount": int(o.amount),
                "dueDate": o.due_date,
                "recurrence": o.recurrence,
                "isEssential": bool(o.is_essential),
                "paid": bool(o.paid),
            }
            for o in state.obligations
        ],
        "wageClaims": [
            {
                "id": w.id,
                "employerName": w.employer_name,
                "ratePerDay": int(w.rate_per_day),
                "daysWorked": list(w.days_worked),
                "advances": [{"date": a.date, "amount": int(a.amount)} for a in w.advances],
                "payments": [{"date": p.date, "amount": int(p.amount)} for p in w.payments],
                **({"promisedDate": w.promised_date} if w.promised_date else {}),
                "status": w.status,
            }
            for w in state.wage_claims
        ],
        "household": {
            "members": [
                {
                    "id": m.id,
                    "name": m.name,
                    "role": m.role,
                    **({"upiId": m.upi_id} if m.upi_id else {}),
                }
                for m in state.household.members
            ],
            "categoryBudgets": {
                k: int(v) for k, v in state.household.category_budgets.items()
            },
        },
        "expenseSplits": [
            {
                "id": sp.id,
                "transactionId": sp.transaction_id,
                "memberId": sp.member_id,
                "paidByMemberId": sp.paid_by_member_id,
                "share": int(sp.share),
                "settled": bool(sp.settled),
            }
            for sp in state.expense_splits
        ],
        "contributions": [
            {
                "id": ct.id,
                "memberId": ct.member_id,
                "date": ct.date,
                "amount": int(ct.amount),
                "purpose": ct.purpose,
            }
            for ct in state.contributions
        ],
        "expectedIncomes": [
            {
                "id": ei.id,
                "title": ei.title,
                "amount": int(ei.amount),
                "expectedDate": ei.expected_date,
                "received": bool(ei.received),
            }
            for ei in state.expected_incomes
        ],
        "helpGroup": {
            "name": state.help_group.name,
            "members": [
                {
                    "id": m.id,
                    "name": m.name,
                    **({"upiId": m.upi_id} if m.upi_id else {}),
                }
                for m in state.help_group.members
            ],
            "requests": [
                {
                    "id": req.id,
                    "requesterId": req.requester_id,
                    "requesterName": req.requester_name,
                    "purpose": req.purpose,
                    "amount": int(req.amount),
                    "createdAt": req.created_at,
                    "status": req.status,
                }
                for req in state.help_group.requests
            ],
            "pledges": [
                {
                    "id": pl.id,
                    "requestId": pl.request_id,
                    "pledgerId": pl.pledger_id,
                    "pledgerName": pl.pledger_name,
                    "kind": pl.kind,
                    "amount": int(pl.amount),
                    **({"repayDate": pl.repay_date} if pl.repay_date else {}),
                    "status": pl.status,
                    "createdAt": pl.created_at,
                }
                for pl in state.help_group.pledges
            ],
            "log": [
                {
                    "seq": int(entry.seq),
                    "timestamp": entry.timestamp,
                    "action": entry.action,
                    "payload": entry.payload,
                    "prevHash": entry.prev_hash,
                    "hash": entry.hash,
                }
                for entry in state.help_group.log
            ],
        },
        "settings": {
            "mode": state.settings.mode,
            "language": state.settings.language,
            "textSize": state.settings.text_size,
            "coverTargetDays": int(state.settings.cover_target_days),
            "reserveTargetDays": int(state.settings.reserve_target_days),
            "startingDailyEssential": int(state.settings.starting_daily_essential),
            "leanMonths": [int(m) for m in state.settings.lean_months],
            "includePromisedWagesInCover": bool(state.settings.include_promised_wages_in_cover),
            "onboardingCompleted": bool(state.settings.onboarding_completed),
            **({"lastBackupAt": state.settings.last_backup_at} if state.settings.last_backup_at else {}),
            "consentLog": [
                {"timestamp": c.timestamp, "action": c.action}
                for c in state.settings.consent_log
            ],
            "demoTag": state.settings.demo_tag,
        },
    }


def export_state_as_json(
    state: AppState,
    scheme_checklists: Optional[Dict[str, bool]] = None,
    exported_at: Optional[str] = None,
) -> str:
    """Export complete AppState to a React-compatible JSON backup string."""
    payload: Dict[str, Any] = {
        "exportedAt": exported_at or datetime.now(timezone.utc).isoformat(),
        "app": "Community Finance",
        "data": state_to_react_dict(state),
    }
    if scheme_checklists:
        payload["schemeChecklists"] = {str(k): bool(v) for k, v in scheme_checklists.items()}
    return json.dumps(payload, indent=2, ensure_ascii=False)


def parse_imported_backup(json_text: str) -> Tuple[AppState, Dict[str, bool]]:
    """Parse and validate a React or Python JSON backup into (AppState, scheme_checklists).

    Raises ValueError if JSON is malformed or missing required AppState structure.
    """
    if not isinstance(json_text, str):
        raise ValueError("Invalid JSON backup: expected a JSON string.")
    try:
        parsed = json.loads(json_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON backup: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ValueError("Backup JSON must be an object.")

    candidate = parsed.get("data") if "data" in parsed else parsed
    if (
        not isinstance(candidate, dict)
        or not isinstance(candidate.get("accounts"), list)
        or not isinstance(candidate.get("transactions"), list)
        or not isinstance(candidate.get("settings"), dict)
    ):
        raise ValueError("Backup JSON is missing required accounts, transactions, or settings.")

    base = create_empty_state()

    # Accounts
    raw_accounts = candidate.get("accounts", [])
    accounts: List[Account] = []
    for item in raw_accounts:
        if not isinstance(item, dict):
            raise ValueError("Invalid account entry in backup.")
        acc_type = item.get("type", "cash")
        if acc_type not in ("cash", "upi", "bank"):
            raise ValueError(f"Unsupported account type: {acc_type!r}")
        accounts.append(
            Account(
                id=_require_str(item, "id", "account"),
                type=acc_type,
                name=_safe_str(item.get("name"), acc_type.upper()),
                opening_balance=_require_int_paise(item.get("openingBalance", 0), "openingBalance", 0),
                member_id=_optional_str(item.get("memberId")),
            )
        )
    if not accounts:
        accounts = base.accounts

    # Transactions
    transactions: List[Transaction] = []
    for item in candidate.get("transactions", []):
        if not isinstance(item, dict):
            raise ValueError("Invalid transaction entry in backup.")
        tx_type = item.get("type")
        if tx_type not in ("income", "expense", "adjustment"):
            raise ValueError(f"Unsupported transaction type: {tx_type!r}")
        entry_method = item.get("entryMethod", "import")
        if entry_method not in ("tap", "voice", "cashcount", "import"):
            entry_method = "import"
        transactions.append(
            Transaction(
                id=_require_str(item, "id", "transaction"),
                occurred_at=_require_str(item, "occurredAt", "transaction"),
                type=tx_type,
                amount=_require_int_paise(item.get("amount"), "transaction.amount"),
                account_id=_require_str(item, "accountId", "transaction"),
                category_id=_safe_str(item.get("categoryId"), "other"),
                source_id=_optional_str(item.get("sourceId")),
                is_essential=bool(item.get("isEssential", False)),
                note=_safe_str(item.get("note"), ""),
                entry_method=entry_method,
                dedupe_key=_safe_str(item.get("dedupeKey"), ""),
                paid_by_member_id=_optional_str(item.get("paidByMemberId")),
            )
        )

    # Income sources
    raw_sources = candidate.get("incomeSources")
    income_sources: List[IncomeSource] = []
    if isinstance(raw_sources, list) and raw_sources:
        for item in raw_sources:
            if not isinstance(item, dict):
                raise ValueError("Invalid incomeSource entry in backup.")
            kind = item.get("kind", "other")
            if kind not in ("wage", "gig", "stipend", "family", "other"):
                kind = "other"
            income_sources.append(
                IncomeSource(
                    id=_require_str(item, "id", "incomeSource"),
                    name=_require_str(item, "name", "incomeSource"),
                    kind=kind,
                )
            )
    if not income_sources:
        income_sources = base.income_sources

    # Day logs
    day_logs: List[DayLog] = []
    for item in candidate.get("dayLogs", []) or []:
        if not isinstance(item, dict):
            raise ValueError("Invalid dayLog entry in backup.")
        status = item.get("status", "unknown")
        if status not in ("worked", "no_work", "unknown"):
            status = "unknown"
        day_logs.append(DayLog(date=_require_str(item, "date", "dayLog"), status=status))

    # Cash counts
    cash_counts: List[CashCount] = []
    for item in candidate.get("cashCounts", []) or []:
        if not isinstance(item, dict):
            raise ValueError("Invalid cashCount entry in backup.")
        tag = item.get("tag", "skip")
        if tag not in ("spent", "gave", "lost", "income", "skip"):
            tag = "skip"
        cash_counts.append(
            CashCount(
                id=_require_str(item, "id", "cashCount"),
                date=_require_str(item, "date", "cashCount"),
                counted=_require_int_paise(item.get("counted"), "cashCount.counted"),
                expected=_require_int_paise(item.get("expected"), "cashCount.expected"),
                difference=_require_int_paise(item.get("difference"), "cashCount.difference"),
                tag=tag,
            )
        )

    # Reserve moves
    reserve_moves: List[ReserveMove] = []
    for item in candidate.get("reserveMoves", []) or []:
        if not isinstance(item, dict):
            raise ValueError("Invalid reserveMove entry in backup.")
        reserve_moves.append(
            ReserveMove(
                id=_require_str(item, "id", "reserveMove"),
                date=_require_str(item, "date", "reserveMove"),
                amount=_require_int_paise(item.get("amount"), "reserveMove.amount", min_value=0),
                note=_safe_str(item.get("note"), ""),
            )
        )

    # Obligations
    obligations: List[Obligation] = []
    for item in candidate.get("obligations", []) or []:
        if not isinstance(item, dict):
            raise ValueError("Invalid obligation entry in backup.")
        rec = item.get("recurrence", "once")
        if rec not in ("once", "weekly", "monthly"):
            rec = "once"
        obligations.append(
            Obligation(
                id=_require_str(item, "id", "obligation"),
                title=_require_str(item, "title", "obligation"),
                amount=_require_int_paise(item.get("amount"), "obligation.amount", min_value=0),
                due_date=_require_str(item, "dueDate", "obligation"),
                recurrence=rec,
                is_essential=bool(item.get("isEssential", True)),
                paid=bool(item.get("paid", False)),
            )
        )

    # Wage claims
    wage_claims: List[WageClaim] = []
    for item in candidate.get("wageClaims", []) or []:
        if not isinstance(item, dict):
            raise ValueError("Invalid wageClaim entry in backup.")
        w_status = item.get("status", "open")
        if w_status not in ("open", "settled", "disputed"):
            w_status = "open"
        advances = [
            DatedAmount(
                date=_require_str(a, "date", "wageClaim.advance"),
                amount=_require_int_paise(a.get("amount"), "wageClaim.advance.amount", min_value=0),
            )
            for a in (item.get("advances") or [])
            if isinstance(a, dict)
        ]
        payments = [
            DatedAmount(
                date=_require_str(p, "date", "wageClaim.payment"),
                amount=_require_int_paise(p.get("amount"), "wageClaim.payment.amount", min_value=0),
            )
            for p in (item.get("payments") or [])
            if isinstance(p, dict)
        ]
        wage_claims.append(
            WageClaim(
                id=_require_str(item, "id", "wageClaim"),
                employer_name=_require_str(item, "employerName", "wageClaim"),
                rate_per_day=_require_int_paise(item.get("ratePerDay"), "wageClaim.ratePerDay", min_value=0),
                days_worked=[str(d) for d in (item.get("daysWorked") or [])],
                advances=advances,
                payments=payments,
                promised_date=_optional_str(item.get("promisedDate")),
                status=w_status,
            )
        )

    # Household
    raw_hh = candidate.get("household") or {}
    hh_members: List[HouseholdMember] = []
    if isinstance(raw_hh, dict):
        for m in raw_hh.get("members") or []:
            if not isinstance(m, dict):
                raise ValueError("Invalid household member entry in backup.")
            role = m.get("role", "member")
            if role not in ("earner", "member", "student"):
                role = "member"
            hh_members.append(
                HouseholdMember(
                    id=_require_str(m, "id", "household.member"),
                    name=_require_str(m, "name", "household.member"),
                    role=role,
                    upi_id=_optional_str(m.get("upiId")),
                )
            )
    if not hh_members:
        hh_members = base.household.members

    merged_budgets = dict(base.household.category_budgets)
    if isinstance(raw_hh, dict) and isinstance(raw_hh.get("categoryBudgets"), dict):
        for cat_id, val in raw_hh["categoryBudgets"].items():
            merged_budgets[str(cat_id)] = _require_int_paise(
                val, f"categoryBudgets.{cat_id}", min_value=0
            )

    household = Household(members=hh_members, category_budgets=merged_budgets)

    # Expense splits
    expense_splits: List[ExpenseSplit] = []
    for item in candidate.get("expenseSplits", []) or []:
        if not isinstance(item, dict):
            raise ValueError("Invalid expenseSplit entry in backup.")
        expense_splits.append(
            ExpenseSplit(
                id=_require_str(item, "id", "expenseSplit"),
                transaction_id=_require_str(item, "transactionId", "expenseSplit"),
                member_id=_require_str(item, "memberId", "expenseSplit"),
                paid_by_member_id=_require_str(item, "paidByMemberId", "expenseSplit"),
                share=_require_int_paise(item.get("share"), "expenseSplit.share", min_value=0),
                settled=bool(item.get("settled", False)),
            )
        )

    # Contributions
    contributions: List[Contribution] = []
    for item in candidate.get("contributions", []) or []:
        if not isinstance(item, dict):
            raise ValueError("Invalid contribution entry in backup.")
        contributions.append(
            Contribution(
                id=_require_str(item, "id", "contribution"),
                member_id=_require_str(item, "memberId", "contribution"),
                date=_require_str(item, "date", "contribution"),
                amount=_require_int_paise(item.get("amount"), "contribution.amount", min_value=0),
                purpose=_safe_str(item.get("purpose"), ""),
            )
        )

    # Expected incomes
    expected_incomes: List[ExpectedIncome] = []
    for item in candidate.get("expectedIncomes", []) or []:
        if not isinstance(item, dict):
            raise ValueError("Invalid expectedIncome entry in backup.")
        expected_incomes.append(
            ExpectedIncome(
                id=_require_str(item, "id", "expectedIncome"),
                title=_require_str(item, "title", "expectedIncome"),
                amount=_require_int_paise(item.get("amount"), "expectedIncome.amount", min_value=0),
                expected_date=_require_str(item, "expectedDate", "expectedIncome"),
                received=bool(item.get("received", False)),
            )
        )

    # Help group
    raw_hg = candidate.get("helpGroup") or {}
    hg_members: List[HelpGroupMember] = []
    hg_requests: List[HelpRequest] = []
    hg_pledges: List[HelpPledge] = []
    hg_log: List[HelpLogEntry] = []
    hg_name = ""
    if isinstance(raw_hg, dict):
        hg_name = _safe_str(raw_hg.get("name"), "")
        for m in raw_hg.get("members") or []:
            if not isinstance(m, dict):
                raise ValueError("Invalid helpGroup member entry in backup.")
            hg_members.append(
                HelpGroupMember(
                    id=_require_str(m, "id", "helpGroup.member"),
                    name=_require_str(m, "name", "helpGroup.member"),
                    upi_id=_optional_str(m.get("upiId")),
                )
            )
        for req in raw_hg.get("requests") or []:
            if not isinstance(req, dict):
                raise ValueError("Invalid helpGroup request entry in backup.")
            r_status = req.get("status", "open")
            if r_status not in ("open", "closed"):
                r_status = "open"
            hg_requests.append(
                HelpRequest(
                    id=_require_str(req, "id", "helpGroup.request"),
                    requester_id=_require_str(req, "requesterId", "helpGroup.request"),
                    requester_name=_require_str(req, "requesterName", "helpGroup.request"),
                    purpose=_require_str(req, "purpose", "helpGroup.request"),
                    amount=_require_int_paise(req.get("amount"), "helpRequest.amount", min_value=0),
                    created_at=_require_str(req, "createdAt", "helpGroup.request"),
                    status=r_status,
                )
            )
        for pl in raw_hg.get("pledges") or []:
            if not isinstance(pl, dict):
                raise ValueError("Invalid helpGroup pledge entry in backup.")
            kind = pl.get("kind", "gift")
            if kind not in ("gift", "zero_loan"):
                kind = "gift"
            p_status = pl.get("status", "unconfirmed")
            if p_status not in ("unconfirmed", "confirmed", "received"):
                p_status = "unconfirmed"
            hg_pledges.append(
                HelpPledge(
                    id=_require_str(pl, "id", "helpGroup.pledge"),
                    request_id=_require_str(pl, "requestId", "helpGroup.pledge"),
                    pledger_id=_require_str(pl, "pledgerId", "helpGroup.pledge"),
                    pledger_name=_require_str(pl, "pledgerName", "helpGroup.pledge"),
                    kind=kind,
                    amount=_require_int_paise(pl.get("amount"), "helpPledge.amount", min_value=0),
                    repay_date=_optional_str(pl.get("repayDate")),
                    status=p_status,
                    created_at=_require_str(pl, "createdAt", "helpGroup.pledge"),
                )
            )
        for entry in raw_hg.get("log") or []:
            if not isinstance(entry, dict):
                raise ValueError("Invalid helpGroup log entry in backup.")
            hg_log.append(
                HelpLogEntry(
                    seq=_require_int(entry.get("seq"), "helpGroup.log.seq"),
                    timestamp=_require_str(entry, "timestamp", "helpGroup.log"),
                    action=_require_str(entry, "action", "helpGroup.log"),
                    payload=_require_str(entry, "payload", "helpGroup.log", allow_empty=True),
                    prev_hash=_require_str(entry, "prevHash", "helpGroup.log", allow_empty=True),
                    hash=_require_str(entry, "hash", "helpGroup.log"),
                )
            )

    if not hg_members:
        hg_members = base.help_group.members

    help_group = HelpGroupState(
        name=hg_name,
        members=hg_members,
        requests=hg_requests,
        pledges=hg_pledges,
        log=hg_log,
    )

    # Settings
    raw_settings = candidate["settings"]
    mode = raw_settings.get("mode", "worker")
    if mode not in ("worker", "household", "student"):
        mode = "worker"
    language = raw_settings.get("language", "en")
    if language not in ("en", "kn", "hi"):
        language = "en"
    text_size = raw_settings.get("textSize", "normal")
    if text_size not in ("normal", "large"):
        text_size = "normal"
    demo_tag = raw_settings.get("demoTag")
    if demo_tag not in ("worker", "household", "student", None):
        demo_tag = None

    consent_log = []
    for c in raw_settings.get("consentLog") or []:
        if not isinstance(c, dict):
            raise ValueError("Invalid consentLog entry in backup.")
        consent_log.append(
            ConsentEntry(
                timestamp=_require_str(c, "timestamp", "settings.consentLog"),
                action=_require_str(c, "action", "settings.consentLog"),
            )
        )

    lean_months = [
        int(m)
        for m in (raw_settings.get("leanMonths") or [])
        if not isinstance(m, bool) and isinstance(m, int) and 1 <= m <= 12
    ]

    settings = Settings(
        mode=mode,
        language=language,
        text_size=text_size,
        cover_target_days=max(
            1,
            _require_int(
                raw_settings.get("coverTargetDays", base.settings.cover_target_days),
                "settings.coverTargetDays",
                base.settings.cover_target_days,
            ),
        ),
        reserve_target_days=max(
            0,
            _require_int(
                raw_settings.get("reserveTargetDays", base.settings.reserve_target_days),
                "settings.reserveTargetDays",
                base.settings.reserve_target_days,
            ),
        ),
        starting_daily_essential=_require_int_paise(
            raw_settings.get("startingDailyEssential", base.settings.starting_daily_essential),
            "settings.startingDailyEssential",
            base.settings.starting_daily_essential,
            min_value=0,
        ),
        lean_months=lean_months,
        include_promised_wages_in_cover=bool(raw_settings.get("includePromisedWagesInCover", False)),
        onboarding_completed=bool(raw_settings.get("onboardingCompleted", False)),
        last_backup_at=_optional_str(raw_settings.get("lastBackupAt")),
        consent_log=consent_log,
        demo_tag=demo_tag,
    )

    state = AppState(
        version=_require_int(candidate.get("version", 1), "version", 1),
        accounts=accounts,
        transactions=transactions,
        income_sources=income_sources,
        day_logs=day_logs,
        cash_counts=cash_counts,
        reserve_moves=reserve_moves,
        obligations=obligations,
        wage_claims=wage_claims,
        household=household,
        expense_splits=expense_splits,
        contributions=contributions,
        expected_incomes=expected_incomes,
        help_group=help_group,
        settings=settings,
    )

    raw_checklists = parsed.get("schemeChecklists")
    checklists: Dict[str, bool] = {}
    if isinstance(raw_checklists, dict):
        for k, v in raw_checklists.items():
            checklists[str(k)] = bool(v)

    return state, checklists


def parse_imported_state(json_text: str) -> Optional[AppState]:
    """Convenience helper matching React parseImportedState(): returns AppState or None."""
    try:
        state, _ = parse_imported_backup(json_text)
        return state
    except ValueError:
        return None
