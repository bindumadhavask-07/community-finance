# Community Finance — Stage 3 Streamlit UI Guide

## 1. Application Structure

```text
Community-Finance-Python/
├── app.py                        # Streamlit entry point (streamlit run app.py)
├── requirements.txt              # Minimal free dependencies (streamlit, plotly)
├── .streamlit/config.toml        # Palette & theme defaults (#0D6E6E, #F6F8F7)
├── ui/
│   ├── __init__.py
│   ├── state.py                  # Session state, singleton repo, & persistence flows
│   ├── components.py             # Header bar, hero status card, stat tiles, tx rows
│   ├── styles/
│   │   ├── __init__.py
│   │   └── theme.py              # Custom CSS, Normal/Large text scale, tabular nums
│   └── pages/
│       ├── __init__.py
│       ├── onboarding.py         # 3-step Onboarding (Language -> Mode -> Balances/Demo)
│       ├── home.py               # Worker, Household, & Student Home screens
│       ├── add_entry.py          # Income/Expense entry with duplicate & impact guards
│       ├── week.py               # Weekly metrics + Plotly 7-day bar chart
│       ├── help_tools.py         # Wages Owed, Lender Check, Schemes, Help Group cards
│       └── settings.py           # Language, Text Size, Mode, Bills, Backup/Restore, Reset
├── community_finance/
│   ├── core/                     # Stage 1 pure integer-paise financial engine & i18n
│   └── db/                       # Stage 2 SQLite schema, FinanceRepository, & JSON backup
└── tests/
    ├── test_core.py              # Stage 1 tests (24 cases)
    ├── test_db.py                # Stage 2 tests (15 cases)
    └── test_ui_stage3.py         # Stage 3 UI business-flow + Streamlit AppTest E2E (5 cases)
```

---

## 2. Installing Dependencies

Create and activate a virtual environment (Python 3.9+), then install from `requirements.txt`:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## 3. Running the Application

```bash
streamlit run app.py
```

(Or directly via the virtual environment: `.venv/bin/streamlit run app.py`)

Optional database override for testing or demo evaluation:

```bash
COMMUNITY_FINANCE_DB_PATH=/path/to/custom.db streamlit run app.py
```

---

## 4. Navigation & Session Management

- **First Launch:** If `settings.onboarding_completed` is `False` in SQLite, `app.py` renders the 3-step onboarding flow (`ui/pages/onboarding.py`). Once completed, relaunches skip onboarding automatically.
- **5-Section Navigation:** `Home`, `Add Entry`, `Week`, `Help & Tools`, and `Settings` are accessible via both the desktop sidebar and the compact top navigation bar (`st.session_state["active_page"]`).
- **Rerun & Data Safety:** Switching tabs never modifies or resets persisted state. All mutations happen inside explicit button handlers via `FinanceRepository` and refresh `st.session_state["app_state"]` from SQLite.

---

## 5. How the UI Connects to the Financial Engine

All financial metrics are computed exclusively by `community_finance/core/calculations.py` (integer paise, `100 paise = ₹1`) — zero financial formulas are duplicated in UI code:

- **Worker Home (`ui/pages/home.py`):** Uses `compute_cover_snapshot()`, `compute_cash_count_difference()`, and `format_rupees()`.
- **Household Home (`ui/pages/home.py`):** Uses `compute_cover_snapshot()`, `compute_household_summary()`, and `compute_shared_expense_balances()`.
- **Student Home (`ui/pages/home.py`):** Uses `compute_cover_snapshot()`, `compute_household_summary()`, and `compute_student_projection()` (rendered with Plotly).
- **Add Entry (`ui/pages/add_entry.py`):** Uses `build_dedupe_key()`, `find_duplicate_transaction()`, `compute_cover_impact_for_expense()`, and `js_round()`.
- **Week (`ui/pages/week.py`):** Uses `compute_week_summary()` and Plotly grouped bar charts.
- **Help & Tools (`ui/pages/help_tools.py`):** Uses `compute_wage_claim_owed()`, `compute_cover_delta_for_extra_cash()`, `compute_lender_check()`, `compute_help_pledges_effective_value()`, and `verify_help_log_chain()`.

---

## 6. How the UI Connects to SQLite

- `ui/state.py:get_repository()` caches a single `FinanceRepository` instance in `st.session_state["_cf_repo"]`, automatically initializing the SQLite schema (`WAL` mode + `PRAGMA foreign_keys = ON`) on first run.
- Every UI action (`save_transaction_flow`, `save_cash_count_flow`, `toggle_no_work_today_flow`, `accept_set_aside_flow`, `update_settings_flow`, `import_backup_flow`, `reset_all_data_flow`) writes atomically to SQLite and immediately reloads `AppState` so Home balances and charts stay synchronized.
- JSON backup export (`repo.export_backup_json`) and restore (`parse_imported_backup` + confirmed `repo.import_backup_json`) support both Python and legacy React `AppState` backups without ever silently overwriting existing data.

---

## 7. Completed vs. Intentionally Pending Features

### Completed in Stage 3
- Custom teal/warm-neutral visual theme (`#0D6E6E`, `#F6F8F7`), Normal & Large text scale, and tabular rupee typography.
- 3-step first-launch Onboarding (English/Kannada/Hindi, Normal/Large text, Worker/Household/Student cards, starting balances or demo data).
- 5-section navigation shell (`Home`, `Add Entry`, `Week`, `Help & Tools`, `Settings`).
- Mode-adaptive **Home** screens for Worker, Household, and Student modes (including Evening Cash Count, No-Work toggle, Good-Day Set-Aside, Category Budgets, Settlements/Contributions, Expected Income, and 30-day Student projection Plotly chart).
- **Add Entry** screen with quick rupee chips, mode-specific categories, payment account balances, Household split support, duplicate guard, and cover-impact warning.
- **Week** screen with 4 summary tiles, Plotly 7-day Earned vs. Spent chart, weekday pattern unlock status, and recent entries with delete.
- **Help & Tools** screen with working Wages Owed tracker, Lender Check IRR calculator (+ Add to Bills), persistent Welfare Schemes checklists, and Help Group status/hash-chain verification.
- **Settings** screen with Language/Text Size/Mode controls, Bills/Slow Months, Backup Export & Preview-Confirmed Restore, Confirmed Demo/Reset controls, Privacy & Consent log, and Stage 1 Self-Test runner.

### Intentionally Pending (Stages 4–6)
- **Stage 4:** Offline voice input (`faster-whisper` / `st.audio_input`), browser `speechSynthesis` Listen button, and full voice-first confirmation workflow.
- **Stage 5:** 1-page `fpdf2` PDF wage summary export, `qrcode` UPI QR code generation, and full interactive Help Group member/request/pledge creation.
- **Stage 6:** Offline-first Support Assistant chat widget (FAQ + live SQLite summary + optional local Ollama adapter) and final end-to-end polish.
