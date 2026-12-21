"""Process one Pending batch using an explicitly selected CLI."""
import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
import plan
from pending import normalize_payload, parse_queue_time
from sensitive_guard import contains_sensitive_data
from storage import (
    enter_store, executable, private_open, read_relative, read_text, regular, replace,
    strict_json, validate_relative,
)

COMMANDS = {
    "codex": ["codex", "exec", "--sandbox", "read-only", "--ephemeral", "--skip-git-repo-check", "-"],
    "codebuddy": ["codebuddy", "-p", "--tools", "", "--no-session-persistence"],
    "claude": ["claude", "-p", "--tools", "", "--no-session-persistence"],
    "agy": ["agy", "--mode", "plan", "--sandbox", "--no-server", "--disable-slash-commands",
            "--input-format", "stream-json", "--output-format", "stream-json"],
}
MEMORY = Path("MEMORY.md")
STATE = Path("organizer-state.json")
PENDING = Path("pending.jsonl")
CONFIG = Path("config.json")
MAX_CONSTRAINT_FILE_CHARS = 20000
MAX_CONSTRAINTS_TOTAL_CHARS = 60000


def invoke(cli, program, prompt):
    argv = COMMANDS[cli].copy() if cli else [program]
    argv[0] = executable(argv[0])
    if cli == "agy":
        prompt = json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "OLDPWD"}
    with tempfile.TemporaryDirectory() as directory:
        env.update(PROJECT_MEMORY_ORGANIZING="1", PWD=directory)
        result = subprocess.run(argv, input=prompt, cwd=directory, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                encoding="utf-8", check=True, timeout=120)
    text = result.stdout.strip()
    if cli == "agy":
        events = [strict_json(line) for line in text.split("\n") if line.strip()]
        final, = [event["result"] for event in events if event.get("event") == "result"]
        if final["status"] != "SUCCESS":
            raise ValueError("model failure")
        text = final["response"].strip()
    if text.startswith("```json\n") and text.endswith("```"):
        text = text[8:-3].strip()
    return strict_json(text)


def timestamp(state, key):
    raw = state.get(key)
    if raw is None:
        return None
    time = parse_queue_time(raw)
    if time is None:
        raise ValueError("invalid timestamp")
    return time


def snapshot(cursor, quiet):
    rows = []
    with private_open(PENDING, errors="surrogateescape") as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        for line in stream:
            if not line.strip():
                continue
            try:
                item = strict_json(line)
                created = timestamp(item, "createdAt")
                if not created or (cursor and created <= cursor):
                    continue
                # Reject both invalid raw bytes and escaped lone surrogates.
                json.dumps(item, ensure_ascii=False, allow_nan=False).encode("utf-8")
                content, evidence = normalize_payload(item)
                key = item["id"]
                if not isinstance(key, str) or not 0 < len(key) <= 128:
                    raise ValueError("invalid id")
                rows.append((created, dict(id=key, createdAt=created.isoformat(),
                                           content=content, evidence=evidence)))
            except (AttributeError, KeyError, TypeError, ValueError):
                if not quiet:
                    print("Skipped invalid or sensitive pending entry", file=sys.stderr)
    rows.sort(key=lambda row: row[0])
    # Do not split equal timestamps across the cursor.
    if len(rows) <= 10:
        return rows
    return [row for row in rows if row[0] <= rows[9][0]]


def save(state):
    replace(STATE, json.dumps(state, indent=2) + "\n")


TRUNCATED = "\n...[truncated]"


def load_constraints(quiet):
    if not regular(CONFIG):
        return ""
    config = strict_json(read_text(CONFIG))
    if not isinstance(config, dict) or set(config) - {"constraintFiles"}:
        raise ValueError("invalid config")
    raw_files = config.get("constraintFiles", [])
    if raw_files is None:
        return ""
    if not isinstance(raw_files, list):
        raise ValueError("invalid constraintFiles")
    root = Path.cwd().parent
    labels = []
    seen = set()
    for item in raw_files:
        if not isinstance(item, str):
            raise ValueError("invalid constraint file entry")
        rel = item.strip()
        if not rel:
            continue
        label = validate_relative(rel)
        if label not in seen:
            seen.add(label)
            labels.append(label)
    chunks = []
    total = 0
    for label in labels:
        try:
            raw = read_relative(root, label, max_chars=MAX_CONSTRAINT_FILE_CHARS + 1)
        except FileNotFoundError:
            if not quiet:
                print(f"Skipped missing constraint file: {label}", file=sys.stderr)
            continue
        except UnicodeError:
            if not quiet:
                print(f"Skipped unreadable constraint file: {label}", file=sys.stderr)
            continue
        if len(raw) > MAX_CONSTRAINT_FILE_CHARS:
            body = raw[: MAX_CONSTRAINT_FILE_CHARS - len(TRUNCATED)].strip()
            text = body + TRUNCATED if body else ""
        else:
            text = raw.strip()
        if not text:
            continue
        chunk = f"--- {label} ---\n{text}"
        sep = 2 if chunks else 0
        if total + sep + len(chunk) > MAX_CONSTRAINTS_TOTAL_CHARS:
            if not quiet:
                print(f"Constraint budget reached; skipped {label} and remaining files", file=sys.stderr)
            break
        total += sep + len(chunk)
        chunks.append(chunk)
    return "\n\n".join(chunks)


def organize(args):
    state = strict_json(read_text(STATE)) if regular(STATE) else {}
    rows = snapshot(timestamp(state, "processedUntil"), args.due)
    if not rows:
        if not args.due:
            print("No eligible candidates")
        return
    now = datetime.now(timezone.utc)
    last = timestamp(state, "lastAttemptAt")
    if args.due:
        if len(rows) < 3 and now - rows[0][0] < timedelta(days=1):
            return
        if last and now - last < timedelta(minutes=30):
            return
    batch = [item for _, item in rows]
    if len({item["id"] for item in batch}) != len(batch):
        raise ValueError("duplicate id")
    original = read_text(MEMORY)
    sections = plan.parse_sections(original)
    if len({s.title for s in sections}) != len(sections):
        raise ValueError("ambiguous headings")
    related = [s for s in plan.related_memory(original, batch)
               if not contains_sensitive_data(s.text)]
    constraints = load_constraints(args.due)
    prompt = plan.build_prompt(batch, related, constraints)
    if contains_sensitive_data(prompt):
        raise ValueError("sensitive prompt")
    state["lastAttemptAt"] = now.isoformat()
    save(state)
    response = invoke(args.cli, args.program, prompt)
    operations = plan.validate_plan(response, batch, original, {s.title for s in related})
    updated, active, retired = plan.apply_operations(original, operations)
    if not (plan.verify_memory(updated, active, retired)
            and plan.verify_operation_scope(original, updated, operations)):
        raise ValueError("unsafe edits")
    if read_text(MEMORY) != original or not regular(PENDING):
        raise ValueError("concurrent edit")
    if updated != original:
        replace(MEMORY, updated)
    try:
        state.update(processedUntil=rows[-1][0].isoformat(),
                     lastSuccessAt=datetime.now(timezone.utc).isoformat())
        save(state)
    except Exception:
        if updated != original and read_text(MEMORY) == updated:
            replace(MEMORY, original)
        raise
    print(f"Processed {len(batch)} candidates")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--cli", choices=COMMANDS)
    choice.add_argument("--program", help="absolute path to a trusted stdin/stdout wrapper")
    parser.add_argument("--due", action="store_true", help="apply batch and retry thresholds")
    args = parser.parse_args()
    if args.program is not None and not os.path.isabs(args.program):
        parser.error("--program requires an absolute path")
    if os.getenv("PROJECT_MEMORY_ORGANIZING"):
        return
    if not enter_store(Path.cwd()):
        sys.exit("Project Memory disabled or unsupported Git layout")
    if regular(PENDING):
        with private_open(Path(".organizer-run.lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            organize(args)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Organization failed ({type(exc).__name__}). Check CLI, files and plan.")
