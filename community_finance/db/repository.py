"""SQLite repository providing full CRUD, atomic AppState persistence, and backup/restore."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Literal, Optional, Tuple, Union

from ..core.hash_chain import append_help_log_entry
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
from .backup import export_state_as_json, parse_imported_backup
from .database import (
    get_default_db_path,
    initialize_connection,
    initialize_database,
    open_connection,
    transaction_scope,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_checklist_key(flat_key: str) -> Tuple[str, str]:
    """Split a serialized checklist key into (scheme_id, doc_key)."""
    if ":" in flat_key:
        scheme_id, doc_key = flat_key.split(":", 1)
        if scheme_id and doc_key:
            return scheme_id, doc_key
    if "_doc_" in flat_key:
        idx = flat_key.index("_doc_")
        scheme_id = flat_key[:idx]
        doc_key = flat_key[idx + 1 :]
        if scheme_id and doc_key:
            return scheme_id, doc_key
    if "_" in flat_key:
        scheme_id, doc_key = flat_key.split("_", 1)
        if scheme_id and doc_key:
            return scheme_id, doc_key
    raise ValueError(f"Invalid scheme checklist key: {flat_key!r}")


class FinanceRepository:
    """SQLite persistence layer for Community Finance (integer paise, WAL, FK-enforced)."""

    def __init__(
        self,
        db_path: Optional[Union[str, Path]] = None,
        auto_init: bool = True,
    ) -> None:
        raw_path = str(db_path) if db_path is not None else None
        self.is_memory = raw_path == ":memory:"
        if self.is_memory:
            self.db_path = Path(":memory:")
            self._conn: Optional[sqlite3.Connection] = open_connection(":memory:")
            if auto_init:
                initialize_connection(self._conn)
        else:
            self.db_path = (
                Path(db_path).expanduser() if db_path is not None else get_default_db_path()
            )
            self._conn = None
            if auto_init:
                initialize_database(self.db_path)

    def __enter__(self) -> "FinanceRepository":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying connection if holding a persistent (in-memory) one."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a configured SQLite connection with foreign keys enabled."""
        if self.is_memory:
            if self._conn is None:
                raise RuntimeError("In-memory FinanceRepository has already been closed.")
            yield self._conn
            return

        conn = open_connection(self.db_path)
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection inside an atomic transaction (with rollback on error)."""
        with self.connect() as conn:
            with transaction_scope(conn):
                yield conn

    # ------------------------------------------------------------------
    # Full AppState Load / Save / Reset
    # ------------------------------------------------------------------

    def ensure_initialized_state(self) -> AppState:
        """Return existing AppState or persist and return a fresh default state."""
        with self.connect() as conn:
            row = conn.execute("SELECT id FROM settings WHERE id = 1;").fetchone()
            if row is not None:
                return self._load_app_state_from_conn(conn)
        default_state = create_empty_state()
        self.save_app_state(default_state)
        return default_state

    def load_app_state(self) -> AppState:
        """Load the full AppState from SQLite (returns create_empty_state() if DB is empty)."""
        with self.connect() as conn:
            return self._load_app_state_from_conn(conn)

    def _load_app_state_from_conn(self, conn: sqlite3.Connection) -> AppState:
        settings_row = conn.execute("SELECT * FROM settings WHERE id = 1;").fetchone()
        acc_count = conn.execute("SELECT COUNT(*) AS cnt FROM accounts;").fetchone()["cnt"]
        if settings_row is None and acc_count == 0:
            return create_empty_state()

        version = int(settings_row["app_version"]) if settings_row else 1
        help_group_name = str(settings_row["help_group_name"]) if settings_row else ""
        settings = self._load_settings_from_conn(conn, settings_row)

        accounts = self._list_accounts_conn(conn)
        transactions = self._list_transactions_conn(conn, order_by="rowid")
        income_sources = self._list_income_sources_conn(conn)
        day_logs = self._list_day_logs_conn(conn, order_by="rowid")
        cash_counts = self._list_cash_counts_conn(conn, order_by="rowid")
        reserve_moves = self._list_reserve_moves_conn(conn, order_by="rowid")
        obligations = self._list_obligations_conn(conn, order_by="rowid")
        wage_claims = self._list_wage_claims_conn(conn)
        hh_members = self._list_household_members_conn(conn)
        category_budgets = self._get_category_budgets_conn(conn)
        expense_splits = self._list_expense_splits_conn(conn, order_by="rowid")
        contributions = self._list_contributions_conn(conn)
        expected_incomes = self._list_expected_incomes_conn(conn, order_by="rowid")
        help_group = self._get_help_group_conn(conn, help_group_name)

        return AppState(
            version=version,
            accounts=accounts,
            transactions=transactions,
            income_sources=income_sources,
            day_logs=day_logs,
            cash_counts=cash_counts,
            reserve_moves=reserve_moves,
            obligations=obligations,
            wage_claims=wage_claims,
            household=Household(members=hh_members, category_budgets=category_budgets),
            expense_splits=expense_splits,
            contributions=contributions,
            expected_incomes=expected_incomes,
            help_group=help_group,
            settings=settings,
        )

    def save_app_state(self, state: AppState) -> None:
        """Atomically replace persisted AppState tables inside a single transaction."""
        with self.transaction() as conn:
            self._save_app_state_conn(conn, state)

    def _save_app_state_conn(self, conn: sqlite3.Connection, state: AppState) -> None:
        # Delete children before parents to satisfy FOREIGN KEY constraints.
        for table in (
            "expense_splits",
            "transactions",
            "accounts",
            "income_sources",
            "household_members",
            "household_category_budgets",
            "day_logs",
            "cash_counts",
            "reserve_moves",
            "obligations",
            "wage_claim_days",
            "wage_claim_entries",
            "wage_claims",
            "contributions",
            "expected_incomes",
            "help_group_pledges",
            "help_group_requests",
            "help_group_members",
            "help_group_logs",
            "consent_logs",
            "settings",
        ):
            conn.execute(f"DELETE FROM {table};")

        self._save_settings_conn(
            conn,
            state.settings,
            app_version=state.version,
            help_group_name=state.help_group.name,
            replace_consent_logs=True,
        )

        for idx, acc in enumerate(state.accounts):
            self._insert_account_conn(conn, acc, sort_order=idx)

        for idx, src in enumerate(state.income_sources):
            self._insert_income_source_conn(conn, src, sort_order=idx)

        for idx, member in enumerate(state.household.members):
            self._insert_household_member_conn(conn, member, sort_order=idx)

        for cat_id, monthly_budget in state.household.category_budgets.items():
            conn.execute(
                """
                INSERT INTO household_category_budgets (category_id, monthly_budget)
                VALUES (?, ?);
                """,
                (cat_id, int(monthly_budget)),
            )

        for tx in state.transactions:
            self._insert_transaction_conn(conn, tx)

        for dl in state.day_logs:
            conn.execute(
                "INSERT INTO day_logs (date, status) VALUES (?, ?);",
                (dl.date, dl.status),
            )

        for cc in state.cash_counts:
            self._insert_cash_count_conn(conn, cc)

        for rm in state.reserve_moves:
            self._insert_reserve_move_conn(conn, rm)

        for ob in state.obligations:
            self._insert_obligation_conn(conn, ob)

        for idx, wc in enumerate(state.wage_claims):
            self._insert_wage_claim_conn(conn, wc, sort_order=idx)

        for sp in state.expense_splits:
            self._insert_expense_split_conn(conn, sp)

        for idx, ct in enumerate(state.contributions):
            self._insert_contribution_conn(conn, ct, sort_order=idx)

        for ei in state.expected_incomes:
            self._insert_expected_income_conn(conn, ei)

        for idx, hg_m in enumerate(state.help_group.members):
            self._insert_help_group_member_conn(conn, hg_m, sort_order=idx)

        for idx, req in enumerate(state.help_group.requests):
            self._insert_help_request_conn(conn, req, sort_order=idx)

        for pl in state.help_group.pledges:
            self._insert_help_pledge_conn(conn, pl)

        for entry in state.help_group.log:
            conn.execute(
                """
                INSERT INTO help_group_logs (seq, timestamp, action, payload, prev_hash, hash)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    int(entry.seq),
                    entry.timestamp,
                    entry.action,
                    entry.payload,
                    entry.prev_hash,
                    entry.hash,
                ),
            )

    def delete_all_data(self) -> None:
        """Atomically wipe all user data tables (including scheme_checklists)."""
        with self.transaction() as conn:
            for table in (
                "expense_splits",
                "transactions",
                "accounts",
                "income_sources",
                "household_members",
                "household_category_budgets",
                "day_logs",
                "cash_counts",
                "reserve_moves",
                "obligations",
                "wage_claim_days",
                "wage_claim_entries",
                "wage_claims",
                "contributions",
                "expected_incomes",
                "help_group_pledges",
                "help_group_requests",
                "help_group_members",
                "help_group_logs",
                "consent_logs",
                "scheme_checklists",
                "settings",
            ):
                conn.execute(f"DELETE FROM {table};")

    reset_all_data = delete_all_data

    # ------------------------------------------------------------------
    # Settings & Consent Logs
    # ------------------------------------------------------------------

    def get_settings(self) -> Settings:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM settings WHERE id = 1;").fetchone()
            return self._load_settings_from_conn(conn, row)

    def _load_settings_from_conn(
        self, conn: sqlite3.Connection, row: Optional[sqlite3.Row]
    ) -> Settings:
        consent_rows = conn.execute(
            "SELECT timestamp, action FROM consent_logs ORDER BY id;"
        ).fetchall()
        consent_log = [
            ConsentEntry(timestamp=str(r["timestamp"]), action=str(r["action"]))
            for r in consent_rows
        ]
        if row is None:
            defaults = Settings()
            defaults.consent_log = consent_log
            return defaults

        lean_raw = json.loads(row["lean_months_json"] or "[]")
        lean_months = [int(m) for m in lean_raw]
        return Settings(
            mode=row["mode"],
            language=row["language"],
            text_size=row["text_size"],
            cover_target_days=int(row["cover_target_days"]),
            reserve_target_days=int(row["reserve_target_days"]),
            starting_daily_essential=int(row["starting_daily_essential"]),
            lean_months=lean_months,
            include_promised_wages_in_cover=bool(row["include_promised_wages_in_cover"]),
            onboarding_completed=bool(row["onboarding_completed"]),
            last_backup_at=row["last_backup_at"],
            consent_log=consent_log,
            demo_tag=row["demo_tag"],
        )

    def save_settings(
        self,
        settings: Settings,
        app_version: Optional[int] = None,
        help_group_name: Optional[str] = None,
        replace_consent_logs: bool = True,
    ) -> None:
        with self.transaction() as conn:
            self._save_settings_conn(
                conn,
                settings,
                app_version=app_version,
                help_group_name=help_group_name,
                replace_consent_logs=replace_consent_logs,
            )

    def _save_settings_conn(
        self,
        conn: sqlite3.Connection,
        settings: Settings,
        app_version: Optional[int] = None,
        help_group_name: Optional[str] = None,
        replace_consent_logs: bool = True,
    ) -> None:
        existing = conn.execute(
            "SELECT app_version, help_group_name FROM settings WHERE id = 1;"
        ).fetchone()
        resolved_version = (
            int(app_version)
            if app_version is not None
            else (int(existing["app_version"]) if existing else 1)
        )
        resolved_hg_name = (
            help_group_name
            if help_group_name is not None
            else (str(existing["help_group_name"]) if existing else "")
        )

        conn.execute(
            """
            INSERT INTO settings (
                id, app_version, mode, language, text_size,
                cover_target_days, reserve_target_days, starting_daily_essential,
                lean_months_json, include_promised_wages_in_cover,
                onboarding_completed, last_backup_at, demo_tag, help_group_name
            ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                app_version = excluded.app_version,
                mode = excluded.mode,
                language = excluded.language,
                text_size = excluded.text_size,
                cover_target_days = excluded.cover_target_days,
                reserve_target_days = excluded.reserve_target_days,
                starting_daily_essential = excluded.starting_daily_essential,
                lean_months_json = excluded.lean_months_json,
                include_promised_wages_in_cover = excluded.include_promised_wages_in_cover,
                onboarding_completed = excluded.onboarding_completed,
                last_backup_at = excluded.last_backup_at,
                demo_tag = excluded.demo_tag,
                help_group_name = excluded.help_group_name;
            """,
            (
                resolved_version,
                settings.mode,
                settings.language,
                settings.text_size,
                int(settings.cover_target_days),
                int(settings.reserve_target_days),
                int(settings.starting_daily_essential),
                json.dumps([int(m) for m in settings.lean_months]),
                1 if settings.include_promised_wages_in_cover else 0,
                1 if settings.onboarding_completed else 0,
                settings.last_backup_at,
                settings.demo_tag,
                resolved_hg_name,
            ),
        )

        if replace_consent_logs:
            conn.execute("DELETE FROM consent_logs;")
            for entry in settings.consent_log:
                conn.execute(
                    "INSERT INTO consent_logs (timestamp, action) VALUES (?, ?);",
                    (entry.timestamp, entry.action),
                )

    def update_settings(self, **fields: Any) -> Settings:
        """Partially update Settings fields and persist atomically."""
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM settings WHERE id = 1;").fetchone()
            current = self._load_settings_from_conn(conn, row)
            for key, val in fields.items():
                if not hasattr(current, key):
                    raise AttributeError(f"Unknown Settings field: {key!r}")
                setattr(current, key, val)
            self._save_settings_conn(
                conn,
                current,
                replace_consent_logs=("consent_log" in fields),
            )
            return current

    def add_consent_entry(
        self, action: str, timestamp: Optional[str] = None
    ) -> ConsentEntry:
        entry = ConsentEntry(timestamp=timestamp or _utc_now_iso(), action=action)
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO consent_logs (timestamp, action) VALUES (?, ?);",
                (entry.timestamp, entry.action),
            )
        return entry

    def list_consent_logs(self) -> List[ConsentEntry]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT timestamp, action FROM consent_logs ORDER BY id;"
            ).fetchall()
            return [
                ConsentEntry(timestamp=str(r["timestamp"]), action=str(r["action"]))
                for r in rows
            ]

    # ------------------------------------------------------------------
    # Accounts CRUD
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_account(row: sqlite3.Row) -> Account:
        return Account(
            id=str(row["id"]),
            type=row["type"],
            name=str(row["name"]),
            opening_balance=int(row["opening_balance"]),
            member_id=row["member_id"],
        )

    def _list_accounts_conn(self, conn: sqlite3.Connection) -> List[Account]:
        rows = conn.execute(
            "SELECT * FROM accounts ORDER BY sort_order, id;"
        ).fetchall()
        return [self._row_to_account(r) for r in rows]

    def _insert_account_conn(
        self, conn: sqlite3.Connection, account: Account, sort_order: int
    ) -> None:
        conn.execute(
            """
            INSERT INTO accounts (id, type, name, opening_balance, member_id, sort_order)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                account.id,
                account.type,
                account.name,
                int(account.opening_balance),
                account.member_id,
                sort_order,
            ),
        )

    def list_accounts(self) -> List[Account]:
        with self.connect() as conn:
            return self._list_accounts_conn(conn)

    def get_account(self, account_id: str) -> Optional[Account]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM accounts WHERE id = ?;", (account_id,)
            ).fetchone()
            return self._row_to_account(row) if row else None

    def create_account(
        self, account: Account, sort_order: Optional[int] = None
    ) -> Account:
        with self.transaction() as conn:
            order = (
                sort_order
                if sort_order is not None
                else int(
                    conn.execute(
                        "SELECT COALESCE(MAX(sort_order) + 1, 0) AS next_ord FROM accounts;"
                    ).fetchone()["next_ord"]
                )
            )
            self._insert_account_conn(conn, account, order)
        return account

    def update_account(self, account: Account) -> Account:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE accounts
                SET type = ?, name = ?, opening_balance = ?, member_id = ?
                WHERE id = ?;
                """,
                (
                    account.type,
                    account.name,
                    int(account.opening_balance),
                    account.member_id,
                    account.id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError(f"Account not found: {account.id!r}")
        return account

    def upsert_account(
        self, account: Account, sort_order: Optional[int] = None
    ) -> Account:
        with self.transaction() as conn:
            existing = conn.execute(
                "SELECT sort_order FROM accounts WHERE id = ?;", (account.id,)
            ).fetchone()
            if existing is not None:
                order = sort_order if sort_order is not None else int(existing["sort_order"])
                conn.execute(
                    """
                    UPDATE accounts
                    SET type = ?, name = ?, opening_balance = ?, member_id = ?, sort_order = ?
                    WHERE id = ?;
                    """,
                    (
                        account.type,
                        account.name,
                        int(account.opening_balance),
                        account.member_id,
                        order,
                        account.id,
                    ),
                )
            else:
                order = (
                    sort_order
                    if sort_order is not None
                    else int(
                        conn.execute(
                            "SELECT COALESCE(MAX(sort_order) + 1, 0) AS next_ord FROM accounts;"
                        ).fetchone()["next_ord"]
                    )
                )
                self._insert_account_conn(conn, account, order)
        return account

    def delete_account(self, account_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM accounts WHERE id = ?;", (account_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Transactions CRUD
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_transaction(row: sqlite3.Row) -> Transaction:
        return Transaction(
            id=str(row["id"]),
            occurred_at=str(row["occurred_at"]),
            type=row["type"],
            amount=int(row["amount"]),
            account_id=str(row["account_id"]),
            category_id=str(row["category_id"]),
            source_id=row["source_id"],
            is_essential=bool(row["is_essential"]),
            note=str(row["note"]),
            entry_method=row["entry_method"],
            dedupe_key=str(row["dedupe_key"]),
            paid_by_member_id=row["paid_by_member_id"],
        )

    def _list_transactions_conn(
        self,
        conn: sqlite3.Connection,
        limit: Optional[int] = None,
        offset: int = 0,
        account_id: Optional[str] = None,
        tx_type: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        order_by: str = "occurred_at, id",
    ) -> List[Transaction]:
        clauses: List[str] = []
        params: List[Any] = []
        if account_id is not None:
            clauses.append("account_id = ?")
            params.append(account_id)
        if tx_type is not None:
            clauses.append("type = ?")
            params.append(tx_type)
        if start_date is not None:
            clauses.append("substr(occurred_at, 1, 10) >= ?")
            params.append(start_date)
        if end_date is not None:
            clauses.append("substr(occurred_at, 1, 10) <= ?")
            params.append(end_date)

        sql = "SELECT * FROM transactions"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        allowed_order = "rowid" if order_by == "rowid" else "occurred_at, id"
        sql += f" ORDER BY {allowed_order}"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            params.extend([int(limit), int(offset)])
        sql += ";"
        rows = conn.execute(sql, params).fetchall()
        return [self._row_to_transaction(r) for r in rows]

    def _insert_transaction_conn(
        self, conn: sqlite3.Connection, tx: Transaction
    ) -> None:
        conn.execute(
            """
            INSERT INTO transactions (
                id, occurred_at, type, amount, account_id, category_id,
                source_id, is_essential, note, entry_method, dedupe_key, paid_by_member_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                tx.id,
                tx.occurred_at,
                tx.type,
                int(tx.amount),
                tx.account_id,
                tx.category_id,
                tx.source_id,
                1 if tx.is_essential else 0,
                tx.note,
                tx.entry_method,
                tx.dedupe_key,
                tx.paid_by_member_id,
            ),
        )

    def list_transactions(
        self,
        limit: Optional[int] = None,
        offset: int = 0,
        account_id: Optional[str] = None,
        tx_type: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> List[Transaction]:
        with self.connect() as conn:
            return self._list_transactions_conn(
                conn,
                limit=limit,
                offset=offset,
                account_id=account_id,
                tx_type=tx_type,
                start_date=start_date,
                end_date=end_date,
            )

    def get_transaction(self, tx_id: str) -> Optional[Transaction]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM transactions WHERE id = ?;", (tx_id,)
            ).fetchone()
            return self._row_to_transaction(row) if row else None

    def create_transaction(self, tx: Transaction) -> Transaction:
        with self.transaction() as conn:
            self._insert_transaction_conn(conn, tx)
        return tx

    add_transaction = create_transaction

    def record_entry_atomically(
        self,
        tx: Transaction,
        day_log: Optional[DayLog] = None,
        expense_split: Optional[ExpenseSplit] = None,
    ) -> Transaction:
        """Atomically persist a transaction along with optional day_log and expense_split."""
        with self.transaction() as conn:
            self._insert_transaction_conn(conn, tx)
            if day_log is not None:
                conn.execute(
                    """
                    INSERT INTO day_logs (date, status) VALUES (?, ?)
                    ON CONFLICT(date) DO UPDATE SET status = excluded.status;
                    """,
                    (day_log.date, day_log.status),
                )
            if expense_split is not None:
                self._insert_expense_split_conn(conn, expense_split)
        return tx

    def update_transaction(self, tx: Transaction) -> Transaction:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE transactions
                SET occurred_at = ?, type = ?, amount = ?, account_id = ?, category_id = ?,
                    source_id = ?, is_essential = ?, note = ?, entry_method = ?,
                    dedupe_key = ?, paid_by_member_id = ?
                WHERE id = ?;
                """,
                (
                    tx.occurred_at,
                    tx.type,
                    int(tx.amount),
                    tx.account_id,
                    tx.category_id,
                    tx.source_id,
                    1 if tx.is_essential else 0,
                    tx.note,
                    tx.entry_method,
                    tx.dedupe_key,
                    tx.paid_by_member_id,
                    tx.id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError(f"Transaction not found: {tx.id!r}")
        return tx

    def delete_transaction(self, tx_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM transactions WHERE id = ?;", (tx_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Income Sources CRUD
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_income_source(row: sqlite3.Row) -> IncomeSource:
        return IncomeSource(id=str(row["id"]), name=str(row["name"]), kind=row["kind"])

    def _list_income_sources_conn(self, conn: sqlite3.Connection) -> List[IncomeSource]:
        rows = conn.execute(
            "SELECT * FROM income_sources ORDER BY sort_order, id;"
        ).fetchall()
        return [self._row_to_income_source(r) for r in rows]

    def _insert_income_source_conn(
        self, conn: sqlite3.Connection, src: IncomeSource, sort_order: int
    ) -> None:
        conn.execute(
            "INSERT INTO income_sources (id, name, kind, sort_order) VALUES (?, ?, ?, ?);",
            (src.id, src.name, src.kind, sort_order),
        )

    def list_income_sources(self) -> List[IncomeSource]:
        with self.connect() as conn:
            return self._list_income_sources_conn(conn)

    def get_income_source(self, source_id: str) -> Optional[IncomeSource]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM income_sources WHERE id = ?;", (source_id,)
            ).fetchone()
            return self._row_to_income_source(row) if row else None

    def upsert_income_source(
        self, src: IncomeSource, sort_order: Optional[int] = None
    ) -> IncomeSource:
        with self.transaction() as conn:
            existing = conn.execute(
                "SELECT sort_order FROM income_sources WHERE id = ?;", (src.id,)
            ).fetchone()
            if existing is not None:
                order = sort_order if sort_order is not None else int(existing["sort_order"])
                conn.execute(
                    "UPDATE income_sources SET name = ?, kind = ?, sort_order = ? WHERE id = ?;",
                    (src.name, src.kind, order, src.id),
                )
            else:
                order = (
                    sort_order
                    if sort_order is not None
                    else int(
                        conn.execute(
                            "SELECT COALESCE(MAX(sort_order) + 1, 0) AS next_ord FROM income_sources;"
                        ).fetchone()["next_ord"]
                    )
                )
                self._insert_income_source_conn(conn, src, order)
        return src

    def delete_income_source(self, source_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM income_sources WHERE id = ?;", (source_id,)
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Day Logs CRUD
    # ------------------------------------------------------------------

    def _list_day_logs_conn(
        self, conn: sqlite3.Connection, order_by: str = "date"
    ) -> List[DayLog]:
        order_col = "rowid" if order_by == "rowid" else "date"
        rows = conn.execute(f"SELECT * FROM day_logs ORDER BY {order_col};").fetchall()
        return [DayLog(date=str(r["date"]), status=r["status"]) for r in rows]

    def list_day_logs(self) -> List[DayLog]:
        with self.connect() as conn:
            return self._list_day_logs_conn(conn)

    def get_day_log(self, date_str: str) -> Optional[DayLog]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM day_logs WHERE date = ?;", (date_str,)
            ).fetchone()
            return DayLog(date=str(row["date"]), status=row["status"]) if row else None

    def upsert_day_log(self, day_log: DayLog) -> DayLog:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO day_logs (date, status) VALUES (?, ?)
                ON CONFLICT(date) DO UPDATE SET status = excluded.status;
                """,
                (day_log.date, day_log.status),
            )
        return day_log

    def delete_day_log(self, date_str: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM day_logs WHERE date = ?;", (date_str,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Cash Counts CRUD
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_cash_count(row: sqlite3.Row) -> CashCount:
        return CashCount(
            id=str(row["id"]),
            date=str(row["date"]),
            counted=int(row["counted"]),
            expected=int(row["expected"]),
            difference=int(row["difference"]),
            tag=row["tag"],
        )

    def _list_cash_counts_conn(
        self, conn: sqlite3.Connection, order_by: str = "date, id"
    ) -> List[CashCount]:
        order_col = "rowid" if order_by == "rowid" else "date, id"
        rows = conn.execute(f"SELECT * FROM cash_counts ORDER BY {order_col};").fetchall()
        return [self._row_to_cash_count(r) for r in rows]

    def _insert_cash_count_conn(
        self, conn: sqlite3.Connection, cc: CashCount
    ) -> None:
        conn.execute(
            """
            INSERT INTO cash_counts (id, date, counted, expected, difference, tag)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (cc.id, cc.date, int(cc.counted), int(cc.expected), int(cc.difference), cc.tag),
        )

    def list_cash_counts(self) -> List[CashCount]:
        with self.connect() as conn:
            return self._list_cash_counts_conn(conn)

    def get_cash_count(self, cash_count_id: str) -> Optional[CashCount]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM cash_counts WHERE id = ?;", (cash_count_id,)
            ).fetchone()
            return self._row_to_cash_count(row) if row else None

    def create_cash_count(self, cash_count: CashCount) -> CashCount:
        with self.transaction() as conn:
            self._insert_cash_count_conn(conn, cash_count)
        return cash_count

    def update_cash_count(self, cash_count: CashCount) -> CashCount:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE cash_counts
                SET date = ?, counted = ?, expected = ?, difference = ?, tag = ?
                WHERE id = ?;
                """,
                (
                    cash_count.date,
                    int(cash_count.counted),
                    int(cash_count.expected),
                    int(cash_count.difference),
                    cash_count.tag,
                    cash_count.id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError(f"CashCount not found: {cash_count.id!r}")
        return cash_count

    def delete_cash_count(self, cash_count_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM cash_counts WHERE id = ?;", (cash_count_id,)
            )
            return cur.rowcount > 0

    def record_cash_count_with_adjustment(
        self,
        cash_count: CashCount,
        adjustment_tx: Optional[Transaction] = None,
    ) -> CashCount:
        """Atomically insert a CashCount and its optional adjustment Transaction."""
        with self.transaction() as conn:
            self._insert_cash_count_conn(conn, cash_count)
            if adjustment_tx is not None:
                self._insert_transaction_conn(conn, adjustment_tx)
        return cash_count

    # ------------------------------------------------------------------
    # Reserve Moves CRUD
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_reserve_move(row: sqlite3.Row) -> ReserveMove:
        return ReserveMove(
            id=str(row["id"]),
            date=str(row["date"]),
            amount=int(row["amount"]),
            note=str(row["note"]),
        )

    def _list_reserve_moves_conn(
        self, conn: sqlite3.Connection, order_by: str = "date, id"
    ) -> List[ReserveMove]:
        order_col = "rowid" if order_by == "rowid" else "date, id"
        rows = conn.execute(f"SELECT * FROM reserve_moves ORDER BY {order_col};").fetchall()
        return [self._row_to_reserve_move(r) for r in rows]

    def _insert_reserve_move_conn(
        self, conn: sqlite3.Connection, rm: ReserveMove
    ) -> None:
        conn.execute(
            "INSERT INTO reserve_moves (id, date, amount, note) VALUES (?, ?, ?, ?);",
            (rm.id, rm.date, int(rm.amount), rm.note),
        )

    def list_reserve_moves(self) -> List[ReserveMove]:
        with self.connect() as conn:
            return self._list_reserve_moves_conn(conn)

    def get_reserve_move(self, move_id: str) -> Optional[ReserveMove]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM reserve_moves WHERE id = ?;", (move_id,)
            ).fetchone()
            return self._row_to_reserve_move(row) if row else None

    def create_reserve_move(self, move: ReserveMove) -> ReserveMove:
        with self.transaction() as conn:
            self._insert_reserve_move_conn(conn, move)
        return move

    def update_reserve_move(self, move: ReserveMove) -> ReserveMove:
        with self.transaction() as conn:
            cur = conn.execute(
                "UPDATE reserve_moves SET date = ?, amount = ?, note = ? WHERE id = ?;",
                (move.date, int(move.amount), move.note, move.id),
            )
            if cur.rowcount == 0:
                raise LookupError(f"ReserveMove not found: {move.id!r}")
        return move

    def delete_reserve_move(self, move_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM reserve_moves WHERE id = ?;", (move_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Obligations CRUD
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_obligation(row: sqlite3.Row) -> Obligation:
        return Obligation(
            id=str(row["id"]),
            title=str(row["title"]),
            amount=int(row["amount"]),
            due_date=str(row["due_date"]),
            recurrence=row["recurrence"],
            is_essential=bool(row["is_essential"]),
            paid=bool(row["paid"]),
        )

    def _list_obligations_conn(
        self, conn: sqlite3.Connection, include_paid: bool = True, order_by: str = "due_date, id"
    ) -> List[Obligation]:
        order_col = "rowid" if order_by == "rowid" else "due_date, id"
        if include_paid:
            rows = conn.execute(
                f"SELECT * FROM obligations ORDER BY {order_col};"
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT * FROM obligations WHERE paid = 0 ORDER BY {order_col};"
            ).fetchall()
        return [self._row_to_obligation(r) for r in rows]

    def _insert_obligation_conn(
        self, conn: sqlite3.Connection, ob: Obligation
    ) -> None:
        conn.execute(
            """
            INSERT INTO obligations (id, title, amount, due_date, recurrence, is_essential, paid)
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                ob.id,
                ob.title,
                int(ob.amount),
                ob.due_date,
                ob.recurrence,
                1 if ob.is_essential else 0,
                1 if ob.paid else 0,
            ),
        )

    def list_obligations(self, include_paid: bool = True) -> List[Obligation]:
        with self.connect() as conn:
            return self._list_obligations_conn(conn, include_paid=include_paid)

    def get_obligation(self, obligation_id: str) -> Optional[Obligation]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM obligations WHERE id = ?;", (obligation_id,)
            ).fetchone()
            return self._row_to_obligation(row) if row else None

    def create_obligation(self, obligation: Obligation) -> Obligation:
        with self.transaction() as conn:
            self._insert_obligation_conn(conn, obligation)
        return obligation

    def update_obligation(self, obligation: Obligation) -> Obligation:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE obligations
                SET title = ?, amount = ?, due_date = ?, recurrence = ?, is_essential = ?, paid = ?
                WHERE id = ?;
                """,
                (
                    obligation.title,
                    int(obligation.amount),
                    obligation.due_date,
                    obligation.recurrence,
                    1 if obligation.is_essential else 0,
                    1 if obligation.paid else 0,
                    obligation.id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError(f"Obligation not found: {obligation.id!r}")
        return obligation

    def mark_obligation_paid(self, obligation_id: str, paid: bool = True) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "UPDATE obligations SET paid = ? WHERE id = ?;",
                (1 if paid else 0, obligation_id),
            )
            return cur.rowcount > 0

    def delete_obligation(self, obligation_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM obligations WHERE id = ?;", (obligation_id,)
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Wage Claims CRUD (with days & advances/payments entries)
    # ------------------------------------------------------------------

    def _hydrate_wage_claim(
        self, conn: sqlite3.Connection, row: sqlite3.Row
    ) -> WageClaim:
        claim_id = str(row["id"])
        day_rows = conn.execute(
            "SELECT work_date FROM wage_claim_days WHERE claim_id = ? ORDER BY work_date;",
            (claim_id,),
        ).fetchall()
        entry_rows = conn.execute(
            "SELECT kind, entry_date, amount FROM wage_claim_entries WHERE claim_id = ? ORDER BY id;",
            (claim_id,),
        ).fetchall()
        advances: List[DatedAmount] = []
        payments: List[DatedAmount] = []
        for er in entry_rows:
            da = DatedAmount(date=str(er["entry_date"]), amount=int(er["amount"]))
            if er["kind"] == "advance":
                advances.append(da)
            else:
                payments.append(da)
        return WageClaim(
            id=claim_id,
            employer_name=str(row["employer_name"]),
            rate_per_day=int(row["rate_per_day"]),
            days_worked=[str(dr["work_date"]) for dr in day_rows],
            advances=advances,
            payments=payments,
            promised_date=row["promised_date"],
            status=row["status"],
        )

    def _list_wage_claims_conn(self, conn: sqlite3.Connection) -> List[WageClaim]:
        rows = conn.execute(
            "SELECT * FROM wage_claims ORDER BY sort_order, id;"
        ).fetchall()
        return [self._hydrate_wage_claim(conn, r) for r in rows]

    def _insert_wage_claim_conn(
        self, conn: sqlite3.Connection, wc: WageClaim, sort_order: int
    ) -> None:
        conn.execute(
            """
            INSERT INTO wage_claims (id, employer_name, rate_per_day, promised_date, status, sort_order)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (wc.id, wc.employer_name, int(wc.rate_per_day), wc.promised_date, wc.status, sort_order),
        )
        self._replace_wage_claim_children_conn(conn, wc)

    @staticmethod
    def _replace_wage_claim_children_conn(
        conn: sqlite3.Connection, wc: WageClaim
    ) -> None:
        conn.execute("DELETE FROM wage_claim_days WHERE claim_id = ?;", (wc.id,))
        conn.execute("DELETE FROM wage_claim_entries WHERE claim_id = ?;", (wc.id,))
        for work_date in dict.fromkeys(wc.days_worked):
            conn.execute(
                "INSERT INTO wage_claim_days (claim_id, work_date) VALUES (?, ?);",
                (wc.id, work_date),
            )
        for idx, adv in enumerate(wc.advances):
            conn.execute(
                """
                INSERT INTO wage_claim_entries (id, claim_id, kind, entry_date, amount)
                VALUES (?, ?, 'advance', ?, ?);
                """,
                (f"{wc.id}:advance:{idx:06d}", wc.id, adv.date, int(adv.amount)),
            )
        for idx, pay in enumerate(wc.payments):
            conn.execute(
                """
                INSERT INTO wage_claim_entries (id, claim_id, kind, entry_date, amount)
                VALUES (?, ?, 'payment', ?, ?);
                """,
                (f"{wc.id}:payment:{idx:06d}", wc.id, pay.date, int(pay.amount)),
            )

    def list_wage_claims(self) -> List[WageClaim]:
        with self.connect() as conn:
            return self._list_wage_claims_conn(conn)

    def get_wage_claim(self, claim_id: str) -> Optional[WageClaim]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM wage_claims WHERE id = ?;", (claim_id,)
            ).fetchone()
            return self._hydrate_wage_claim(conn, row) if row else None

    def create_wage_claim(
        self, claim: WageClaim, sort_order: Optional[int] = None
    ) -> WageClaim:
        with self.transaction() as conn:
            order = (
                sort_order
                if sort_order is not None
                else int(
                    conn.execute(
                        "SELECT COALESCE(MAX(sort_order) + 1, 0) AS next_ord FROM wage_claims;"
                    ).fetchone()["next_ord"]
                )
            )
            self._insert_wage_claim_conn(conn, claim, order)
        return claim

    def update_wage_claim(self, claim: WageClaim) -> WageClaim:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE wage_claims
                SET employer_name = ?, rate_per_day = ?, promised_date = ?, status = ?
                WHERE id = ?;
                """,
                (
                    claim.employer_name,
                    int(claim.rate_per_day),
                    claim.promised_date,
                    claim.status,
                    claim.id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError(f"WageClaim not found: {claim.id!r}")
            self._replace_wage_claim_children_conn(conn, claim)
        return claim

    def upsert_wage_claim(
        self, claim: WageClaim, sort_order: Optional[int] = None
    ) -> WageClaim:
        with self.transaction() as conn:
            existing = conn.execute(
                "SELECT sort_order FROM wage_claims WHERE id = ?;", (claim.id,)
            ).fetchone()
            if existing is not None:
                order = sort_order if sort_order is not None else int(existing["sort_order"])
                conn.execute(
                    """
                    UPDATE wage_claims
                    SET employer_name = ?, rate_per_day = ?, promised_date = ?, status = ?, sort_order = ?
                    WHERE id = ?;
                    """,
                    (
                        claim.employer_name,
                        int(claim.rate_per_day),
                        claim.promised_date,
                        claim.status,
                        order,
                        claim.id,
                    ),
                )
                self._replace_wage_claim_children_conn(conn, claim)
            else:
                order = (
                    sort_order
                    if sort_order is not None
                    else int(
                        conn.execute(
                            "SELECT COALESCE(MAX(sort_order) + 1, 0) AS next_ord FROM wage_claims;"
                        ).fetchone()["next_ord"]
                    )
                )
                self._insert_wage_claim_conn(conn, claim, order)
        return claim

    def add_wage_claim_work_day(self, claim_id: str, work_date: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO wage_claim_days (claim_id, work_date) VALUES (?, ?);",
                (claim_id, work_date),
            )

    def remove_wage_claim_work_day(self, claim_id: str, work_date: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM wage_claim_days WHERE claim_id = ? AND work_date = ?;",
                (claim_id, work_date),
            )
            return cur.rowcount > 0

    def add_wage_claim_entry(
        self,
        claim_id: str,
        kind: Literal["advance", "payment"],
        entry: DatedAmount,
    ) -> str:
        with self.transaction() as conn:
            count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM wage_claim_entries WHERE claim_id = ? AND kind = ?;",
                (claim_id, kind),
            ).fetchone()
            seq = int(count_row["cnt"])
            entry_id = f"{claim_id}:{kind}:{seq:06d}:{uuid.uuid4().hex[:6]}"
            conn.execute(
                """
                INSERT INTO wage_claim_entries (id, claim_id, kind, entry_date, amount)
                VALUES (?, ?, ?, ?, ?);
                """,
                (entry_id, claim_id, kind, entry.date, int(entry.amount)),
            )
            return entry_id

    def delete_wage_claim(self, claim_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM wage_claims WHERE id = ?;", (claim_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Household (Members, Category Budgets, Expense Splits, Contributions)
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_household_member(row: sqlite3.Row) -> HouseholdMember:
        return HouseholdMember(
            id=str(row["id"]),
            name=str(row["name"]),
            role=row["role"],
            upi_id=row["upi_id"],
        )

    def _list_household_members_conn(
        self, conn: sqlite3.Connection
    ) -> List[HouseholdMember]:
        rows = conn.execute(
            "SELECT * FROM household_members ORDER BY sort_order, id;"
        ).fetchall()
        return [self._row_to_household_member(r) for r in rows]

    def _insert_household_member_conn(
        self, conn: sqlite3.Connection, member: HouseholdMember, sort_order: int
    ) -> None:
        conn.execute(
            """
            INSERT INTO household_members (id, name, role, upi_id, sort_order)
            VALUES (?, ?, ?, ?, ?);
            """,
            (member.id, member.name, member.role, member.upi_id, sort_order),
        )

    def list_household_members(self) -> List[HouseholdMember]:
        with self.connect() as conn:
            return self._list_household_members_conn(conn)

    def get_household_member(self, member_id: str) -> Optional[HouseholdMember]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM household_members WHERE id = ?;", (member_id,)
            ).fetchone()
            return self._row_to_household_member(row) if row else None

    def upsert_household_member(
        self, member: HouseholdMember, sort_order: Optional[int] = None
    ) -> HouseholdMember:
        with self.transaction() as conn:
            existing = conn.execute(
                "SELECT sort_order FROM household_members WHERE id = ?;", (member.id,)
            ).fetchone()
            if existing is not None:
                order = sort_order if sort_order is not None else int(existing["sort_order"])
                conn.execute(
                    """
                    UPDATE household_members
                    SET name = ?, role = ?, upi_id = ?, sort_order = ?
                    WHERE id = ?;
                    """,
                    (member.name, member.role, member.upi_id, order, member.id),
                )
            else:
                order = (
                    sort_order
                    if sort_order is not None
                    else int(
                        conn.execute(
                            "SELECT COALESCE(MAX(sort_order) + 1, 0) AS next_ord FROM household_members;"
                        ).fetchone()["next_ord"]
                    )
                )
                self._insert_household_member_conn(conn, member, order)
        return member

    def delete_household_member(self, member_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM household_members WHERE id = ?;", (member_id,)
            )
            return cur.rowcount > 0

    def _get_category_budgets_conn(self, conn: sqlite3.Connection) -> Dict[str, int]:
        rows = conn.execute(
            "SELECT category_id, monthly_budget FROM household_category_budgets ORDER BY category_id;"
        ).fetchall()
        return {str(r["category_id"]): int(r["monthly_budget"]) for r in rows}

    def get_category_budgets(self) -> Dict[str, int]:
        with self.connect() as conn:
            return self._get_category_budgets_conn(conn)

    def set_category_budget(self, category_id: str, monthly_budget: int) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO household_category_budgets (category_id, monthly_budget)
                VALUES (?, ?)
                ON CONFLICT(category_id) DO UPDATE SET monthly_budget = excluded.monthly_budget;
                """,
                (category_id, int(monthly_budget)),
            )

    def delete_category_budget(self, category_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM household_category_budgets WHERE category_id = ?;",
                (category_id,),
            )
            return cur.rowcount > 0

    @staticmethod
    def _row_to_expense_split(row: sqlite3.Row) -> ExpenseSplit:
        return ExpenseSplit(
            id=str(row["id"]),
            transaction_id=str(row["transaction_id"]),
            member_id=str(row["member_id"]),
            paid_by_member_id=str(row["paid_by_member_id"]),
            share=int(row["share"]),
            settled=bool(row["settled"]),
        )

    def _list_expense_splits_conn(
        self,
        conn: sqlite3.Connection,
        transaction_id: Optional[str] = None,
        order_by: str = "id",
    ) -> List[ExpenseSplit]:
        order_col = "rowid" if order_by == "rowid" else "id"
        if transaction_id is not None:
            rows = conn.execute(
                f"SELECT * FROM expense_splits WHERE transaction_id = ? ORDER BY {order_col};",
                (transaction_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT * FROM expense_splits ORDER BY {order_col};"
            ).fetchall()
        return [self._row_to_expense_split(r) for r in rows]

    def _insert_expense_split_conn(
        self, conn: sqlite3.Connection, sp: ExpenseSplit
    ) -> None:
        conn.execute(
            """
            INSERT INTO expense_splits (
                id, transaction_id, member_id, paid_by_member_id, share, settled
            ) VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                sp.id,
                sp.transaction_id,
                sp.member_id,
                sp.paid_by_member_id,
                int(sp.share),
                1 if sp.settled else 0,
            ),
        )

    def list_expense_splits(
        self, transaction_id: Optional[str] = None
    ) -> List[ExpenseSplit]:
        with self.connect() as conn:
            return self._list_expense_splits_conn(conn, transaction_id=transaction_id)

    def get_expense_split(self, split_id: str) -> Optional[ExpenseSplit]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM expense_splits WHERE id = ?;", (split_id,)
            ).fetchone()
            return self._row_to_expense_split(row) if row else None

    def create_expense_split(self, split: ExpenseSplit) -> ExpenseSplit:
        with self.transaction() as conn:
            self._insert_expense_split_conn(conn, split)
        return split

    def update_expense_split(self, split: ExpenseSplit) -> ExpenseSplit:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE expense_splits
                SET transaction_id = ?, member_id = ?, paid_by_member_id = ?, share = ?, settled = ?
                WHERE id = ?;
                """,
                (
                    split.transaction_id,
                    split.member_id,
                    split.paid_by_member_id,
                    int(split.share),
                    1 if split.settled else 0,
                    split.id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError(f"ExpenseSplit not found: {split.id!r}")
        return split

    def mark_expense_split_settled(
        self, split_id: str, settled: bool = True
    ) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "UPDATE expense_splits SET settled = ? WHERE id = ?;",
                (1 if settled else 0, split_id),
            )
            return cur.rowcount > 0

    def settle_split_pair(self, member_a: str, member_b: str) -> int:
        """Mark all unsettled splits between two household members as settled."""
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE expense_splits
                SET settled = 1
                WHERE settled = 0
                  AND (
                    (member_id = ? AND paid_by_member_id = ?)
                    OR (member_id = ? AND paid_by_member_id = ?)
                  );
                """,
                (member_a, member_b, member_b, member_a),
            )
            return cur.rowcount

    def delete_expense_split(self, split_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM expense_splits WHERE id = ?;", (split_id,)
            )
            return cur.rowcount > 0

    @staticmethod
    def _row_to_contribution(row: sqlite3.Row) -> Contribution:
        return Contribution(
            id=str(row["id"]),
            member_id=str(row["member_id"]),
            date=str(row["date"]),
            amount=int(row["amount"]),
            purpose=str(row["purpose"]),
        )

    def _list_contributions_conn(
        self, conn: sqlite3.Connection
    ) -> List[Contribution]:
        rows = conn.execute(
            "SELECT * FROM contributions ORDER BY sort_order, date, id;"
        ).fetchall()
        return [self._row_to_contribution(r) for r in rows]

    def _insert_contribution_conn(
        self, conn: sqlite3.Connection, ct: Contribution, sort_order: int
    ) -> None:
        conn.execute(
            """
            INSERT INTO contributions (id, member_id, date, amount, purpose, sort_order)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (ct.id, ct.member_id, ct.date, int(ct.amount), ct.purpose, sort_order),
        )

    def list_contributions(self) -> List[Contribution]:
        with self.connect() as conn:
            return self._list_contributions_conn(conn)

    def get_contribution(self, contribution_id: str) -> Optional[Contribution]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM contributions WHERE id = ?;", (contribution_id,)
            ).fetchone()
            return self._row_to_contribution(row) if row else None

    def create_contribution(
        self, contribution: Contribution, sort_order: Optional[int] = None
    ) -> Contribution:
        with self.transaction() as conn:
            order = (
                sort_order
                if sort_order is not None
                else int(
                    conn.execute(
                        "SELECT COALESCE(MAX(sort_order) + 1, 0) AS next_ord FROM contributions;"
                    ).fetchone()["next_ord"]
                )
            )
            self._insert_contribution_conn(conn, contribution, order)
        return contribution

    def update_contribution(self, contribution: Contribution) -> Contribution:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE contributions
                SET member_id = ?, date = ?, amount = ?, purpose = ?
                WHERE id = ?;
                """,
                (
                    contribution.member_id,
                    contribution.date,
                    int(contribution.amount),
                    contribution.purpose,
                    contribution.id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError(f"Contribution not found: {contribution.id!r}")
        return contribution

    def delete_contribution(self, contribution_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM contributions WHERE id = ?;", (contribution_id,)
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Expected Incomes CRUD (Student mode)
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_expected_income(row: sqlite3.Row) -> ExpectedIncome:
        return ExpectedIncome(
            id=str(row["id"]),
            title=str(row["title"]),
            amount=int(row["amount"]),
            expected_date=str(row["expected_date"]),
            received=bool(row["received"]),
        )

    def _list_expected_incomes_conn(
        self, conn: sqlite3.Connection, order_by: str = "expected_date, id"
    ) -> List[ExpectedIncome]:
        order_col = "rowid" if order_by == "rowid" else "expected_date, id"
        rows = conn.execute(
            f"SELECT * FROM expected_incomes ORDER BY {order_col};"
        ).fetchall()
        return [self._row_to_expected_income(r) for r in rows]

    def _insert_expected_income_conn(
        self, conn: sqlite3.Connection, ei: ExpectedIncome
    ) -> None:
        conn.execute(
            """
            INSERT INTO expected_incomes (id, title, amount, expected_date, received)
            VALUES (?, ?, ?, ?, ?);
            """,
            (
                ei.id,
                ei.title,
                int(ei.amount),
                ei.expected_date,
                1 if ei.received else 0,
            ),
        )

    def list_expected_incomes(self) -> List[ExpectedIncome]:
        with self.connect() as conn:
            return self._list_expected_incomes_conn(conn)

    def get_expected_income(self, income_id: str) -> Optional[ExpectedIncome]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM expected_incomes WHERE id = ?;", (income_id,)
            ).fetchone()
            return self._row_to_expected_income(row) if row else None

    def create_expected_income(self, income: ExpectedIncome) -> ExpectedIncome:
        with self.transaction() as conn:
            self._insert_expected_income_conn(conn, income)
        return income

    def update_expected_income(self, income: ExpectedIncome) -> ExpectedIncome:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE expected_incomes
                SET title = ?, amount = ?, expected_date = ?, received = ?
                WHERE id = ?;
                """,
                (
                    income.title,
                    int(income.amount),
                    income.expected_date,
                    1 if income.received else 0,
                    income.id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError(f"ExpectedIncome not found: {income.id!r}")
        return income

    def mark_expected_income_received(
        self, income_id: str, received: bool = True
    ) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "UPDATE expected_incomes SET received = ? WHERE id = ?;",
                (1 if received else 0, income_id),
            )
            return cur.rowcount > 0

    def delete_expected_income(self, income_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM expected_incomes WHERE id = ?;", (income_id,)
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Help Group CRUD & Hash-Chained Audit Log
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_hg_member(row: sqlite3.Row) -> HelpGroupMember:
        return HelpGroupMember(
            id=str(row["id"]), name=str(row["name"]), upi_id=row["upi_id"]
        )

    @staticmethod
    def _row_to_hg_request(row: sqlite3.Row) -> HelpRequest:
        return HelpRequest(
            id=str(row["id"]),
            requester_id=str(row["requester_id"]),
            requester_name=str(row["requester_name"]),
            purpose=str(row["purpose"]),
            amount=int(row["amount"]),
            created_at=str(row["created_at"]),
            status=row["status"],
        )

    @staticmethod
    def _row_to_hg_pledge(row: sqlite3.Row) -> HelpPledge:
        return HelpPledge(
            id=str(row["id"]),
            request_id=str(row["request_id"]),
            pledger_id=str(row["pledger_id"]),
            pledger_name=str(row["pledger_name"]),
            kind=row["kind"],
            amount=int(row["amount"]),
            repay_date=row["repay_date"],
            status=row["status"],
            created_at=str(row["created_at"]),
        )

    @staticmethod
    def _row_to_hg_log(row: sqlite3.Row) -> HelpLogEntry:
        return HelpLogEntry(
            seq=int(row["seq"]),
            timestamp=str(row["timestamp"]),
            action=str(row["action"]),
            payload=str(row["payload"]),
            prev_hash=str(row["prev_hash"]),
            hash=str(row["hash"]),
        )

    def _get_help_group_conn(
        self, conn: sqlite3.Connection, help_group_name: Optional[str] = None
    ) -> HelpGroupState:
        if help_group_name is None:
            s_row = conn.execute(
                "SELECT help_group_name FROM settings WHERE id = 1;"
            ).fetchone()
            help_group_name = str(s_row["help_group_name"]) if s_row else ""

        members = [
            self._row_to_hg_member(r)
            for r in conn.execute(
                "SELECT * FROM help_group_members ORDER BY sort_order, id;"
            ).fetchall()
        ]
        requests = [
            self._row_to_hg_request(r)
            for r in conn.execute(
                "SELECT * FROM help_group_requests ORDER BY sort_order, created_at, id;"
            ).fetchall()
        ]
        pledges = [
            self._row_to_hg_pledge(r)
            for r in conn.execute(
                "SELECT * FROM help_group_pledges ORDER BY rowid;"
            ).fetchall()
        ]
        log = [
            self._row_to_hg_log(r)
            for r in conn.execute("SELECT * FROM help_group_logs ORDER BY seq;").fetchall()
        ]
        return HelpGroupState(
            name=help_group_name,
            members=members,
            requests=requests,
            pledges=pledges,
            log=log,
        )

    def get_help_group(self) -> HelpGroupState:
        with self.connect() as conn:
            return self._get_help_group_conn(conn)

    def set_help_group_name(self, name: str) -> None:
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM settings WHERE id = 1;").fetchone()
            if row is None:
                self._save_settings_conn(
                    conn, Settings(), help_group_name=name, replace_consent_logs=False
                )
            else:
                conn.execute(
                    "UPDATE settings SET help_group_name = ? WHERE id = 1;", (name,)
                )

    def _insert_help_group_member_conn(
        self, conn: sqlite3.Connection, member: HelpGroupMember, sort_order: int
    ) -> None:
        conn.execute(
            """
            INSERT INTO help_group_members (id, name, upi_id, sort_order)
            VALUES (?, ?, ?, ?);
            """,
            (member.id, member.name, member.upi_id, sort_order),
        )

    def list_help_group_members(self) -> List[HelpGroupMember]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM help_group_members ORDER BY sort_order, id;"
            ).fetchall()
            return [self._row_to_hg_member(r) for r in rows]

    def upsert_help_group_member(
        self, member: HelpGroupMember, sort_order: Optional[int] = None
    ) -> HelpGroupMember:
        with self.transaction() as conn:
            existing = conn.execute(
                "SELECT sort_order FROM help_group_members WHERE id = ?;", (member.id,)
            ).fetchone()
            if existing is not None:
                order = sort_order if sort_order is not None else int(existing["sort_order"])
                conn.execute(
                    """
                    UPDATE help_group_members
                    SET name = ?, upi_id = ?, sort_order = ?
                    WHERE id = ?;
                    """,
                    (member.name, member.upi_id, order, member.id),
                )
            else:
                order = (
                    sort_order
                    if sort_order is not None
                    else int(
                        conn.execute(
                            "SELECT COALESCE(MAX(sort_order) + 1, 0) AS next_ord FROM help_group_members;"
                        ).fetchone()["next_ord"]
                    )
                )
                self._insert_help_group_member_conn(conn, member, order)
        return member

    def delete_help_group_member(self, member_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM help_group_members WHERE id = ?;", (member_id,)
            )
            return cur.rowcount > 0

    def _insert_help_request_conn(
        self, conn: sqlite3.Connection, req: HelpRequest, sort_order: int
    ) -> None:
        conn.execute(
            """
            INSERT INTO help_group_requests (
                id, requester_id, requester_name, purpose, amount, created_at, status, sort_order
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                req.id,
                req.requester_id,
                req.requester_name,
                req.purpose,
                int(req.amount),
                req.created_at,
                req.status,
                sort_order,
            ),
        )

    def list_help_requests(self) -> List[HelpRequest]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM help_group_requests ORDER BY sort_order, created_at, id;"
            ).fetchall()
            return [self._row_to_hg_request(r) for r in rows]

    def get_help_request(self, request_id: str) -> Optional[HelpRequest]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM help_group_requests WHERE id = ?;", (request_id,)
            ).fetchone()
            return self._row_to_hg_request(row) if row else None

    def create_help_request(
        self, req: HelpRequest, sort_order: Optional[int] = None
    ) -> HelpRequest:
        with self.transaction() as conn:
            order = (
                sort_order
                if sort_order is not None
                else int(
                    conn.execute(
                        "SELECT COALESCE(MAX(sort_order) + 1, 0) AS next_ord FROM help_group_requests;"
                    ).fetchone()["next_ord"]
                )
            )
            self._insert_help_request_conn(conn, req, order)
        return req

    def update_help_request(self, req: HelpRequest) -> HelpRequest:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE help_group_requests
                SET requester_id = ?, requester_name = ?, purpose = ?, amount = ?, created_at = ?, status = ?
                WHERE id = ?;
                """,
                (
                    req.requester_id,
                    req.requester_name,
                    req.purpose,
                    int(req.amount),
                    req.created_at,
                    req.status,
                    req.id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError(f"HelpRequest not found: {req.id!r}")
        return req

    def delete_help_request(self, request_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM help_group_requests WHERE id = ?;", (request_id,)
            )
            return cur.rowcount > 0

    def _insert_help_pledge_conn(
        self, conn: sqlite3.Connection, pl: HelpPledge
    ) -> None:
        conn.execute(
            """
            INSERT INTO help_group_pledges (
                id, request_id, pledger_id, pledger_name, kind, amount, repay_date, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                pl.id,
                pl.request_id,
                pl.pledger_id,
                pl.pledger_name,
                pl.kind,
                int(pl.amount),
                pl.repay_date,
                pl.status,
                pl.created_at,
            ),
        )

    def list_help_pledges(
        self, request_id: Optional[str] = None
    ) -> List[HelpPledge]:
        with self.connect() as conn:
            if request_id is not None:
                rows = conn.execute(
                    "SELECT * FROM help_group_pledges WHERE request_id = ? ORDER BY created_at, id;",
                    (request_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM help_group_pledges ORDER BY created_at, id;"
                ).fetchall()
            return [self._row_to_hg_pledge(r) for r in rows]

    def get_help_pledge(self, pledge_id: str) -> Optional[HelpPledge]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM help_group_pledges WHERE id = ?;", (pledge_id,)
            ).fetchone()
            return self._row_to_hg_pledge(row) if row else None

    def create_help_pledge(self, pledge: HelpPledge) -> HelpPledge:
        with self.transaction() as conn:
            self._insert_help_pledge_conn(conn, pledge)
        return pledge

    def update_help_pledge(self, pledge: HelpPledge) -> HelpPledge:
        with self.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE help_group_pledges
                SET request_id = ?, pledger_id = ?, pledger_name = ?, kind = ?,
                    amount = ?, repay_date = ?, status = ?, created_at = ?
                WHERE id = ?;
                """,
                (
                    pledge.request_id,
                    pledge.pledger_id,
                    pledge.pledger_name,
                    pledge.kind,
                    int(pledge.amount),
                    pledge.repay_date,
                    pledge.status,
                    pledge.created_at,
                    pledge.id,
                ),
            )
            if cur.rowcount == 0:
                raise LookupError(f"HelpPledge not found: {pledge.id!r}")
        return pledge

    def delete_help_pledge(self, pledge_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM help_group_pledges WHERE id = ?;", (pledge_id,)
            )
            return cur.rowcount > 0

    def list_help_logs(self) -> List[HelpLogEntry]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM help_group_logs ORDER BY seq;"
            ).fetchall()
            return [self._row_to_hg_log(r) for r in rows]

    def append_help_log(
        self,
        action: str,
        payload_obj: Any,
        timestamp: Optional[str] = None,
    ) -> HelpLogEntry:
        """Append a SHA-256 hash-chained entry to help_group_logs atomically."""
        with self.transaction() as conn:
            existing = [
                self._row_to_hg_log(r)
                for r in conn.execute(
                    "SELECT * FROM help_group_logs ORDER BY seq;"
                ).fetchall()
            ]
            updated = append_help_log_entry(
                existing, action, payload_obj, timestamp=timestamp
            )
            new_entry = updated[-1]
            conn.execute(
                """
                INSERT INTO help_group_logs (seq, timestamp, action, payload, prev_hash, hash)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    int(new_entry.seq),
                    new_entry.timestamp,
                    new_entry.action,
                    new_entry.payload,
                    new_entry.prev_hash,
                    new_entry.hash,
                ),
            )
            return new_entry

    # ------------------------------------------------------------------
    # Persistent Scheme Checklists
    # ------------------------------------------------------------------

    def get_scheme_checklists(self) -> Dict[str, bool]:
        """Return all scheme checklist items keyed as 'scheme_id:doc_key' -> bool."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT scheme_id, doc_key, checked FROM scheme_checklists ORDER BY scheme_id, doc_key;"
            ).fetchall()
            return {
                f"{r['scheme_id']}:{r['doc_key']}": bool(r["checked"])
                for r in rows
            }

    def get_scheme_checklist(self, scheme_id: str) -> Dict[str, bool]:
        """Return checklist items for a single scheme keyed as doc_key -> bool."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT doc_key, checked FROM scheme_checklists WHERE scheme_id = ? ORDER BY doc_key;",
                (scheme_id,),
            ).fetchall()
            return {str(r["doc_key"]): bool(r["checked"]) for r in rows}

    def is_scheme_doc_checked(self, scheme_id: str, doc_key: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT checked FROM scheme_checklists WHERE scheme_id = ? AND doc_key = ?;",
                (scheme_id, doc_key),
            ).fetchone()
            return bool(row["checked"]) if row else False

    def set_scheme_doc_checked(
        self,
        scheme_id: str,
        doc_key: str,
        checked: bool,
        updated_at: Optional[str] = None,
    ) -> None:
        ts = updated_at or _utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO scheme_checklists (scheme_id, doc_key, checked, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(scheme_id, doc_key) DO UPDATE SET
                    checked = excluded.checked,
                    updated_at = excluded.updated_at;
                """,
                (scheme_id, doc_key, 1 if checked else 0, ts),
            )

    def toggle_scheme_doc_checked(self, scheme_id: str, doc_key: str) -> bool:
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT checked FROM scheme_checklists WHERE scheme_id = ? AND doc_key = ?;",
                (scheme_id, doc_key),
            ).fetchone()
            new_val = not bool(row["checked"]) if row else True
            conn.execute(
                """
                INSERT INTO scheme_checklists (scheme_id, doc_key, checked, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(scheme_id, doc_key) DO UPDATE SET
                    checked = excluded.checked,
                    updated_at = excluded.updated_at;
                """,
                (scheme_id, doc_key, 1 if new_val else 0, _utc_now_iso()),
            )
            return new_val

    def save_scheme_checklists(self, checklists: Dict[str, bool]) -> None:
        with self.transaction() as conn:
            self._save_scheme_checklists_conn(conn, checklists)

    @staticmethod
    def _save_scheme_checklists_conn(
        conn: sqlite3.Connection, checklists: Dict[str, bool]
    ) -> None:
        conn.execute("DELETE FROM scheme_checklists;")
        ts = _utc_now_iso()
        for flat_key, checked in checklists.items():
            scheme_id, doc_key = _parse_checklist_key(flat_key)
            conn.execute(
                """
                INSERT INTO scheme_checklists (scheme_id, doc_key, checked, updated_at)
                VALUES (?, ?, ?, ?);
                """,
                (scheme_id, doc_key, 1 if checked else 0, ts),
            )

    # ------------------------------------------------------------------
    # JSON Backup Export / Restore
    # ------------------------------------------------------------------

    def export_backup_json(
        self, exported_at: Optional[str] = None, record_timestamp: bool = False
    ) -> str:
        """Export current SQLite state + scheme checklists to React-compatible JSON."""
        ts = exported_at or _utc_now_iso()
        with self.transaction() as conn:
            state = self._load_app_state_from_conn(conn)
            rows = conn.execute(
                "SELECT scheme_id, doc_key, checked FROM scheme_checklists ORDER BY scheme_id, doc_key;"
            ).fetchall()
            checklists = {
                f"{r['scheme_id']}:{r['doc_key']}": bool(r["checked"]) for r in rows
            }
            if record_timestamp:
                state.settings.last_backup_at = ts
                self._save_settings_conn(
                    conn,
                    state.settings,
                    app_version=state.version,
                    help_group_name=state.help_group.name,
                    replace_consent_logs=False,
                )
        return export_state_as_json(
            state,
            scheme_checklists=checklists if checklists else None,
            exported_at=ts,
        )

    def import_backup_json(
        self, json_text: str, mark_backup_restored: bool = False
    ) -> Tuple[AppState, Dict[str, bool]]:
        """Validate and atomically restore a React or Python JSON backup into SQLite."""
        state, checklists = parse_imported_backup(json_text)
        if mark_backup_restored:
            state.settings.last_backup_at = _utc_now_iso()

        with self.transaction() as conn:
            self._save_app_state_conn(conn, state)
            self._save_scheme_checklists_conn(conn, checklists)

        return state, checklists
