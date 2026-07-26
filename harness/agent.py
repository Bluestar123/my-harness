import json
from typing import cast
from openai.types.chat import ChatCompletionMessageFunctionToolCall
from config import MODEL_ID, DEFAULT_MAX_TOKENS, client, CONTEXT_LIMIT
from llm import call_llm
from prompt import get_system_prompt
from utils import assistant_message_dict, message_text
from tools.executor import execute_tool
from tools import handlers
from hooks import trigger_hooks
from history import (tool_result_budget,
                     snip_compact, compact_history,
                     micro_compact, estimate_size,
                     repair_messages_chain, is_prompt_too_long_error, reactive_compact)


from memory import load_memories, extract_memories


# 定义变量，用于记录上次 todo_write 的轮数，超过 3 次就提醒更新
rounds_since_todo = 0


def agent_loop(messages: list):
    global rounds_since_todo
    # 最大token数量设置默认值
    max_tokens = DEFAULT_MAX_TOKENS
    model = MODEL_ID
    while True:
        # Get system prompt
        system = get_system_prompt()

        # 加载有关历史消息的记忆内容
        memories_content = load_memories(messages)
        # 如果记忆系统有值
        if memories_content:
            # 将记忆内容添加到系统提示中
            system += '\n\n' + memories_content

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

        # 仅在还存在未完成的 todo 时才提醒；没有列表或已全部完成时无需提醒
        has_pending_todo = any(
            todo.get('status') != 'completed' for todo in handlers.CURRENT_TODOS
        )
        if rounds_since_todo >= 3 and messages and has_pending_todo:
            messages.append({
                "role": "user",
                "content": "<reminder>请及时更新你的 todo 列表</reminder>"
            })
            rounds_since_todo = 0
            print(f'已添加提醒，请及时更新 todo 列表')

        # 上面压缩完了，可能还是有错误
        try:
            # 调用大模型 获取回复
            response = call_llm(system, messages, max_tokens, model)
        except Exception as e:
            # 如果报错是 提示词过长
            if is_prompt_too_long_error(e):
                messages[:] = reactive_compact(messages)
                continue
            raise e

        choice = response.choices[0]
        assistant_message = choice.message
        # 将助手的回复添加到消息列表中
        messages.append(assistant_message_dict(assistant_message))
        rounds_since_todo += 1
        # 如果没有工具调用，则返回
        if not assistant_message.tool_calls:
            # 会话结束提取记忆
            extract_memories(pre_messages)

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

        # 遍历工具调用列表
        for tool_call in assistant_message.tool_calls:
            # 本 agent 只注册了 function 类型工具，运行时必为 function 调用；
            # cast 仅做类型收窄，不产生任何运行时行为
            tool_call = cast(ChatCompletionMessageFunctionToolCall, tool_call)
            # 获取工具调用名称
            name = tool_call.function.name
            args = json.loads(tool_call.function.arguments or '{}')

            # 用户请求压缩历史，不再 配置了，直接处理
            if name == 'compact':
                messages[:] = compact_history(messages)
                break

            # 工具调用前，触发钩子，判断是否允许继续执行
            blocked = trigger_hooks("PreToolUse", name, args)
            # 只要有任何一个非 none，直接跳过
            if blocked:
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": str(blocked)
                })
                continue
            # 执行工具，获取工具输出
            output = execute_tool(name, args)
            trigger_hooks("PostToolUse", name, args, output)

            # 如果本次调用的工具就是 todo_write，则重置轮数计数器
            if name == 'todo_write':
                rounds_since_todo = 0

            messages.append({
                "role": 'tool',
                "tool_call_id": tool_call.id,
                "content": output
            })
