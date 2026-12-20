#!/usr/bin/env python3
"""Conservative deterministic guard for credentials entering Project Memory."""
from __future__ import annotations

import re

_EXPLICIT_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----", re.IGNORECASE),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b", re.IGNORECASE),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{16,}\b", re.IGNORECASE),
    re.compile(
        r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"
    ),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}\b", re.IGNORECASE),
)
_ASSIGNMENT = re.compile(
    r"(?i)(?:^|[^a-z0-9])(?:api[_ -]?key|token|access[_ -]?token|auth[_ -]?token|password|passwd|secret)\b"
    r"['\"]?\s*[:=]\s*['\"]?([^\s'\";,，。；]{8,})"
)
_PLACEHOLDERS = {
    "placeholder",
    "redacted",
    "example",
    "your_token",
    "your-token",
    "your_api_key",
    "your-api-key",
    "changeme",
}


def contains_sensitive_data(text: str) -> bool:
    """Reject obvious credential material; intentionally avoid broad semantic PII guessing."""
    if any(pattern.search(text) for pattern in _EXPLICIT_PATTERNS):
        return True
    for match in _ASSIGNMENT.finditer(text):
        value = match.group(1).strip().lower()
        if value not in _PLACEHOLDERS and not value.startswith(("<", "${")):
            return True
    return False
