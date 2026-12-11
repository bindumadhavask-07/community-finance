"""Comprehensive Stage 2 tests for SQLite schema, database, repository, and backup/restore."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from community_finance.core.calculations import (
    compute_balances,
    compute_cover_snapshot,
    compute_household_summary,
    compute_student_projection,
)
from community_finance.core.demo_data import (
    build_demo_household_state,
    build_demo_student_state,
    build_demo_worker_state,
)
from community_finance.core.hash_chain import verify_help_log_chain
from community_finance.core.models import (
    Account,
    AppState,
    CashCount,
    Contribution,
    DatedAmount,
    DayLog,
    ExpectedIncome,
    ExpenseSplit,
    HelpGroupMember,
    HelpPledge,
    HelpRequest,
    HouseholdMember,
    IncomeSource,
    Obligation,
    ReserveMove,
    Settings,
    Transaction,
    WageClaim,
    create_empty_state,
)
from community_finance.db import (
    CURRENT_SCHEMA_VERSION,
    FinanceRepository,
    export_state_as_json,
    get_schema_version,
    initialize_database,
    open_connection,
    parse_imported_backup,
    parse_imported_state,
    transaction_scope,
)


class TestDatabaseInitializationAndPersistence(unittest.TestCase):
    def test_file_database_initializes_wal_fk_and_persists_across_reopen(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "nested" / "cf.db"
            created_path = initialize_database(db_path)
            self.assertEqual(created_path, db_path)
            self.assertTrue(db_path.exists())

            # Idempotent re-init
            initialize_database(db_path)

            conn = open_connection(db_path)
            try:
                self.assertEqual(get_schema_version(conn), CURRENT_SCHEMA_VERSION)
                fk_val = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
                jm_val = conn.execute("PRAGMA journal_mode;").fetchone()[0]
                self.assertEqual(fk_val, 1)
                self.assertEqual(str(jm_val).lower(), "wal")
            finally:
                conn.close()

            # Persist state in first repo instance, close/discard, read in new instance
            worker = build_demo_worker_state(reference_date="2026-06-15")
            repo1 = FinanceRepository(db_path)
            repo1.save_app_state(worker)
            repo1.set_scheme_doc_checked("eshram", "doc_id_card", True)

            repo2 = FinanceRepository(db_path)
            loaded = repo2.load_app_state()
            self.assertEqual(loaded, worker)
            self.assertTrue(repo2.is_scheme_doc_checked("eshram", "doc_id_card"))

    def test_empty_db_returns_default_state_and_ensure_initialized_persists(self) -> None:
        with FinanceRepository(":memory:") as repo:
            empty = repo.load_app_state()
            self.assertEqual(empty, create_empty_state())
            seeded = repo.ensure_initialized_state()
            self.assertEqual(seeded, create_empty_state())
            self.assertEqual(len(repo.list_accounts()), 2)
            self.assertEqual(len(repo.list_income_sources()), 5)

    def test_all_three_demo_modes_round_trip_and_preserve_stage1_calculations(self) -> None:
        ref_date = "2026-06-15"
        for builder in (
            build_demo_worker_state,
            build_demo_household_state,
            build_demo_student_state,
        ):
            original = builder(reference_date=ref_date)
            with self.subTest(mode=original.settings.mode):
                with FinanceRepository(":memory:") as repo:
                    repo.save_app_state(original)
                    loaded = repo.load_app_state()
                    self.assertEqual(loaded, original)

                    if loaded.help_group.log:
                        self.assertTrue(verify_help_log_chain(loaded.help_group.log))

                    self.assertEqual(
                        compute_balances(loaded.accounts, loaded.transactions, ref_date),
                        compute_balances(original.accounts, original.transactions, ref_date),
                    )
                    snap_loaded = compute_cover_snapshot(loaded, ref_date)
                    snap_orig = compute_cover_snapshot(original, ref_date)
                    self.assertEqual(snap_loaded, snap_orig)
                    self.assertEqual(
                        compute_household_summary(loaded, ref_date),
                        compute_household_summary(original, ref_date),
                    )
                    self.assertEqual(
                        compute_student_projection(
                            snap_loaded.balances.total_a,
                            snap_loaded.daily_essential,
                            loaded.obligations,
                            loaded.expected_incomes,
                            ref_date,
                        ),
                        compute_student_projection(
                            snap_orig.balances.total_a,
                            snap_orig.daily_essential,
                            original.obligations,
                            original.expected_incomes,
                            ref_date,
                        ),
                    )


class TestRepositoryCRUD(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = FinanceRepository(":memory:")
        self.repo.ensure_initialized_state()

    def tearDown(self) -> None:
        self.repo.close()

    def test_settings_and_consent_logs_crud(self) -> None:
        updated = self.repo.update_settings(
            mode="household",
            language="kn",
            text_size="large",
            cover_target_days=14,
            lean_months=[6, 7, 8],
            onboarding_completed=True,
        )
        self.assertEqual(updated.mode, "household")
        self.assertEqual(updated.language, "kn")
        self.assertEqual(updated.lean_months, [6, 7, 8])

        entry = self.repo.add_consent_entry("User accepted offline storage", "2026-06-15T10:00:00Z")
        logs = self.repo.list_consent_logs()
        self.assertEqual(logs, [entry])

        s2 = Settings(mode="student", language="hi", starting_daily_essential=18000)
        self.repo.save_settings(s2, app_version=2, help_group_name="Hostel Circle", replace_consent_logs=False)
        loaded_settings = self.repo.get_settings()
        self.assertEqual(loaded_settings.mode, "student")
        self.assertEqual(loaded_settings.language, "hi")
        self.assertEqual(loaded_settings.consent_log, [entry])
        self.assertEqual(self.repo.get_help_group().name, "Hostel Circle")

    def test_accounts_and_transactions_crud_with_filters(self) -> None:
        bank = Account(id="acc_bank", type="bank", name="Jan Dhan", opening_balance=50000, member_id="mem_me")
        self.repo.create_account(bank)
        self.assertEqual(self.repo.get_account("acc_bank"), bank)

        bank_updated = Account(id="acc_bank", type="bank", name="SBI Savings", opening_balance=75000)
        self.repo.update_account(bank_updated)
        self.assertEqual(self.repo.get_account("acc_bank"), bank_updated)

        upserted = Account(id="acc_bank", type="bank", name="SBI Main", opening_balance=80000)
        self.repo.upsert_account(upserted)
        self.assertEqual(self.repo.get_account("acc_bank"), upserted)

        tx1 = Transaction(
            id="tx_1",
            occurred_at="2026-06-14T10:00:00",
            type="income",
            amount=60000,
            account_id="acc_cash",
            category_id="wage",
            source_id="src_wage",
            is_essential=False,
            note="Site work",
            entry_method="tap",
            dedupe_key="k1",
        )
        tx2 = Transaction(
            id="tx_2",
            occurred_at="2026-06-15T12:00:00",
            type="expense",
            amount=15000,
            account_id="acc_bank",
            category_id="food",
            is_essential=True,
            note="Lunch",
            entry_method="voice",
            dedupe_key="k2",
            paid_by_member_id="mem_me",
        )
        self.repo.create_transaction(tx1)
        self.repo.create_transaction(tx2)

        self.assertEqual(self.repo.get_transaction("tx_2"), tx2)
        self.assertEqual(self.repo.list_transactions(account_id="acc_bank"), [tx2])
        self.assertEqual(self.repo.list_transactions(tx_type="income"), [tx1])
        self.assertEqual(self.repo.list_transactions(start_date="2026-06-15"), [tx2])
        self.assertEqual(self.repo.list_transactions(limit=1, offset=1), [tx2])

        tx2_edit = Transaction(**{**tx2.__dict__, "amount": 18000, "note": "Lunch + tea"})
        self.repo.update_transaction(tx2_edit)
        self.assertEqual(self.repo.get_transaction("tx_2"), tx2_edit)

        self.assertTrue(self.repo.delete_transaction("tx_2"))
        self.assertIsNone(self.repo.get_transaction("tx_2"))
        self.assertFalse(self.repo.delete_transaction("nonexistent"))

        self.assertTrue(self.repo.delete_account("acc_bank"))
        self.assertIsNone(self.repo.get_account("acc_bank"))

    def test_income_sources_day_logs_cash_counts_reserve_and_obligations_crud(self) -> None:
        src = IncomeSource(id="src_custom", name="Tailoring", kind="gig")
        self.repo.upsert_income_source(src)
        self.assertEqual(self.repo.get_income_source("src_custom"), src)
        self.assertTrue(self.repo.delete_income_source("src_custom"))

        dl = DayLog(date="2026-06-15", status="worked")
        self.repo.upsert_day_log(dl)
        self.assertEqual(self.repo.get_day_log("2026-06-15"), dl)
        self.repo.upsert_day_log(DayLog(date="2026-06-15", status="no_work"))
        self.assertEqual(self.repo.get_day_log("2026-06-15"), DayLog(date="2026-06-15", status="no_work"))
        self.assertTrue(self.repo.delete_day_log("2026-06-15"))

        cc = CashCount(id="cc_1", date="2026-06-15", counted=45000, expected=50000, difference=5000, tag="spent")
        adj = Transaction(
            id="tx_adj_1",
            occurred_at="2026-06-15T20:00:00",
            type="adjustment",
            amount=-5000,
            account_id="acc_cash",
            category_id="cash_adjustment",
            is_essential=False,
            note="Cash count",
            entry_method="cashcount",
            dedupe_key="adj1",
        )
        self.repo.record_cash_count_with_adjustment(cc, adj)
        self.assertEqual(self.repo.get_cash_count("cc_1"), cc)
        self.assertEqual(self.repo.get_transaction("tx_adj_1"), adj)
        cc_upd = CashCount(id="cc_1", date="2026-06-15", counted=46000, expected=50000, difference=4000, tag="gave")
        self.repo.update_cash_count(cc_upd)
        self.assertEqual(self.repo.get_cash_count("cc_1"), cc_upd)
        self.assertTrue(self.repo.delete_cash_count("cc_1"))

        rm = ReserveMove(id="rm_1", date="2026-06-15", amount=20000, note="Good day")
        self.repo.create_reserve_move(rm)
        self.assertEqual(self.repo.get_reserve_move("rm_1"), rm)
        rm_upd = ReserveMove(id="rm_1", date="2026-06-15", amount=25000, note="Updated")
        self.repo.update_reserve_move(rm_upd)
        self.assertEqual(self.repo.get_reserve_move("rm_1"), rm_upd)
        self.assertTrue(self.repo.delete_reserve_move("rm_1"))

        ob = Obligation(
            id="ob_1",
            title="Electricity",
            amount=35000,
            due_date="2026-06-20",
            recurrence="monthly",
            is_essential=True,
            paid=False,
        )
        self.repo.create_obligation(ob)
        self.assertEqual(self.repo.list_obligations(include_paid=False), [ob])
        self.assertTrue(self.repo.mark_obligation_paid("ob_1", True))
        self.assertEqual(self.repo.list_obligations(include_paid=False), [])
        self.assertEqual(len(self.repo.list_obligations(include_paid=True)), 1)
        self.assertTrue(self.repo.delete_obligation("ob_1"))

    def test_wage_claims_crud_and_children(self) -> None:
        wc = WageClaim(
            id="wc_1",
            employer_name="Mahesh Builders",
            rate_per_day=65000,
            days_worked=["2026-06-10", "2026-06-11"],
            advances=[DatedAmount(date="2026-06-10", amount=20000)],
            payments=[],
            promised_date="2026-06-14",
            status="open",
        )
        self.repo.create_wage_claim(wc)
        self.assertEqual(self.repo.get_wage_claim("wc_1"), wc)

        self.repo.add_wage_claim_work_day("wc_1", "2026-06-12")
        self.repo.add_wage_claim_work_day("wc_1", "2026-06-12")  # duplicate ignored cleanly
        self.repo.add_wage_claim_entry("wc_1", "payment", DatedAmount(date="2026-06-14", amount=50000))
        loaded = self.repo.get_wage_claim("wc_1")
        assert loaded is not None
        self.assertEqual(loaded.days_worked, ["2026-06-10", "2026-06-11", "2026-06-12"])
        self.assertEqual(loaded.payments, [DatedAmount(date="2026-06-14", amount=50000)])

        self.assertTrue(self.repo.remove_wage_claim_work_day("wc_1", "2026-06-11"))
        loaded2 = self.repo.get_wage_claim("wc_1")
        assert loaded2 is not None
        self.assertEqual(loaded2.days_worked, ["2026-06-10", "2026-06-12"])

        wc_settled = WageClaim(
            id="wc_1",
            employer_name="Mahesh Builders",
            rate_per_day=65000,
            days_worked=["2026-06-10"],
            advances=[],
            payments=[DatedAmount(date="2026-06-15", amount=65000)],
            promised_date="2026-06-14",
            status="settled",
        )
        self.repo.update_wage_claim(wc_settled)
        self.assertEqual(self.repo.get_wage_claim("wc_1"), wc_settled)
        self.assertTrue(self.repo.delete_wage_claim("wc_1"))

    def test_household_student_help_group_and_checklists_crud(self) -> None:
        m2 = HouseholdMember(id="mem_2", name="Ravi", role="earner", upi_id="ravi@upi")
        self.repo.upsert_household_member(m2)
        self.assertEqual(self.repo.get_household_member("mem_2"), m2)

        self.repo.set_category_budget("groceries", 800000)
        self.assertEqual(self.repo.get_category_budgets()["groceries"], 800000)
        self.assertTrue(self.repo.delete_category_budget("groceries"))

        tx = Transaction(
            id="tx_split_parent",
            occurred_at="2026-06-15T11:00:00",
            type="expense",
            amount=100000,
            account_id="acc_upi",
            category_id="groceries",
            is_essential=True,
            note="Rice bag",
            entry_method="tap",
            dedupe_key="sp1",
            paid_by_member_id="mem_me",
        )
        self.repo.create_transaction(tx)
        split = ExpenseSplit(
            id="sp_1",
            transaction_id="tx_split_parent",
            member_id="mem_2",
            paid_by_member_id="mem_me",
            share=50000,
            settled=False,
        )
        self.repo.create_expense_split(split)
        self.assertEqual(self.repo.get_expense_split("sp_1"), split)
        self.assertTrue(self.repo.mark_expense_split_settled("sp_1", True))
        self.assertTrue(self.repo.get_expense_split("sp_1").settled)  # type: ignore[union-attr]

        ct = Contribution(id="ct_1", member_id="mem_2", date="2026-06-15", amount=250000, purpose="Rent")
        self.repo.create_contribution(ct)
        self.assertEqual(self.repo.get_contribution("ct_1"), ct)
        self.assertTrue(self.repo.delete_contribution("ct_1"))

        ei = ExpectedIncome(id="ei_1", title="Scholarship", amount=300000, expected_date="2026-06-25", received=False)
        self.repo.create_expected_income(ei)
        self.assertTrue(self.repo.mark_expected_income_received("ei_1", True))
        self.assertTrue(self.repo.get_expected_income("ei_1").received)  # type: ignore[union-attr]
        self.assertTrue(self.repo.delete_expected_income("ei_1"))

        # Help group + hash-chained log
        self.repo.set_help_group_name("Ward 4 Circle")
        hgm = HelpGroupMember(id="hg_2", name="Lakshmi", upi_id="lakshmi@upi")
        self.repo.upsert_help_group_member(hgm)
        req = HelpRequest(
            id="req_1",
            requester_id="hg_me",
            requester_name="Me",
            purpose="Clinic",
            amount=60000,
            created_at="2026-06-15T09:00:00Z",
            status="open",
        )
        self.repo.create_help_request(req)
        pl = HelpPledge(
            id="pl_1",
            request_id="req_1",
            pledger_id="hg_2",
            pledger_name="Lakshmi",
            kind="zero_loan",
            amount=40000,
            repay_date="2026-06-30",
            status="confirmed",
            created_at="2026-06-15T10:00:00Z",
        )
        self.repo.create_help_pledge(pl)
        self.repo.append_help_log("GROUP_CREATED", {"name": "Ward 4 Circle"}, "2026-06-15T08:00:00Z")
        self.repo.append_help_log("REQUEST_POSTED", {"requestId": "req_1"}, "2026-06-15T09:00:00Z")
        hg_state = self.repo.get_help_group()
        self.assertEqual(hg_state.name, "Ward 4 Circle")
        self.assertEqual(len(hg_state.log), 2)
        self.assertTrue(verify_help_log_chain(hg_state.log))

        # Scheme checklists
        self.assertFalse(self.repo.is_scheme_doc_checked("bocw", "doc_work_90_days"))
        self.assertTrue(self.repo.toggle_scheme_doc_checked("bocw", "doc_work_90_days"))
        self.assertTrue(self.repo.is_scheme_doc_checked("bocw", "doc_work_90_days"))
        self.assertEqual(self.repo.get_scheme_checklist("bocw"), {"doc_work_90_days": True})
        self.assertFalse(self.repo.toggle_scheme_doc_checked("bocw", "doc_work_90_days"))

    def test_update_nonexistent_raises_lookup_error(self) -> None:
        with self.assertRaises(LookupError):
            self.repo.update_account(Account(id="missing", type="cash", name="X", opening_balance=0))
        with self.assertRaises(LookupError):
            self.repo.update_obligation(
                Obligation(
                    id="missing",
                    title="X",
                    amount=100,
                    due_date="2026-06-15",
                    recurrence="once",
                    is_essential=True,
                    paid=False,
                )
            )


class TestTransactionsRollbackAndForeignKeys(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = FinanceRepository(":memory:")
        self.repo.ensure_initialized_state()

    def tearDown(self) -> None:
        self.repo.close()

    def test_explicit_transaction_and_nested_savepoint_rollback(self) -> None:
        with self.assertRaises(RuntimeError):
            with self.repo.transaction():
                self.repo.create_obligation(
                    Obligation(
                        id="ob_roll",
                        title="Should rollback",
                        amount=10000,
                        due_date="2026-06-20",
                        recurrence="once",
                        is_essential=True,
                        paid=False,
                    )
                )
                raise RuntimeError("Simulated mid-transaction failure")

        self.assertIsNone(self.repo.get_obligation("ob_roll"))

        # Nested savepoint rollback inside outer transaction preserves outer work
        with self.repo.transaction() as conn:
            conn.execute(
                "INSERT INTO reserve_moves (id, date, amount, note) VALUES ('rm_keep', '2026-06-15', 5000, 'keep');"
            )
            with self.assertRaises(ValueError):
                with transaction_scope(conn):
                    conn.execute(
                        "INSERT INTO reserve_moves (id, date, amount, note) VALUES ('rm_drop', '2026-06-15', 5000, 'drop');"
                    )
                    raise ValueError("Inner savepoint failure")

        self.assertIsNotNone(self.repo.get_reserve_move("rm_keep"))
        self.assertIsNone(self.repo.get_reserve_move("rm_drop"))

    def test_foreign_key_restrict_cascade_and_check_constraints(self) -> None:
        # 1. FK violation: transaction referencing nonexistent account
        bad_tx = Transaction(
            id="tx_bad_acc",
            occurred_at="2026-06-15T10:00:00",
            type="expense",
            amount=5000,
            account_id="acc_does_not_exist",
            category_id="food",
            is_essential=True,
            note="bad",
            entry_method="tap",
            dedupe_key="bad1",
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.create_transaction(bad_tx)

        # 2. Atomic rollback of record_cash_count_with_adjustment when adjustment tx fails FK
        cc = CashCount(id="cc_atomic", date="2026-06-15", counted=1000, expected=2000, difference=1000, tag="spent")
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.record_cash_count_with_adjustment(cc, bad_tx)
        self.assertIsNone(self.repo.get_cash_count("cc_atomic"))

        # 3. ON DELETE RESTRICT: cannot delete acc_cash while transactions reference it
        good_tx = Transaction(**{**bad_tx.__dict__, "id": "tx_good", "account_id": "acc_cash"})
        self.repo.create_transaction(good_tx)
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.delete_account("acc_cash")

        # 4. ON DELETE CASCADE: deleting transaction removes expense_splits
        self.repo.create_expense_split(
            ExpenseSplit(
                id="sp_cas",
                transaction_id="tx_good",
                member_id="mem_2",
                paid_by_member_id="mem_me",
                share=2500,
                settled=False,
            )
        )
        self.assertTrue(self.repo.delete_transaction("tx_good"))
        self.assertIsNone(self.repo.get_expense_split("sp_cas"))

        # 5. ON DELETE CASCADE: wage_claim -> days & entries
        self.repo.create_wage_claim(
            WageClaim(
                id="wc_cas",
                employer_name="Boss",
                rate_per_day=50000,
                days_worked=["2026-06-15"],
                advances=[DatedAmount(date="2026-06-15", amount=10000)],
            )
        )
        self.assertTrue(self.repo.delete_wage_claim("wc_cas"))
        with self.repo.connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM wage_claim_days;").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM wage_claim_entries;").fetchone()[0], 0)

        # 6. ON DELETE CASCADE: help_group_request -> pledges
        self.repo.create_help_request(
            HelpRequest(
                id="req_cas",
                requester_id="hg_me",
                requester_name="Me",
                purpose="Test",
                amount=10000,
                created_at="2026-06-15T10:00:00Z",
            )
        )
        self.repo.create_help_pledge(
            HelpPledge(
                id="pl_cas",
                request_id="req_cas",
                pledger_id="hg_2",
                pledger_name="Friend",
                kind="gift",
                amount=10000,
                status="confirmed",
                created_at="2026-06-15T10:05:00Z",
            )
        )
        self.assertTrue(self.repo.delete_help_request("req_cas"))
        self.assertIsNone(self.repo.get_help_pledge("pl_cas"))

        # 7. CHECK constraint: negative obligation amount rejected
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.create_obligation(
                Obligation(
                    id="ob_neg",
                    title="Bad",
                    amount=-100,
                    due_date="2026-06-20",
                    recurrence="once",
                    is_essential=True,
                    paid=False,
                )
            )

    def test_save_app_state_rolls_back_atomically_on_fk_error(self) -> None:
        valid_state = build_demo_worker_state(reference_date="2026-06-15")
        self.repo.save_app_state(valid_state)

        broken_state = build_demo_worker_state(reference_date="2026-06-15")
        broken_state.transactions.append(
            Transaction(
                id="tx_orphan",
                occurred_at="2026-06-15T10:00:00",
                type="expense",
                amount=1000,
                account_id="acc_missing",
                category_id="food",
                is_essential=True,
                note="orphan",
                entry_method="tap",
                dedupe_key="orp",
            )
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.repo.save_app_state(broken_state)

        # Previous valid state must remain completely intact
        self.assertEqual(self.repo.load_app_state(), valid_state)


class TestBackupRestoreAndLegacyReactCompatibility(unittest.TestCase):
    def test_backup_export_and_restore_round_trip_with_checklists(self) -> None:
        worker = build_demo_worker_state(reference_date="2026-06-15")
        with FinanceRepository(":memory:") as repo1:
            repo1.save_app_state(worker)
            repo1.set_scheme_doc_checked("eshram", "doc_id_card", True)
            repo1.set_scheme_doc_checked("pmjjby_pmsby", "doc_bank_passbook", True)
            backup_json = repo1.export_backup_json(
                exported_at="2026-06-15T18:00:00Z", record_timestamp=True
            )
            self.assertEqual(repo1.get_settings().last_backup_at, "2026-06-15T18:00:00Z")

        with FinanceRepository(":memory:") as repo2:
            restored_state, checklists = repo2.import_backup_json(
                backup_json, mark_backup_restored=True
            )
            self.assertIsNotNone(restored_state.settings.last_backup_at)
            # Clear last_backup_at only for structural equality against initial demo state
            restored_state.settings.last_backup_at = None
            self.assertEqual(restored_state, worker)
            self.assertEqual(
                checklists,
                {"eshram:doc_id_card": True, "pmjjby_pmsby:doc_bank_passbook": True},
            )
            self.assertTrue(repo2.is_scheme_doc_checked("eshram", "doc_id_card"))
            self.assertTrue(repo2.is_scheme_doc_checked("pmjjby_pmsby", "doc_bank_passbook"))

    def test_invalid_json_and_malformed_backups_rejected_safely(self) -> None:
        bad_payloads = [
            "",
            "{not valid json",
            "[]",
            '"just a string"',
            json.dumps({"app": "Community Finance"}),
            json.dumps({"accounts": [], "transactions": []}),  # missing settings
            json.dumps({"accounts": [{"id": "a1", "type": "crypto"}], "transactions": [], "settings": {}}),
            json.dumps({"accounts": [{"id": "a1", "type": "cash", "openingBalance": 12.5}], "transactions": [], "settings": {}}),
            json.dumps({"accounts": [{"id": "a1", "type": "cash", "openingBalance": True}], "transactions": [], "settings": {}}),
            json.dumps({"accounts": [{"type": "cash"}], "transactions": [], "settings": {}}),  # missing id
            json.dumps({
                "accounts": [{"id": "acc_cash", "type": "cash", "openingBalance": 0}],
                "transactions": [{"id": "t1", "type": "expense", "amount": 100, "accountId": "acc_cash"}],  # missing occurredAt
                "settings": {},
            }),
            json.dumps({
                "accounts": [{"id": "acc_cash", "type": "cash", "openingBalance": 0}],
                "transactions": [],
                "obligations": [{"id": "ob1", "title": "Rent", "amount": -500, "dueDate": "2026-06-15"}],
                "settings": {},
            }),
            json.dumps({
                "accounts": [{"id": "acc_cash", "type": "cash", "openingBalance": 0}],
                "transactions": [],
                "settings": {"coverTargetDays": "seven"},
            }),
        ]

        for payload in bad_payloads:
            with self.subTest(payload=payload[:60]):
                with self.assertRaises(ValueError):
                    parse_imported_backup(payload)
                self.assertIsNone(parse_imported_state(payload))

        # Verify failed import leaves existing DB untouched
        with FinanceRepository(":memory:") as repo:
            repo.ensure_initialized_state()
            repo.create_obligation(
                Obligation(
                    id="existing_ob",
                    title="Keep me",
                    amount=50000,
                    due_date="2026-06-20",
                    recurrence="once",
                    is_essential=True,
                    paid=False,
                )
            )
            with self.assertRaises(ValueError):
                repo.import_backup_json("{corrupt")
            self.assertIsNotNone(repo.get_obligation("existing_ob"))

    def test_react_legacy_appstate_formats_compatible(self) -> None:
        # 1. Wrapped React backup omitting newer/optional fields and using React checklist keys
        react_wrapped = {
            "exportedAt": "2026-06-15T12:00:00.000Z",
            "app": "Community Finance",
            "data": {
                "version": 1,
                "accounts": [
                    {"id": "acc_cash", "type": "cash", "name": "Cash", "openingBalance": 50000},
                    {"id": "acc_upi", "type": "upi", "name": "UPI", "openingBalance": 100000},
                ],
                "transactions": [
                    {
                        "id": "r_tx_1",
                        "occurredAt": "2026-06-15T09:30:00.000Z",
                        "type": "expense",
                        "amount": 12000,
                        "accountId": "acc_cash",
                        "categoryId": "food",
                        "isEssential": True,
                        "note": None,
                        "entryMethod": "tap",
                        "dedupeKey": "expense|acc_cash|12000|lunch",
                    }
                ],
                "expenseSplits": [
                    {
                        "id": "r_sp_1",
                        "transactionId": "r_tx_1",
                        "memberId": "mem_2",
                        "paidByMemberId": "mem_me",
                        "share": 6000,
                        # settled omitted intentionally (optional in React models.ts)
                    }
                ],
                "settings": {
                    "mode": "worker",
                    "language": "en",
                    "textSize": "normal",
                    "coverTargetDays": 7,
                    "reserveTargetDays": 3,
                    "startingDailyEssential": 25000,
                    "leanMonths": [6, True, 7, 13],
                    "includePromisedWagesInCover": False,
                    "onboardingCompleted": True,
                    "lastBackupAt": None,
                    "demoTag": None,
                },
            },
            "schemeChecklists": {
                "pmjjby_pmsby_doc_id_card": True,
            },
        }

        with FinanceRepository(":memory:") as repo:
            state, checklists = repo.import_backup_json(json.dumps(react_wrapped))
            self.assertEqual(state.transactions[0].note, "")
            self.assertFalse(state.expense_splits[0].settled)
            self.assertEqual(state.settings.lean_months, [6, 7])
            self.assertEqual(len(state.income_sources), 5)  # defaulted like storage.ts
            self.assertEqual(checklists, {"pmjjby_pmsby_doc_id_card": True})
            self.assertTrue(repo.is_scheme_doc_checked("pmjjby_pmsby", "doc_id_card"))

        # 2. Unwrapped raw React AppState with empty accounts/incomeSources falling back to defaults
        raw_react_unwrapped = {
            "accounts": [],
            "transactions": [],
            "incomeSources": [],
            "settings": {
                "mode": "student",
                "language": "hi",
                "onboardingCompleted": True,
                "demoTag": None,
            },
        }
        parsed = parse_imported_state(json.dumps(raw_react_unwrapped))
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed.settings.mode, "student")
        self.assertEqual(parsed.settings.language, "hi")
        self.assertEqual([a.id for a in parsed.accounts], ["acc_cash", "acc_upi"])
        self.assertEqual(len(parsed.income_sources), 5)

        # 3. Exported JSON matches React envelope structure
        exported = json.loads(export_state_as_json(parsed))
        self.assertEqual(exported["app"], "Community Finance")
        self.assertIn("exportedAt", exported)
        self.assertIn("data", exported)
        self.assertIn("incomeSources", exported["data"])
        self.assertIn("helpGroup", exported["data"])


if __name__ == "__main__":
    unittest.main()
