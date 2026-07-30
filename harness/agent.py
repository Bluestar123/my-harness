import json
from typing import cast
from openai.types.chat import ChatCompletionMessageFunctionToolCall
from background import should_run_in_background, start_background_task, collect_background_results, has_running_tasks, wait_for_background_tasks
from config import CONTINUE_PROMPT, ESCALATE_MAX_TOKENS, MAX_RECOVERY_RETRIES, DEFAULT_MAX_TOKENS, TODO_REMINDER_ROUNDS, CONTEXT_LIMIT
from llm import call_llm, RecoveryState, with_retry
from prompt import get_system_prompt
from utils import assistant_message_dict, message_text
from tools.executor import execute_tool
from tools import handlers
from hooks import trigger_hooks
from permission import PermissionAborted
from history import (tool_result_budget,
                     snip_compact, compact_history,
                     micro_compact, estimate_size,
                     repair_messages_chain, is_prompt_too_long_error, reactive_compact)


from memory import load_memories, extract_memories, consolidate_memories
from tools.handlers import todo_update_reminder
from cron import consume_cron_queue

# 定义变量，用于记录上次 todo_write 的轮数，超过 3 次就提醒更新
rounds_since_todo = 0


# 用户手动拒绝后，为当前及剩余未执行的 tool_call 补占位响应，
# 保证 tool_call 与 tool 消息成对，否则下次请求会报错
def abort_pending_tool_calls(messages: list, pending_calls, reason: str):
    for call in pending_calls:
        messages.append({
            "role": "tool",
            "tool_call_id": call.id,
            "content": f"用户已取消操作，未执行：{reason}"
        })
    print(f"[用户中止] {reason}")


def agent_loop(messages: list):
    # 创建一个记录恢复状态的实例
    state = RecoveryState()

    global rounds_since_todo
    # 最大token数量设置默认值
    max_tokens = DEFAULT_MAX_TOKENS
    while True:
        # 调用 cron 消费队列, 获取需要执行的定时任务
        fired = consume_cron_queue()
        for job in fired:
            messages.append({
                'role': 'user',
                'content': f"执行定时任务 {job.prompt}"
            })
            print(f"\x1b[1;33m[注入定时任务] {job.prompt}\x1b[0m")
        # 从后台获取通知，是否后台任务执行完
        bg_notification = collect_background_results()
        if bg_notification:
            messages.append({
                'role': 'user',
                'content': '\n\n'.join(bg_notification)
            })
            print(f"[后台通知] 已经注入 {len(bg_notification)} 消息")

        # Get system prompt
        system = get_system_prompt()

        # 加载有关历史消息的记忆内容
        memories_content = load_memories(messages)
        # 如果记忆系统有值
        if memories_content:
            # 将记忆内容添加到系统提示中
            system += '\n\n' + memories_content

        # 如果有活跃的todo，且n轮未更新了，吧消息写入system 提醒
        todo_remainder = todo_update_reminder(
            rounds_since_todo, TODO_REMINDER_ROUNDS)

        if todo_remainder:
            system += '\n\n' + todo_remainder

        # 创建一个提取记忆的消息内容列表， 备份一个，后面压缩就没了
        pre_messages = [
            {"role": m["role"], "content": message_text(m)}
            for m in messages if isinstance(m, dict)
        ]

        # l3 tool_result_budget 控制工具调用结果数量，防止超大浪费上下文
        # 概览，存缓存
        messages[:] = tool_result_budget(messages)

        # l1 snip_compact 消息 >50条，保留头3尾47， 中间裁剪
        messages[:] = snip_compact(messages)

        # l2 旧工具结果占位, 仅保留最近3条tool完整内容，旧的变占位符
        messages[:] = micro_compact(messages)

        # l4 llm 全量摘要, 只有一条用户消息，关键信息保留
        if estimate_size(messages) > CONTEXT_LIMIT:
            messages[:] = compact_history(messages)

        messages[:] = repair_messages_chain(messages)

        # 上面压缩完了，可能还是有错误
        try:
            # 调用大模型 获取回复；注意：model 必须在 lambda 体内延迟读取
            # state.current_model，不能写成默认参数（定义时就固定了），
            # 否则 with_retry 内部切换备用模型后重试仍用旧模型
            response = with_retry(
                lambda: call_llm(system, messages,
                                 max_tokens, state.current_model),
                state
            )
        except Exception as e:
            # 如果报错是 提示词过长
            if is_prompt_too_long_error(e):
                # 还没有尝试过被动压缩
                if not state.has_attempted_reactive_compact:
                    state.has_attempted_reactive_compact = True
                    messages[:] = reactive_compact(messages)
                    continue
                # 如果尝试过压缩了还是出问题，就失败了
                messages.append({
                    "role": "assistant",
                    "content": "错误，提示词太长了，无法继续。请尝试简化问题或提供更多信息。"
                })
                return
            name = type(e).__name__
            print(f"[不可恢复]: {name} {str(e)[:100]}")
            messages.append({
                "role": "assistant",
                "content": f"错误，{name} {str(e)[:100]}"
            })
            return

        choice = response.choices[0]
        # 恢复是否是因为达到最大限度 被截断,,,
        # 1. 上下文长，输出的展示不下被截断
        # 2. 返回太长，被截断，说继续再试
        if choice.finish_reason == "length":
            # 如果没升级 max_tokens, 就升级，因为模型退出因为长度不够
            if not state.has_escalated:
                state.has_escalated = True
                max_tokens = ESCALATE_MAX_TOKENS
                print(f'升级 max_tokens 到 {ESCALATE_MAX_TOKENS}')
                # 升级完再重新跑一边
                continue
            else:
                # 升级完还是被截断, 续写
                # 把截断的消息 以字典形式添加到消息列表中
                messages.append(assistant_message_dict(choice.message))
                if choice.message.tool_calls:
                    # 虽然不能调用工具，但为了保证工具消息合法性，还是需要添加工具调用消息，成对出现
                    # 因为是截断的，toolcall可能异常，截断的执行不可信，
                    for tool_call in choice.message.tool_calls:
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": '输出被截断，未能执行工具'
                        })
                    # 跳出本次循环 重新开始
                    # 如果有工具，看到了被截断，会再重新触发
                    continue
                # 恢复次数 判断，如果超过最大恢复次数，则返回
                if state.recovery_count < MAX_RECOVERY_RETRIES:
                    state.recovery_count += 1
                    messages.append({
                        "role": "user",
                        "content": CONTINUE_PROMPT
                    })
                    print(
                        f"续写 {state.recovery_count} 次 / {MAX_RECOVERY_RETRIES} 次")
                    # 单次返回的内容太多，截断，跟模型说继续，模型继续生成
                    continue
                # 已达上限
                return

        assistant_message = choice.message
        # 将助手的回复添加到消息列表中
        messages.append(assistant_message_dict(assistant_message))
        # 每完成一轮 LLM 调用计一轮；下方 todo_write 分支会重置为 0
        rounds_since_todo += 1
        # 如果没有工具调用，则返回
        if not assistant_message.tool_calls:
            # 还有后台任务在跑：不能就此退出，否则结果永远没人接收；
            # 等任务完成后回到循环顶部注入通知，让模型基于结果继续
            if has_running_tasks():
                print("[后台等待] 仍有任务运行中，等待完成...")
                wait_for_background_tasks()
                continue
            # 会话结束提取记忆
            extract_memories(pre_messages)

            # 记忆整理
            consolidate_memories()

            # 触发 Stop 钩子，判断是否强制返回
            force = trigger_hooks("Stop", messages)
            if force:
                # 说明还需要处理，还没干完
                messages.append({
                    "role": "user",
                    "content": force
                })
                # 继续 while 循环
                continue
            return

        # 遍历工具调用列表；记住索引，用户中止时需要为剩余 tool_call 补占位
        for call_index, tool_call in enumerate(assistant_message.tool_calls):
            # 本 agent 只注册了 function 类型工具，运行时必为 function 调用；
            # cast 仅做类型收窄，不产生任何运行时行为
            tool_call = cast(ChatCompletionMessageFunctionToolCall, tool_call)
            # 获取工具调用名称
            name = tool_call.function.name
            # 模型可能输出非法 JSON 参数，解析失败不能崩掉主循环，
            # 必须作为 tool 结果回传，保证 tool_call 与 tool 消息成对
            try:
                args = json.loads(tool_call.function.arguments or '{}')
            except json.JSONDecodeError as e:
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": f"错误，工具参数不是合法JSON，无法执行: {e}"
                })
                continue

            # 用户请求压缩历史，不再 配置了，直接处理
            if name == 'compact':
                messages[:] = compact_history(messages)
                break

            # 模型可能幻觉出未注册的工具名，兜底回传错误而不是抛 ValueError
            if name not in handlers.TOOL_HANDLERS:
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": f"错误，未知工具 {name}，请从已注册的工具中选择"
                })
                continue

            # 工具调用前，触发钩子，判断是否允许继续执行；
            # 用户手动拒绝时 permission_hook 抛 PermissionAborted，终止整个任务
            try:
                blocked = trigger_hooks("PreToolUse", name, args)
                print(f"PreToolUse 工具: {name}")
            except PermissionAborted as e:
                abort_pending_tool_calls(
                    messages, assistant_message.tool_calls[call_index:], str(e))
                return
            # 只要有任何一个非 none，直接跳过
            if blocked:
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": str(blocked)
                })
                continue
            # 执行工具，获取工具输出；handler 内部异常同样不能穿透主循环
            try:
                # 是否要后台运行
                if should_run_in_background(name, args):
                    # 启动后台任务，并获取后台任务id
                    bg_id = start_background_task(tool_call.id, name, args)
                    # 输出提示 假结果，给模型看的
                    output = (
                        f"后台任务 {bg_id} 已启动，请稍候..."
                        f"命令：{args.get('command', '')}"
                        f"完成后将通过task_notification通知"
                    )
                else:
                    output = execute_tool(name, args)
            except PermissionAborted as e:
                # 子 agent 内部的用户拒绝同样终止整个任务
                abort_pending_tool_calls(
                    messages, assistant_message.tool_calls[call_index:], str(e))
                return
            except Exception as e:
                output = f"错误，工具 {name} 执行失败: {type(e).__name__}: {e}"
            trigger_hooks("PostToolUse", name, args, output)

            # 如果本次调用的工具就是 todo_write，则重置轮数计数器
            if name == 'todo_write':
                rounds_since_todo = 0

            messages.append({
                "role": 'tool',
                "tool_call_id": tool_call.id,
                # 统一转字符串，handler 误返非字符串对象时，
                # 不致于在下一次 LLM 请求的 JSON 序列化处炸掉
                "content": str(output)
            })
