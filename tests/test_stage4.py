"""Stage 4 focused test suite: Voice, Wages, Lender, Schemes, Help Group, PDF/QR, Assistant."""

from __future__ import annotations

import os
import tempfile
import unittest

from community_finance.core.assistant import (
    answer_support_question,
    build_live_account_summary,
    get_faq_items,
)
from community_finance.core.calculations import (
    LenderCheckInput,
    compute_help_pledges_effective_value,
    compute_lender_check,
    compute_wage_claim_owed,
)
from community_finance.core.demo_data import build_demo_worker_state
from community_finance.core.hash_chain import verify_help_log_chain
from community_finance.core.models import WageClaim, create_empty_state
from community_finance.core.reports import (
    build_validated_upi_qr_png,
    generate_financial_activity_pdf,
    generate_help_group_pdf,
    generate_wage_summary_pdf,
    validate_upi_id,
)
from community_finance.core.schemes_data import DEMO_WORKER_SCHEMES
from community_finance.core.voice_parser import (
    build_spoken_readback,
    detect_voice_yes_no,
    parse_entry_locally,
    parse_wage_locally,
)
from community_finance.db import FinanceRepository
from ui.state import (
    add_help_group_member_flow,
    add_help_pledge_flow,
    add_wage_claim_flow,
    add_wage_entry_flow,
    post_help_request_flow,
    save_transaction_flow,
    settle_wage_claim_flow,
    update_help_pledge_status_flow,
)


class TestStage4VoiceAndAssistant(unittest.TestCase):
    def test_multilingual_voice_parser_and_readback(self) -> None:
        # English
        en = parse_entry_locally("Spent 200 rupees on food in cash")
        self.assertEqual(en.type, "spent")
        self.assertEqual(en.amount, 200)
        self.assertEqual(en.category, "food")
        self.assertEqual(en.pot, "cash")

        # Hindi / Hinglish
        hi = parse_entry_locally("पाँच सौ रुपये कमाई कैश में")
        self.assertEqual(hi.type, "earned")
        self.assertEqual(hi.amount, 500)
        self.assertEqual(hi.pot, "cash")

        # Kannada / Kanglish
        kn = parse_entry_locally("ಎರಡು ನೂರು ರೂಪಾಯಿ ಆಟೋ ಖರ್ಚು UPI")
        self.assertEqual(kn.type, "spent")
        self.assertEqual(kn.amount, 200)
        self.assertEqual(kn.category, "travel")
        self.assertEqual(kn.pot, "upi")

        # Yes/No detection across languages
        self.assertEqual(detect_voice_yes_no("haudu"), "yes")
        self.assertEqual(detect_voice_yes_no("haan"), "yes")
        self.assertEqual(detect_voice_yes_no("illa"), "no")
        self.assertEqual(detect_voice_yes_no("nahin"), "no")

        # Spoken readback generation
        rb_en = build_spoken_readback("en", en, "Food", "Cash")
        rb_kn = build_spoken_readback("kn", en, "ಊಟ", "ನಗದು")
        rb_hi = build_spoken_readback("hi", en, "खाना", "नकद")
        self.assertIn("200", rb_en)
        self.assertIn("200", rb_kn)
        self.assertIn("200", rb_hi)

        # Wage parser
        wage = parse_wage_locally("Ramesh 5 days 600 per day 500 advance")
        self.assertEqual(wage.employer_name, "Ramesh")
        self.assertEqual(wage.days_worked, 5)
        self.assertEqual(wage.rate_per_day, 600)
        self.assertEqual(wage.advance_taken, 500)

    def test_voice_entry_persists_with_voice_method(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "voice.db")
            with FinanceRepository(db_path) as repo:
                state = create_empty_state(onboarding_completed=True)
                repo.save_app_state(state)
                updated, tx = save_transaction_flow(
                    repo=repo,
                    state=state,
                    tx_type="expense",
                    amount_paise=20000,
                    account_id="acc_cash",
                    category_id="food",
                    is_essential=True,
                    note="Voice lunch",
                    occurred_date="2026-06-15",
                    today_str="2026-06-15",
                    entry_method="voice",
                )
                self.assertEqual(tx.entry_method, "voice")
                self.assertEqual(len(updated.transactions), 1)

    def test_offline_support_assistant_multilingual_and_unknown_guard(self) -> None:
        state = build_demo_worker_state(language="en", reference_date="2026-06-15")
        summary = build_live_account_summary(state, "2026-06-15")
        self.assertGreater(summary["open_wages_paise"], 0)

        for lang in ("en", "kn", "hi"):
            faqs = get_faq_items(lang)  # type: ignore[arg-type]
            self.assertEqual(len(faqs), 7)

        cover_reply = answer_support_question(
            "What does Bad-Day Cover mean?", state, "2026-06-15"
        )
        self.assertTrue(cover_reply.is_known)
        self.assertEqual(cover_reply.matched_topic, "bad_day_cover")
        self.assertIn(f"{summary['cover_days']} days", cover_reply.answer)

        wages_reply = answer_support_question(
            "How much wages owed?", state, "2026-06-15"
        )
        self.assertTrue(wages_reply.is_known)
        self.assertEqual(wages_reply.matched_topic, "wages_owed")

        unknown_reply = answer_support_question(
            "What is the stock price of Acme Corp tomorrow?", state, "2026-06-15"
        )
        self.assertFalse(unknown_reply.is_known)
        self.assertEqual(unknown_reply.matched_topic, "unknown")
        self.assertIn("not available", unknown_reply.answer.lower())


class TestStage4ToolsReportsAndPersistence(unittest.TestCase):
    def test_wages_owed_advances_payments_settle_and_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "wages.db")
            with FinanceRepository(db_path) as repo:
                state = create_empty_state(onboarding_completed=True)
                state.accounts[0].opening_balance = 100000
                repo.save_app_state(state)

                state = add_wage_claim_flow(
                    repo,
                    employer_name="Mahesh Contractor",
                    rate_per_day_paise=60000,
                    days_worked=["2026-06-11", "2026-06-12", "2026-06-13", "2026-06-14"],
                    advance_paise=40000,
                    promised_date="2026-06-15",
                    today_str="2026-06-15",
                )
                claim = state.wage_claims[0]
                self.assertEqual(compute_wage_claim_owed(claim).owed, 200000)

                state = add_wage_entry_flow(
                    repo, claim.id, "advance", 20000, "2026-06-14"
                )
                state = add_wage_entry_flow(
                    repo, claim.id, "payment", 80000, "2026-06-15"
                )
                claim = state.wage_claims[0]
                totals = compute_wage_claim_owed(claim)
                self.assertEqual(totals.total_advances, 60000)
                self.assertEqual(totals.total_payments, 80000)
                self.assertEqual(totals.owed, 100000)

                pdf_bytes = generate_wage_summary_pdf(claim, state, "2026-06-15")
                self.assertTrue(pdf_bytes.startswith(b"%PDF"))
                self.assertGreater(len(pdf_bytes), 800)

                state = settle_wage_claim_flow(repo, claim)
                self.assertEqual(state.wage_claims[0].status, "settled")

    def test_lender_check_all_three_modes_and_high_rate_warning(self) -> None:
        state = build_demo_worker_state(reference_date="2026-06-15")

        res1 = compute_lender_check(
            LenderCheckInput(
                mode="per_100_month",
                principal_paise=500000,
                upfront_deduction_paise=25000,
                rupees_per_100_per_month=10.0,
                duration_months=3,
            ),
            state,
            "2026-06-15",
        )
        self.assertTrue(res1.valid)
        self.assertTrue(res1.is_very_high)
        self.assertGreater(res1.yearly_rate_pct, 36.0)
        self.assertEqual(res1.net_received_paise, 475000)

        res2 = compute_lender_check(
            LenderCheckInput(
                mode="per_1000_period",
                principal_paise=200000,
                upfront_deduction_paise=0,
                rupees_per_1000=50.0,
                period_unit="week",
                period_count=4,
            ),
            state,
            "2026-06-15",
        )
        self.assertTrue(res2.valid)
        self.assertTrue(res2.is_very_high)

        res3 = compute_lender_check(
            LenderCheckInput(
                mode="lump_sum",
                principal_paise=1000000,
                upfront_deduction_paise=0,
                repay_paise=1050000,
                lump_duration_count=1,
                lump_duration_unit="month",
            ),
            state,
            "2026-06-15",
        )
        self.assertTrue(res3.valid)
        self.assertEqual(len(res3.repayment_obligations), 1)

    def test_scheme_checklist_persistence_all_schemes(self) -> None:
        scheme_ids = {s.id for s in DEMO_WORKER_SCHEMES}
        self.assertEqual(scheme_ids, {"eshram", "bocw", "pmjjby_pmsby", "pmsvanidhi"})

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "schemes.db")
            with FinanceRepository(db_path) as repo:
                repo.set_scheme_doc_checked("eshram", "doc_id_card", True)
                repo.set_scheme_doc_checked("pmsvanidhi", "doc_vending_cert", True)
            with FinanceRepository(db_path) as repo2:
                self.assertTrue(repo2.is_scheme_doc_checked("eshram", "doc_id_card"))
                self.assertTrue(
                    repo2.is_scheme_doc_checked("pmsvanidhi", "doc_vending_cert")
                )

    def test_help_group_max_8_members_pledges_hash_chain_qr_and_pdfs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "hg.db")
            with FinanceRepository(db_path) as repo:
                state = create_empty_state(onboarding_completed=True)
                state.accounts[0].opening_balance = 100000
                repo.save_app_state(state)

                # create_empty_state() starts with 1 default member ("Me")
                for i in range(2, 9):
                    state = add_help_group_member_flow(
                        repo,
                        state,
                        name=f"Member {i}",
                        upi_id=f"member{i}@okaxis",
                    )
                self.assertEqual(len(state.help_group.members), 8)

                with self.assertRaises(ValueError):
                    add_help_group_member_flow(repo, state, name="Member 9", upi_id="")

                req_by = state.help_group.members[0].id
                pledger = state.help_group.members[1].id
                state = post_help_request_flow(
                    repo, state, req_by, "Clinic bill", 80000
                )
                req_id = state.help_group.requests[0].id

                state = add_help_pledge_flow(
                    repo,
                    state,
                    request_id=req_id,
                    pledger_id=pledger,
                    kind="zero_loan",
                    amount_paise=40000,
                    repay_date="2026-07-01",
                )
                eff_unconf = compute_help_pledges_effective_value(
                    state.help_group.pledges
                )
                self.assertEqual(eff_unconf["unconfirmed_weighted_paise"], 20000)

                pledge_id = state.help_group.pledges[0].id
                state = update_help_pledge_status_flow(
                    repo, state, pledge_id, "confirmed"
                )
                eff_conf = compute_help_pledges_effective_value(
                    state.help_group.pledges
                )
                self.assertEqual(eff_conf["confirmed_paise"], 40000)

                self.assertTrue(verify_help_log_chain(state.help_group.log))
                self.assertEqual(len(state.help_group.log), 10)

                # QR validation & PNG generation
                self.assertFalse(validate_upi_id("not-a-upi")[0])
                self.assertTrue(validate_upi_id("member1@okaxis")[0])
                upi_url, png_bytes = build_validated_upi_qr_png(
                    name="Member 1",
                    amount_paise=40000,
                    note="Clinic bill",
                    upi_id="member1@okaxis",
                )
                self.assertTrue(upi_url.startswith("upi://pay?pa=member1%40okaxis"))
                self.assertTrue(png_bytes.startswith(b"\x89PNG"))

                # Activity & Help Group PDFs (plus Unicode safety)
                activity_pdf = generate_financial_activity_pdf(state, "2026-06-15")
                hg_pdf = generate_help_group_pdf(state, "2026-06-15")
                unicode_wage_pdf = generate_wage_summary_pdf(
                    WageClaim(
                        id="wc_uni",
                        employer_name="ರಮೇಶ್ / रमेश",
                        rate_per_day=60000,
                        days_worked=["2026-06-14"],
                    ),
                    state,
                    "2026-06-15",
                )
                self.assertTrue(activity_pdf.startswith(b"%PDF"))
                self.assertTrue(hg_pdf.startswith(b"%PDF"))
                self.assertTrue(unicode_wage_pdf.startswith(b"%PDF"))


class TestStage4StreamlitSmoke(unittest.TestCase):
    def test_stage4_ui_pages_render_and_assistant_works_without_errors(self) -> None:
        from streamlit.testing.v1 import AppTest

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "stage4_e2e.db")
            prev_env = os.environ.get("COMMUNITY_FINANCE_DB_PATH")
            os.environ["COMMUNITY_FINANCE_DB_PATH"] = db_path
            try:
                with FinanceRepository(db_path) as repo:
                    demo = build_demo_worker_state(reference_date="2026-06-15")
                    repo.save_app_state(demo)

                at = AppTest.from_file("app.py").run(timeout=15)
                self.assertFalse(at.exception)

                # Ask a question in Home's Offline Support Assistant
                at.text_input(key="home_assistant_input").set_value("What is Bad-Day Cover?")
                at.button(key="home_assistant_send").click().run(timeout=15)
                self.assertFalse(at.exception)

                # Open Help & Tools (Wages, Lender, Schemes, Help Group, App Helper)
                at.button(key="top_nav_help").click().run(timeout=15)
                self.assertFalse(at.exception)
                self.assertEqual(at.session_state["active_page"], "help")

                # Ask in Help & Tools Assistant tab
                at.text_input(key="assistant_question_input").set_value("Unknown policy XYZ?")
                at.button(key="assistant_send_btn").click().run(timeout=15)
                self.assertFalse(at.exception)

                # Open Week (includes Activity PDF export)
                at.button(key="top_nav_week").click().run(timeout=15)
                self.assertFalse(at.exception)
                self.assertEqual(at.session_state["active_page"], "week")

                # Open Add Entry (includes Multilingual Voice Entry expander)
                at.button(key="top_nav_add").click().run(timeout=15)
                self.assertFalse(at.exception)
                at.text_input(key="voice_transcript_input").set_value(
                    "Spent 200 rupees on food in cash"
                )
                at.button(key="voice_parse_btn").click().run(timeout=15)
                self.assertFalse(at.exception)
                self.assertIsNotNone(at.session_state["_voice_parsed"])
            finally:
                if prev_env is None:
                    os.environ.pop("COMMUNITY_FINANCE_DB_PATH", None)
                else:
                    os.environ["COMMUNITY_FINANCE_DB_PATH"] = prev_env


if __name__ == "__main__":
    unittest.main()
