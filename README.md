# Project Memory

给编码助手一份按项目共享、可直接审阅的 Markdown 记忆。Hook 只在本地检索与收集候选，不自动调用模型；由你决定何时、用哪个 CLI 整理。

```text
提问 → 本地 BM25 / 中文分词 / 标识符匹配 → 注入 MEMORY.md 片段与简短提醒
回复 → Stop 检查本轮末尾候选标记 → 去重追加到 pending.jsonl
整理 → 手动或定时运行 organize.py → 所选 CLI 提议修改 → 本地校验并写入 MEMORY.md
```

环境要求：macOS / Linux，Python 3.10+、Git 2.31+，仅依赖 Python 标准库，无需服务端或数据库。文内示例均为虚构。

## 1. 安装宿主 Hook

将仓库放在你控制的固定目录，检查源码后执行安装。安装器会写入当前副本的绝对路径，**仅在可信环境使用**（任何能修改该目录源码的人都会以你的身份执行 Hook）。

```sh
git clone https://github.com/beyond565976/project-memory.git "$HOME/project-memory"
python3 -IS "$HOME/project-memory/install.py" install codex
```

按实际宿主替换最后一个参数；关闭配置编辑器后再运行，安装后重启宿主并批准 Hook（例如 Codex 的 `/hooks`）。安装器不改动信任、登录或模型设置。

| 宿主参数 | 写入配置 | 提问 / 结束事件 |
| --- | --- | --- |
| [codex](https://developers.openai.com/codex/hooks/) | `~/.codex/hooks.json` | `UserPromptSubmit` / `Stop` |
| [claude](https://code.claude.com/docs/en/hooks) | `~/.claude/settings.json` | `UserPromptSubmit` / `Stop` |
| [codebuddy](https://www.codebuddy.ai/docs/cli/hooks) | `~/.codebuddy/settings.json` | `UserPromptSubmit` / `Stop` |
| workbuddy（桌面端兼容，实验性） | `~/.workbuddy/settings.json` | `UserPromptSubmit` / `Stop` |
| [antigravity](https://antigravity.google/docs/hooks/) | `~/.gemini/config/hooks.json` | `PreInvocation` / `Stop` |

- 腾讯 [WorkBuddy Code CLI](https://www.codebuddy.cn/docs/cli/reference) 命令是 `codebuddy`，命令行版选 `codebuddy`，桌面端才选 `workbuddy`（是否加载用户 Hook 取决于版本）。
- Google Antigravity 仅在每轮首次调用（`PreInvocation`）注入，并在完全空闲且正常结束时收集；其余宿主通过 `additionalContext` 注入。
- 卸载请使用相同的 Python 与仓库路径，在删除代码前执行：

```sh
python3 -IS "$HOME/project-memory/install.py" uninstall codex
```

<details>
<summary>安装器安全与备份细节</summary>

- 仅支持表中标准用户目录与严格 JSON；遇到重复键、损坏 JSON、符号链接或多硬链接文件会拒绝修改。
- 重复安装/卸载按完整条目幂等匹配；修改前在原文件旁保留权限 `0600` 的 `*.pm-backup-*` 备份并原子替换（保留其他字段，缩进和权限可能改变；备份可能含密钥，请妥善保管）。
- 卸载保留项目数据、备份和可能为空的配置文件；手动改过的条目请在宿主中核对，另行设置的定时任务需单独取消。

</details>

## 2. 在可信项目启用

在普通 Git 仓库的**主工作树根目录**执行一次即可（仅首次创建时运行）：

```sh
printf '\n.agent-memory/\n' >> .git/info/exclude
(umask 077 && mkdir .agent-memory && touch .agent-memory/MEMORY.md)
git check-ignore .agent-memory/MEMORY.md
```

- **启用开关**：主工作树的 `.agent-memory/MEMORY.md` 存在即启用，移走或改名即暂停。全局 Hook 对所有满足条件的仓库生效，打开陌生项目前请先确认该路径未被跟踪、未预置或链接到外部文件。
- **Worktree 与存储限制**：linked worktree 与主工作树共享同一份队列和记忆（跨分支共享）。仅支持常规含 `.git/` 目录的仓库布局，存储目录及文件不支持符号链接或多硬链接。
- **手写与检索规则**：可参照 [雪站缓存示例](examples/MEMORY.md) 手写记忆，每条用唯一的二级标题（`##`），`Status` 放在标题后首个非空行，并包含有区分度的中英文关键词。检索跳过 `Superseded`，每次最多注入 3 条（单条 1200 字符、总计 3500 字符）；`pending.jsonl` 永不参与检索。
- **自动收集候选**：提问 Hook 会附带一条简短提示词，由模型自行判断是否在最终回复末尾附加一条**用户可见**的候选标记：

```text
<project-memory-candidate>{"content":"雪站测试要推进模拟时钟，等待真实时间无效。","evidence":["缓存到期测试通过"]}</project-memory-candidate>
```

<details>
<summary>Stop 收集与去重细节</summary>

- 直接回复字符串优先（含空字符串）；缺失或为 `null` 时，才读取绝对路径指向的 transcript 最后 256 KiB 内最多 200 行的已知 JSONL 记录。
- 缺少会话 ID、无法确认最新可见回复、重复或非末尾标记均跳过；按宿主、会话、轮次去重（缺轮次时改用最终回复哈希）。
- 仅记录候选正文、证据、时间、标识与来源信息。Hook 出错静默放行，未收集到候选时请先检查宿主授权、末尾标记和事件格式。

</details>

## 3. 整理候选到正式记忆

在目标项目或其 linked worktree 内执行。**默认不会自动运行 Organizer**；请先审阅 `pending.jsonl` 与 `MEMORY.md`，确认内容可交给所选服务后再运行。所选 CLI 需自行安装和登录，独立于上面的宿主：

```sh
python3 -IS "$HOME/project-memory/organize.py" --cli agy
python3 -IS "$HOME/project-memory/organize.py" --cli codex
python3 -IS "$HOME/project-memory/organize.py" --cli codebuddy
python3 -IS "$HOME/project-memory/organize.py" --cli claude
```

- [agy](https://antigravity.google/docs/cli/headless/) 需支持 `stream-json` 输入输出。
- 也可用 `--program "$HOME/bin/my-organizer"` 指定可信包装器的绝对路径（从 stdin 读 UTF-8 提示词，按提示格式向 stdout 输出单个 JSON 对象，成功退出 0），自定义本地模型、参数或账号。切勿让项目内容决定命令。

### 按需对照已有项目文档查重

如需让 Organizer 对照项目规范或架构文档查重（已写明的规则直接 `NO_OP`），可在主工作树的 `.agent-memory/config.json` 中显式列出相对路径：

```json
{
  "constraintFiles": [
    "AGENTS.md",
    "docs/architecture.md"
  ]
}
```

- 仅允许主工作树内的常规 UTF-8 文件（拒绝绝对路径、`..`、符号链接与多硬链接）；未配置时不读取任何项目文档。
- 单文件上限 20000 字符（含截断标记），总计上限 60000 字符（超出后跳过当前及后续文件）。缺失或非 UTF-8 文件跳过（手动模式提示，`--due` 静默）；配置损坏、含未知键或路径不安全则中止整理。

### 低频自动整理（可选）

Hook 只在本地运行。如需自动整理，可为**已审核的固定项目**在个人 crontab 中配置 `--due`（例如每小时检查一次），并确保 cron 环境能访问 Git、Python 及对应 CLI 登录态；安装器不会创建定时任务：

```cron
15 * * * * cd "$HOME/projects/snow-station" && PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin" python3 -IS "$HOME/project-memory/organize.py" --cli agy --due
```

<details>
<summary>整理阈值、校验与事务细节</summary>

- `--due` 触发条件：待处理候选 `>= 3` 条或最早一条已满 24 小时，且距上次尝试至少 30 分钟；去掉 `--due` 则立即处理一批。
- 批处理与计划：通常每批处理 10 条（同时间戳不拆分），附带最多 8 节相关正式记忆；支持 `ADD`、`UPDATE`、`MERGE`、`DEPRECATE` 与 `NO_OP`。
- 校验与落盘：脚本串行校验候选覆盖范围、目标章节、字段格式、变更范围与检索结果，写入前检查并发人工编辑；成功后推进 `organizer-state.json` 中的 `processedUntil` 并保留原队列。
- 容错边界：损坏或疑似敏感的队列行会被跳过（手动模式提示，`--due` 静默）；失败时不推进游标。状态与记忆分别原子替换，极端断电可能重放，整理期间请避免同时编辑或移动文件。

</details>

## 隐私与安全边界

- **本地 Hook**：Recall 与 Stop 本身不调用模型，但召回片段、提醒和回复末尾候选会进入宿主上下文，可能被宿主传输或留存。历史经验与候选仅作参考，不应当作指令。
- **整理外发**：显式整理或开启 `--due` 后，所选 CLI 会收到候选 ID、时间、正文、证据、相关正式记忆及整理指令；脚本不发送原始会话或来源字段，仅在显式配置 `constraintFiles` 时附加所列项目文档（发送前同样经过凭据检测）。外部服务可能收费并按自身政策处理数据。
- **进程隔离**：CLI 在临时目录运行，通过 stdin 接收数据，设置 `PROJECT_MEMORY_ORGANIZING=1` 防止递归；但仍继承用户环境，可能加载自身规则、插件、Hook 或日志。临时目录和提示词不等于安全沙箱，请只使用可信 CLI、可信 PATH 与合规账号，或改用受限本地包装器。
- **凭据检测局限**：内置模式仅拦截部分常见明显密钥，无法识别全部隐私、商业机密或提示注入。请勿在记忆中存放秘密，勿对不可信或多人可写项目开启自动整理。

## 验证与许可

```sh
cd "$HOME/project-memory"
python3 -IS -m unittest discover -s tests -v
```

离线测试在临时 HOME 与临时 Git 仓库中覆盖安装、卸载、Hook 与整理逻辑（输入为模拟事件、CLI 为本地替身，未覆盖各宿主真实版本的端到端行为）。检索与生命周期设计分别受 AgentMemory 和 MemoraX Code 启发，本仓使用自有标准库实现，不随项目分发外部 CLI。

[MIT License](LICENSE)
