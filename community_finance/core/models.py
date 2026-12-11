"""Core typed data models for Community Finance.

All monetary amounts are stored as integer paise (100 paise = ₹1) to avoid
floating-point rounding drift in financial calculations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Literal, Optional

AccountType = Literal["cash", "upi", "bank"]
TransactionType = Literal["income", "expense", "adjustment"]
EntryMethod = Literal["tap", "voice", "cashcount", "import"]
IncomeSourceKind = Literal["wage", "gig", "stipend", "family", "other"]
DayWorkStatus = Literal["worked", "no_work", "unknown"]
CashCountTag = Literal["spent", "gave", "lost", "income", "skip"]
Recurrence = Literal["once", "weekly", "monthly"]
WageClaimStatus = Literal["open", "settled", "disputed"]
HouseholdMemberRole = Literal["earner", "member", "student"]
HelpRequestStatus = Literal["open", "closed"]
HelpPledgeKind = Literal["gift", "zero_loan"]
HelpPledgeStatus = Literal["unconfirmed", "confirmed", "received"]
AppMode = Literal["worker", "household", "student"]
Language = Literal["en", "kn", "hi"]
TextSize = Literal["normal", "large"]


@dataclass
class Account:
    id: str
    type: AccountType
    name: str
    opening_balance: int  # integer paise
    member_id: Optional[str] = None


@dataclass
class Transaction:
    id: str
    occurred_at: str  # ISO-8601 timestamp
    type: TransactionType
    amount: int  # integer paise (positive for income/expense; signed for adjustment)
    account_id: str
    category_id: str
    is_essential: bool
    note: str
    entry_method: EntryMethod
    dedupe_key: str
    source_id: Optional[str] = None
    paid_by_member_id: Optional[str] = None


@dataclass
class IncomeSource:
    id: str
    name: str
    kind: IncomeSourceKind


@dataclass
class DayLog:
    date: str  # YYYY-MM-DD local date
    status: DayWorkStatus


@dataclass
class CashCount:
    id: str
    date: str  # YYYY-MM-DD
    counted: int  # integer paise
    expected: int  # integer paise
    difference: int  # expected - counted (positive = unaccounted, negative = extra)
    tag: CashCountTag


@dataclass
class ReserveMove:
    id: str
    date: str  # YYYY-MM-DD
    amount: int  # integer paise; label only, remains inside Total A
    note: str


@dataclass
class Obligation:
    id: str
    title: str
    amount: int  # integer paise
    due_date: str  # YYYY-MM-DD
    recurrence: Recurrence
    is_essential: bool
    paid: bool


@dataclass
class DatedAmount:
    date: str  # YYYY-MM-DD
    amount: int  # integer paise


@dataclass
class WageClaim:
    id: str
    employer_name: str
    rate_per_day: int  # integer paise
    days_worked: List[str] = field(default_factory=list)  # YYYY-MM-DD list
    advances: List[DatedAmount] = field(default_factory=list)
    payments: List[DatedAmount] = field(default_factory=list)
    promised_date: Optional[str] = None  # YYYY-MM-DD
    status: WageClaimStatus = "open"


@dataclass
class HouseholdMember:
    id: str
    name: str
    role: HouseholdMemberRole
    upi_id: Optional[str] = None


@dataclass
class Household:
    members: List[HouseholdMember] = field(default_factory=list)
    category_budgets: Dict[str, int] = field(default_factory=dict)  # category_id -> monthly paise


@dataclass
class ExpenseSplit:
    id: str
    transaction_id: str
    member_id: str  # member who owes this share
    paid_by_member_id: str  # member who paid
    share: int  # integer paise
    settled: bool = False


@dataclass
class Contribution:
    id: str
    member_id: str
    date: str  # YYYY-MM-DD
    amount: int  # integer paise
    purpose: str


@dataclass
class ExpectedIncome:
    id: str
    title: str
    amount: int  # integer paise
    expected_date: str  # YYYY-MM-DD
    received: bool = False


@dataclass
class HelpGroupMember:
    id: str
    name: str
    upi_id: Optional[str] = None


@dataclass
class HelpRequest:
    id: str
    requester_id: str
    requester_name: str
    purpose: str
    amount: int  # integer paise
    created_at: str
    status: HelpRequestStatus = "open"


@dataclass
class HelpPledge:
    id: str
    request_id: str
    pledger_id: str
    pledger_name: str
    kind: HelpPledgeKind
    amount: int  # integer paise
    status: HelpPledgeStatus
    created_at: str
    repay_date: Optional[str] = None  # YYYY-MM-DD


@dataclass
class HelpLogEntry:
    seq: int
    timestamp: str
    action: str
    payload: str
    prev_hash: str
    hash: str


@dataclass
class HelpGroupState:
    name: str = ""
    members: List[HelpGroupMember] = field(default_factory=list)
    requests: List[HelpRequest] = field(default_factory=list)
    pledges: List[HelpPledge] = field(default_factory=list)
    log: List[HelpLogEntry] = field(default_factory=list)


@dataclass
class ConsentEntry:
    timestamp: str
    action: str


@dataclass
class Settings:
    mode: AppMode = "worker"
    language: Language = "en"
    text_size: TextSize = "normal"
    cover_target_days: int = 7
    reserve_target_days: int = 3
    starting_daily_essential: int = 25000  # ₹250 in paise
    lean_months: List[int] = field(default_factory=list)  # 1..12
    include_promised_wages_in_cover: bool = False
    onboarding_completed: bool = False
    last_backup_at: Optional[str] = None
    consent_log: List[ConsentEntry] = field(default_factory=list)
    demo_tag: Optional[AppMode] = None


@dataclass
class AppState:
    version: int = 1
    accounts: List[Account] = field(default_factory=list)
    transactions: List[Transaction] = field(default_factory=list)
    income_sources: List[IncomeSource] = field(default_factory=list)
    day_logs: List[DayLog] = field(default_factory=list)
    cash_counts: List[CashCount] = field(default_factory=list)
    reserve_moves: List[ReserveMove] = field(default_factory=list)
    obligations: List[Obligation] = field(default_factory=list)
    wage_claims: List[WageClaim] = field(default_factory=list)
    household: Household = field(default_factory=Household)
    expense_splits: List[ExpenseSplit] = field(default_factory=list)
    contributions: List[Contribution] = field(default_factory=list)
    expected_incomes: List[ExpectedIncome] = field(default_factory=list)
    help_group: HelpGroupState = field(default_factory=HelpGroupState)
    settings: Settings = field(default_factory=Settings)


WORKER_EXPENSE_CATEGORIES = [
    {"id": "food", "default_essential": True},
    {"id": "travel", "default_essential": True},
    {"id": "room", "default_essential": True},
    {"id": "phone", "default_essential": True},
    {"id": "health", "default_essential": True},
    {"id": "family", "default_essential": False},
    {"id": "other", "default_essential": False},
]

HOUSEHOLD_EXPENSE_CATEGORIES = [
    {"id": "groceries", "default_essential": True},
    {"id": "utilities", "default_essential": True},
    {"id": "school", "default_essential": True},
    {"id": "medical", "default_essential": True},
    {"id": "transport", "default_essential": True},
    {"id": "other", "default_essential": False},
]

STUDENT_EXPENSE_CATEGORIES = [
    {"id": "food", "default_essential": True},
    {"id": "transport", "default_essential": True},
    {"id": "books", "default_essential": True},
    {"id": "fees", "default_essential": True},
    {"id": "phone", "default_essential": True},
    {"id": "other", "default_essential": False},
]


def create_empty_state(**partial_settings: Any) -> AppState:
    """Create a fresh AppState with default Cash/UPI pots, categories, and settings."""
    settings = Settings(
        mode=partial_settings.get("mode", "worker"),
        language=partial_settings.get("language", "en"),
        text_size=partial_settings.get("text_size", "normal"),
        cover_target_days=partial_settings.get("cover_target_days", 7),
        reserve_target_days=partial_settings.get("reserve_target_days", 3),
        starting_daily_essential=partial_settings.get("starting_daily_essential", 25000),
        lean_months=list(partial_settings.get("lean_months", [])),
        include_promised_wages_in_cover=partial_settings.get(
            "include_promised_wages_in_cover", False
        ),
        onboarding_completed=partial_settings.get("onboarding_completed", False),
        last_backup_at=partial_settings.get("last_backup_at"),
        consent_log=list(partial_settings.get("consent_log", [])),
        demo_tag=partial_settings.get("demo_tag"),
    )

    return AppState(
        version=1,
        accounts=[
            Account(id="acc_cash", type="cash", name="Cash", opening_balance=0),
            Account(id="acc_upi", type="upi", name="UPI", opening_balance=0),
        ],
        transactions=[],
        income_sources=[
            IncomeSource(id="src_wage", name="Daily wage", kind="wage"),
            IncomeSource(id="src_gig", name="Delivery / gig", kind="gig"),
            IncomeSource(id="src_family", name="Family / salary", kind="family"),
            IncomeSource(id="src_stipend", name="Allowance / stipend", kind="stipend"),
            IncomeSource(id="src_other", name="Other", kind="other"),
        ],
        day_logs=[],
        cash_counts=[],
        reserve_moves=[],
        obligations=[],
        wage_claims=[],
        household=Household(
            members=[HouseholdMember(id="mem_me", name="Me", role="earner")],
            category_budgets={
                "groceries": 600000,
                "utilities": 250000,
                "school": 300000,
                "medical": 150000,
                "transport": 200000,
                "other": 150000,
            },
        ),
        expense_splits=[],
        contributions=[],
        expected_incomes=[],
        help_group=HelpGroupState(
            name="",
            members=[HelpGroupMember(id="hg_me", name="Me")],
            requests=[],
            pledges=[],
            log=[],
        ),
        settings=settings,
    )


def state_to_dict(state: AppState) -> Dict[str, Any]:
    """Convert an AppState dataclass tree into a plain dictionary."""
    return asdict(state)
