-- Community Finance SQLite Schema (v1)
-- All monetary amounts are stored strictly as INTEGER paise (100 paise = ₹1).

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    app_version INTEGER NOT NULL DEFAULT 1,
    mode TEXT NOT NULL DEFAULT 'worker' CHECK (mode IN ('worker', 'household', 'student')),
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'kn', 'hi')),
    text_size TEXT NOT NULL DEFAULT 'normal' CHECK (text_size IN ('normal', 'large')),
    cover_target_days INTEGER NOT NULL DEFAULT 7 CHECK (cover_target_days >= 1),
    reserve_target_days INTEGER NOT NULL DEFAULT 3 CHECK (reserve_target_days >= 0),
    starting_daily_essential INTEGER NOT NULL DEFAULT 25000 CHECK (starting_daily_essential >= 0),
    lean_months_json TEXT NOT NULL DEFAULT '[]',
    include_promised_wages_in_cover INTEGER NOT NULL DEFAULT 0 CHECK (include_promised_wages_in_cover IN (0, 1)),
    onboarding_completed INTEGER NOT NULL DEFAULT 0 CHECK (onboarding_completed IN (0, 1)),
    last_backup_at TEXT,
    demo_tag TEXT CHECK (demo_tag IN ('worker', 'household', 'student') OR demo_tag IS NULL),
    help_group_name TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL CHECK (type IN ('cash', 'upi', 'bank')),
    name TEXT NOT NULL,
    opening_balance INTEGER NOT NULL DEFAULT 0,
    member_id TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS income_sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('wage', 'gig', 'stipend', 'family', 'other')),
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS household_members (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('earner', 'member', 'student')),
    upi_id TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS household_category_budgets (
    category_id TEXT PRIMARY KEY,
    monthly_budget INTEGER NOT NULL CHECK (monthly_budget >= 0)
);

CREATE TABLE IF NOT EXISTS transactions (
    id TEXT PRIMARY KEY,
    occurred_at TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('income', 'expense', 'adjustment')),
    amount INTEGER NOT NULL,
    account_id TEXT NOT NULL,
    category_id TEXT NOT NULL,
    source_id TEXT,
    is_essential INTEGER NOT NULL DEFAULT 0 CHECK (is_essential IN (0, 1)),
    note TEXT NOT NULL DEFAULT '',
    entry_method TEXT NOT NULL CHECK (entry_method IN ('tap', 'voice', 'cashcount', 'import')),
    dedupe_key TEXT NOT NULL,
    paid_by_member_id TEXT,
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS day_logs (
    date TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('worked', 'no_work', 'unknown'))
);

CREATE TABLE IF NOT EXISTS cash_counts (
    id TEXT PRIMARY KEY,
    date TEXT NOT NULL,
    counted INTEGER NOT NULL,
    expected INTEGER NOT NULL,
    difference INTEGER NOT NULL,
    tag TEXT NOT NULL CHECK (tag IN ('spent', 'gave', 'lost', 'income', 'skip'))
);

CREATE TABLE IF NOT EXISTS reserve_moves (
    id TEXT PRIMARY KEY,
    date TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK (amount >= 0),
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS obligations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK (amount >= 0),
    due_date TEXT NOT NULL,
    recurrence TEXT NOT NULL CHECK (recurrence IN ('once', 'weekly', 'monthly')),
    is_essential INTEGER NOT NULL DEFAULT 1 CHECK (is_essential IN (0, 1)),
    paid INTEGER NOT NULL DEFAULT 0 CHECK (paid IN (0, 1))
);

CREATE TABLE IF NOT EXISTS wage_claims (
    id TEXT PRIMARY KEY,
    employer_name TEXT NOT NULL,
    rate_per_day INTEGER NOT NULL CHECK (rate_per_day >= 0),
    promised_date TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'settled', 'disputed')),
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS wage_claim_days (
    claim_id TEXT NOT NULL,
    work_date TEXT NOT NULL,
    PRIMARY KEY (claim_id, work_date),
    FOREIGN KEY (claim_id) REFERENCES wage_claims(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS wage_claim_entries (
    id TEXT PRIMARY KEY,
    claim_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('advance', 'payment')),
    entry_date TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK (amount >= 0),
    FOREIGN KEY (claim_id) REFERENCES wage_claims(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS expense_splits (
    id TEXT PRIMARY KEY,
    transaction_id TEXT NOT NULL,
    member_id TEXT NOT NULL,
    paid_by_member_id TEXT NOT NULL,
    share INTEGER NOT NULL CHECK (share >= 0),
    settled INTEGER NOT NULL DEFAULT 0 CHECK (settled IN (0, 1)),
    FOREIGN KEY (transaction_id) REFERENCES transactions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS contributions (
    id TEXT PRIMARY KEY,
    member_id TEXT NOT NULL,
    date TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK (amount >= 0),
    purpose TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS expected_incomes (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK (amount >= 0),
    expected_date TEXT NOT NULL,
    received INTEGER NOT NULL DEFAULT 0 CHECK (received IN (0, 1))
);

CREATE TABLE IF NOT EXISTS help_group_members (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    upi_id TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS help_group_requests (
    id TEXT PRIMARY KEY,
    requester_id TEXT NOT NULL,
    requester_name TEXT NOT NULL,
    purpose TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK (amount >= 0),
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS help_group_pledges (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    pledger_id TEXT NOT NULL,
    pledger_name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('gift', 'zero_loan')),
    amount INTEGER NOT NULL CHECK (amount >= 0),
    repay_date TEXT,
    status TEXT NOT NULL DEFAULT 'unconfirmed' CHECK (status IN ('unconfirmed', 'confirmed', 'received')),
    created_at TEXT NOT NULL,
    FOREIGN KEY (request_id) REFERENCES help_group_requests(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS help_group_logs (
    seq INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL,
    action TEXT NOT NULL,
    payload TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consent_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    action TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scheme_checklists (
    scheme_id TEXT NOT NULL,
    doc_key TEXT NOT NULL,
    checked INTEGER NOT NULL DEFAULT 0 CHECK (checked IN (0, 1)),
    updated_at TEXT NOT NULL,
    PRIMARY KEY (scheme_id, doc_key)
);

CREATE INDEX IF NOT EXISTS idx_transactions_occurred_at ON transactions(occurred_at);
CREATE INDEX IF NOT EXISTS idx_transactions_account_id ON transactions(account_id);
CREATE INDEX IF NOT EXISTS idx_obligations_due_date ON obligations(due_date);
CREATE INDEX IF NOT EXISTS idx_expense_splits_tx_id ON expense_splits(transaction_id);
CREATE INDEX IF NOT EXISTS idx_help_pledges_request_id ON help_group_pledges(request_id);
CREATE INDEX IF NOT EXISTS idx_wage_entries_claim_id ON wage_claim_entries(claim_id);
