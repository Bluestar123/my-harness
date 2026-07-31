# my-harness 项目架构详解

> 一个用纯 Python 手写实现的命令行 Coding Agent「外壳」（Harness）。
> 它包裹大模型、驱动其自主完成编程任务，模仿 Claude Code / Cursor 这类工具的底层机制，
> 手写实现了：Agent 主循环、工具系统、四层上下文压缩、长期记忆、后台任务、
> 定时任务、权限护栏、事件钩子、技能系统、子代理等能力。

本文档面向想彻底读懂这套框架的读者，逐模块、逐流程、逐设计要点讲清楚
「每一步怎么做的、有哪些部分、各自干了什么、harness 到底做了什么」。

---

## 目录

- [一、宏观定位：harness 是什么](#一宏观定位harness-是什么)
- [二、目录结构与职责总览](#二目录结构与职责总览)
- [三、启动流程与并发模型](#三启动流程与并发模型)
- [四、核心：Agent 主循环](#四核心agent-主循环)
- [五、LLM 调用与容错恢复](#五llm-调用与容错恢复)
- [六、四层上下文压缩机制](#六四层上下文压缩机制)
- [七、工具系统](#七工具系统)
- [八、子代理机制](#八子代理机制)
- [九、记忆系统](#九记忆系统)
- [十、后台任务系统](#十后台任务系统)
- [十一、定时任务（Cron）系统](#十一定时任务cron系统)
- [十二、任务看板系统](#十二任务看板系统)
- [十三、权限护栏与事件钩子](#十三权限护栏与事件钩子)
- [十四、技能系统](#十四技能系统)
- [十五、配置与工具函数](#十五配置与工具函数)
- [十六、一次完整请求的端到端数据流](#十六一次完整请求的端到端数据流)
- [十七、关键设计要点与踩坑总结](#十七关键设计要点与踩坑总结)

---

## 一、宏观定位：harness 是什么

大模型本身只能「输入文本 → 输出文本」，它不能自己读文件、跑命令、记住上次聊了什么，
也不会在上下文超长时自动瘦身。**harness（外壳）就是把大模型包起来、补齐这些能力的工程层**，
让它变成一个能自主干活的「编程代理（Coding Agent）」。

harness 具体做了 8 件事：

1. **驱动循环**：让模型反复「思考 → 调工具 → 看结果 → 再思考」，直到任务完成。
2. **给模型手脚**：提供文件读写、shell 命令、glob 搜索等一整套工具。
3. **管理有限上下文**：四层压缩 + 结果落盘 + 消息链修复，让长任务不撑爆上下文窗口。
4. **容错恢复**：自动处理限流、过载、输出截断、prompt 超长四类故障。
5. **长期记忆**：跨会话记住用户偏好、项目事实，并周期性整理。
6. **异步与调度**：后台跑慢命令、按 cron 定时触发任务。
7. **安全护栏**：拦截危险命令、路径越界确认、可扩展的钩子点。
8. **任务编排**：子代理拆解复杂任务、任务看板管理依赖关系。

---

## 二、目录结构与职责总览

### 顶层三大目录

| 目录 | 角色 | 说明 |
|------|------|------|
| `harness/` | **框架本体** | Agent 引擎，全部能力都在这里 |
| `project/` | **被操作的目标工作区（示例）** | Agent 实际去读写/修改的项目，含它自己的 `.memory`、`.tasks`、`skills` |
| `shared/` | **共享枚举** | 仅一个 `Role` 枚举（user / assistant / system） |

> 注意：`harness/` 是「代理程序」，`project/` 是「代理干活的地方」。二者分离，
> 说明这套框架被设计成可以对任意目标工作区工作。

### `harness/` 内部文件分工

| 文件 | 职责 | 关键函数/对象 |
|------|------|--------------|
| `main.py` | 程序入口、REPL 交互循环、启动定时线程 | `main`、`run_agent_turn_locked`、`agent_lock`、`history` |
| `agent.py` | **核心：Agent 主循环**（think-act loop） | `agent_loop`、`abort_pending_tool_calls` |
| `llm.py` | LLM 调用 + 重试/降级/恢复状态机 | `call_llm`、`with_retry`、`RecoveryState` |
| `config.py` | 全部配置常量 + OpenAI 客户端初始化 | 各类阈值常量、`client` |
| `history.py` | **四层上下文压缩** + 消息链修复 | `tool_result_budget`、`snip_compact`、`micro_compact`、`compact_history`、`repair_messages_chain` |
| `prompt.py` | 系统提示词拼装（带缓存） | `get_system_prompt`、`assemble_system_prompt`、`SUB_SYSTEM` |
| `memory.py` | 记忆的选取/加载/提取/整理 | `load_memories`、`extract_memories`、`consolidate_memories` |
| `background.py` | 后台任务（慢命令异步执行） | `should_run_in_background`、`start_background_task`、`collect_background_results` |
| `cron.py` | 定时任务调度器 + 队列 + 持久化 | `cron_scheduler_loop`、`consume_cron_queue`、`schedule_cron` |
| `tasks.py` | 结构化任务看板（含依赖 blockedBy） | `create_task`、`claim_task`、`complete_task` |
| `permission.py` | 危险命令拦截 + 用户确认 | `check_permission`、`PermissionAborted` |
| `hooks.py` | 事件钩子系统（4 个事件点） | `register_hook`、`trigger_hooks` |
| `skills.py` | 技能扫描与按需加载 | `scan_skills`、`run_load_skill`、`SKILL_REGISTRY` |
| `utils.py` | 消息转换、编码、frontmatter 解析 | `assistant_message_dict`、`parse_frontmatter`、`llm_text` |
| `tools/schema.py` | 工具的 JSON Schema 定义 | `TOOLS`（主）、`BASE_TOOLS`（子） |
| `tools/handlers.py` | 工具的具体实现函数 | `TOOL_HANDLERS` 字典、各 `run_*` 函数 |
| `tools/executor.py` | 工具分发执行 + 子代理实现 | `execute_tool`、`run_spawn_subagent` |

### 运行时产生的目录/文件（在工作区下）

| 路径 | 用途 |
|------|------|
| `.memory/` | 记忆文件（Markdown + frontmatter），`MEMORY.md` 为索引 |
| `.tasks/` | 任务看板 JSON 文件 |
| `.task_outputs/tool_results/` | 超大工具结果落盘位置 |
| `.transcripts/` | 全量摘要压缩前的原始对话备份（jsonl） |
| `.scheduled_tasks.json` | 持久化的定时任务 |
| `.memory/.last_consolidated` | 记忆整理的时间戳文件（节流用） |

---

## 三、启动流程与并发模型

入口在 [`main.py`](file:///Users/aaron/Desktop/project/my-harness/harness/main.py)。

```
main()
 ├─ start_cron_scheduler()        # 启动定时调度线程（daemon）
 │    ├─ load_durable_jobs()      # 从磁盘加载持久化定时任务
 │    └─ cron_scheduler_loop()    # 每秒扫描到期任务，投入 cron_queue
 ├─ start_queue_processor(...)    # 启动队列消费线程（daemon）
 │    └─ _queue_processor_loop()  # 抢 agent_lock，把到期任务派发给 agent
 └─ while True:                   # 主 REPL 循环（前台）
      ├─ input(">> ")             # 读用户输入，q/quit 退出
      ├─ trigger_user_prompt_hooks(query)   # 钩子丰富输入（注入工作目录）
      └─ with agent_lock:
           run_agent_turn_locked(query)     # 加锁执行一个 Agent 回合
```

### 并发模型：三线程一把锁

程序运行时存在 **3 个线程**，共享一把全局互斥锁 `agent_lock`：

| 线程 | 来源 | 职责 |
|------|------|------|
| 主交互线程 | `main()` 的 `while True` | 读取用户输入，加锁驱动 Agent |
| Cron 调度线程 | `start_cron_scheduler` | 每秒判断哪些定时任务到期，投入 `cron_queue` |
| 队列消费线程 | `start_queue_processor` | 非阻塞抢锁，抢到后把队列任务派发给 Agent |

**为什么要一把锁？** 因为「用户输入」和「定时任务」都会驱动同一份会话历史 `history`，
如果两者同时触发 `agent_loop`，消息列表会被并发写坏（tool_call 与 tool 消息错位）。
`agent_lock` 保证任意时刻**只有一个 Agent 回合在跑**。

**队列消费线程用非阻塞抢锁**（`agent_lock.acquire(blocking=False)`）：
抢不到（说明用户正在交互）就跳过本轮，下次再来，绝不阻塞等待，避免定时任务卡死交互。

### `run_agent_turn_locked` 的细节

```python
def run_agent_turn_locked(query=None):
    if query:
        history.append({'role': Role.user, 'content': query})
    agent_loop(history)                    # 驱动主循环
    final = history[-1]
    if final.get('role') == Role.assistant and final.get('content'):
        print(final['content'])            # 只有最终是助手回复才打印
```

注意：定时任务派发时 `query=None`，因为任务本身是在 `agent_loop` 内部通过
`consume_cron_queue()` 注入的（见第四节）。

---

## 四、核心：Agent 主循环

主循环 [`agent_loop`](file:///Users/aaron/Desktop/project/my-harness/harness/agent.py) 是整个 harness 的心脏，
一个 `while True` 循环，每一轮（每次 LLM 调用）依次做 7 件事。

### ① 回合开始——注入外部异步事件

```python
fired = consume_cron_queue()          # 取出到期的定时任务
for job in fired:
    messages.append({'role': 'user', 'content': f"执行定时任务 {job.prompt}"})

bg_notification = collect_background_results()   # 取出已完成的后台任务结果
if bg_notification:
    messages.append({'role': 'user', 'content': '\n\n'.join(bg_notification)})
```

**设计要点**：定时任务和后台结果都在循环顶部作为 user 消息注入，
这样模型在下一次调用时就能「看到」这些外部事件，无缝把它们纳入对话。

### ② 组装系统提示词 + 记忆 + 提醒

```python
system = get_system_prompt()                          # 身份+工作目录+技能列表+记忆索引
memories_content = load_memories(messages)            # 语义选取相关记忆正文
if memories_content:
    system += '\n\n' + memories_content
todo_remainder = todo_update_reminder(rounds_since_todo, TODO_REMINDER_ROUNDS)
if todo_remainder:
    system += '\n\n' + todo_remainder                 # 连续 N 轮没更新 todo 就提醒
```

同时会备份一份 `pre_messages`（纯 role+text），供会话结束时提取记忆使用——
因为下面的压缩会破坏原始消息，必须先备份。

### ③ 四层上下文压缩（详见第六节）

```python
messages[:] = tool_result_budget(messages)    # L3 工具结果总量预算
messages[:] = snip_compact(messages)          # L1 消息条数裁剪
messages[:] = micro_compact(messages)         # L2 旧工具结果占位
if estimate_size(messages) > CONTEXT_LIMIT:
    messages[:] = compact_history(messages)   # L4 LLM 全量摘要
messages[:] = repair_messages_chain(messages) # 修复 tool_call/tool 配对
```

### ④ 调用 LLM（带完整容错）

```python
try:
    response = with_retry(
        lambda: call_llm(system, messages, max_tokens, state.current_model),
        state
    )
except Exception as e:
    if is_prompt_too_long_error(e):
        if not state.has_attempted_reactive_compact:
            state.has_attempted_reactive_compact = True
            messages[:] = reactive_compact(messages)   # 被动应急压缩后重试
            continue
        # 压过还超长 → 不可恢复
        ...return
    # 其他不可恢复错误 → 记录并返回
    ...return
```

**关键陷阱**：`lambda` 里必须延迟读取 `state.current_model`，不能写成默认参数——
否则 `with_retry` 内部切换备用模型后，重试仍用旧模型（默认参数在定义时就固定了）。

### ⑤ 处理输出截断（finish_reason == "length"）

模型因输出长度上限被截断时，分级恢复：

1. **先升级 max_tokens**（`DEFAULT_MAX_TOKENS 8000 → ESCALATE_MAX_TOKENS 32000`），重跑一轮。
2. 升级后仍截断：
   - 若这一截断消息带 tool_calls，为每个补占位 tool 消息（截断的工具调用不可信），`continue`。
   - 否则补 `CONTINUE_PROMPT` 让模型「从中断处继续」，最多续写 `MAX_RECOVERY_RETRIES`（3）次。

> `ESCALATE_MAX_TOKENS` 不能超过模型输出上限（qwen 系一般 16k~32k），
> 否则 API 直接报 400 InvalidParameter，把可恢复的截断变成不可恢复错误。

### ⑥ 无工具调用 = 模型想结束本回合

```python
if not assistant_message.tool_calls:
    if has_running_tasks():                # 还有后台任务在跑
        wait_for_background_tasks()        # 必须等完成，否则结果没人接收
        continue
    extract_memories(pre_messages)         # 提取记忆
    consolidate_memories()                 # 周期整理记忆
    force = trigger_hooks("Stop", messages)# Stop 钩子可强制继续
    if force:
        messages.append({"role": "user", "content": force})
        continue
    return                                 # 真正结束
```

### ⑦ 有工具调用 = 执行动作

逐个遍历 `tool_calls`，每一步都有防御式处理：

| 情况 | 处理 |
|------|------|
| JSON 参数非法 | 回传错误 tool 消息，不崩循环 |
| 工具名是 `compact` | 直接压缩历史并 break |
| 未知工具名（模型幻觉） | 兜底回传「未知工具」 |
| `PreToolUse` 钩子拒绝 | 用户手动拒绝抛 `PermissionAborted` → 补全剩余占位 → 终止整个任务 |
| 钩子返回非空（策略拦截） | 把拦截原因作为 tool 结果回传，继续 |
| 应后台运行 | `start_background_task`，返回「已启动」假结果给模型 |
| 正常执行 | `execute_tool` → 触发 `PostToolUse` 钩子 |
| handler 抛异常 | 转成错误字符串回传，不穿透主循环 |

**贯穿始终的铁律**：无论发生什么，每个 `tool_call` 都必须有一条配对的 `tool` 消息。
否则下一次 LLM 请求会因为 tool_call 与 tool 不成对而直接报错。
`abort_pending_tool_calls` 专门用于用户中止时，为「当前及剩余未执行」的 tool_call 补占位响应。

---

## 五、LLM 调用与容错恢复

见 [`llm.py`](file:///Users/aaron/Desktop/project/my-harness/harness/llm.py)。

### `call_llm`：最底层的一次 API 调用

```python
def call_llm(system, messages, max_tokens, model):
    return client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, *messages],
        tools=TOOLS,
        max_tokens=max_tokens,
    )
```

### `RecoveryState`：跨重试的恢复状态机

一个回合内共享的状态对象，记录：

| 字段 | 含义 |
|------|------|
| `has_escalated` | 是否已升级过 max_tokens |
| `current_model` | 当前使用的模型（可被切换成备用） |
| `consecutive_529` | 连续 529 过载次数 |
| `has_attempted_reactive_compact` | 是否已做过被动压缩 |
| `recovery_count` | 续写恢复次数 |

### `with_retry`：三类错误的分级重试

```
每次尝试（最多 MAX_RETRIES=10 次）：
  ├─ 529 过载（先判断）→ consecutive_529++；累计到 MAX_CONSECUTIVE_529(3)
  │                       → 切换 FALLBACK_MODEL_ID 备用模型 → 指数退避重试
  ├─ 429 限流         → 指数退避重试
  └─ 其他错误         → 原样抛出（重试无法恢复，必须让上层分类）
```

**为什么 529 要先于 429 判断？** 因为 529 的错误消息里也可能含数字特征，
如果先命中 429 分支，就永远走不到「切换备用模型」的逻辑。

**指数退避 `retry_delay`**：`base = min(500ms * 2^attempt, 32s)`，再加 0~25% 随机抖动，
避免大量请求同时重试（惊群效应）。

**重试耗尽**：抛出**最后一次的原始异常**，而不是新建 `RuntimeError`——
保留错误类型，避免吞掉信息导致上层 `is_prompt_too_long_error` 判不出来。


---

## 六、四层上下文压缩机制

见 [`history.py`](file:///Users/aaron/Desktop/project/my-harness/harness/history.py)。这是整个 harness 最精华的部分。
大模型的上下文窗口有限，长任务会不断堆积消息与工具结果，必须逐级降压。
四层按主循环里的**执行顺序**施加（注意命名 L1~L4 与执行顺序不完全一致）：

### L3 `tool_result_budget`——工具结果总量预算（最先执行）

- **触发**：所有 `role == 'tool'` 消息的内容总量 > `MAX_BYTES`（10000 字节）。
- **动作**：按内容长度从长到短排序，把最长的那些**落盘到磁盘**
  （`.task_outputs/tool_results/{tool_id}.txt`），消息里只留一段
  `<persisted_output>` 提示（含完整文件路径 + 前 1000 字节预览）。
- **阈值**：单条内容 ≤ `PERSIST_THRESHOLD`（1000 字节）的不动，直到总量降到预算内。
- **价值**：大文件读取、长命令输出不会永久占满上下文，需要时可从磁盘路径重新取。

### L1 `snip_compact`——消息条数裁剪

- **触发**：消息数 > `MAX_MESSAGES_LENGTH`（50）。
- **动作**：保留头 3 条 + 尾 47 条，中间所有消息压成一条
  `[已裁减 N 条消息]` 的 user 消息。
- **收尾**：调用 `repair_messages_chain` 修复被裁断的 tool_call/tool 配对。

### L2 `micro_compact`——旧工具结果占位

- **触发**：tool 消息数 > `KEEP_RECENT`（3）。
- **动作**：只保留最近 3 条 tool 结果的完整内容，更早的、长度 > 120 的
  换成占位符 `[较早的工具结果被压缩了，需要时重新执行]`。
- **与 L3 的区别**：L3 管「总量」（落盘保留），L2 管「时效」（旧的直接丢弃占位）。

### L4 `compact_history`——LLM 全量摘要（终极手段）

- **触发**：`estimate_size(messages)`（即 `len(str(messages))`）> `CONTEXT_LIMIT`（100000 字符）。
- **动作**：
  1. `write_transcript`：把原始消息全量写到 `.transcripts/transcript_{ts}.jsonl` 备份。
  2. `summarize_history`：调 LLM 对话做摘要（保留：当前目标、关键发现/决策、
     读改过的文件、剩余工作、用户约束）。
  3. 把整段历史压成**一条** `[已压缩]` user 消息。
- 也可由模型主动调 `compact` 工具触发。

### 兜底 `repair_messages_chain`——消息链修复

在每轮压缩后调用，保证 `tool_call` 与 `tool` 消息严格成对：

- 遍历消息，记录每个 assistant 消息声明的待响应 `tool_call_id` 集合。
- 遇到匹配的 tool 消息就配对成功、移出待响应集合。
- 遇到新的 assistant / 其他角色消息前，为仍未配对的 tool_call **补一条伪造的 tool 响应**
  （`[工具响应缺失，已自动补全]`）。
- 孤立的 tool 消息（没有对应 assistant）直接丢弃。

> 一句话记忆：`<div>xx` → 补成 `<div>xx</div>`（补后半）；
> `xx</div>` → 直接删除（没前半的孤儿）。

### `reactive_compact`——被动应急压缩

当 LLM 真的返回「prompt 太长」错误时才触发（区别于 L4 的主动预判）：
写 transcript 备份 → LLM 摘要 → 返回「[响应式压缩] 摘要 + 最近 5 条消息」，再修复消息链。
一个回合内只做一次（`has_attempted_reactive_compact` 标记）。

| 层 | 函数 | 触发条件 | 策略 | 是否落盘 |
|----|------|---------|------|---------|
| L3 | `tool_result_budget` | tool 总量 > 10KB | 最长的落盘留路径+预览 | 是 |
| L1 | `snip_compact` | 消息数 > 50 | 头3尾47，中间裁一条 | 否 |
| L2 | `micro_compact` | tool 数 > 3 | 旧 tool 结果换占位符 | 否 |
| L4 | `compact_history` | 总量 > 100K 字符 | LLM 全量摘要成一条 | 是（transcript） |
| 应急 | `reactive_compact` | API 报 prompt 超长 | 摘要+最近5条 | 是（transcript） |

---

## 七、工具系统

工具系统采用**三段式**：Schema（声明）→ Executor（分发）→ Handlers（实现）。

### 7.1 Schema 声明（[`tools/schema.py`](file:///Users/aaron/Desktop/project/my-harness/harness/tools/schema.py)）

`fn_tool()` 是个辅助函数，生成 OpenAI function-calling 规范的工具描述。分两组：

**`BASE_TOOLS`（子代理也能用的基础工具）：**

| 工具 | 作用 |
|------|------|
| `bash` | 执行 shell 命令，支持 `run_in_background` |
| `read_file` | 读文件，支持 `limit` 行数限制 |
| `write_file` | 写文件 |
| `edit_file` | 精确替换一段文本（仅一次） |
| `glob` | glob 模式匹配文件 |
| `schedule_cron` | 调度 cron 任务（5 段） |
| `list_crons` | 列出所有 cron 任务 |
| `cancel_cron` | 按 id 取消 cron 任务 |

**`TOOLS`（主 Agent 专用，= BASE_TOOLS + 以下）：**

| 工具 | 作用 |
|------|------|
| `spawn_subagent` | 启动子代理处理复杂子任务 |
| `load_skill` | 按名加载技能全文 |
| `compact` | 主动摘要历史释放上下文 |
| `create_task` / `list_tasks` / `get_task` / `claim_task` / `complete_task` / `delete_task` | 任务看板 6 件套 |

> 代码里 `todo_write` 的 schema 被注释掉了（handler 仍在），说明当前版本停用了 todo 工具，
> 但保留了「连续 N 轮未更新 todo 就提醒」的逻辑框架。

### 7.2 Executor 分发（[`tools/executor.py`](file:///Users/aaron/Desktop/project/my-harness/harness/tools/executor.py)）

```python
def execute_tool(name, args):
    handler = TOOL_HANDLERS.get(name)
    sig = inspect.signature(handler)
    valid = {k: v for k, v in args.items() if k in sig.parameters}  # 过滤无效参数
    return handler(**valid)
```

用 `inspect.signature` 只挑 handler 真正接受的参数，模型多传的参数会被自动忽略，
避免 `TypeError: unexpected keyword argument`。

### 7.3 Handlers 实现（[`tools/handlers.py`](file:///Users/aaron/Desktop/project/my-harness/harness/tools/handlers.py)）

所有 `run_*` 函数 + `TOOL_HANDLERS` 字典（名字 → 函数）。要点：

- `run_bash`：先查危险命令黑名单（`rm -rf`/`sudo`/`shutdown`…），`subprocess.run` 带 120s 超时，
  输出解码后截断到 50000 字符。
- `run_write` / `run_edit` / `run_read`：都经 `save_path` 做工作目录越界校验。
- `run_glob`：结果需 `is_relative_to(WORKDIR)`，防止逃逸出工作区。
- `get_task`：**必须返回 JSON 字符串**而非 Task 对象——否则下次 LLM 请求 JSON 序列化会 `TypeError`。
- `run_schedule_cron`：`recurring`/`durable` 给默认值，模型不传也不报错；校验失败返回错误字符串透传给模型。

---

## 八、子代理机制

`run_spawn_subagent`（在 [`tools/executor.py`](file:///Users/aaron/Desktop/project/my-harness/harness/tools/executor.py)）
让主 Agent 能把复杂子任务委派出去：

```python
def run_spawn_subagent(description):
    messages = [{'role': 'user', 'content': description}]
    for _ in range(30):                       # 独立会话，最多 30 轮
        response = client.chat.completions.create(
            model=MODEL_ID,
            messages=[{'role': 'system', 'content': SUB_SYSTEM}, *messages],
            tools=BASE_TOOLS,                 # 关键：只给基础工具
            max_tokens=DEFAULT_MAX_TOKENS,
        )
        ... # 执行工具，直到没有工具调用
    return 最后一条助手文本            # 返回最终结论给主 Agent
```

### 防止无限递归的两道锁（见 [`README.md`](file:///Users/aaron/Desktop/project/my-harness/harness/README.md)）

1. **提示词限制**：`SUB_SYSTEM` 明确要求「完成后返回简洁摘要，**不要继续委派子 Agent**」。
2. **工具限制**：子代理只拿到 `BASE_TOOLS`，其中**没有 `spawn_subagent`**——
   物理上无法再开子代理。

子代理是**独立上下文**（全新的 messages 列表），跑完把结论作为一条 tool 结果返回给主 Agent，
主 Agent 的上下文只增加「结论」而非子任务的全部中间过程——这也是一种上下文隔离/节省。

---

## 九、记忆系统

见 [`memory.py`](file:///Users/aaron/Desktop/project/my-harness/harness/memory.py)，仿 Claude 记忆机制。
记忆以 **Markdown + frontmatter** 存于 `.memory/`，`MEMORY.md` 是索引。

### 记忆文件格式

```markdown
---
name: 记忆短标识（kebab-case）
type: user|reference|project|feedback
description: 一行摘要（供索引检索）
---
记忆正文
```

### 三大操作

**① 加载相关记忆 `load_memories`（每回合）**
- `select_relevant_memories`：把最近 3 条用户消息 + 记忆目录交给 LLM，
  让它返回相关记忆的索引数组（如 `[0,3]`）。
- **降级兜底**：LLM 没返回合法数组时，用「长度 > 3 的关键词」做子串匹配。
- 选中的记忆正文用 `<relevant_memories>` 包裹注入系统提示词。

**② 提取记忆 `extract_memories`（会话结束时）**
- 取最近 10 条对话，连同「现有记忆描述」一起交给 LLM，
  让它提炼用户偏好/约束/项目事实，返回 `[{name,type,description,body}]`。
- 每条 `description` 和 `body` 都非空才写入，并 `rebuild_index` 重建索引。

**③ 整理记忆 `consolidate_memories`（周期性）**
- **双闸门**：距上次整理 ≥ `CONSOLIDATE_INTERVAL`（24 小时）**且**
  记忆数 ≥ `CONSOLIDATE_THRESHOLD`（10 条）才触发。
- 把所有记忆全文交给 LLM，要求：重复合并、总数 ≤ 30、删过时/矛盾的、优先留用户偏好。
- **安全设计**：先校验 LLM 返回的有效项（防返回垃圾把记忆删光），
  **校验通过后**才清空旧文件重写，最后写时间戳 `.last_consolidated`。

---

## 十、后台任务系统

见 [`background.py`](file:///Users/aaron/Desktop/project/my-harness/harness/background.py)。让耗时命令异步跑，不阻塞主循环。

### 何时进后台？`should_run_in_background`

1. 显式 `run_in_background=true`；或
2. `is_slow_operation`：命中慢命令正则（`pip install`、`npm install`、`docker build`、
   `cargo build`、`pytest`、`make`、`deploy`、`npm run build/test` 等）。

### 生命周期

```
start_background_task(tool_call_id, name, args)
  ├─ bg_id = f"bg_{计数:04d}"
  ├─ 起 daemon 线程 worker() 跑 execute_tool
  │    └─ 完成后加锁写 background_results，状态置 completed
  └─ 立即返回「后台任务已启动」假结果给模型（不阻塞）

主循环回合开始：
  collect_background_results()   # 取出 completed 的，包成 <task_notification> 注入
                                 # 取出即删除（pop），避免重复通知
```

**防丢结果**：主循环里如果模型「不调工具想结束」但 `has_running_tasks()` 为真，
会 `wait_for_background_tasks`（轮询，最多 180s）等任务完成，再回循环注入结果——
否则后台结果永远没人接收。

---

## 十一、定时任务（Cron）系统

见 [`cron.py`](file:///Users/aaron/Desktop/project/my-harness/harness/cron.py)。手写实现了 5 段 cron（分 时 日 月 周）。

### 数据结构

```python
@dataclass
class CronJob:
    id: str           # 六位零填充随机 ID
    cron: str         # 5 段表达式
    prompt: str       # 触发时注入的消息
    recurring: bool   # True 循环 / False 执行一次
    durable: bool     # True 持久化到磁盘 / False 会话内
```

三个全局态（`cron_lock` 保护）：`scheduled_jobs`（注册表）、`cron_queue`（待执行队列）、
`_last_run`（各任务上次触发的分钟标记，用于去重）。

### 两套 cron 逻辑

- **`validate_cron` / `_validate_cron_field`**：注册时校验合法性（`*`、`*/n`、`a,b,c`、`a-b`、单值，含范围/顺序检查）。
- **`cron_matches` / `_cron_field_match`**：调度时判断当前时间是否匹配。
  日和周的组合遵循标准 cron 语义（都限定时取并集）。

### 调度与消费（生产者-消费者）

```
cron_scheduler_loop（调度线程，每秒）：
  遍历 scheduled_jobs → cron_matches 命中且本分钟未跑过 → 加入 cron_queue
  非 recurring 的执行后从注册表删除；durable 变更则 save_durable_jobs 落盘

consume_cron_queue（主循环内调用）：
  加锁 clone 队列 + 清空，返回待执行任务
```

**持久化**：`durable=True` 的任务存 `.scheduled_tasks.json`，
启动时 `load_durable_jobs` 恢复（并重新校验 cron，跳过非法的）。

**防覆盖**：`schedule_cron` 生成 ID 时若碰撞会重新生成，避免静默覆盖旧任务。

---

## 十二、任务看板系统

见 [`tasks.py`](file:///Users/aaron/Desktop/project/my-harness/harness/tasks.py)。与 cron 不同，这是**结构化任务管理**（带依赖），
每个任务是一个 JSON 文件存于 `.tasks/`。

```python
@dataclass
class Task:
    id: str            # task_{时间戳}_{4位随机}
    subject: str
    description: str
    status: str        # pending / in_progress / completed
    owner: str | None
    blockedBy: list[str] | None   # 依赖的任务 ID 列表
```

### 依赖驱动的状态机

- `can_start`：所有 `blockedBy` 依赖都 `completed` 才能开始。
- `claim_task`：pending 且无阻塞 → 置 `in_progress` + 设 owner；被阻塞则返回未完成依赖列表。
- `complete_task`：in_progress → completed，并**报告因此解锁的下游任务**。
- `delete_task`：若被其他任务依赖，先从它们的 `blockedBy` 移除本任务 id 再删除。

---

## 十三、权限护栏与事件钩子

### 权限（[`permission.py`](file:///Users/aaron/Desktop/project/my-harness/harness/permission.py)）

`check_permission` 返回 `(拒绝原因, 是否中止)` 二元组，分两级：

| 级别 | 名单 | 行为 |
|------|------|------|
| 硬拒绝 | `DENY_LIST`（`rm -rf /`、`sudo`、`mkfs`…） | 直接返回原因，**反馈给模型继续**（不中止） |
| 需确认 | `DESTRUCTIVE`（`rm`、`> /etc/`、`chmod 777`…） | 弹窗 `input` 让用户确认；拒绝则**中止整个任务** |

`write_file`/`edit_file` 若路径越出工作目录，也会弹窗确认。
用户拒绝时通过 `permission_hook` 抛 `PermissionAborted` 异常，一路冒泡终止 `agent_loop`。

### 钩子（[`hooks.py`](file:///Users/aaron/Desktop/project/my-harness/harness/hooks.py)）

事件驱动的可扩展点，4 个事件：

| 事件 | 时机 | 已注册钩子 |
|------|------|-----------|
| `UserPromptSubmit` | 用户输入后 | `workspace_inject_hook`（注入工作目录信息） |
| `PreToolUse` | 工具执行前 | `permission_hook`（权限）、`log_hook`（日志） |
| `PostToolUse` | 工具执行后 | `large_output_hook`（大输出提醒） |
| `Stop` | 模型想结束时 | `summary_hook`（统计工具调用数） |

- `trigger_hooks`：按注册顺序执行，**任一钩子返回非 None 就短路返回**（用于拦截/强制继续）。
- `trigger_user_prompt_hooks`：链式处理，上一个输出作为下一个输入（用于逐步丰富 prompt）。

---

## 十四、技能系统

见 [`skills.py`](file:///Users/aaron/Desktop/project/my-harness/harness/skills.py)。渐进式披露（progressive disclosure），节省 token。

- **启动扫描 `scan_skills`**：遍历 `skills/*/SKILL.md`，解析 frontmatter，
  把 `{name, description, when_to_use, content}` 存入 `SKILL_REGISTRY`。
- **提示词里只放简介**（`skills_text`：名称 + 描述 + 何时用），不放全文。
- **按需加载 `run_load_skill`**：模型判断需要某技能时，用 `load_skill` 工具拉取完整正文。

`project/skills/` 下已有示例：`code-review`、`commit`、`json-formatter`（后者还带 `scripts/format.py`）。

---

## 十五、配置与工具函数

### 配置（[`config.py`](file:///Users/aaron/Desktop/project/my-harness/harness/config.py)）

集中管理所有常量，关键项：

| 常量 | 值 | 含义 |
|------|-----|------|
| `DEFAULT_MAX_TOKENS` | 8000 | 默认最大输出 token |
| `ESCALATE_MAX_TOKENS` | 32000 | 截断时升级到的上限 |
| `MAX_BYTES` | 10000 | 工具结果总量预算 |
| `PERSIST_THRESHOLD` | 1000 | 单条落盘阈值 |
| `MAX_MESSAGES_LENGTH` | 50 | 消息条数上限 |
| `KEEP_RECENT` | 3 | 保留的最近 tool 结果数 |
| `CONTEXT_LIMIT` | 100000 | 触发全量摘要的字符阈值 |
| `CONSOLIDATE_THRESHOLD` | 10 | 触发记忆整理的记忆数 |
| `CONSOLIDATE_INTERVAL` | 24h | 记忆整理最小间隔 |
| `TODO_REMINDER_ROUNDS` | 3 | 提醒更新 todo 的轮数 |
| `MAX_RETRIES` | 10 | LLM 最大重试次数 |
| `MAX_RECOVERY_RETRIES` | 3 | 截断续写最大次数 |
| `MAX_CONSECUTIVE_529` | 3 | 切换备用模型的 529 阈值 |
| `BASE_DELAY_MS` | 500 | 退避基础延迟 |

模型与密钥从 `.env` 读取（`MODEL_ID`、`FALLBACK_MODEL_ID`、`BASE_URL`、`DASHSCOPE_API_KEY`），
说明后端接的是**阿里云 DashScope（通义千问 qwen 系）**的 OpenAI 兼容接口。

### 工具函数（[`utils.py`](file:///Users/aaron/Desktop/project/my-harness/harness/utils.py)）

| 函数 | 作用 |
|------|------|
| `assistant_message_dict` | pydantic 消息对象 → dict（`model_dump` 排除 None） |
| `decode_subprocess_output` | 命令输出多编码解码（utf-8→gbk→cp936→替换） |
| `save_path` | 路径拼接 + 工作目录越界校验 |
| `parse_frontmatter` | 解析 Markdown frontmatter |
| `message_text` | 安全取消息文本 |
| `llm_text` | 取 LLM 回复文本（**属性访问**，ChatCompletion 是 pydantic 对象，不能下标） |

### 共享枚举（[`shared/enum.py`](file:///Users/aaron/Desktop/project/my-harness/shared/enum.py)）

只有 `Role(str, Enum)`：user / assistant / system。`main.py` 用它来构造和判断消息角色。

---

## 十六、一次完整请求的端到端数据流

```
用户输入 ">> 帮我重构 hello.py"
   │
   ▼
trigger_user_prompt_hooks           # UserPromptSubmit：注入 <workspace> 工作目录
   │
   ▼
with agent_lock: history.append(user_msg) → agent_loop(history)
   │
   ├─ 每轮循环：
   │   ① consume_cron_queue + collect_background_results   注入外部事件
   │   ② get_system_prompt + load_memories + todo 提醒     组装系统提示
   │   ③ L3→L1→L2→L4 压缩 + repair_messages_chain          上下文降压
   │   ④ with_retry(call_llm)                              调模型（重试/降级/续写）
   │   ⑤ finish_reason=='length'? → 升级 max_tokens / 续写
   │   ⑥ 无 tool_calls?
   │        ├─ 有后台任务 → 等待 → continue
   │        └─ extract_memories + consolidate_memories + Stop钩子 → return
   │   ⑦ 有 tool_calls：逐个
   │        PreToolUse(权限) → 后台判断 → execute_tool → PostToolUse
   │        → 结果作为 tool 消息回传 → 回到循环顶部
   │
   ▼
final = history[-1]；若为 assistant 回复则 print 给用户
```

---

## 十七、关键设计要点与踩坑总结

这套代码注释里沉淀了大量实战经验，汇总如下：

1. **tool_call 与 tool 必须成对**：贯穿主循环、压缩、修复、中止的第一铁律。
   任何分支（JSON 错误、未知工具、截断、用户拒绝）都要补齐 tool 响应，否则下次请求直接报错。

2. **备用模型切换靠延迟读取 model**：`call_llm` 的 model 必须在 lambda 体内实时读
   `state.current_model`，写成默认参数会导致切换后仍用旧模型。

3. **529 先于 429 判断**：否则永远走不到切换备用模型的分支。

4. **重试耗尽抛原始异常**：不要包成新的 RuntimeError，否则吞掉错误类型，
   上层无法识别「prompt 过长」。

5. **ESCALATE_MAX_TOKENS 不能超模型上限**：否则把可恢复的截断变成 400 不可恢复错误。

6. **工具 handler 必须返回字符串**：如 `get_task` 返回 Task 对象会在下次 JSON 序列化时 TypeError。

7. **记忆整理先校验后删除**：防止 LLM 返回垃圾时把旧记忆全删光。

8. **记忆整理双闸门**：24 小时 + 10 条，用时间戳文件跨进程节流。

9. **后台任务不能丢结果**：模型想结束但仍有后台任务时必须等待，否则结果无人接收。

10. **子代理防递归两道锁**：提示词约束 + 不给 `spawn_subagent` 工具。

11. **cron ID 防覆盖**：碰撞重新生成，非 recurring 任务触发后即删。

12. **一切文件操作走 `save_path` 越界校验**：限制在工作目录内，防止路径逃逸。

13. **系统提示词缓存**：`get_system_prompt` 按记忆索引文件 mtime 缓存，减少重复拼装。

---

> 文档基于当前代码实现整理。若后续修改了阈值、工具集或压缩策略，请同步更新本文件。
