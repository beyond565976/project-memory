"""Current-turn visible response extraction shared by Stop consumers."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

TRANSCRIPT_TAIL_BYTES = 256 * 1024
TRANSCRIPT_TAIL_LINES = 200
VISIBLE_BLOCK_TYPES = {"text", "output_text"}
NON_VISIBLE_BLOCK_TYPES = {
    "thinking",
    "reasoning",
    "tool_use",
    "tool_result",
    "function_call",
    "function_call_output",
}


def visible_text_strings(value: object) -> list[str]:
    """Extract only user-visible text from known message/content shapes."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        found: list[str] = []
        for child in value:
            found.extend(visible_text_strings(child))
        return found
    if not isinstance(value, dict):
        return []

    # A nested message record is not a visible content block of its parent.
    if value.get("role") in {"assistant", "model", "user", "human"}:
        return []

    block_type = value.get("type")
    if block_type in NON_VISIBLE_BLOCK_TYPES:
        return []
    if block_type in VISIBLE_BLOCK_TYPES:
        text = value.get("text")
        if isinstance(text, str):
            return [text]
        content = value.get("content")
        return [content] if isinstance(content, str) else []
    # Typed blocks are allow-listed. Unknown future block types must not become
    # user-visible text merely because they happen to contain a content/text key.
    if isinstance(block_type, str) and block_type:
        return []

    found: list[str] = []
    for key in ("content", "text", "message", "output"):
        if key in value:
            found.extend(visible_text_strings(value[key]))
    return found


USER_ROLES = {"user", "human"}
USER_TYPES = {"user", "USER_INPUT"}
USER_SOURCES = {"USER_EXPLICIT"}


def is_user_record(value: object) -> bool:
    """Detect a real user turn record, the boundary Stop must never look past."""
    if not isinstance(value, dict):
        return False
    return (
        value.get("role") in USER_ROLES
        or value.get("type") in USER_TYPES
        or value.get("source") in USER_SOURCES
    )


def tail_lines(path: Path) -> list[str]:
    """Read only a bounded transcript tail; Stop must stay cheap even in long sessions."""
    try:
        with path.open("rb") as source:
            source.seek(0, 2)
            size = source.tell()
            start = max(0, size - TRANSCRIPT_TAIL_BYTES)
            source.seek(start)
            data = source.read(TRANSCRIPT_TAIL_BYTES)
    except OSError:
        return []

    # Unicode separators inside JSON strings must not split a user boundary.
    lines = data.splitlines()
    if start > 0 and lines:
        lines = lines[1:]
    return [line.decode("utf-8", errors="replace") for line in lines[-TRANSCRIPT_TAIL_LINES:]]


def latest(path, user=False):
    """Accept known record envelopes only. Never walk arbitrary nested tool data."""
    if not path.is_absolute() or not path.is_file():
        return ""
    for line in reversed(tail_lines(path)):
        if not line.strip():
            continue
        record = json.loads(line)
        if not isinstance(record, dict):
            return ""
        item = record
        for key in ("message", "payload"):
            child = record.get(key)
            if isinstance(child, dict) and "role" in child:
                item = child
                break
        is_user = is_user_record(record) or is_user_record(item)
        assistant = (
            item.get("role") in ("assistant", "model")
            or record.get("type") == "assistant"
            or (record.get("source") == "MODEL" and record.get("type") == "PLANNER_RESPONSE")
        )
        if is_user or assistant:
            if user != is_user:
                return ""
            value = item.get("content", item.get("text", item.get("message")))
            return "\n".join(visible_text_strings(value)).strip()
        if record.get("type") not in ("usage", "summary", "metadata"):
            return ""
    return ""


def message(payload, user=False):
    keys = ("prompt", "lastUserInput") if user else ("last_assistant_message", "lastAssistantMessage")
    for key in keys:
        if payload.get(key) is not None:
            value = payload[key]
            return value.strip() if isinstance(value, str) else ""
    transcript = payload.get("transcript_path") or payload.get("transcriptPath")
    return latest(Path(transcript).expanduser(), user) if transcript else ""
