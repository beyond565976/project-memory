"""Offline integration tests. Child PATH contains only Git and explicit test doubles."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-IS"]
HOSTS = {
    "codex": ".codex/hooks.json", "claude": ".claude/settings.json",
    "workbuddy": ".workbuddy/settings.json", "codebuddy": ".codebuddy/settings.json",
    "antigravity": ".gemini/config/hooks.json",
}
EXAMPLE = (ROOT / "examples/MEMORY.md").read_text()
MARKER = '<project-memory-candidate>{"content":"QuartzClock drift","evidence":["suite"]}</project-memory-candidate>'
MEM = dict(title="QuartzClock", keywords=["drift"], experience="check offset",
           reason="timer precision", verification="run clock suite")
ADD = dict(action="ADD", targetTitle=None, memory=MEM)
NOOP = dict(action="NO_OP", targetTitle=None, memory=None)

FAKE = '''
import json, os, sys
from pathlib import Path
assert os.environ["PROJECT_MEMORY_ORGANIZING"] == "1"
assert not Path(".git").exists() and not Path("MEMORY.md").exists()
prompt = sys.stdin.read()
agy = "--input-format" in sys.argv
if agy:
    prompt = json.loads(prompt)["message"]["content"]
home = Path.home()
(home / "sent").write_text(prompt)
(home / "argv").write_text(json.dumps(sys.argv))
if (home / "conflict").exists():
    (home / "project/.agent-memory/MEMORY.md").write_text("human")
reply = (home / "reply").read_text()
if agy:
    print(json.dumps(dict(event="note", text="a\u2028b"), ensure_ascii=False))
    print(json.dumps(dict(event="result", result=dict(status="SUCCESS", response=reply))))
else:
    print(reply)
'''


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.repo = self.home / "project"
        self.repo.mkdir()
        self.bin = self.home / "bin"
        self.bin.mkdir()
        (self.bin / "git").symlink_to(shutil.which("git"))
        self.env = dict(HOME=str(self.home), PATH=str(self.bin), TMPDIR=str(self.home),
                        GIT_CONFIG_NOSYSTEM="1", LC_ALL="C")
        self.call(["git", "init", "-q"])
        self.store = self.repo / ".agent-memory"
        self.memory = self.store / "MEMORY.md"
        self.pending = self.store / "pending.jsonl"
        self.state = self.store / "organizer-state.json"

    def call(self, cmd, payload=None, ok=True, cwd=None, env=None):
        result = subprocess.run(cmd, cwd=cwd or self.repo, env=env or self.env,
                                input=json.dumps(payload), text=True, capture_output=True, timeout=12)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def enable(self):
        self.store.mkdir(mode=0o700)
        self.memory.write_text(EXAMPLE)

    def install(self, host, action="install", ok=True):
        self.call(PYTHON + [ROOT / "install.py", action, host], ok=ok)

    def stop(self, turn="t", text=MARKER, **extra):
        data = dict(session_id="example", cwd=str(self.repo), turn_id=turn)
        if text is not None:
            data["last_assistant_message"] = text
        self.call(PYTHON + [ROOT / "src/hook.py", "codex", "Stop"], dict(data, **extra))

    def fake(self, name, operation=ADD):
        binary = self.bin / name
        binary.write_text("#!" + sys.executable + " -IS\n" + FAKE)
        binary.chmod(0o700)
        ids = [json.loads(line)["id"] for line in self.pending.read_text().splitlines()]
        reply = dict(handledCandidateIds=ids, operations=[operation])
        (self.home / "reply").write_text(json.dumps(reply))
        return binary

    def organize(self, *args, **kwargs):
        return self.call(PYTHON + [ROOT / "organize.py", *args], **kwargs)

    def test_install_and_run_every_host(self):
        self.enable()
        for host, location in HOSTS.items():
            with self.subTest(host=host):
                flat = host == "antigravity"
                group = "project-memory" if flat else "hooks"
                path = self.home / location
                path.parent.mkdir(parents=True)
                old = {"other": 7, group: {"Stop": [{"command": "keep"}]}}
                path.write_text(json.dumps(old))
                self.install(host)
                installed = path.read_bytes()
                self.install(host)
                self.assertEqual(installed, path.read_bytes())
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                config = json.loads(installed)[group]
                self.assertEqual(len(config["Stop"]), 2)
                def emit(event, **payload):
                    entry = config[event][-1]
                    command = (entry if flat else entry["hooks"][0])["command"]
                    return self.call(shlex.split(command), payload)
                if flat:
                    transcript = self.home / "chat"
                    transcript.write_text(json.dumps(dict(type="USER_INPUT", source="USER_EXPLICIT",
                                                          content="purgeExpired")))
                    data = dict(conversationId="example", workspacePaths=[],
                                transcriptPath=str(transcript), terminationReason="NO_TOOL_CALL")
                    self.assertFalse(emit("PreInvocation", invocationNum=1, **data))
                    self.assertFalse(emit("PreInvocation", invocationNum=False, **data))
                    result = json.loads(emit("PreInvocation", invocationNum=0, **data))
                    context = result["injectSteps"][0]["systemMessage"]["systemMessage"]
                    transcript.write_text(json.dumps(dict(type="PLANNER_RESPONSE", source="MODEL",
                                                          content=MARKER)))
                    self.assertEqual(json.loads(emit("Stop", fullyIdle=False, **data)), {"decision": "allow"})
                    self.assertEqual(json.loads(emit("Stop", fullyIdle=True, **data)), {"decision": "allow"})
                else:
                    data = dict(cwd=str(self.repo), session_id="example")
                    result = json.loads(emit("UserPromptSubmit", prompt="purgeExpired", **data))
                    context = result["hookSpecificOutput"]["additionalContext"]
                    if "buddy" in host:
                        transcript = self.home / "chat"
                        transcript.write_text(json.dumps(dict(message=dict(role="assistant",
                            content=[dict(type="text", text=MARKER)]))))
                        data.update(transcript_path=str(transcript))
                    else:
                        data.update(last_assistant_message=MARKER)
                    emit("Stop", **data)
                    emit("Stop", **data)
                self.assertIn("测试时钟", context)
                self.assertNotIn("QuartzClock", context)
                self.install(host, "uninstall")
                self.install(host, "uninstall")
                self.assertEqual(json.loads(path.read_text()), old)
                backups = list(path.parent.glob(path.name + ".pm-backup-*"))
                self.assertEqual(len(backups), 2)
                self.assertTrue(all(p.stat().st_mode & 0o777 == 0o600 for p in backups))
        rows = [json.loads(line) for line in self.pending.read_text().splitlines()]
        self.assertCountEqual([r["source"]["platform"] for r in rows], HOSTS)

    def test_installer_refuses_unsafe_merge(self):
        path = self.home / HOSTS["codex"]
        path.parent.mkdir()
        for data in ('{', '[]', '{"hooks":{"Stop":1}}', '{"a":1,"a":2}'):
            path.write_text(data)
            self.install("codex", ok=False)
            self.assertEqual(path.read_text(), data)
        path.unlink()
        target = self.home / "other"
        target.write_text("{}")
        path.symlink_to(target)
        self.install("codex", ok=False)
        self.assertEqual(target.read_text(), "{}")

    def test_disabled_and_links(self):
        self.stop()
        self.assertFalse(self.store.exists())
        self.enable()
        self.pending.symlink_to(self.memory)
        self.stop()
        self.assertEqual(self.memory.read_text(), EXAMPLE)
        self.pending.unlink()
        self.memory.unlink()
        self.memory.symlink_to(ROOT / "examples/MEMORY.md")
        self.stop()
        self.assertFalse(self.pending.exists())

    def test_latest_only_and_guard(self):
        self.enable()
        chat = self.home / "chat"
        older = json.dumps(dict(role="assistant", content=MARKER))
        for latest in [dict(role="user", content=MARKER), dict(payload=dict(role="user")),
                       dict(role="assistant", content=[dict(type="thinking", text=MARKER)]),
                       dict(role="assistant", content="done"), dict(type="tool_result", text=MARKER)]:
            chat.write_text(older + "\n" + json.dumps(latest))
            self.stop(text=None, transcript_path=str(chat))
        chat.write_text(older)
        self.stop(text="ok", transcript_path=str(chat))
        self.stop(stop_hook_active=True)
        self.stop(text=MARKER + MARKER)
        self.stop(text=MARKER + "trailing")
        self.stop(text=MARKER.replace("suite", "token=" + "x"*20))
        self.stop(text=MARKER.replace("suite", r"password=Abcd\\efgh1234"))
        self.stop(text=MARKER.replace("suite", "password=!!!!!!!!!!!!"))
        self.stop(text=MARKER.replace("suite", "password=<!!!!!!!!!!!"))
        self.stop(text=MARKER.replace("suite", r'{\"password\": \"Abcd123\\\"efgh1234\"}'))
        self.stop(text=MARKER.replace("suite", "使用github_pat_" + "A"*24 + "即可"))
        self.stop(continuationActive=True)
        self.assertFalse(self.pending.exists())
        self.stop(text=None, transcript_path=str(chat), continuationActive="false")
        self.assertEqual(len(self.pending.read_text().splitlines()), 1)
        self.stop(text=MARKER.replace("suite", "other"))
        self.assertEqual(len(self.pending.read_text().splitlines()), 1)
        self.stop(turn="t-chinese-doc", text=MARKER.replace("suite", "配置token: 仅用于说明请求格式"))
        self.assertEqual(len(self.pending.read_text().splitlines()), 2)
        # Sensitive sections must not crowd out valid recall results past the candidate limit.
        leaks = "\n\n".join(
            f"## Leak {i}\n\nStatus: Active\n\nKeywords:\nLeakTarget, LeakTarget\n\n### 经验\npassword=Abcd\\efgh{i:04d}"
            for i in range(12)
        )
        self.memory.write_text(leaks + "\n\n" + EXAMPLE.replace("FrostCache", "LeakTarget"))
        out = self.call(PYTHON + [ROOT / "src/hook.py", "codex", "UserPromptSubmit"],
                        dict(cwd=str(self.repo), prompt="LeakTarget"))
        ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("LeakTarget 缓存清理", ctx)
        self.assertNotIn("Abcd\\efgh", ctx)

    def test_worktree_and_recursion(self):
        self.enable()
        self.call(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                   "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "initial"])
        linked = self.home / "linked"
        self.call(["git", "worktree", "add", "--detach", "-q", linked])
        cmd = PYTHON + [ROOT / "src/hook.py", "codex", "UserPromptSubmit"]
        payload = dict(cwd=str(linked), prompt="测试时钟")
        self.assertFalse(self.call(cmd, payload, env=dict(self.env, PROJECT_MEMORY_ORGANIZING="1")))
        agy_stop = PYTHON + [ROOT / "src/hook.py", "antigravity", "Stop"]
        self.assertEqual(
            json.loads(self.call(agy_stop, dict(cwd=str(linked)), env=dict(self.env, PROJECT_MEMORY_ORGANIZING="1"))),
            {"decision": "allow"},
        )
        self.assertIn("FrostCache", self.call(cmd, payload))
        self.stop(cwd=str(linked))
        program = self.fake("local wrapper")
        self.organize("--program", program, cwd=linked)
        self.assertIn("QuartzClock", self.call(cmd, dict(payload, prompt="QuartzClock")))
        self.assertFalse((linked / ".agent-memory").exists())

    def test_mock_cli_matrix(self):
        self.enable()
        self.stop()
        original = self.pending.read_bytes()
        for cli in ("agy", "claude", "codebuddy", "codex"):
            with self.subTest(cli=cli):
                self.fake(cli)
                self.organize("--cli", cli)
                self.assertIn("QuartzClock", self.memory.read_text())
                self.assertEqual(self.pending.read_bytes(), original)
                self.assertNotIn("sourceTurnKey", (self.home / "sent").read_text())
                self.assertNotIn("FrostCache", (self.home / "sent").read_text())
                argv = json.loads((self.home / "argv").read_text())
                self.assertNotIn("QuartzClock", json.dumps(argv))
                if cli == "codebuddy":
                    self.assertIn("--no-session-persistence", argv)
                    tools_index = argv.index("--tools")
                    self.assertEqual(argv[tools_index + 1], "")
                self.assertIn("No eligible", self.organize("--cli", cli))
                self.state.unlink()
                self.memory.write_text(EXAMPLE)

    def test_due_and_noop(self):
        self.enable()
        self.stop()
        self.fake("codex", NOOP)
        self.organize("--cli", "codex", "--due")
        self.assertFalse(self.state.exists())
        self.stop("t2")
        self.stop("t3")
        self.fake("codex", NOOP)
        self.organize("--cli", "codex", "--due")
        self.assertIn("processedUntil", json.loads(self.state.read_text()))
        self.assertEqual(self.organize("--cli", "codex", "--due"), "")
        self.assertEqual(self.memory.read_text(), EXAMPLE)

    def test_failed_plan_and_concurrent_edit(self):
        self.enable()
        self.stop()
        for op in [dict(ADD, memory=dict(MEM, experience="secret=" + "x"*16)),
                   dict(ADD, memory=dict(MEM, reason="ok\n## Unexpected")),
                   dict(ADD, action="UPDATE", targetTitle="FrostCache 缓存清理")]:
            self.fake("codex", op)
            self.organize("--cli", "codex", ok=False)
            self.assertNotIn("processedUntil", json.loads(self.state.read_text()))
            self.assertEqual(self.memory.read_text(), EXAMPLE)
        self.fake("codex")
        (self.home / "conflict").touch()
        self.organize("--cli", "codex", ok=False)
        self.assertEqual(self.memory.read_text(), "human")
        self.assertNotIn("processedUntil", json.loads(self.state.read_text()))

    def test_update_merge_deprecate(self):
        self.enable()
        for action in ("UPDATE", "MERGE", "DEPRECATE"):
            self.memory.write_text(EXAMPLE)
            self.stop(text=MARKER.replace("QuartzClock", "FrostCache"))
            title = "FrostCache 缓存清理"
            op = dict(action=action, targetTitle=title,
                      memory=MEM if action == "DEPRECATE" else dict(MEM, title=title))
            self.fake("agy", op)
            self.organize("--cli", "agy")
            result = self.memory.read_text()
            self.assertIn("check offset", result)
            self.assertEqual(result.count("## " + title), 1)
            self.assertEqual("Status: Superseded" in result, action == "DEPRECATE")
            self.pending.unlink()
            self.state.unlink()

    def test_malformed_cli_output_and_retry(self):
        self.enable()
        self.stop()
        self.fake("codebuddy")
        for response in ["invalid", '{"handledCandidateIds":[],"operations":[]}']:
            (self.home / "reply").write_text(response)
            self.organize("--cli", "codebuddy", ok=False)
            self.assertNotIn("processedUntil", json.loads(self.state.read_text()))
        self.fake("codebuddy")
        self.organize("--cli", "codebuddy")
        self.assertIn("QuartzClock", self.memory.read_text())

    def test_null_fallback_and_native_ids(self):
        self.enable()
        transcript = self.home / "chat"
        transcript.write_text(json.dumps(dict(role="assistant", content=MARKER)))
        (self.store / "relative").write_text(transcript.read_text())
        self.stop(text=None, transcript_path="relative")
        self.stop(text="", transcript_path=str(transcript))
        self.assertFalse(self.pending.exists())
        for index, turn in enumerate([None, False, "  ", ""]):
            self.stop(turn=turn, last_assistant_message=None,
                      turnId=index, transcript_path=str(transcript))
        self.stop(turn=" 1 ")
        ids = [json.loads(line)["source"]["turnId"] for line in self.pending.read_text().splitlines()]
        self.assertEqual(ids, ["0", "1", "2", "3"])

    def test_corrupt_state_and_relative_path(self):
        self.enable()
        decoy = self.repo / "git"
        decoy.write_text("#!/bin/sh\necho unsafe > invoked\n")
        decoy.chmod(0o700)
        self.env["PATH"] = ".::" + self.env["PATH"]
        for n, broken in enumerate(["[]", "{", '{"processedUntil":"bad"}']):
            self.state.write_text(broken)
            self.stop(str(n))
        self.assertFalse((self.repo / "invoked").exists())
        self.assertEqual(len(self.pending.read_text().splitlines()), 3)
        self.fake("codex")
        self.organize("--cli", "codex", ok=False)
        self.assertFalse((self.home / "sent").exists())

    def test_markdown_boundaries(self):
        self.enable()
        self.stop()
        for field in [dict(reason="ok\u2028```"), dict(title="Clock\x85~~~"),
                      dict(keywords=["one\ntwo"]), dict(verification="ok\n### Hidden"),
                      dict(title="API Fix", keywords=[])]:
            self.fake("codex", dict(ADD, memory=dict(MEM, **field)))
            self.organize("--cli", "codex", ok=False)
            self.assertEqual(self.memory.read_text(), EXAMPLE)
            self.assertNotIn("processedUntil", json.loads(self.state.read_text()))

    def test_deprecate_preserves_status_examples(self):
        self.enable()
        body = "```\nStatus: OK\nStatus: Superseded\n```"
        self.memory.write_text("## QuartzClock drift\n\n" + body + "\n")
        self.stop()
        self.fake("codex", dict(ADD, action="DEPRECATE", targetTitle="QuartzClock drift"))
        self.organize("--cli", "codex")
        self.assertIn(body, self.memory.read_text())
        self.assertIn("Superseded-By: QuartzClock", self.memory.read_text())

    def test_invalid_pending_encoding_does_not_block_next_record(self):
        self.enable()
        self.stop()
        self.fake("codex")
        good = self.pending.read_bytes()
        bad = good.replace(b"QuartzClock", b"broken\xff")
        escaped = good.replace(b"QuartzClock", br"broken\udcff")
        self.pending.write_bytes(bad + escaped + good)
        self.organize("--cli", "codex")
        self.assertIn("QuartzClock", self.memory.read_text())
        self.assertNotIn("broken", (self.home / "sent").read_text())

    def test_constraint_files_inject_dedupe_and_budget(self):
        self.enable()
        self.call(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                   "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "initial"])
        linked = self.home / "linked"
        self.call(["git", "worktree", "add", "--detach", "-q", linked])
        docs = self.repo / "docs"
        docs.mkdir()
        (self.repo / "AGENTS.md").write_text("  Keep tests deterministic.  \n")
        (docs / "empty.md").write_text("   \n")
        (docs / "binary.md").write_bytes(b"\xff\xfeinvalid")
        (docs / "long.md").write_text("L" * 20500)
        (docs / "a.md").write_text("A" * 20000)
        (docs / "b.md").write_text("B" * 20000)
        (docs / "overflow.md").write_text("SHOULD_NOT_BE_SENT")
        (self.store / "config.json").write_text(json.dumps({
            "constraintFiles": [
                "./AGENTS.md", "AGENTS.md", "docs/missing.md", "docs/empty.md",
                "docs/binary.md", "docs/long.md", "docs/a.md", "docs/b.md", "docs/overflow.md",
            ]
        }))
        self.stop(cwd=str(linked))
        self.fake("codex", NOOP)
        proc = subprocess.run(PYTHON + [ROOT / "organize.py", "--cli", "codex"],
                              cwd=linked, env=self.env, text=True, capture_output=True, timeout=12)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Skipped missing constraint file", proc.stderr)
        self.assertIn("Skipped unreadable constraint file", proc.stderr)
        self.assertIn("Constraint budget reached", proc.stderr)
        sent = (self.home / "sent").read_text()
        self.assertIn("<project-constraints>", sent)
        self.assertEqual(sent.count("--- AGENTS.md ---"), 1)
        self.assertIn("Keep tests deterministic.", sent)
        self.assertIn("--- docs/long.md ---", sent)
        self.assertIn("...[truncated]", sent)
        self.assertIn("--- docs/a.md ---", sent)
        self.assertNotIn("--- docs/b.md ---", sent)
        self.assertNotIn("SHOULD_NOT_BE_SENT", sent)
        self.assertNotIn("docs/empty.md", sent)
        self.assertNotIn("docs/missing.md", sent)
        self.assertNotIn("docs/binary.md", sent)
        block = sent.split("<project-constraints>\n", 1)[1].split("\n</project-constraints>", 1)[0]
        self.assertLessEqual(len(block), 60000)
        # Empty configs omit the constraints block, and --due stays quiet on skipped files.
        for empty_cfg in ({}, {"constraintFiles": []}, {"constraintFiles": None}):
            self.state.unlink()
            (self.store / "config.json").write_text(json.dumps(empty_cfg))
            self.organize("--cli", "codex")
            self.assertNotIn("<project-constraints>", (self.home / "sent").read_text())
        self.state.unlink()
        self.stop("t2")
        self.stop("t3")
        (self.store / "config.json").write_text(json.dumps({"constraintFiles": ["docs/missing.md", "docs/binary.md"]}))
        self.fake("codex", NOOP)
        due = subprocess.run(PYTHON + [ROOT / "organize.py", "--cli", "codex", "--due"],
                             cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=12)
        self.assertEqual(due.returncode, 0, due.stderr)
        self.assertEqual(due.stderr, "")

    def test_constraint_files_security_and_sensitive_guard(self):
        self.enable()
        self.stop()
        outside = self.home / "outside.md"
        outside.write_text("secret outside repo")
        (self.repo / "docs").mkdir()
        (self.repo / "AGENTS.md").write_text("rule")
        (self.repo / "link.md").symlink_to(outside)
        link_dir = self.repo / "linkdir"
        link_dir.symlink_to(self.home)
        hard_src = self.repo / "hard_src.md"
        hard_src.write_text("shared inode")
        os.link(hard_src, self.repo / "hard.md")
        os.mkfifo(self.repo / "pipe.md")
        (self.repo / "sensitive.md").write_text("token=super-secret-value-123456")
        (self.repo / "sensitive-json-quote.md").write_text(json.dumps({"password": 'Abcd123"efgh1234'}))
        (self.repo / "docs" / "big1.md").write_text("X" * 20000)
        (self.repo / "docs" / "big2.md").write_text("Y" * 20000)
        (self.repo / "docs" / "big3.md").write_text("Z" * 20000)
        cases = [
            "{broken",
            "[]",
            json.dumps({"unknownKey": []}),
            json.dumps({"constraintFiles": "AGENTS.md"}),
            json.dumps({"constraintFiles": [123]}),
            json.dumps({"constraintFiles": [str(outside)]}),
            json.dumps({"constraintFiles": ["../outside.md"]}),
            json.dumps({"constraintFiles": ["docs/../AGENTS.md"]}),
            json.dumps({"constraintFiles": ["."]}),
            json.dumps({"constraintFiles": ["AGENTS.md/"]}),
            json.dumps({"constraintFiles": ["AGENTS.md/."]}),
            json.dumps({"constraintFiles": ["AGENTS.md", "AGENTS.md/"]}),
            json.dumps({"constraintFiles": ["docs/big1.md", "docs/big2.md", "docs/big3.md", "../outside.md"]}),
            json.dumps({"constraintFiles": ["AGENTS.md\x00"]}),
            json.dumps({"constraintFiles": ["docs"]}),
            json.dumps({"constraintFiles": ["pipe.md"]}),
            json.dumps({"constraintFiles": ["link.md"]}),
            json.dumps({"constraintFiles": ["linkdir/outside.md"]}),
            json.dumps({"constraintFiles": ["hard.md"]}),
            json.dumps({"constraintFiles": ["sensitive.md"]}),
            json.dumps({"constraintFiles": ["sensitive-json-quote.md"]}),
        ]
        for raw in cases:
            with self.subTest(config=raw):
                (self.store / "config.json").write_text(raw)
                self.fake("codex")
                if (self.home / "sent").exists():
                    (self.home / "sent").unlink()
                self.organize("--cli", "codex", ok=False)
                self.assertFalse((self.home / "sent").exists())
                self.assertFalse(self.state.exists())
        (self.store / "config.json").unlink()
        (self.store / "config.json").symlink_to(outside)
        self.fake("codex")
        self.organize("--cli", "codex", ok=False)
        self.assertFalse((self.home / "sent").exists())
