"""SQLite database, repository, and JSON backup/restore package for Community Finance."""

from .backup import (
    export_state_as_json,
    parse_imported_backup,
    parse_imported_state,
    state_to_react_dict,
)
from .database import (
    CURRENT_SCHEMA_VERSION,
    get_default_app_data_dir,
    get_default_db_path,
    get_schema_version,
    initialize_connection,
    initialize_database,
    open_connection,
    transaction_scope,
)
from .repository import FinanceRepository

__all__ = [
    "CURRENT_SCHEMA_VERSION",
    "FinanceRepository",
    "export_state_as_json",
    "get_default_app_data_dir",
    "get_default_db_path",
    "get_schema_version",
    "initialize_connection",
    "initialize_database",
    "open_connection",
    "parse_imported_backup",
    "parse_imported_state",
    "state_to_react_dict",
    "transaction_scope",
]
