# Community Finance — SQLite Database Architecture (Stage 2)

## Overview

Stage 2 replaces the React/IndexedDB + `localStorage` persistence (`src/core/storage.ts`) with a local-first, offline-only SQLite persistence layer in `community_finance/db/` with **₹0 external dependencies** (Python standard library `sqlite3` only).

All monetary values are stored strictly as **`INTEGER` paise** (`100 paise = ₹1`) to match Stage 1 dataclasses and avoid floating-point rounding drift.

---

## Module Layout

| File | Responsibility |
| --- | --- |
| `community_finance/db/__init__.py` | Public package exports (`FinanceRepository`, schema/connection helpers, backup functions). |
| `community_finance/db/schema.sql` | Versioned SQLite DDL (v1), `CHECK` constraints, `FOREIGN KEY` constraints, and indexes. |
| `community_finance/db/database.py` | OS-appropriate data path resolution, `WAL` & `PRAGMA foreign_keys = ON` connection setup, `SAVEPOINT`-capable `transaction_scope`, and idempotent schema initialization. |
| `community_finance/db/repository.py` | `FinanceRepository` implementing full per-entity CRUD, atomic `AppState` load/save, hash-chained `help_group_logs` appends, persistent `scheme_checklists`, and JSON backup/restore. |
| `community_finance/db/backup.py` | React-compatible camelCase JSON export (`export_state_as_json`) and strict validating importer (`parse_imported_backup`, `parse_imported_state`). |

---

## Storage Path & Connection Settings

- **Default DB directory (`get_default_app_data_dir()`):**
  - Overridable via `COMMUNITY_FINANCE_DATA_DIR` or `COMMUNITY_FINANCE_DB_PATH`
  - macOS: `~/Library/Application Support/CommunityFinance/community_finance.db`
  - Windows: `%LOCALAPPDATA%\CommunityFinance\community_finance.db`
  - Linux / POSIX: `$XDG_DATA_HOME/CommunityFinance/community_finance.db` (default `~/.local/share/...`)
- **Connection Pragmas (`open_connection()`):**
  - `PRAGMA foreign_keys = ON;` (always enabled, including `:memory:`)
  - `PRAGMA journal_mode = WAL;` and `PRAGMA synchronous = NORMAL;` (file-backed DBs)
  - `isolation_level = None` with explicit `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` (and `SAVEPOINT` for nested `transaction_scope` blocks)

---

## Relational Schema (`schema.sql` v1)

### Metadata & Settings
- `schema_migrations(version PK, applied_at)` — tracks applied schema version (`1`).
- `settings(id PK CHECK (id = 1), ...)` — single-row configuration storing `app_version`, `mode`, `language`, `text_size`, `cover_target_days`, `reserve_target_days`, `starting_daily_essential`, `lean_months_json`, `include_promised_wages_in_cover`, `onboarding_completed`, `last_backup_at`, `demo_tag`, `help_group_name`.
- `consent_logs(id AUTOINCREMENT PK, timestamp, action)` — user consent/audit entries mapped to `Settings.consent_log`.

### Core Ledger & Cash Tracking
- `accounts(id PK, type, name, opening_balance, member_id, sort_order)` — Cash, UPI, Bank pots.
- `income_sources(id PK, name, kind, sort_order)` — wage, gig, stipend, family, other sources.
- `transactions(id PK, occurred_at, type, amount, account_id FK, category_id, source_id, is_essential, note, entry_method, dedupe_key, paid_by_member_id)`
  - `FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE RESTRICT`
  - `amount` is signed `INTEGER` paise (allows signed `adjustment` entries).
  - Indexed on `occurred_at` and `account_id`.
- `day_logs(date PK, status)` — daily work status (`worked`, `no_work`, `unknown`).
- `cash_counts(id PK, date, counted, expected, difference, tag)` — physical cash reconciliations.
- `reserve_moves(id PK, date, amount >= 0, note)` — logical set-aside labels (remains in Total A).
- `obligations(id PK, title, amount >= 0, due_date, recurrence, is_essential, paid)` — bills & recurring commitments (indexed on `due_date`).

### Wages Owed
- `wage_claims(id PK, employer_name, rate_per_day >= 0, promised_date, status, sort_order)`
- `wage_claim_days(claim_id FK, work_date, PK (claim_id, work_date))` — `ON DELETE CASCADE` to `wage_claims(id)`.
- `wage_claim_entries(id PK, claim_id FK, kind ('advance'|'payment'), entry_date, amount >= 0)` — `ON DELETE CASCADE` to `wage_claims(id)`, indexed on `claim_id`.

### Household & Student Extensions
- `household_members(id PK, name, role, upi_id, sort_order)`
- `household_category_budgets(category_id PK, monthly_budget >= 0)`
- `expense_splits(id PK, transaction_id FK, member_id, paid_by_member_id, share >= 0, settled)` — `ON DELETE CASCADE` to `transactions(id)`, indexed on `transaction_id`.
- `contributions(id PK, member_id, date, amount >= 0, purpose, sort_order)`
- `expected_incomes(id PK, title, amount >= 0, expected_date, received)`

### Help Group (Mutual Aid & Hash-Chained Audit Log)
- `help_group_members(id PK, name, upi_id, sort_order)`
- `help_group_requests(id PK, requester_id, requester_name, purpose, amount >= 0, created_at, status, sort_order)`
- `help_group_pledges(id PK, request_id FK, pledger_id, pledger_name, kind, amount >= 0, repay_date, status, created_at)` — `ON DELETE CASCADE` to `help_group_requests(id)`, indexed on `request_id`.
- `help_group_logs(seq PK, timestamp, action, payload, prev_hash, hash)` — append-only SHA-256 hash chain verified by `community_finance.core.hash_chain.verify_help_log_chain`.

### Welfare Scheme Checklists
- `scheme_checklists(scheme_id, doc_key, checked, updated_at, PK (scheme_id, doc_key))` — persists document readiness checkboxes independently of `AppState` and exports/imports inside JSON backups.

---

## Atomic Persistence & Legacy Compatibility

1. **Atomic `AppState` Replacement (`save_app_state`):** Clears and re-inserts `AppState` tables in dependency order inside a single `BEGIN IMMEDIATE` transaction; any `CHECK` or `FOREIGN KEY` violation rolls back completely. Insertion order is preserved via `sort_order` / `rowid`.
2. **React Backup Compatibility (`backup.py`):**
   - Exports `{"exportedAt", "app": "Community Finance", "data": <camelCase AppState>, "schemeChecklists"?: ...}`.
   - Imports both wrapped (`{"data": ...}`) and unwrapped React `AppState` payloads, applies React `mergeWithDefaults` fallback rules for empty `accounts` / `incomeSources` / `household.members` / `helpGroup.members`, validates exact integer paise (rejecting floats/booleans), and supports both `scheme_id:doc_key` and React `scheme_id_doc_key` checklist keys.
