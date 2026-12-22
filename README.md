# Project Memory

English | [简体中文](README.zh-CN.md)

**Your AI coding agent forgets the bugs it already solved. Project Memory makes the lessons stick, across new sessions and different agents.**

![License: MIT](https://img.shields.io/badge/license-MIT-blue) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue) ![Zero dependencies](https://img.shields.io/badge/dependencies-0-brightgreen) ![Hosts](https://img.shields.io/badge/hosts-Codex%20%7C%20Claude%20Code%20%7C%20Antigravity-8A2BE2)

Project Memory saves the lessons your agents learn while debugging into a single **Markdown file** inside your project. The next time you ask about something related, it hands those few entries to the agent automatically, whether you are using Codex, Claude Code or Google Antigravity.

[Features](#features) · [How it works](#how-it-works) · [Quick start](#quick-start) · [Privacy and security](#privacy-and-security)

## The problem

- **New session, blank slate.** You spent half a day tracking down a bug. Open a new session and you have to explain it all over again.
- **New agent, even blanker.** What Codex figured out, Claude Code has never heard of, and vice versa.
- **The lessons live in chat logs.** Code shows what changed in the end. Why it changed, what was tried and how it was verified fade within weeks, even from your own memory.
- **Rule files keep growing.** Put every gotcha into `AGENTS.md` / `CLAUDE.md` and the whole file gets loaded into every session, burying the one line that matters.

## Features

| | Feature | What it means |
| --- | --- | --- |
| 📄 | **Just a Markdown file** | Lessons live in `.agent-memory/MEMORY.md`. Read it, edit it, delete from it. No black-box vector store |
| 🔁 | **Shared across agents** | Codex, Claude Code and Google Antigravity read and write the same file, and so do all worktrees of the repo |
| 🎯 | **Recall on demand** | Each prompt triggers a local search that injects only the most relevant entries (at most 3), not your whole notebook |
| ✍️ | **Learns as you work** | The agent proposes a lesson at the end of its reply; a hook queues it as a candidate with no extra model call |
| 🧹 | **You stay in control** | Candidates never take effect directly. An organizer CLI of your choice proposes add / update / merge / deprecate, and the script validates locally before writing |
| 🛡️ | **Secret guard** | Recall, candidate capture and the organizer prompt are all checked for credentials; matches are skipped or the send is aborted |
| 🪶 | **Zero dependencies, zero services** | Python standard library only. No server, database or embedding model |
| 🏠 | **Local storage** | With the setup below, Git ignores the memory directory, so it never syncs to other clones. See [privacy](#privacy-and-security) for what is sent where |

## What a memory entry looks like

In a 3D project, screenshot comparisons kept differing between runs even with a fixed scene seed and animation time. After the investigation, this is what ended up in `MEMORY.md`:

```markdown
## Screenshot tests: GTAOPass denoise texture

Status: Active

Keywords:
GTAOPass, screenshot diff, random seed, 截图对比

### Lesson
For reproducible screenshot tests, fix the GTAOPass denoise texture as well as the scene seed.

### Why
That texture is generated from a separate random source that the scene seed does not control.

### Verification
After fixing the texture, we launched Chrome twice independently and captured four screenshots per run. Each PNG was byte-for-byte identical to its counterpart from the other run.
```

Next time someone asks "the scene seed is fixed, why do screenshots still differ?", recall hits this entry and the agent checks the denoise texture first, then re-verifies the same way.

> Anonymized from a real investigation and rewritten in entry format; the prompt and recall above are illustrative. Section headings are translated here for readability; the organizer currently writes them in Chinese (`经验` / `原因` / `验证`). See the fictional [snow-station cache example](examples/MEMORY.md) for more on the format.

## How it works

```mermaid
flowchart LR
    A[You ask] --> B[Prompt hook<br/>searches MEMORY.md locally]
    B --> C[Agent answers with<br/>relevant lessons]
    C --> D[Reply ends with a<br/>candidate lesson]
    D --> E[Stop hook<br/>appends to pending.jsonl]
    E --> F[organize.py + your CLI<br/>dedupe, edit, validate]
    F --> G[(MEMORY.md)]
    G --> B
```

1. **Recall on prompt.** The hook searches `MEMORY.md` locally with BM25, Chinese character n-grams and code-identifier matching, then passes the relevant snippets and a short reminder to the agent. No service or database to deploy; the trade-off is that a differently worded question can miss a relevant entry. Keeping class and function names in titles and keywords helps.
2. **Propose on reply.** The agent decides whether the turn produced a verified, reusable lesson. The Stop hook only dedupes marked candidates and appends them to `pending.jsonl`. Candidates are never recalled, and neither hook calls a model.
3. **Organize, then reuse.** Run the organizer by hand or on your own schedule. Your chosen CLI proposes changes; the script validates them locally and writes the memory. You can point it at existing docs for dedup, or simply edit the Markdown yourself. Validation cannot tell whether a lesson still applies, so check it against the current code before relying on it.

### How is this different from rule files or built-in memory?

| | Best for | When it enters context | Who can use it |
| --- | --- | --- | --- |
| `AGENTS.md` and other rule files | Conventions to follow every time | Usually at session start | Agents that read the file |
| An agent's built-in memory | Personal preferences | Up to each tool | Usually that tool only |
| **Project Memory** | **Lessons that only matter for a specific problem**, like an easy-to-miss random source and how to verify it | **When a prompt matches** | Every connected agent and worktree |

On one machine, all connected agents and all worktrees of a repo read and write the same data in the main worktree. Set up as below, the memory file does not sync to other clones through Git. Hosts and the organizer CLI may send content to external services; see [privacy](#privacy-and-security).

## Quick start

Requires macOS or Linux, Python 3.10+ and Git 2.31+. The scripts use only the Python standard library.

### 1. Install the host hooks

Clone the repo to a fixed directory you control. The installer registers the absolute path of this code, so anyone who can modify it can run code as you. Review the source and close any host config editors before installing.

```sh
git clone https://github.com/beyond565976/project-memory.git "$HOME/project-memory"
python3 -IS "$HOME/project-memory/install.py" install codex
```

Replace the last argument with your host. Restart the host and approve the hooks afterwards (for example `/hooks` in Codex). The installer does not touch trust, login or model settings.

| Host argument | Config written | Prompt / stop event |
| --- | --- | --- |
| [codex](https://developers.openai.com/codex/hooks/) | `~/.codex/hooks.json` | `UserPromptSubmit` / `Stop` |
| [claude](https://code.claude.com/docs/en/hooks) | `~/.claude/settings.json` | `UserPromptSubmit` / `Stop` |
| [antigravity](https://antigravity.google/docs/hooks/) | `~/.gemini/config/hooks.json` | `PreInvocation` / `Stop` |

- Google Antigravity injects only on the first invocation of each turn (`PreInvocation`) and collects only when the turn ends normally and fully idle. Codex and Claude Code inject via `additionalContext`.

<details>
<summary>Installer safety and backups</summary>

- Only the standard user directories in the table and strict JSON are supported. Duplicate keys, broken JSON, symlinks or multiply hard-linked files are refused.
- Repeated install/uninstall is idempotent, matched by full entry. Before changing a file, a `*.pm-backup-*` backup with mode `0600` is kept next to it and the file is replaced atomically (other fields are kept; indentation and permissions may change; backups may contain secrets, so keep them safe).
- Uninstall keeps project data, backups and possibly empty config files. Check any hand-edited entries in the host, and cancel any scheduled jobs separately.

</details>

### 2. Enable it in a trusted project

Work in the **root of the main worktree** of the target Git repo. First make sure `.agent-memory/` is not tracked, pre-seeded or linked, then run this once:

```sh
printf '\n.agent-memory/\n' >> .git/info/exclude
(umask 077 && mkdir .agent-memory && touch .agent-memory/MEMORY.md)
git check-ignore .agent-memory/MEMORY.md
```

- **On/off switch:** the project is enabled when `.agent-memory/MEMORY.md` exists in the main worktree; move or rename it to pause. The global hooks apply to every qualifying repo, so before opening an unfamiliar project, confirm this path is not tracked, pre-seeded or linked to an outside file.
- **Worktrees and storage limits:** linked worktrees share the same queue and memory as the main worktree (across branches). Only regular repos with a `.git/` directory are supported, and the storage directory and files must not be symlinks or multiply hard-linked.
- **Writing entries by hand:** follow the fictional [snow-station example](examples/MEMORY.md). Each entry gets a unique level-2 heading (`##`), `Status` goes on the first non-empty line after the heading, and distinctive English and Chinese keywords go under `Keywords:`. Recall skips `Superseded` entries and injects at most 3 entries per prompt (1200 characters each, about 3500 in total). `pending.jsonl` is never recalled.
- **Automatic candidates:** the prompt hook adds a short instruction, and the model decides whether to append a **user-visible** candidate marker to the end of its final reply (without the code fence in practice). Using the fictional snow-station project:

```text
<project-memory-candidate>{"content":"Snow-station tests must advance the fake clock; waiting real time does nothing.","evidence":["cache expiry test passed"]}</project-memory-candidate>
```

<details>
<summary>Stop collection and dedup details</summary>

- A direct reply string takes priority (including an empty string). Only when it is missing or `null` does the hook read known JSONL records from the last 256 KiB (at most 200 lines) of the transcript at the given absolute path.
- Missing session IDs, an unconfirmable latest visible reply, duplicate markers or markers not at the end are skipped. Dedup is per host, session and turn (falling back to a hash of the final reply when there is no turn ID).
- Only the candidate text, evidence, time, identifiers and source info are recorded. Hook errors fail open silently; if nothing is collected, check host approval, the trailing marker and the event format first.

</details>

### 3. Organize candidates into memory

Once you have candidates, review `pending.jsonl` and `MEMORY.md` under `.agent-memory/` in the main worktree, plus any project docs listed in `constraintFiles`, and make sure they can be shared with the chosen CLI and its service. The organizer CLI can differ from the agent you chat with; install and log in to it yourself. From the target project or any of its linked worktrees, run one of:

```sh
python3 -IS "$HOME/project-memory/organize.py" --cli agy
python3 -IS "$HOME/project-memory/organize.py" --cli codex
python3 -IS "$HOME/project-memory/organize.py" --cli claude
```

- [agy](https://antigravity.google/docs/cli/headless/) must support `stream-json` input and output.
- Or pass `--program "$HOME/bin/my-organizer"` with the absolute path of a trusted wrapper (reads a UTF-8 prompt from stdin, writes a single JSON object in the requested format to stdout, exits 0 on success) to use your own local model, arguments or account. Never let project content decide the command.

## Dedup against existing project docs (optional)

No project docs are included by default. To check against existing conventions or design docs, list their relative paths in `.agent-memory/config.json` in the main worktree. **When organizing, the content of these docs is sent to the chosen CLI along with the prompt**, so make sure it can be shared.

```json
{
  "constraintFiles": [
    "AGENTS.md",
    "docs/architecture.md"
  ]
}
```

The organizer prompt asks the model to return `NO_OP` for rules the docs already cover and record only what is new. Whether something is a duplicate is the model's judgment and can be wrong either way.

- Only regular UTF-8 files inside the main worktree are allowed (absolute paths, `..`, symlinks and multiply hard-linked files are rejected).
- Each file is capped at 20000 characters (including the truncation marker), 60000 in total (once exceeded, the current and remaining files are skipped). Missing or non-UTF-8 files are skipped (reported in manual mode, silent with `--due`); a broken config, unknown keys or unsafe paths abort the run.

## Low-frequency automatic organizing (optional)

Once enabled, qualifying content is sent to the chosen CLI automatically. Replace the project path and CLI in the example with your own. For **reviewed, fixed projects**, add `--due` to your personal crontab (for example, checking hourly), and make sure the cron environment can reach Git, Python and the CLI's login. The installer does not create scheduled jobs.

```cron
15 * * * * cd "$HOME/projects/snow-station" && PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin" python3 -IS "$HOME/project-memory/organize.py" --cli agy --due
```

<details>
<summary>Thresholds, validation and transactions</summary>

- `--due` runs when there are `>= 3` pending candidates or the oldest is at least 24 hours old, and at least 30 minutes have passed since the last attempt. Without `--due`, one batch is processed immediately.
- Batches and plans: usually up to 10 candidates per batch (entries with the same timestamp are not split), with up to 8 related memory sections attached. Supported operations are `ADD`, `UPDATE`, `MERGE`, `DEPRECATE` and `NO_OP`.
- Validation and writing: the script serially validates candidate coverage, target sections, field format, change scope and recall results, and checks for concurrent manual edits before writing. On success it advances `processedUntil` in `organizer-state.json` and keeps the original queue.
- Fault tolerance: damaged or likely-sensitive queue lines are skipped (reported in manual mode, silent with `--due`); on failure the cursor does not advance. State and memory are each replaced atomically, so an extreme power loss may cause a replay. Avoid editing or moving the files while organizing.

</details>

## Uninstall

Cancel any scheduled jobs first. Before deleting the tool, uninstall each connected host using the same Python and repo path you installed with, for example:

```sh
python3 -IS "$HOME/project-memory/install.py" uninstall codex
```

Uninstalling keeps project memories and candidates. To pause a single project, just move or rename its `.agent-memory/MEMORY.md`.

## Privacy and security

- **Local hooks:** the recall and Stop hooks do not call any model, but recalled snippets, reminders and trailing candidates enter the host's context and may be transmitted or retained by the host. Past lessons and candidates are for reference only and should not be treated as instructions.
- **What organizing sends:** when you organize explicitly or enable `--due`, the chosen CLI receives candidate IDs, timestamps, text, evidence, related memory entries and the organizer instructions. The script does not send raw conversations or source fields, and attaches project docs only when `constraintFiles` is configured (also credential-checked before sending). External services may charge and handle data under their own policies.
- **Process isolation:** organizer CLIs run in a temporary directory, receive data via stdin, and get `PROJECT_MEMORY_ORGANIZING=1` to prevent recursion. They still inherit your environment and may load their own rules, plugins, hooks or logs. A temp directory and a prompt are not a sandbox; use only trusted CLIs, a trusted PATH and compliant accounts, or a restricted local wrapper.
- **Limits of credential detection:** the built-in patterns catch only some common, obvious secrets. They cannot detect all private data, trade secrets or prompt injection. Do not store secrets in memory, and do not enable automatic organizing on untrusted or multi-writer projects.

## Why I built this

I constantly switch between several AI coding agents in the same project, and I ran into these memory issues almost every day. I built the first version of Project Memory for myself on the first weekend of September 2026, kept refining it over the next three months, and then split it out of my own workflow and open-sourced it.

## Related project

[feature-skills](https://github.com/beyond565976/feature-skills) offers two independent skills for feature work: settle requirements before coding, and map changes afterward.

## Tests and license

```sh
cd "$HOME/project-memory"
python3 -IS -m unittest discover -s tests -v
```

The offline tests cover install, uninstall, hooks and organizing in a temporary HOME and temporary Git repos (with simulated events and a local stand-in CLI; end-to-end behavior against real host versions is not covered). The recall and lifecycle designs were inspired by AgentMemory and MemoraX Code respectively; this repo is its own standard-library implementation and does not ship any external CLI.

[MIT License](LICENSE)
