# Community Finance — Python Migration Status

**Target Stack:** Python 3.9+ · Streamlit · SQLite · Plotly · fpdf2 · qrcode · Free Local Alternatives (₹0 cost)  
**Source Preserved:** Original React/TypeScript files in this workspace (`src/`, `server.ts`, `package.json`, etc.) remain untouched.

---

## Current Stage: Stage 4 Complete (Voice Entry, Wages Owed, Lender Check, Schemes, Help Group, PDF/QR, Offline Support Assistant)

### Completed Features (Stage 1)
- **Typed Domain Models** (`community_finance/core/models.py`):
  - Full integer-paise (`100 paise = ₹1`) dataclasses for `Account`, `Transaction`, `IncomeSource`, `DayLog`, `CashCount`, `ReserveMove`, `Obligation`, `WageClaim`, `Household`, `ExpenseSplit`, `Contribution`, `ExpectedIncome`, `HelpGroupState`, `Settings`, `AppState`.
  - Worker, Household, and Student expense category presets + `create_empty_state()`.
- **Pure Financial Calculation Engine** (`community_finance/core/calculations.py`):
  - JavaScript-compatible half-up rounding (`js_round`) to prevent Python banker's rounding drift.
  - Date utilities (`to_date_str`, `iso_to_date_str`, `add_days`, `add_months` with month-end clamping, `diff_days`, `get_weekday_index` `0=Sun..6=Sat`, `get_month_number`).
  - `compute_balances`, `compute_daily_essential_spend` (7-day threshold + 14-day median), `compute_income_stats` (28-day median/p25/p75).
  - `compute_obligations_due_by_day` (`once`, `weekly`, `monthly`), `compute_bad_day_cover_days` (`0..365`), `get_effective_cover_target` (+3 lean months), `get_cover_status` (never green on first estimate).
  - `compute_safe_to_spend_today`, `compute_good_day_set_aside`, `compute_cash_count_difference`, `find_duplicate_transaction`.
  - `compute_wage_claim_owed`, `compute_promised_wages_adjustment`, `compute_cover_snapshot`, cover impact helpers.
  - `compute_lender_check` (all 3 modes: `per_100_month`, `per_1000_period`, `lump_sum`; daily IRR bisection solver; 30-day monthly & 360-day annual compounding; `>36%` warning).
  - `compute_week_summary` (7-day bars + 7-weekday pattern unlocked at `>=3` samples per weekday).
  - `compute_shared_expense_balances` (greedy settlement), `compute_household_summary`, `compute_student_projection`, `compute_help_pledges_effective_value`, `build_upi_pay_link`, `format_rupees` (Indian grouping), `should_show_backup_reminder`.
- **SHA-256 Append-Only Hash Chain** (`community_finance/core/hash_chain.py`):
  - `sha256_hex`, `append_help_log_entry`, `verify_help_log_chain` with compact JSON serialization matching JS `JSON.stringify`.
- **Offline Multilingual Voice Parser** (`community_finance/core/voice_parser.py`):
  - Devanagari (`०-९`) and Kannada (`೦-೯`) numeral normalization.
  - EN/KN/HI/Hinglish/Kanglish spoken amount phrases, `earned`/`spent`, `cash`/`upi`, categories, yes/no detection, wage fill parser, and localized spoken readback.
- **Demo Data & Schemes** (`community_finance/core/demo_data.py`, `community_finance/core/schemes_data.py`):
  - Calibrated Worker (28d, ₹640 Cash, ₹1,100 UPI, 5d amber cover, ₹2,600 wages owed), Household (14d), and Student (11d + 30d projection) presets + 4 sample welfare schemes.
- **Multilingual Dictionary** (`community_finance/i18n/translations.py`):
  - English (`en`), Kannada (`kn`), and Hindi (`hi`) UI translations and speech locales.
- **Self-Tests & Unit Tests** (`community_finance/core/self_tests.py`, `tests/test_core.py`):
  - All 14 original self-tests ported + 24 `unittest` test cases covering formulas and edge cases.

---

### Completed Features (Stage 2)
- **Versioned SQLite Schema** (`community_finance/db/schema.sql`):
  - Full v1 relational schema storing all monetary fields as integer paise (`100 paise = ₹1`), with `CHECK` constraints, `FOREIGN KEY` enforcement (`ON DELETE RESTRICT` on `transactions.account_id`, `ON DELETE CASCADE` on `expense_splits`, `wage_claim_days`, `wage_claim_entries`, and `help_group_pledges`), and performance indexes.
  - Persistent `scheme_checklists` and `consent_logs` tables plus `schema_migrations` tracking.
- **Database Initialization & Transaction Management** (`community_finance/db/database.py`):
  - Persistent OS-appropriate app data directory (`get_default_app_data_dir`, `get_default_db_path`, `COMMUNITY_FINANCE_DATA_DIR` / `COMMUNITY_FINANCE_DB_PATH` overrides).
  - `WAL` journal mode, `PRAGMA foreign_keys = ON`, `initialize_database`, `initialize_connection` (for `:memory:` support), and `SAVEPOINT`-capable `transaction_scope`.
- **SQLite Repository & AppState Persistence** (`community_finance/db/repository.py`, `community_finance/db/__init__.py`):
  - `FinanceRepository` with atomic `load_app_state()`, `save_app_state()`, `ensure_initialized_state()`, and `delete_all_data()`.
  - Complete CRUD for `settings`, `consent_logs`, `accounts`, `transactions` (with filters/pagination), `income_sources`, `day_logs`, `cash_counts` (including atomic `record_cash_count_with_adjustment`), `reserve_moves`, `obligations`, `wage_claims` (with days & advance/payment entries), `household_members`, `household_category_budgets`, `expense_splits`, `contributions`, `expected_incomes`, `help_group` (members, requests, pledges, and SHA-256 hash-chained `append_help_log`), and persistent `scheme_checklists`.
- **React-Compatible JSON Backup Export & Restore** (`community_finance/db/backup.py`):
  - Lossless camelCase export (`export_state_as_json`) and strict validation importer (`parse_imported_backup`, `parse_imported_state`) supporting both wrapped and unwrapped legacy React `AppState` payloads, integer-paise checks, and `schemeChecklists` round-tripping.
- **Database Architecture Documentation & Stage 2 Tests** (`DB_ARCHITECTURE.md`, `tests/test_db.py`):
  - 15 Stage 2 test methods (covering all 3 demo mode round-trips, full CRUD, transactions/savepoint rollback, FK restrict/cascade & CHECK constraints, backup/restore, invalid JSON rejection, and React legacy compatibility).

---

### Completed Features (Stage 3)
- **Custom Visual Theme & Layout** (`.streamlit/config.toml`, `ui/styles/theme.py`, `ui/components.py`):
  - Community Finance identity preserved (`#0D6E6E` primary teal, `#F6F8F7` background, white rounded cards, accessible Normal/Large text scaling, tabular rupee formatting, `DEMO DATA` and offline banners).
- **Session State & Repository Integration** (`app.py`, `ui/state.py`):
  - Single cached `FinanceRepository` in `st.session_state`, atomic `record_entry_atomically` & `settle_split_pair` helpers, duplicate-safe rerun handling.
- **3-Step First-Launch Onboarding** (`ui/pages/onboarding.py`):
  - Language (`en`, `kn`, `hi`) & text size (`normal`, `large`), Worker/Household/Student mode cards, starting Cash/UPI/daily essential setup, Start Empty, or Load Demo Data.
- **Mode-Adaptive Home Screens** (`ui/pages/home.py`):
  - **Worker Home:** Bad-Day Cover hero card, Cash/UPI/Total/Safe-to-Spend tiles, I earned / I spent / No work today actions, Today's income & expenses, Good-day set-aside card, Evening Cash Count reconciliation, "Why this number?" breakdown, and Recent transactions.
  - **Household Home:** Left This Month, Family Cover, Cash/UPI/Bank balances, monthly income/expense, weekly must-have envelope bar, Category budgets, Settlements (`Mark settled`), Contributions, and Recent transactions.
  - **Student Home:** Current balance, monthly spend, Cover days, 30-day projection Plotly chart & lowest expected balance, category breakdown, Expected Income (`Mark received` + add), and Recent transactions.
- **Add Entry, Week, Help & Tools, & Settings Screens** (`ui/pages/add_entry.py`, `ui/pages/week.py`, `ui/pages/help_tools.py`, `ui/pages/settings.py`):
  - **Add Entry:** Income/Expense toggle, quick rupee chips, mode-specific categories, account balances, essential toggle, date picker, Household split support, duplicate guard, and cover-impact confirmation.
  - **Week:** Weekly totals, Bad-Day Cover change, Plotly 7-day Earned vs. Spent chart (empty-state safe), weekday pattern status, and Recent entries.
  - **Help & Tools:** Connected Wages Owed tracker, Lender Check IRR calculator (+ Add to Bills), persistent Welfare Schemes checklists, and Help Group status/hash-chain verification (upcoming PDF/voice/QR features clearly marked for Stages 4–5).
  - **Settings:** Language, Text Size, Mode, Goal & Slow Months, Bills management, JSON Backup Export & preview-confirmed Restore, confirmed Demo/Reset controls, Privacy & Consent log, and Stage 1 Self-Test runner.
- **Documentation & Stage 3 Tests** (`STAGE3_UI_GUIDE.md`, `requirements.txt`, `tests/test_ui_stage3.py`):
  - Added 5 Stage 3 test methods covering UI business flows and real Streamlit `AppTest` E2E navigation, onboarding, persistence, and all 3 modes.

---

### Completed Features (Stage 4)
- **Multilingual Voice Entry** (`ui/pages/add_entry.py`, `ui/components.py`, `community_finance/core/voice_parser.py`):
  - Offline EN / KN / HI / Hinglish / Kanglish parsing for amounts, `earned`/`spent`, categories, Cash/UPI pots, and yes/no confirmation (`detect_voice_yes_no`).
  - Browser Web Speech API mic helper (`SpeechRecognition`) + browser `speechSynthesis` spoken readback (`build_spoken_readback`), optional `st.audio_input` local hook (when `faster_whisper` is installed), and full manual fallback.
- **Complete Wages Owed Workflow** (`ui/pages/help_tools.py`, `ui/state.py`):
  - Add wage claims (with optional voice fill via `parse_wage_locally` and optional promised pay date), record dated advances and payments received, view payment history and polite reminder text, mark settled, toggle 50% overdue credit in Bad-Day Cover, and download 1-page printable PDF summaries.
- **Complete Lender Check** (`ui/pages/help_tools.py`):
  - Supports all 3 loan modes (`per_100_month`, `per_1000_period`, `lump_sum`), displays upfront deduction, net cash received, total repayment, borrowing cost, repayment frequency & schedule, monthly & annualized rates, >36% warning, before/after Bad-Day Cover, and 1-click Add Repayments to Bills.
- **Welfare Schemes** (`ui/pages/help_tools.py`, `community_finance/core/schemes_data.py`):
  - Covers e-Shram, BOCW, PMJJBY & PMSBY, and PM SVANidhi with clear distinction between sample guidance and official portal verification, document checklists persisted in SQLite, and application steps.
- **Community Help Group** (`ui/pages/help_tools.py`, `ui/state.py`):
  - Up to 8 trusted members with validated optional UPI IDs, emergency support requests, `gift` and `0% loan` pledges (`unconfirmed 50%` -> `confirmed 100%` -> `received`), weighted cover delta, SHA-256 append-only audit log + integrity verification, UPI QR generation (initiation-only disclaimer), and Help Group PDF export.
- **Local PDF & UPI QR Generation** (`community_finance/core/reports.py`, `ui/pages/week.py`):
  - `fpdf2` PDF reports for Wage Summary, Financial Activity Report (on Week screen), and Help Group Summary; `qrcode` + `Pillow` PNG generation with VPA validation and explicit payment-initiation-only notice.
- **Offline Rule-Based Support Assistant** (`community_finance/core/assistant.py`, `ui/pages/help_tools.py`, `ui/pages/home.py`):
  - Multilingual (`en`, `kn`, `hi`) rule-based Q&A grounded in localized FAQs and live Stage 1 calculations, refusing to invent answers when information is unavailable offline.
- **Stage 4 Tests & Documentation** (`tests/test_stage4.py`, `STAGE4_FEATURES_GUIDE.md`, `requirements.txt`):
  - Added 8 Stage 4 tests covering voice parsing/persistence, wages, lender modes, scheme persistence, Help Group & SHA-256 log, PDF/QR generation, offline assistant, and Streamlit `AppTest` smoke navigation.

---

### Pending / Future Enhancements
- Optional local Whisper binary/model installation (`faster-whisper`) for direct `st.audio_input` waveform transcription on air-gapped devices (browser `SpeechRecognition` and offline phrase/manual entry already work without it).
- Optional local Ollama adapter for open-ended natural-language queries beyond the offline rule-based Support Assistant.
- Fix known Stage 3 `AppTest` navigation issue (`test_all_three_modes_empty_and_demo_navigation_and_add_entry`, `KeyError: 'chip_100'` at line 240).

---

### Test Results (Executed)
- **Stage 1 + Stage 2 + Stage 4 Suites (`.venv/bin/python -m unittest tests/test_core.py tests/test_db.py tests/test_stage4.py -v`)**: **47 / 47 tests passed** (24 Stage 1 + 15 Stage 2 + 8 Stage 4).
- **Full Python Discovery Suite (`.venv/bin/python -m unittest discover -s tests -v`)**: **51 / 52 tests passed**, 1 pre-existing known Stage 3 `AppTest` error (`test_all_three_modes_empty_and_demo_navigation_and_add_entry` at line 240, `KeyError: 'chip_100'`).
- **Original TypeScript Baseline (`npx vitest run`)**: 13 / 14 passed in IST (`+05:30`); 1 test (`cash_count_adjustment`) failed in the original `src/core/selfTests.ts` because it hardcoded `'2026-06-15T19:00:00.000Z'`, which rolls over to `2026-06-16 00:30` in IST.

### Known Limitations & Notes
- `pytest` is not installed in `.venv` or system Python 3.9; `unittest` runs the full suite (`python -m unittest`).
- Known Stage 3 `AppTest` issue: `test_all_three_modes_empty_and_demo_navigation_and_add_entry` fails on line 240 (`KeyError: 'chip_100'`) after `_commit_entry`'s `st.rerun()` in `tests/test_ui_stage3.py`.
- Direct audio-buffer transcription (`st.audio_input`) requires an optional local model like `faster-whisper`; without it, browser `SpeechRecognition` and text-based voice parsing + manual entry provide full fallback.
