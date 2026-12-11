# Community Finance — Stage 4 Features Guide

Stage 4 adds offline-first advanced tools on top of the Stage 1 pure integer-paise calculation engine, Stage 2 SQLite `FinanceRepository`, and Stage 3 Streamlit UI while preserving `#0D6E6E` teal branding, `#F6F8F7` background, and zero paid API dependencies.

---

## 1. Implemented Features & How They Work

### Feature 1: Multilingual Voice Entry
- **Where:** `ui/pages/add_entry.py`, `ui/components.py`, `community_finance/core/voice_parser.py`, `ui/state.py`
- **How it works:**
  - Uses `parse_entry_locally` to parse English, Kannada, Hindi, Hinglish, and Kanglish phrases (including Devanagari `०-९` and Kannada `೦-೯` numerals) into `earned`/`spent`, rupee amount, category, Cash/UPI pot, essential toggle, and confidence.
  - Provides a browser Web Speech API microphone helper (`render_browser_mic_helper` using `SpeechRecognition` / `webkitSpeechRecognition`), optional `st.audio_input` capture (uses `faster_whisper` if installed locally), quick multilingual sample buttons, and an offline transcript input box.
  - Generates localized spoken confirmation text via `build_spoken_readback` with browser `speechSynthesis` playback (`render_speech_readback_widget`) and yes/no confirmation (`detect_voice_yes_no`), allowing either form pre-fill or direct SQLite save (`entry_method="voice"`).
  - Manual entry remains immediately available below at all times.

### Feature 2: Wages Owed Workflow
- **Where:** `ui/pages/help_tools.py` (Wages Owed tab), `ui/state.py`, `community_finance/core/reports.py`
- **How it works:**
  - Create wage claims with employer/contractor name, days worked, daily rate, optional initial advance, and optional promised pay date—plus offline voice wage fill (`parse_wage_locally`).
  - Record dated advances and payments received (`add_wage_entry_flow` -> `repo.add_wage_claim_entry`), view full advance/payment history, copy a localized polite reminder message, mark settled (`settle_wage_claim_flow`), toggle 50% overdue credit into Bad-Day Cover (`compute_promised_wages_adjustment`), and download a 1-page printable PDF summary (`generate_wage_summary_pdf`).

### Feature 3: Lender Check
- **Where:** `ui/pages/help_tools.py` (Lender Check tab)
- **How it works:**
  - Connects directly to Stage 1 `compute_lender_check` for all three modes:
    1. `per_100_month` (₹ per ₹100 per month)
    2. `per_1000_period` (₹ per ₹1,000 per week/day)
    3. `lump_sum` (borrow & total repayment over days/weeks/months)
  - Displays upfront deduction, net cash received, total repayment, borrowing cost (`total_interest_paise`), repayment frequency & installment schedule, monthly and annualized effective IRR rates, a high-rate warning when `yearly_rate_pct > 36%`, before/after Bad-Day Cover days, and a button to add repayments as unpaid bills (`repo.create_obligation`).

### Feature 4: Welfare Schemes
- **Where:** `ui/pages/help_tools.py` (Schemes tab), `community_finance/core/schemes_data.py`
- **How it works:**
  - Displays sample guidance for **e-Shram**, **BOCW**, **PMJJBY & PMSBY**, and **PM SVANidhi** (`DEMO_WORKER_SCHEMES`).
  - Clearly distinguishes **Sample Guidance (Demo Data)** from **Officially Verified Current Eligibility** (`eshram.gov.in`, State Labour/BOCW Board, `jansuraksha.gov.in`, `pmsvanidhi.mohua.gov.in`).
  - Persists document-name checklists (no Aadhaar/ID numbers or photos collected) in SQLite via `repo.set_scheme_doc_checked` and displays readiness count (`X/Y docs`) and sample application steps.

### Feature 5: Community Help Group
- **Where:** `ui/pages/help_tools.py` (Help Group tab), `ui/state.py`, `community_finance/core/hash_chain.py`
- **How it works:**
  - Manages up to **8 trusted members** (`add_help_group_member_flow`) with validated optional UPI IDs.
  - Posts emergency support requests (`post_help_request_flow`) and records `gift` or `0% loan` (with repay date) pledges (`add_help_pledge_flow`).
  - Tracks pledge lifecycle: `unconfirmed` (50% weight), `confirmed` (100% weight), and `received`, computing weighted support and Bad-Day Cover delta via `compute_help_pledges_effective_value` and `compute_cover_delta_for_extra_cash`.
  - Every group action appends to the SHA-256 hash-chained log (`repo.append_help_log`) and verifies integrity with `verify_help_log_chain`.
  - Generates per-request UPI QR codes and explicitly states that pledges and QR codes only record intent or initiate payment—they never hold funds or verify payment completion.

### Feature 6: Local PDF & UPI QR Generation
- **Where:** `community_finance/core/reports.py`, `ui/pages/week.py`, `ui/pages/help_tools.py`
- **How it works:**
  - **PDF Reports (`fpdf2`):**
    - `generate_wage_summary_pdf`: 1-page printable wage summary (Wages Owed tab).
    - `generate_financial_activity_pdf`: balances, Bad-Day Cover, 7-day summary, unpaid bills, and up to 25 recent transactions (Week screen).
    - `generate_help_group_pdf`: members, weighted pledges, SHA-256 verification status, requests, and pledges (Help Group tab).
  - **UPI QR (`qrcode` + `Pillow`):**
    - `validate_upi_id` checks standard `handle@bank` syntax; `build_validated_upi_qr_png` calls Stage 1 `build_upi_pay_link` and returns `(upi_url, png_bytes)`.

### Feature 7: Offline Support Assistant
- **Where:** `community_finance/core/assistant.py`, `ui/pages/help_tools.py` (App Helper tab), `ui/pages/home.py`
- **How it works:**
  - Deterministic, local rule-based assistant supporting English, Kannada, and Hindi (plus Hinglish/Kanglish keywords) using existing `faq_q1..faq_q7` / `faq_a1..faq_a7` translations and live `AppState` metrics (`build_live_account_summary`).
  - When a question is outside offline knowledge, `answer_support_question` returns `is_known=False` and explicitly tells the user that the information is unavailable rather than inventing financial or government scheme rules.

---

## 2. Libraries Used (Zero Paid Services)
- `streamlit>=1.35.0,<2.0.0` (UI & browser audio input / HTML speech hooks)
- `plotly>=5.18.0,<7.0.0` (7-day & 30-day charts)
- `fpdf2>=2.8.0,<3.0.0` (100% local PDF generation)
- `qrcode>=8.0,<9.0` & `pillow>=10.0.0,<13.0.0` (100% local UPI QR PNG generation)

---

## 3. Incomplete / Optional Future Items
- **Air-gapped audio waveform transcription:** `st.audio_input` calls `faster_whisper` only if installed locally; otherwise users use the built-in browser `SpeechRecognition` widget or offline phrase/manual entry.
- **Known Stage 3 test issue:** `test_all_three_modes_empty_and_demo_navigation_and_add_entry` in `tests/test_ui_stage3.py` (line 240, `KeyError: 'chip_100'`) remains a known Stage 3 `AppTest` issue.

---

## 4. Actual Executed Test Results
- `.venv/bin/python -m unittest tests/test_core.py tests/test_db.py tests/test_stage4.py -v`: **47 / 47 passed** (`OK`).
- `.venv/bin/python -m unittest discover -s tests -v`: **51 / 52 passed**, 1 error (`test_all_three_modes_empty_and_demo_navigation_and_add_entry` in `tests/test_ui_stage3.py`).
