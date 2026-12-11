"""Stage 3 tests for UI state flows, Streamlit AppTest screens, navigation, and persistence."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from community_finance.core.calculations import compute_balances, compute_cover_snapshot
from community_finance.db import FinanceRepository
from ui.state import (
    accept_set_aside_flow,
    add_obligation_flow,
    add_wage_claim_flow,
    complete_onboarding_custom,
    complete_onboarding_empty,
    delete_transaction_flow,
    import_backup_flow,
    load_demo_mode,
    reset_all_data_flow,
    rupees_to_paise,
    save_cash_count_flow,
    save_transaction_flow,
    toggle_no_work_today_flow,
    update_settings_flow,
)


class TestStage3BusinessFlows(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "stage3_flows.db"
        self.repo = FinanceRepository(self.db_path)

    def tearDown(self) -> None:
        self.repo.close()
        self.tmpdir.cleanup()

    def test_onboarding_custom_empty_and_persists_across_reopen(self) -> None:
        state = complete_onboarding_custom(
            self.repo,
            mode="worker",
            language="kn",
            text_size="large",
            cash_paise=rupees_to_paise(640),
            upi_paise=rupees_to_paise(1100),
            starting_daily_essential_paise=rupees_to_paise(260),
        )
        self.assertTrue(state.settings.onboarding_completed)
        self.assertEqual(state.settings.language, "kn")
        self.assertEqual(state.settings.text_size, "large")
        bal = compute_balances(state.accounts, state.transactions)
        self.assertEqual(bal.cash, 64000)
        self.assertEqual(bal.upi, 110000)

        # Re-open repo to verify persistence
        reopened = FinanceRepository(self.db_path)
        loaded = reopened.load_app_state()
        self.assertTrue(loaded.settings.onboarding_completed)
        self.assertEqual(loaded.accounts[0].opening_balance, 64000)

        # Empty onboarding
        empty_state = complete_onboarding_empty(self.repo, "student", "hi", "normal")
        self.assertEqual(empty_state.settings.mode, "student")
        self.assertEqual(empty_state.settings.language, "hi")
        self.assertEqual(compute_balances(empty_state.accounts, empty_state.transactions).total_a, 0)

    def test_transaction_entry_refresh_no_work_cash_count_and_set_aside(self) -> None:
        today = "2026-06-15"
        state = complete_onboarding_custom(
            self.repo,
            mode="worker",
            language="en",
            text_size="normal",
            cash_paise=50000,
            upi_paise=100000,
            starting_daily_essential_paise=25000,
        )

        # Invalid amounts rejected
        with self.assertRaises(ValueError):
            save_transaction_flow(
                self.repo, state, "expense", 0, "acc_cash", "food", True, "bad", today, today
            )
        with self.assertRaises(ValueError):
            save_transaction_flow(
                self.repo, state, "expense", 1000, "acc_missing", "food", True, "bad", today, today
            )

        # Save income -> refreshes balance & marks worked day log
        state, inc_tx = save_transaction_flow(
            self.repo, state, "income", 80000, "acc_cash", "wage", False, "Site work", today, today
        )
        bal1 = compute_balances(state.accounts, state.transactions, today)
        self.assertEqual(bal1.cash, 130000)
        self.assertTrue(any(d.date == today and d.status == "worked" for d in state.day_logs))

        # Save expense -> refreshes balance
        state, exp_tx = save_transaction_flow(
            self.repo, state, "expense", 20000, "acc_upi", "food", True, "Lunch", today, today
        )
        bal2 = compute_balances(state.accounts, state.transactions, today)
        self.assertEqual(bal2.upi, 80000)

        # Cash count adjustment (expected 130000, counted 125000 -> -5000 adjustment)
        state = save_cash_count_flow(self.repo, state, today, 125000, "spent")
        bal3 = compute_balances(state.accounts, state.transactions, today)
        self.assertEqual(bal3.cash, 125000)

        # Good-day set-aside
        state = accept_set_aside_flow(self.repo, 15000, today)
        self.assertEqual(sum(r.amount for r in state.reserve_moves), 15000)

        # Toggle no-work
        state, is_nw = toggle_no_work_today_flow(self.repo, state, today)
        self.assertTrue(is_nw)
        state, is_nw = toggle_no_work_today_flow(self.repo, state, today)
        self.assertFalse(is_nw)

        # Delete transaction
        state = delete_transaction_flow(self.repo, exp_tx.id)
        self.assertEqual(compute_balances(state.accounts, state.transactions, today).upi, 100000)
        self.assertTrue(any(t.id == inc_tx.id for t in state.transactions))

    def test_household_split_wage_claim_obligation_backup_and_reset(self) -> None:
        today = "2026-06-15"
        state = load_demo_mode(self.repo, "household", "en", "normal", reference_date=today)
        state, _ = save_transaction_flow(
            self.repo,
            state,
            "expense",
            10000,
            "acc_upi",
            "groceries",
            True,
            "Milk",
            today,
            today,
            paid_by_member_id="mem_me",
            split_with_member_id="mem_2",
        )
        self.assertTrue(any(sp.share == 5000 and not sp.settled for sp in state.expense_splits))

        state = add_wage_claim_flow(
            self.repo, "Contractor X", 50000, [today], advance_paise=10000, today_str=today
        )
        self.assertEqual(len(state.wage_claims), 1)

        state = add_obligation_flow(self.repo, "Water bill", 25000, today, "monthly", True)
        self.assertTrue(any(o.title == "Water bill" for o in state.obligations))

        backup_str = self.repo.export_backup_json(record_timestamp=True)
        state = reset_all_data_flow(self.repo)
        self.assertFalse(state.settings.onboarding_completed)
        self.assertEqual(len(state.transactions), 0)

        restored = import_backup_flow(self.repo, backup_str)
        self.assertTrue(restored.settings.onboarding_completed)
        self.assertEqual(restored.settings.mode, "household")
        self.assertTrue(any(o.title == "Water bill" for o in restored.obligations))

        # Verify cover snapshot runs cleanly after restore
        snap = compute_cover_snapshot(restored, today)
        self.assertGreater(snap.balances.total_a, 0)


class TestStreamlitAppE2E(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "app_e2e.db"
        self._prev_env = os.environ.get("COMMUNITY_FINANCE_DB_PATH")
        os.environ["COMMUNITY_FINANCE_DB_PATH"] = str(self.db_path)

    def tearDown(self) -> None:
        if self._prev_env is None:
            os.environ.pop("COMMUNITY_FINANCE_DB_PATH", None)
        else:
            os.environ["COMMUNITY_FINANCE_DB_PATH"] = self._prev_env
        self.tmpdir.cleanup()

    def test_onboarding_wizard_and_skip_on_relaunch(self) -> None:
        at = AppTest.from_file("app.py").run(timeout=15)
        self.assertFalse(at.exception)

        # Step 1 -> Step 2
        at.button(key="ob_step1_next").click().run(timeout=15)
        self.assertFalse(at.exception)

        # Step 2 pick Worker -> Step 3
        at.button(key="ob_pick_worker").click().run(timeout=15)
        at.button(key="ob_step2_next").click().run(timeout=15)
        self.assertFalse(at.exception)

        # Step 3 start with custom numbers
        at.number_input(key="ob_cash_input").set_value(750.0)
        at.number_input(key="ob_upi_input").set_value(1250.0)
        at.button(key="ob_finish_custom").click().run(timeout=15)
        self.assertFalse(at.exception)

        # Should now be on Home (nav buttons present, onboarding not repeated)
        self.assertTrue(any(b.key == "top_nav_home" for b in at.button))

        # Relaunch a fresh AppTest against the same DB -> skips onboarding directly
        at2 = AppTest.from_file("app.py").run(timeout=15)
        self.assertFalse(at2.exception)
        self.assertTrue(any(b.key == "top_nav_home" for b in at2.button))

    def test_all_three_modes_empty_and_demo_navigation_and_add_entry(self) -> None:
        # 1. Start with empty worker account & check Week empty state
        with FinanceRepository(self.db_path) as repo:
            complete_onboarding_empty(repo, "worker", "en", "normal")

        at = AppTest.from_file("app.py").run(timeout=15)
        self.assertFalse(at.exception)

        # Navigate across all 5 tabs on empty state
        for nav_key in ("top_nav_week", "top_nav_help", "top_nav_settings", "top_nav_add", "top_nav_home"):
            at.button(key=nav_key).click().run(timeout=15)
            self.assertFalse(at.exception)

        # 2. Add an income entry via Add Entry screen & verify DB persistence
        at.button(key="top_nav_add").click().run(timeout=15)
        at.radio(key="add_tx_type_radio").set_value("income").run(timeout=15)
        at.number_input(key="add_amount_rs").set_value(600.0)
        at.text_input(key="add_note_input").set_value("E2E wage")
        at.button(key="add_save_submit").click().run(timeout=15)
        self.assertFalse(at.exception)

        with FinanceRepository(self.db_path) as repo:
            loaded = repo.load_app_state()
            self.assertEqual(len(loaded.transactions), 1)
            self.assertEqual(loaded.transactions[0].amount, 60000)

        # 2b. Click chip +100, enter an expense, handle impact confirmation if shown, verify reset
        at.button(key="top_nav_add").click().run(timeout=15)
        self.assertFalse(at.exception)
        at.button(key="chip_100").click().run(timeout=15)
        self.assertFalse(at.exception)
        at.button(key="add_save_submit").click().run(timeout=15)
        self.assertFalse(at.exception)
        if any(b.key == "add_confirm_override" for b in at.button):
            at.button(key="add_confirm_override").click().run(timeout=15)
            self.assertFalse(at.exception)

        with FinanceRepository(self.db_path) as repo:
            loaded = repo.load_app_state()
            self.assertEqual(len(loaded.transactions), 2)

        # Re-open Add Entry to verify form reset did not raise StreamlitAPIException
        at.button(key="top_nav_add").click().run(timeout=15)
        self.assertFalse(at.exception)

        # Check Settings backup download & language switch
        at.button(key="top_nav_settings").click().run(timeout=15)
        self.assertFalse(at.exception)
        at.selectbox(key="settings_lang_select").set_value("kn").run(timeout=15)
        self.assertFalse(at.exception)

        # 3. Verify all 3 demo modes render cleanly across Home, Week, Help, Settings
        for mode in ("worker", "household", "student"):
            with self.subTest(mode=mode):
                with FinanceRepository(self.db_path) as repo:
                    load_demo_mode(repo, mode, "en", "normal")
                at_mode = AppTest.from_file("app.py").run(timeout=15)
                self.assertFalse(at_mode.exception)
                for nav_key in ("top_nav_week", "top_nav_help", "top_nav_settings", "top_nav_home"):
                    at_mode.button(key=nav_key).click().run(timeout=15)
                    self.assertFalse(at_mode.exception)


if __name__ == "__main__":
    unittest.main()
