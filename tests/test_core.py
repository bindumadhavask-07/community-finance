"""Unit and integration tests for Stage 1 core engine, voice parser, demo data, and i18n."""

from __future__ import annotations

import unittest

from community_finance.core.calculations import (
    LenderCheckInput,
    add_days,
    add_months,
    build_upi_pay_link,
    compute_bad_day_cover_days,
    compute_cover_snapshot,
    compute_good_day_set_aside,
    compute_help_pledges_effective_value,
    compute_household_summary,
    compute_lender_check,
    compute_obligations_due_by_day,
    compute_promised_wages_adjustment,
    compute_safe_to_spend_today,
    compute_shared_expense_balances,
    compute_student_projection,
    compute_week_summary,
    format_rupees,
    get_cover_status,
    get_effective_cover_target,
    get_weekday_index,
    iso_to_date_str,
    js_round,
    median,
    percentile,
    should_show_backup_reminder,
)
from community_finance.core.demo_data import (
    build_demo_household_state,
    build_demo_student_state,
    build_demo_worker_state,
)
from community_finance.core.hash_chain import append_help_log_entry, verify_help_log_chain
from community_finance.core.models import (
    DatedAmount,
    DayLog,
    ExpenseSplit,
    HelpPledge,
    Obligation,
    Transaction,
    WageClaim,
    create_empty_state,
)
from community_finance.core.schemes_data import DEMO_WORKER_SCHEMES
from community_finance.core.self_tests import run_all_self_tests
from community_finance.core.voice_parser import (
    build_spoken_readback,
    extract_amount_from_speech,
    normalize_indian_digits,
    parse_entry_locally,
    parse_wage_locally,
)
from community_finance.i18n.translations import get_speech_locale, get_weekday_label, t


class TestOriginalSelfTests(unittest.TestCase):
    def test_all_14_self_tests_pass(self) -> None:
        results = run_all_self_tests()
        self.assertEqual(len(results), 14)
        for res in results:
            with self.subTest(test_id=res.id, name=res.name):
                self.assertTrue(res.passed, res.detail)


class TestRoundingAndDates(unittest.TestCase):
    def test_js_round_half_up(self) -> None:
        self.assertEqual(js_round(0.5), 1)
        self.assertEqual(js_round(2.5), 3)
        self.assertEqual(js_round(3.5), 4)
        self.assertEqual(js_round(-1.5), -1)

    def test_add_months_clamps_month_end(self) -> None:
        self.assertEqual(add_months("2026-01-31", 1), "2026-02-28")
        self.assertEqual(add_months("2024-01-31", 1), "2024-02-29")  # leap year
        self.assertEqual(add_months("2026-03-31", 1), "2026-04-30")

    def test_weekday_index_matches_js_sunday_zero(self) -> None:
        # 2026-06-14 is Sunday, 2026-06-15 is Monday
        self.assertEqual(get_weekday_index("2026-06-14"), 0)
        self.assertEqual(get_weekday_index("2026-06-15"), 1)
        self.assertEqual(get_weekday_index("2026-06-20"), 6)

    def test_iso_to_date_str_plain_and_naive(self) -> None:
        self.assertEqual(iso_to_date_str("2026-06-15"), "2026-06-15")
        self.assertEqual(iso_to_date_str("2026-06-15T19:00:00"), "2026-06-15")


class TestIndianRupeeFormatting(unittest.TestCase):
    def test_format_rupees_indian_grouping_and_decimals(self) -> None:
        self.assertEqual(format_rupees(0), "₹0")
        self.assertEqual(format_rupees(64000), "₹640")
        self.assertEqual(format_rupees(174000), "₹1,740")
        self.assertEqual(format_rupees(12345600), "₹1,23,456")
        self.assertEqual(format_rupees(12345678900), "₹12,34,56,789")
        self.assertEqual(format_rupees(-50000), "-₹500")
        self.assertEqual(format_rupees(1250, show_decimals_if_non_zero=True), "₹12.50")
        self.assertEqual(format_rupees(1200, show_decimals_if_non_zero=True), "₹12")


class TestFinancialFormulasAndEdgeCases(unittest.TestCase):
    def test_percentile_and_median_interpolation(self) -> None:
        self.assertEqual(percentile([], 0.5), 0)
        self.assertEqual(percentile([500], 0.5), 500)
        self.assertEqual(median([100, 200, 300, 400]), 250)
        self.assertEqual(percentile([0, 500, 600, 700, 800], 0.25), 500)

    def test_recurring_weekly_and_monthly_obligations(self) -> None:
        ref = "2026-06-01"
        obs = [
            Obligation(
                id="w1",
                title="Weekly chit",
                amount=10000,
                due_date="2026-06-02",
                recurrence="weekly",
                is_essential=True,
                paid=False,
            ),
            Obligation(
                id="m1",
                title="Monthly rent",
                amount=50000,
                due_date="2026-06-05",
                recurrence="monthly",
                is_essential=True,
                paid=False,
            ),
            Obligation(
                id="p1",
                title="Already paid",
                amount=99900,
                due_date="2026-06-02",
                recurrence="once",
                is_essential=True,
                paid=True,
            ),
            Obligation(
                id="ne1",
                title="Non-essential",
                amount=88800,
                due_date="2026-06-02",
                recurrence="once",
                is_essential=False,
                paid=False,
            ),
        ]
        # Over 14 days from June 1 (horizon June 15):
        # Weekly hits June 2 and June 9 = 20000; Monthly hits June 5 = 50000 -> total 70000
        self.assertEqual(compute_obligations_due_by_day(obs, ref, 14), 70000)

    def test_cover_zero_daily_essential_caps_at_365_respecting_obligations(self) -> None:
        ref = "2026-06-01"
        obs = [
            Obligation(
                id="ob1",
                title="Big bill",
                amount=100000,
                due_date="2026-06-11",  # t=10
                recurrence="once",
                is_essential=True,
                paid=False,
            )
        ]
        # Available ₹500 < ₹1,000 bill on day 10 -> covers days 0..9 = 9 days
        self.assertEqual(compute_bad_day_cover_days(50000, 0, obs, ref), 9)
        # No bills and E=0 -> capped at 365
        self.assertEqual(compute_bad_day_cover_days(50000, 0, [], ref), 365)

    def test_lean_season_adds_3_days_to_target(self) -> None:
        state = create_empty_state(cover_target_days=7, lean_months=[6, 7, 8])
        target, is_lean = get_effective_cover_target(state.settings, "2026-07-10")
        self.assertTrue(is_lean)
        self.assertEqual(target, 10)
        self.assertEqual(get_cover_status(8, target, False), "careful")
        self.assertEqual(get_cover_status(10, target, False), "okay")

    def test_safe_to_spend_positive_surplus(self) -> None:
        # Available ₹4,000 (400000), E = ₹250 (25000), reserve = 10 * 250 = ₹2,500, D7 = ₹100 (10000)
        # Surplus = 4000 - 100 - 2500 = ₹1,400 -> 1400 // 7 = ₹200 -> safeToday = 250 + 200 = ₹450
        obs = [
            Obligation(
                id="ob1",
                title="Gas",
                amount=10000,
                due_date="2026-06-05",
                recurrence="once",
                is_essential=True,
                paid=False,
            )
        ]
        res = compute_safe_to_spend_today(400000, 25000, obs, "2026-06-01", 3)
        self.assertFalse(res.essentials_only)
        self.assertEqual(res.surplus, 140000)
        self.assertEqual(res.safe_today, 45000)

    def test_good_day_set_aside_edge_cases(self) -> None:
        # Below 1.25 * median -> None
        self.assertIsNone(compute_good_day_set_aside(62500, 50000, 4, 7, 0))
        # Already set aside ₹150 of ₹200 -> remaining ₹50 (5000)
        sug = compute_good_day_set_aside(90000, 50000, 4, 7, 15000)
        self.assertIsNotNone(sug)
        assert sug is not None
        self.assertEqual(sug.suggested_amount, 5000)
        # Remaining < ₹10 -> None
        self.assertIsNone(compute_good_day_set_aside(90000, 50000, 4, 7, 19500))

    def test_promised_wages_50_percent_credit(self) -> None:
        claims = [
            WageClaim(
                id="c1",
                employer_name="Site A",
                rate_per_day=50000,
                days_worked=["2026-06-01", "2026-06-02", "2026-06-03"],
                advances=[DatedAmount(date="2026-06-02", amount=20000)],
                payments=[],
                promised_date="2026-06-10",
                status="open",
            ),
            WageClaim(
                id="c2",
                employer_name="Future",
                rate_per_day=50000,
                days_worked=["2026-06-14"],
                promised_date="2026-06-20",
                status="open",
            ),
        ]
        # c1 owed = 150000 - 20000 = 130000 -> 50% = 65000; c2 future date ignored
        self.assertEqual(compute_promised_wages_adjustment(claims, "2026-06-15", False), 0)
        self.assertEqual(compute_promised_wages_adjustment(claims, "2026-06-15", True), 65000)

    def test_lender_check_all_modes_and_upfront_deduction(self) -> None:
        state = create_empty_state()
        state.accounts[0].opening_balance = 300000  # ₹3,000
        ref = "2026-06-01"

        # Mode 1: per_100_month (₹5 per ₹100/mo = 5%/mo simple cashflows -> bisection IRR)
        res_m100 = compute_lender_check(
            LenderCheckInput(
                mode="per_100_month",
                principal_paise=100000,
                upfront_deduction_paise=0,
                rupees_per_100_per_month=5.0,
                duration_months=3,
            ),
            state,
            ref,
        )
        self.assertTrue(res_m100.valid)
        self.assertEqual(res_m100.total_repay_paise, 115000)
        self.assertEqual(len(res_m100.repayment_obligations), 3)
        self.assertAlmostEqual(res_m100.monthly_rate_pct, 5.0, delta=0.1)
        self.assertTrue(res_m100.is_very_high)

        # Mode 2: per_1000_period (₹20 per ₹1,000 per week for 4 weeks with ₹50 upfront cut)
        res_m1000 = compute_lender_check(
            LenderCheckInput(
                mode="per_1000_period",
                principal_paise=100000,
                upfront_deduction_paise=5000,
                rupees_per_1000=20.0,
                period_unit="week",
                period_count=4,
            ),
            state,
            ref,
        )
        self.assertTrue(res_m1000.valid)
        self.assertEqual(res_m1000.net_received_paise, 95000)
        self.assertEqual(res_m1000.total_repay_paise, 108000)
        self.assertGreater(res_m1000.yearly_rate_pct, 100.0)

        # Invalid case: upfront deduction >= principal
        res_bad = compute_lender_check(
            LenderCheckInput(
                mode="lump_sum",
                principal_paise=100000,
                upfront_deduction_paise=100000,
                repay_paise=110000,
            ),
            state,
            ref,
        )
        self.assertFalse(res_bad.valid)


class TestHouseholdStudentAndGroup(unittest.TestCase):
    def test_demo_household_calibration(self) -> None:
        ref = "2026-06-15"
        hh_state = build_demo_household_state("en", "normal", ref)
        hh = compute_household_summary(hh_state, ref)
        # Ravi owes Asha ₹1,200 (120000 paise)
        self.assertEqual(len(hh.settlements), 1)
        self.assertEqual(hh.settlements[0].from_member_id, "mem_2")
        self.assertEqual(hh.settlements[0].to_member_id, "mem_me")
        self.assertEqual(hh.settlements[0].amount, 120000)
        self.assertGreater(hh.bills_due_7_days_total, 0)

    def test_shared_expense_3way_settlement_and_settled_filter(self) -> None:
        splits = [
            ExpenseSplit(id="1", transaction_id="t1", member_id="B", paid_by_member_id="A", share=30000),
            ExpenseSplit(id="2", transaction_id="t2", member_id="C", paid_by_member_id="A", share=20000),
            ExpenseSplit(id="3", transaction_id="t3", member_id="A", paid_by_member_id="B", share=10000),
            ExpenseSplit(id="4", transaction_id="t4", member_id="C", paid_by_member_id="B", share=50000, settled=True),
        ]
        pairs = compute_shared_expense_balances(splits)
        # Net: A=+40000, B=-20000, C=-20000
        self.assertEqual(sum(p.amount for p in pairs), 40000)
        self.assertTrue(all(p.to_member_id == "A" for p in pairs))

    def test_demo_student_30_day_projection(self) -> None:
        ref = "2026-06-15"
        st_state = build_demo_student_state("en", "normal", ref)
        snap = compute_cover_snapshot(st_state, ref)
        proj = compute_student_projection(
            snap.balances.total_a,
            snap.daily_essential,
            st_state.obligations,
            st_state.expected_incomes,
            ref,
            30,
        )
        self.assertEqual(len(proj.daily_series), 31)
        self.assertLessEqual(proj.min_balance, snap.balances.total_a)
        self.assertTrue(any("+ Next month allowance" in e.label for e in proj.events))

    def test_help_pledges_and_upi_link(self) -> None:
        pledges = [
            HelpPledge(id="1", request_id="r", pledger_id="p1", pledger_name="S", kind="gift", amount=50000, status="confirmed", created_at="2026-06-15"),
            HelpPledge(id="2", request_id="r", pledger_id="p2", pledger_name="K", kind="zero_loan", amount=30000, status="unconfirmed", created_at="2026-06-15"),
            HelpPledge(id="3", request_id="r", pledger_id="p3", pledger_name="I", kind="gift", amount=90000, status="received", created_at="2026-06-15"),
        ]
        val = compute_help_pledges_effective_value(pledges)
        self.assertEqual(val["confirmed_paise"], 50000)
        self.assertEqual(val["unconfirmed_weighted_paise"], 15000)
        self.assertEqual(val["total_weighted_paise"], 65000)

        upi = build_upi_pay_link(name="Asha", amount_paise=12500, note="Clinic help", upi_id="asha@upi")
        self.assertIn("pa=asha%40upi", upi)
        self.assertIn("am=125.00", upi)
        self.assertIn("cu=INR", upi)

    def test_week_summary_and_weekday_pattern_lock(self) -> None:
        ref = "2026-06-15"
        demo = build_demo_worker_state("en", "normal", ref)
        week = compute_week_summary(demo, ref)
        self.assertEqual(len(week.days), 7)
        # 28 days = 4 full weeks -> every weekday has 4 samples (>= 3) -> unlocked!
        self.assertTrue(week.weekday_pattern_available)
        self.assertTrue(all(row.sample_count >= 3 for row in week.weekday_pattern))

        # Sparse state (< 3 samples on weekdays) -> locked
        sparse = create_empty_state()
        sparse.day_logs = [DayLog(date="2026-06-15", status="worked")]
        sparse_week = compute_week_summary(sparse, ref)
        self.assertFalse(sparse_week.weekday_pattern_available)

    def test_backup_reminder_logic(self) -> None:
        empty = create_empty_state()
        self.assertFalse(should_show_backup_reminder(empty, "2026-06-15"))
        empty.transactions.append(
            Transaction(
                id="t1",
                occurred_at="2026-06-15T10:00:00",
                type="income",
                amount=10000,
                account_id="acc_cash",
                category_id="wage",
                is_essential=False,
                note="Wage",
                entry_method="tap",
                dedupe_key="k",
            )
        )
        self.assertTrue(should_show_backup_reminder(empty, "2026-06-15"))
        empty.settings.last_backup_at = "2026-06-10T10:00:00"
        self.assertFalse(should_show_backup_reminder(empty, "2026-06-15"))
        empty.settings.last_backup_at = "2026-06-08T10:00:00"
        self.assertTrue(should_show_backup_reminder(empty, "2026-06-15"))


class TestVoiceParserAndTranslations(unittest.TestCase):
    def test_indian_digits_and_spoken_readback(self) -> None:
        self.assertEqual(normalize_indian_digits("₹५०० ಮತ್ತು ೨೫೦"), "₹500 ಮತ್ತು 250")
        self.assertEqual(extract_amount_from_speech("dhai hazaar"), 2500)
        entry = parse_entry_locally("ಊಟಕ್ಕೆ ಐನೂರು ರೂಪಾಯಿ ಖರ್ಚು ಯುಪಿಐ")
        self.assertEqual(entry.amount, 500)
        self.assertEqual(entry.type, "spent")
        self.assertEqual(entry.pot, "upi")
        self.assertEqual(entry.category, "food")

        rb_kn = build_spoken_readback("kn", entry, "ಊಟ", "UPI")
        self.assertIn("500", rb_kn)
        rb_hi = build_spoken_readback("hi", entry, "खाना", "UPI")
        self.assertIn("500", rb_hi)

    def test_wage_parser_with_total_promised(self) -> None:
        wage = parse_wage_locally("Suresh 4 days 2400")
        self.assertEqual(wage.employer_name, "Suresh")
        self.assertEqual(wage.days_worked, 4)
        self.assertEqual(wage.amount_promised, 2400)
        self.assertEqual(wage.rate_per_day, 600)

    def test_translations_and_schemes(self) -> None:
        self.assertEqual(get_speech_locale("kn"), "kn-IN")
        self.assertEqual(get_speech_locale("hi"), "hi-IN")
        self.assertEqual(get_speech_locale("en"), "en-IN")
        self.assertEqual(get_weekday_label("en", 0), "Sun")
        self.assertEqual(t("en", "home_cover_sentence", days=5), "You can manage 5 bad days")
        self.assertIn("5", t("kn", "home_cover_sentence", days=5))
        self.assertIn("5", t("hi", "home_cover_sentence", days=5))
        self.assertEqual(len(DEMO_WORKER_SCHEMES), 4)

    def test_hash_chain_detects_seq_gap(self) -> None:
        log = append_help_log_entry([], "A", {"x": 1}, "2026-06-15T09:00:00.000Z")
        log = append_help_log_entry(log, "B", {"x": 2}, "2026-06-15T09:01:00.000Z")
        broken = [log[1]]  # missing genesis seq 1
        res = verify_help_log_chain(broken)
        self.assertFalse(res["valid"])
        self.assertEqual(res["broken_at_seq"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
