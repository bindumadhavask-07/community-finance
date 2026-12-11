"""SHA-256 append-only hash-chained event log for Help Group records.

Produces hashes identical to the original TypeScript implementation by using
compact JSON serialization (no spaces) and the exact pipe-delimited preimage:
    "{seq}|{timestamp}|{action}|{payload}|{prev_hash}"
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .models import HelpLogEntry


def sha256_hex(message: str) -> str:
    """Return lowercase hexadecimal SHA-256 digest of a UTF-8 string."""
    return hashlib.sha256(message.encode("utf-8")).hexdigest()


def append_help_log_entry(
    log: List[HelpLogEntry],
    action: str,
    payload_obj: Dict[str, Any],
    timestamp: Optional[str] = None,
) -> List[HelpLogEntry]:
    """Append a new hash-linked entry to a Help Group log and return a new list."""
    ts = timestamp if timestamp is not None else datetime.now(timezone.utc).isoformat()
    prev_hash = "GENESIS" if len(log) == 0 else log[-1].hash
    seq = len(log) + 1
    # Match JavaScript JSON.stringify compact output (no whitespace)
    payload = json.dumps(payload_obj, separators=(",", ":"), ensure_ascii=False)
    entry_hash = sha256_hex(f"{seq}|{ts}|{action}|{payload}|{prev_hash}")
    return [
        *log,
        HelpLogEntry(
            seq=seq,
            timestamp=ts,
            action=action,
            payload=payload,
            prev_hash=prev_hash,
            hash=entry_hash,
        ),
    ]


def verify_help_log_chain(log: List[HelpLogEntry]) -> Dict[str, Any]:
    """Verify sequence numbering, prev_hash links, and SHA-256 digests."""
    expected_prev = "GENESIS"
    for i, entry in enumerate(log):
        if entry.seq != i + 1 or entry.prev_hash != expected_prev:
            return {"valid": False, "checked_count": i, "broken_at_seq": entry.seq}
        recomputed = sha256_hex(
            f"{entry.seq}|{entry.timestamp}|{entry.action}|{entry.payload}|{entry.prev_hash}"
        )
        if recomputed != entry.hash:
            return {"valid": False, "checked_count": i, "broken_at_seq": entry.seq}
        expected_prev = entry.hash
    return {"valid": True, "checked_count": len(log), "broken_at_seq": None}
