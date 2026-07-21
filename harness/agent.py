import json
from typing import cast
from openai.types.chat import ChatCompletionMessageFunctionToolCall
from config import MODEL_ID, DEFAULT_MAX_TOKENS, client
from llm import call_llm
from prompt import get_system_prompt
from utils import assistant_message_dict
from tools.executor import execute_tool
from hooks import trigger_hooks


def agent_loop(messages: list):
    # 最大token数量设置默认值
    max_tokens = DEFAULT_MAX_TOKENS
    model = MODEL_ID
    while True:
        # Get system prompt
        system = get_system_prompt()
        # 调用大模型 获取回复
        response = call_llm(system, messages, max_tokens, model)
        choice = response.choices[0]
        assistant_message = choice.message
        # 将助手的回复添加到消息列表中
        messages.append(assistant_message_dict(assistant_message))
        # 如果没有工具调用，则返回
        if not assistant_message.tool_calls:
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

        # 标记是否被用户拒绝而中止
        # aborted = False
        # 遍历工具调用列表
        for tool_call in assistant_message.tool_calls:
            # 本 agent 只注册了 function 类型工具，运行时必为 function 调用；
            # cast 仅做类型收窄，不产生任何运行时行为
            tool_call = cast(ChatCompletionMessageFunctionToolCall, tool_call)
            # 获取工具调用名称
            name = tool_call.function.name
            args = json.loads(tool_call.function.arguments or '{}')

            # 已中止：为剩余工具调用补一个占位结果，保证消息完整
            # if aborted:
            #     messages.append({
            #         "role": "tool",
            #         "tool_call_id": tool_call.id,
            #         "content": "用户已取消操作，未执行"
            #     })
            #     continue

            # 对工具调用权限检查
            # reason, abort = check_permission(name, args)
            # # 如果没通过权限检查，则返回 问题原因
            # if reason is not None:
            #     messages.append({
            #         "role": "tool",
            #         "tool_call_id": tool_call.id,
            #         "content": reason
            #     })
            #     # 用户手动拒绝：中止整个任务，不再回传模型继续尝试
            #     if abort:
            #         print(reason)
            #         aborted = True
            #     # 本地调用失败，继续调用下一个
            #     continue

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
            messages.append({
                "role": 'tool',
                "tool_call_id": tool_call.id,
                "content": output
            })

        # 用户拒绝，终止整个 agent 循环，返回输入提示符
        # if aborted:
        #     return
