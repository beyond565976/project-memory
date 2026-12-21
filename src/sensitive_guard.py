#!/usr/bin/env python3
"""Conservative deterministic guard for credentials entering Project Memory."""
from __future__ import annotations

import re

_EXPLICIT_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])AKIA[0-9A-Z]{16}(?![A-Za-z0-9_])"),
    re.compile(r"(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{20,}(?![A-Za-z0-9_])"),
    re.compile(r"(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{20,}(?![A-Za-z0-9_])"),
    re.compile(r"(?<![A-Za-z0-9_])sk-[A-Za-z0-9_-]{20,}(?![A-Za-z0-9_-])"),
    re.compile(r"(?<![A-Za-z0-9_])xox[baprs]-[A-Za-z0-9-]{10,}(?![A-Za-z0-9-])", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_])AIza[0-9A-Za-z_-]{35}(?![A-Za-z0-9_-])"),
    re.compile(r"(?<![A-Za-z0-9_])(?:sk|rk)_live_[0-9A-Za-z]{16,}(?![A-Za-z0-9_])", re.IGNORECASE),
    re.compile(
        r"(?<![A-Za-z0-9_])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?![A-Za-z0-9_-])"
    ),
    re.compile(r"(?<![A-Za-z0-9_])Bearer\s+[A-Za-z0-9._~+/=-]{16,}(?![A-Za-z0-9._~+/=-])", re.IGNORECASE),
)
_ASSIGNMENT = re.compile(
    r"(?i)(?:^|[^a-z0-9])(?:api[_ -]?key|token|access[_ -]?token|auth[_ -]?token|password|passwd|secret)(?![a-z0-9])"
    r"(?:\\?['\"])?\s*[:=]\s*"
    r"(?:"
    r"\"(?P<dq>(?:\\[^\r\n]|[^\"\\\s\r\n]){8,})\"?"
    r"|'(?P<sq>(?:\\[^\r\n]|[^'\\\s\r\n]){8,})'?"
    r"|\\\"(?P<edq>(?:\\(?:\\\\\"|\\|[^\"\\\r\n])|[^\"\\\s\r\n]){8,})(?:\\\")?"
    r"|\\'(?P<esq>(?:\\(?:\\\\'|\\|[^'\\\r\n])|[^'\\\s\r\n]){8,})(?:\\')?"
    r"|(?P<bare>(?!\\['\"])(?:\\[^\r\n]?|[^'\"\\\s;,，。；]){8,})"
    r")"
)
_HAS_ASCII_VISIBLE = re.compile(r"[\x21-\x7e]")
_PLACEHOLDER_TEMPLATE = re.compile(r"^(?:<[a-z0-9_.-]+>|\$\{[a-z0-9_.-]+\})$")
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
        raw = next(group for group in match.groupdict().values() if group is not None)
        value = raw.strip().lower()
        if (
            _HAS_ASCII_VISIBLE.search(value)
            and value not in _PLACEHOLDERS
            and not _PLACEHOLDER_TEMPLATE.match(value)
        ):
            return True
    return False
