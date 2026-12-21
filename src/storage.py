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


def validate_relative(rel):
    """Validate a safe relative file path and return its normalized POSIX label."""
    if not isinstance(rel, str) or "\x00" in rel:
        raise ValueError("unsafe relative path")
    if rel.endswith(("/", "/.")) or rel == ".":
        raise ValueError("unsafe relative path")
    path = Path(rel)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise ValueError("unsafe relative path")
    return path.as_posix()


def read_relative(root, rel, max_chars=None):
    """Read a regular, unlinked UTF-8 file strictly inside root without following symlinks."""
    path = Path(validate_relative(rel))
    dir_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in path.parts[:-1]:
            next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
            os.close(dir_fd)
            dir_fd = next_fd
        fd = os.open(path.parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    finally:
        os.close(dir_fd)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("expected a regular, unlinked file")
        with os.fdopen(fd, "r", encoding="utf-8", newline="") as stream:
            fd = -1
            return stream.read() if max_chars is None else stream.read(max_chars)
    finally:
        if fd >= 0:
            os.close(fd)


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
