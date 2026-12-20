"""File operations for short-lived CLI processes on POSIX."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile


def executable(name):
    paths = os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p))
    binary = shutil.which(name, path=paths)
    if not binary or not os.path.isabs(binary):
        raise ValueError("CLI unavailable")
    return binary


def enter_store(cwd):
    """Pin the main worktree store as cwd, even when invoked from a linked checkout."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    result = subprocess.run(
        [executable("git"), "-C", str(cwd), "rev-parse", "--show-toplevel",
         "--path-format=absolute", "--git-common-dir"],
        capture_output=True, env=env, timeout=3,
    )
    if result.returncode:
        return False
    _, common = os.fsdecode(result.stdout).removesuffix("\n").split("\n")
    git = Path(common)
    if not git.is_absolute() or git.name != ".git" or git.is_symlink():
        return False
    directory = git.parent / ".agent-memory"
    try:
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        os.fchdir(fd)
    finally:
        os.close(fd)
    return regular(Path("MEMORY.md"))


def regular(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("expected a regular, unlinked file")
    return True


def private_open(path, mode="r", **kwargs):
    def opener(name, flags):
        fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            os.close(fd)
            raise ValueError("unsafe file")
        return fd

    regular(path)
    return open(path, mode, encoding="utf-8", opener=opener, newline="", **kwargs)


def read_text(path):
    with private_open(path) as stream:
        return stream.read()


def strict_json(text):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate JSON keys")
        return result

    def invalid(_):
        raise ValueError("invalid JSON number")

    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid)


def replace(path, text):
    regular(path)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)
