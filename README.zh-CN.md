# Project Memory

[English](README.md) | 简体中文

**让 AI 编程助手记住你项目里踩过的坑：换会话、换助手，经验都还在。**

![License: MIT](https://img.shields.io/badge/license-MIT-blue) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue) ![Zero dependencies](https://img.shields.io/badge/dependencies-0-brightgreen) ![Hosts](https://img.shields.io/badge/hosts-Codex%20%7C%20Claude%20Code%20%7C%20Antigravity-8A2BE2)

Project Memory 把 AI 帮你排查出来的经验，存成项目里的一份 **Markdown 文件**。下次你问到相关问题，它自动把那几条经验递给助手，不管你用的是 Codex、Claude Code 还是 Google Antigravity。

[特点](#特点) · [工作原理](#工作原理) · [快速开始](#快速开始) · [隐私与安全](#隐私与安全边界)

## 解决什么问题

- **换个会话就失忆**：上次花半天才查明白的问题，开个新会话，又得从头解释一遍。
- **换个助手更失忆**：Codex 里查出来的结论，Claude Code 不知道，反过来也一样。
- **聊天记录里的经验留不住**：代码只记录最后改了什么；为什么这么改、试过哪些路、怎么验证的，几周后连你自己都想不起来。
- **规则文件越写越长**：把所有坑都写进 `AGENTS.md` / `CLAUDE.md`，每次对话都要整份加载，真正相关的那条反而被淹没。

## 特点

| | 特点 | 说明 |
| --- | --- | --- |
| 📄 | **就是一份 Markdown** | 经验存在 `.agent-memory/MEMORY.md`，随时打开看、动手改，不是黑盒向量库 |
| 🔁 | **多个助手共用** | Codex、Claude Code、Google Antigravity 读写同一份记录，同一仓库的各个 worktree 也共享 |
| 🎯 | **按需召回** | 提问时在本地检索，只注入最相关的几条（最多 3 条），不把整本笔记塞进上下文 |
| ✍️ | **边干活边积累** | 助手在回复末尾提议值得记的经验，Hook 自动收进候选队列，不额外调用模型 |
| 🧹 | **人能把关** | 候选不会直接生效；整理时由你选的 CLI 提议新增、更新、合并或废弃，脚本本地校验后才写入 |
| 🛡️ | **防止密钥外泄** | 召回、收集候选、发给整理 CLI 前都会做凭据检测，命中则跳过该内容或中止发送 |
| 🪶 | **零依赖、零部署** | 只用 Python 标准库，不需要服务、数据库或向量模型 |
| 🏠 | **本地存储** | 按下文配置后，Git 会忽略记忆目录，不会同步到其他克隆；对外发送的内容见[隐私说明](#隐私与安全边界) |

## 一条记忆长什么样

某个 3D 项目做截图对比时，明明固定了场景种子和动画时刻，两次运行的画面却仍有差异。排查完，`MEMORY.md` 里留下的是这样一条：

```markdown
## 截图测试：GTAOPass 去噪纹理

Status: Active

Keywords:
GTAOPass, 截图对比, 随机种子, screenshot diff

### 经验
做可重复的截图测试时，除了场景种子，还要固定 GTAOPass 的去噪纹理。

### 原因
生成这张纹理另有随机源，固定场景种子并不能控制它。

### 验证
固定纹理后，分两轮独立启动 Chrome，每轮截四张图；两轮对应的 PNG 逐文件比较，二进制内容一致。
```

下次有人问「场景种子已经固定，为什么截图还有差异？」，检索命中这条记录，助手就会先检查去噪纹理，再用同样的方法复验。

> 以上是匿名转述的真实排查结果，按记忆格式整理后展示；提问和召回过程仅作示意。更多格式细节见虚构的[雪站缓存示例](examples/MEMORY.md)。

## 工作原理

```mermaid
flowchart LR
    A[你提问] --> B[提问 Hook<br/>本地检索 MEMORY.md]
    B --> C[助手带着相关经验回答]
    C --> D[回复末尾提议候选经验]
    D --> E[Stop Hook<br/>写入 pending.jsonl]
    E --> F[organize.py + 你选的 CLI<br/>整理、去重、校验]
    F --> G[(MEMORY.md)]
    G --> B
```

1. **提问时查找**。Hook 用 BM25、中文 n-gram 切分和代码标识符在本地检索 `MEMORY.md`，把相关片段和简短提醒交给助手。无需部署服务或数据库，代价是换一种说法就可能漏掉相关经验。标题和关键词里保留类名、函数名会有帮助。
2. **回复时提议**。当前助手自行判断有没有经过验证、值得复用的经验。Stop Hook 只把带标记的候选去重后写入 `pending.jsonl`。候选不参与检索，两种 Hook 都不会额外调用模型。
3. **整理后复用**。你手动运行整理脚本，或自行设置定时任务。所选 CLI 提议修改，脚本在本地校验并写入正式记忆。你可以指定已有文档供 CLI 查重，也可以直接编辑 Markdown。校验无法判断经验是否仍然适用，使用前请对照当前代码。

### 和规则文件、工具自带记忆有什么不同

| | 适合放什么 | 什么时候进上下文 | 谁能用 |
| --- | --- | --- | --- |
| `AGENTS.md` 等规则文件 | 每次都该遵守的约定 | 通常在会话开始时 | 读取该文件的助手 |
| 工具自带记忆 | 个人偏好 | 由各工具决定 | 通常只限该工具 |
| **Project Memory** | **遇到特定问题才用得上的经验**，比如一个容易漏掉的随机源及验证方法 | **提问命中时** | 接入的所有助手和 worktree |

同一台机器上，接入的助手和同一仓库的各个 worktree 读写主工作树里的同一份数据。按下文配置后，记忆文件不会随 Git 同步到其他克隆。宿主和整理 CLI 可能把内容发给外部服务，详见[隐私说明](#隐私与安全边界)。

## 快速开始

需要 macOS 或 Linux、Python 3.10+ 和 Git 2.31+。脚本只用 Python 标准库。

### 1. 安装宿主 Hook

将仓库克隆到你控制的固定目录。安装器会注册这份代码的绝对路径，能修改它的人也能以你的身份执行代码。请先检查源码、关闭宿主配置编辑器，再执行安装命令。

```sh
git clone https://github.com/beyond565976/project-memory.git "$HOME/project-memory"
python3 -IS "$HOME/project-memory/install.py" install codex
```

按实际宿主替换最后一个参数。安装后重启宿主并批准 Hook（例如 Codex 的 `/hooks`）。安装器不改动信任、登录或模型设置。

| 宿主参数 | 写入配置 | 提问 / 结束事件 |
| --- | --- | --- |
| [codex](https://developers.openai.com/codex/hooks/) | `~/.codex/hooks.json` | `UserPromptSubmit` / `Stop` |
| [claude](https://code.claude.com/docs/en/hooks) | `~/.claude/settings.json` | `UserPromptSubmit` / `Stop` |
| [antigravity](https://antigravity.google/docs/hooks/) | `~/.gemini/config/hooks.json` | `PreInvocation` / `Stop` |

- Google Antigravity 仅在每轮首次调用（`PreInvocation`）注入，并在完全空闲且正常结束时收集；Codex 与 Claude Code 通过 `additionalContext` 注入。

<details>
<summary>安装器安全与备份细节</summary>

- 仅支持表中标准用户目录与严格 JSON；遇到重复键、损坏 JSON、符号链接或多硬链接文件会拒绝修改。
- 重复安装/卸载按完整条目幂等匹配；修改前在原文件旁保留权限 `0600` 的 `*.pm-backup-*` 备份并原子替换（保留其他字段，缩进和权限可能改变；备份可能含密钥，请妥善保管）。
- 卸载保留项目数据、备份和可能为空的配置文件；手动改过的条目请在宿主中核对，另行设置的定时任务需单独取消。

</details>

### 2. 在可信项目启用

在目标 Git 仓库的**主工作树根目录**操作。先确认没有被跟踪、预置或链接的 `.agent-memory/`，仅首次创建时执行：

```sh
printf '\n.agent-memory/\n' >> .git/info/exclude
(umask 077 && mkdir .agent-memory && touch .agent-memory/MEMORY.md)
git check-ignore .agent-memory/MEMORY.md
```

- **启用开关**：主工作树的 `.agent-memory/MEMORY.md` 存在即启用，移走或改名即暂停。全局 Hook 对所有满足条件的仓库生效，打开陌生项目前请先确认该路径未被跟踪、未预置或链接到外部文件。
- **Worktree 与存储限制**：linked worktree 与主工作树共享同一份队列和记忆（跨分支共享）。仅支持常规含 `.git/` 目录的仓库布局，存储目录及文件不支持符号链接或多硬链接。
- **手写与检索规则**：可参照虚构的[雪站缓存示例](examples/MEMORY.md) 手写记忆，每条用唯一的二级标题（`##`），`Status` 放在标题后首个非空行，在 `Keywords:` 下列出有区分度的中英文关键词。检索跳过 `Superseded`，每次最多注入 3 条（单条 1200 字符、总计 3500 字符）；`pending.jsonl` 永不参与检索。
- **自动收集候选**：提问 Hook 会附带一条简短提示词，由模型自行判断是否在最终回复末尾附加一条**用户可见**的候选标记（实际回复不加代码围栏）。以下沿用虚构的雪站项目：

```text
<project-memory-candidate>{"content":"雪站测试要推进模拟时钟，等待真实时间无效。","evidence":["缓存到期测试通过"]}</project-memory-candidate>
```

<details>
<summary>Stop 收集与去重细节</summary>

- 直接回复字符串优先（含空字符串）；缺失或为 `null` 时，才读取绝对路径指向的 transcript 最后 256 KiB 内最多 200 行的已知 JSONL 记录。
- 缺少会话 ID、无法确认最新可见回复、重复或非末尾标记均跳过；按宿主、会话、轮次去重（缺轮次时改用最终回复哈希）。
- 仅记录候选正文、证据、时间、标识与来源信息。Hook 出错静默放行，未收集到候选时请先检查宿主授权、末尾标记和事件格式。

</details>

### 3. 整理候选到正式记忆

有候选后，先审阅主工作树 `.agent-memory/` 下的 `pending.jsonl` 和 `MEMORY.md`，以及 `constraintFiles` 指定的项目文档，确认可以交给所选 CLI 及其服务。整理用的 CLI 可以和提问时的助手不同，需自行安装和登录。在目标项目或其 linked worktree 中任选一条执行：

```sh
python3 -IS "$HOME/project-memory/organize.py" --cli agy
python3 -IS "$HOME/project-memory/organize.py" --cli codex
python3 -IS "$HOME/project-memory/organize.py" --cli claude
```

- [agy](https://antigravity.google/docs/cli/headless/) 需支持 `stream-json` 输入输出。
- 也可用 `--program "$HOME/bin/my-organizer"` 指定可信包装器的绝对路径（从 stdin 读 UTF-8 提示词，按提示格式向 stdout 输出单个 JSON 对象，成功退出 0），自定义本地模型、参数或账号。切勿让项目内容决定命令。

## 按需对照已有项目文档查重

默认不附带项目文档。如需对照已有规范或设计文档，在主工作树的 `.agent-memory/config.json` 中列出相对路径。**整理时，所列文档的内容会随提示词发给所选 CLI**，请先确认可以分享。

```json
{
  "constraintFiles": [
    "AGENTS.md",
    "docs/architecture.md"
  ]
}
```

整理提示会要求模型对文档已覆盖的规则返回 `NO_OP`，只记录尚未覆盖的经验。是否重复由模型判断，可能漏判或误判。

- 仅允许主工作树内的常规 UTF-8 文件（拒绝绝对路径、`..`、符号链接与多硬链接）。
- 单文件上限 20000 字符（含截断标记），总计上限 60000 字符（超出后跳过当前及后续文件）。缺失或非 UTF-8 文件跳过（手动模式提示，`--due` 静默）；配置损坏、含未知键或路径不安全则中止整理。

## 低频自动整理（可选）

开启后，后续符合条件的内容会自动交给所选 CLI。请把示例中的项目路径和 CLI 换成自己的。可为**已审核的固定项目**在个人 crontab 中配置 `--due`（例如每小时检查一次），并确保 cron 环境能访问 Git、Python 及对应 CLI 登录态；安装器不会创建定时任务：

```cron
15 * * * * cd "$HOME/projects/snow-station" && PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin" python3 -IS "$HOME/project-memory/organize.py" --cli agy --due
```

<details>
<summary>整理阈值、校验与事务细节</summary>

- `--due` 触发条件：待处理候选 `>= 3` 条或最早一条已满 24 小时，且距上次尝试至少 30 分钟；去掉 `--due` 则立即处理一批。
- 批处理与计划：通常每批最多处理 10 条（同时间戳不拆分），附带最多 8 节相关正式记忆；支持 `ADD`、`UPDATE`、`MERGE`、`DEPRECATE` 与 `NO_OP`。
- 校验与落盘：脚本串行校验候选覆盖范围、目标章节、字段格式、变更范围与检索结果，写入前检查并发人工编辑；成功后推进 `organizer-state.json` 中的 `processedUntil` 并保留原队列。
- 容错边界：损坏或疑似敏感的队列行会被跳过（手动模式提示，`--due` 静默）；失败时不推进游标。状态与记忆分别原子替换，极端断电可能重放，整理期间请避免同时编辑或移动文件。

</details>

## 卸载 Hook

如已设置定时任务，先单独取消。删除工具代码前，用安装时的 Python 和仓库路径逐个卸载已接入的宿主，例如：

```sh
python3 -IS "$HOME/project-memory/install.py" uninstall codex
```

卸载会保留项目记忆和候选。只想暂停一个项目时，移走或改名该项目的 `.agent-memory/MEMORY.md` 即可。

## 隐私与安全边界

- **本地 Hook**：Recall 与 Stop 本身不调用模型，但召回片段、提醒和回复末尾候选会进入宿主上下文，可能被宿主传输或留存。历史经验与候选仅作参考，不应当作指令。
- **整理外发**：显式整理或开启 `--due` 后，所选 CLI 会收到候选 ID、时间、正文、证据、相关正式记忆及整理指令；脚本不发送原始会话或来源字段，仅在显式配置 `constraintFiles` 时附加所列项目文档（发送前同样经过凭据检测）。外部服务可能收费并按自身政策处理数据。
- **进程隔离**：CLI 在临时目录运行，通过 stdin 接收数据，设置 `PROJECT_MEMORY_ORGANIZING=1` 防止递归；但仍继承用户环境，可能加载自身规则、插件、Hook 或日志。临时目录和提示词不等于安全沙箱，请只使用可信 CLI、可信 PATH 与合规账号，或改用受限本地包装器。
- **凭据检测局限**：内置模式仅拦截部分常见明显密钥，无法识别全部隐私、商业机密或提示注入。请勿在记忆中存放秘密，勿对不可信或多人可写项目开启自动整理。

## 缘起

我经常在同一个项目里换着用几个 AI 编程助手，上面那些「失忆」的问题几乎天天遇到。2026 年 9 月的第一个周末，我给自己做了 Project Memory 的第一版。后来边用边改，用了三个多月，觉得挺实用，就把它从自己的工作流里拆出来开源了。

## 相关项目

[feature-skills](https://github.com/beyond565976/feature-skills/blob/main/README.zh-CN.md) 提供两个独立的 Skill：开工前定需求，开发后找改动。

## 验证与许可

```sh
cd "$HOME/project-memory"
python3 -IS -m unittest discover -s tests -v
```

离线测试在临时 HOME 与临时 Git 仓库中覆盖安装、卸载、Hook 与整理逻辑（输入为模拟事件、CLI 为本地替身，未覆盖各宿主真实版本的端到端行为）。检索与生命周期设计分别受 AgentMemory 和 MemoraX Code 启发，本仓使用自有标准库实现，不随项目分发外部 CLI。

[MIT License](LICENSE)
