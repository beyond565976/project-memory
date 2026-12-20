"""Validate candidates and serialize duplicate detection with append."""
import fcntl
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sensitive_guard import contains_sensitive_data
from storage import private_open, read_text, regular, strict_json

MAX_CONTENT_CHARS = 4000
MAX_EVIDENCE_ITEMS = 5
MAX_EVIDENCE_CHARS = 500


def normalize_payload(raw: object) -> tuple[str, list[str]]:
    if not isinstance(raw, dict):
        raise ValueError("input must be a JSON object")

    content = raw.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("content must be a non-empty string")
    content = content.strip()
    if len(content) > MAX_CONTENT_CHARS:
        raise ValueError(f"content exceeds {MAX_CONTENT_CHARS} characters")

    raw_evidence = raw.get("evidence", [])
    if raw_evidence is None:
        raw_evidence = []
    if not isinstance(raw_evidence, list):
        raise ValueError("evidence must be an array of strings")

    evidence: list[str] = []
    seen: set[str] = set()
    for value in raw_evidence:
        if not isinstance(value, str):
            raise ValueError("evidence must contain only strings")
        normalized = value.strip()
        if len(normalized) > MAX_EVIDENCE_CHARS:
            raise ValueError(
                f"evidence item exceeds {MAX_EVIDENCE_CHARS} characters"
            )
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        if len(evidence) < MAX_EVIDENCE_ITEMS:
            evidence.append(normalized)

    if contains_sensitive_data("\n".join([content, *evidence])):
        raise ValueError("candidate contains credential-like sensitive data")

    return content, evidence


def parse_queue_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def capture(raw: dict, source: dict) -> None:
    content, evidence = normalize_payload(raw)
    if contains_sensitive_data(json.dumps(source, ensure_ascii=False)):
        raise ValueError("unsafe source")
    path = Path("pending.jsonl")
    with private_open(path, "a+", errors="surrogateescape") as output:
        fcntl.flock(output.fileno(), fcntl.LOCK_EX)
        output.seek(0)
        # Keep commit time strictly increasing, including after clock rollback.
        now = datetime.now().astimezone()
        for line in output:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue
            old = record.get("source")
            if isinstance(old, dict) and old.get("sourceTurnKey") == source["sourceTurnKey"]:
                return
            previous = parse_queue_time(record.get("createdAt"))
            if previous:
                now = max(now, previous + timedelta(microseconds=1))
        state = Path("organizer-state.json")
        if regular(state):
            try:
                data = strict_json(read_text(state))
            except ValueError:
                data = None  # A corrupt cursor must not disable local capture.
            if isinstance(data, dict):
                cursor = parse_queue_time(data.get("processedUntil"))
                if cursor:
                    now = max(now, cursor + timedelta(microseconds=1))
        candidate = {
            "id": "pmc-" + uuid.uuid4().hex,
            "createdAt": now.isoformat(timespec="microseconds"),
            "content": content, "evidence": evidence, "source": source,
        }
        line = json.dumps(candidate, ensure_ascii=False, separators=(",", ":")) + "\n"
        line.encode("utf-8")
        # A crash mid-append can leave a partial last line; never glue a new record onto it.
        size = os.fstat(output.fileno()).st_size
        if size and os.pread(output.fileno(), 1, size - 1) != b"\n":
            line = "\n" + line
        output.seek(0, os.SEEK_END)
        output.write(line)
        output.flush()
        os.fsync(output.fileno())
