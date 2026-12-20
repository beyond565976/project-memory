# Project Memory

给编码助手一份按项目共享、可以直接审阅的 Markdown 记忆。Hook 在本地检索，任务结束时收集候选。你决定何时、用哪个 CLI 整理。

```text
提问 → 本地 BM25 / 中文分词 / 标识符匹配 → 注入 MEMORY.md 片段
回复 → Stop 检查本轮末尾标记 → 去重追加 pending.jsonl
手动或定时运行 organize.py → 所选 CLI 提议修改 → 本地校验并写入 MEMORY.md
```

macOS / Linux，Python 3.10+、Git 2.31+，只用 Python 标准库。无需服务端或数据库。所有示例均为虚构。

## 安装一个宿主

将工具放在自己控制的固定位置，检查源码后执行。安装器只注册当前副本的绝对路径。**只在可信环境使用**，其他人如能改动这份代码，就能以你的身份执行 Hook。

```sh
git clone https://github.com/beyond565976/project-memory.git "$HOME/project-memory"
python3 -IS "$HOME/project-memory/install.py" install codex
```

根据实际宿主替换最后一个参数。只支持表中的标准用户目录和严格 JSON，关闭配置编辑器再安装。重启宿主，在宿主中检查并批准所需的 Hook，例如 Codex 的 `/hooks`。安装器不修改信任、登录或模型设置。

| 参数 | 用户配置 | 提问 / 结束 |
| --- | --- | --- |
| [codex](https://developers.openai.com/codex/hooks/) | ~/.codex/hooks.json | UserPromptSubmit / Stop |
| [claude](https://code.claude.com/docs/en/hooks) | ~/.claude/settings.json | UserPromptSubmit / Stop |
| [codebuddy](https://www.codebuddy.ai/docs/cli/hooks) | ~/.codebuddy/settings.json | UserPromptSubmit / Stop |
| workbuddy（桌面端兼容入口，实验性） | ~/.workbuddy/settings.json | UserPromptSubmit / Stop |
| [antigravity](https://antigravity.google/docs/hooks/) | ~/.gemini/config/hooks.json | PreInvocation / Stop |

腾讯 [WorkBuddy Code CLI](https://www.codebuddy.cn/docs/cli/reference) 命令是 `codebuddy`，独立 CLI 用 `codebuddy` 配置。桌面版是否加载用户 Hook 取决于版本。Google Antigravity 只在首次 invocation 注入，在完全空闲且正常结束时收集。其他宿主通过 additionalContext 注入。

安装和卸载按完整条目匹配，重复执行不会重复添加。修改前在原文件旁保留权限 0600 的 `*.pm-backup-*`，原子替换 JSON，保留其他设置，缩进和权限可能改变。备份也可能含密钥，务必妥善保管。遇到重复键、损坏的 JSON、符号链接或多硬链接文件会拒绝修改。卸载请用相同的 Python 和工具路径，在移走代码前执行。

```sh
python3 -IS "$HOME/project-memory/install.py" uninstall codex
```

卸载保留项目数据、备份和可能为空的配置。手动改过的条目请在宿主中核对。另行设置的定时任务需单独取消。

## 在可信项目启用

在普通 Git 仓库的**主工作树根目录**执行一次。先将 `.agent-memory/` 加到项目的本地 Git 排除规则（通常是 `.git/info/exclude`），确认目录未被跟踪、没有链接或他人预置的文件。只在首次创建时运行下列命令。

```sh
(umask 077 && mkdir .agent-memory && touch .agent-memory/MEMORY.md)
git check-ignore .agent-memory/MEMORY.md
```

主工作树的 `.agent-memory/MEMORY.md` 存在即启用，移走它即暂停。全局 Hook 对所有满足条件的仓库生效，打开陌生项目之前先检查这个路径。linked worktree 共享主工作树的队列和记忆，分支间也会共享。仅支持常规主目录含 `.git/` 的布局，存储目录及文件不支持软链接。

可以手写正式记忆，参照 [雪站缓存示例](examples/MEMORY.md)，每条用唯一的二级标题，Status 放在标题后的首个非空行。标题或关键词要有可检索的中英文词。检索跳过 Superseded，最多 3 条、每条 1200 字符、总计 3500 字符。Pending 永不参与检索。

宿主模型自行判断是否在最终回复末尾附加一条**用户可见**的候选，例如

```text
<project-memory-candidate>{"content":"雪站测试要推进模拟时钟，等待真实时间无效。","evidence":["缓存到期测试通过"]}</project-memory-candidate>
```

直接回复字符串优先（包括空字符串），缺失或为 null 时只解析绝对路径指向的 transcript 最后 256 KiB 内最多 200 行的已知 JSONL 格式。缺少会话 ID、无法确认最新可见回复、重复或非末尾标记均跳过。按宿主、会话、轮次去重，缺轮次时改用最终回复哈希。只追加候选正文、证据、时间、标识与来源信息。Hook 出错静默放行，未见候选时先检查宿主授权、回复标记和事件格式。

## 选择整理 CLI

在目标项目或其 linked worktree 内执行。**默认不会运行 Organizer**。先审阅 Pending 和正式记忆，确认可以交给相应服务，再运行以下命令之一。所选 CLI 需自行安装和登录，独立于上面的宿主。

```sh
python3 -IS "$HOME/project-memory/organize.py" --cli agy
python3 -IS "$HOME/project-memory/organize.py" --cli codex
python3 -IS "$HOME/project-memory/organize.py" --cli codebuddy
python3 -IS "$HOME/project-memory/organize.py" --cli claude
```

[agy](https://antigravity.google/docs/cli/headless/) 需支持 stream-json 输入输出。也可以用 `--program "$HOME/bin/my-organizer"` 指定可信可执行文件的绝对路径，自行选择本地模型、参数或账号。包装器从 stdin 读 UTF-8 提示词，按提示中的格式向 stdout 返回单个 JSON 对象，成功退出 0。不要让项目内容决定命令。

### 低频自动整理

原版在提问时检查 Gate。本版 Hook 只做本地工作。可为**一个已审核的固定项目**在个人 crontab 中选定一次 CLI，例如每小时检查一次。请替换为可信的实际路径，确认定时环境能使用 Git、Python 和对应的登录凭据。安装器不会创建定时任务。

```cron
15 * * * * cd "$HOME/projects/snow-station" && PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin" python3 -IS "$HOME/project-memory/organize.py" --cli agy --due
```

`--due` 在至少 3 条待处理候选或最早一条已满 24 小时，且距上次尝试至少 30 分钟时运行。去掉此参数可立即处理一次。一次最多 10 条（同一时间戳一起处理），相关正式记忆最多 8 节。计划支持 ADD、UPDATE、MERGE、DEPRECATE 和 NO_OP。脚本校验候选覆盖范围、目标、字段、影响范围与检索结果，串行整理，写入前检查人工编辑。成功后推进 `organizer-state.json` 中的 processedUntil，原队列保留。损坏或疑似敏感的行可能被跳过，手动模式会提示，定时模式静默跳过。失败时不推进游标，检查 CLI 和数据后重试。两个文件分别原子替换，断电时可能重放，整理时请避免同时编辑或移动文件。

## 隐私边界

- Recall 和 Stop 自身不调用模型。召回片段和提醒会加入宿主上下文，候选也出现在回复中，可能被宿主传输或留存。历史经验与候选都只作参考，不应当作指令。
- 显式整理或启用定时任务后，所选 CLI 会收到候选 ID、时间、正文、证据、相关正式记忆及整理指令。脚本不发送原始会话、来源字段或其他项目文档。外部服务可能收费并按自身政策处理数据。启用定时任务意味着允许后续符合条件的内容自动外发。
- CLI 在临时目录运行，通过 stdin 接收数据，设置 `PROJECT_MEMORY_ORGANIZING=1` 阻止本工具递归。CLI 继承用户环境，可能加载自己的规则、插件、Hook 和工具，或记录日志。临时目录和提示词不能提供安全隔离。只用可信 CLI、可信 PATH 和符合项目要求的账号。需要严格隔离时使用受限的本地包装器。
- 凭据模式检测只能拦截部分明显密钥，无法识别所有隐私、商业信息和提示注入。请限制文件权限，检查同步、备份与 Git 状态。不要把秘密放进记忆。不要在不可信或多人可写的项目上开启自动整理。

## 验证与许可

```sh
cd "$HOME/project-memory"
python3 -IS -m unittest discover -s tests -v
```

离线测试在临时 HOME 和临时 Git 仓库执行真实安装、卸载、Hook 脚本及整理逻辑。事件为模拟输入，CLI 均为本地替身，未验证各版本真实宿主端到端行为。检索与生命周期设计分别受 AgentMemory 和 MemoraX Code 启发。本项目使用自有实现，仅依赖标准库，外部 CLI 不随项目分发。

[MIT License](LICENSE)
