"""Register one pair of user hooks in a standard host configuration."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from storage import read_text, regular, replace, strict_json

TARGETS = {
    "codex": ".codex/hooks.json",
    "claude": ".claude/settings.json",
    "codebuddy": ".codebuddy/settings.json",
    "workbuddy": ".workbuddy/settings.json",
    "antigravity": ".gemini/config/hooks.json",
}


def merge(data, host, remove):
    flat = host == "antigravity"
    group = "project-memory" if flat else "hooks"
    hooks = data.get(group, {})
    if not isinstance(hooks, dict):
        raise ValueError("unexpected hooks group")
    changed = False
    for event in ("PreInvocation" if flat else "UserPromptSubmit", "Stop"):
        command = shlex.join([sys.executable, "-IS", str(ROOT / "src/hook.py"), host, event])
        item = {"type": "command", "command": command}
        entry = item if flat else {"hooks": [item]}
        entries = hooks.get(event, [])
        if not isinstance(entries, list):
            raise ValueError("unexpected event format")
        if remove:
            if entry in entries:
                entries.remove(entry)
                if not entries:
                    del hooks[event]
                changed = True
        elif entry not in entries:
            entries.append(entry)
            hooks[event] = entries
            changed = True
    if changed:
        if hooks:
            data[group] = hooks
        else:
            del data[group]
    return changed


def update(path, host, remove):
    existed = regular(path)
    old = read_text(path) if existed else "{}"
    data = strict_json(old)
    if not isinstance(data, dict):
        raise ValueError("expected JSON object")
    if not merge(data, host, remove):
        print("unchanged")
        return
    new = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if existed:
        fd, backup = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".pm-backup-")
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(old)
        print("Backup", backup)
    if regular(path) != existed or (existed and read_text(path) != old):
        raise ValueError("concurrent configuration change")
    replace(path, new)
    print("Updated", path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "uninstall"])
    parser.add_argument("host", choices=TARGETS)
    args = parser.parse_args()
    remove = args.action == "uninstall"
    home = Path.home().resolve(strict=True)
    path = home / TARGETS[args.host]
    if args.host == "codex" and os.environ.get("CODEX_HOME"):
        if Path(os.environ["CODEX_HOME"]).resolve() != path.parent:
            raise ValueError("custom CODEX_HOME unsupported")
    parent = home
    for part in path.parent.relative_to(home).parts:
        parent /= part
        if parent.is_symlink():
            raise ValueError("linked configuration directory")
        if not remove:
            parent.mkdir(mode=0o700, exist_ok=True)
        if not parent.exists():
            return
    fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        update(path, args.host, remove)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f"Cannot safely update host configuration ({type(error).__name__}). "
                 "Check file format, links, permissions, CODEX_HOME and concurrent edits.")
