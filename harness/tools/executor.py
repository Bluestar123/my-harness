import inspect
import json
from typing import cast
from config import DEFAULT_MAX_TOKENS, client, MODEL_ID
from tools.handlers import TOOL_HANDLERS
from prompt import SUB_SYSTEM
from hooks import trigger_hooks
from tools.schema import BASE_TOOLS
from utils import assistant_message_dict, extract_text
from typing import cast
from openai.types.chat import ChatCompletionMessageFunctionToolCall, ChatCompletionMessageParam

# 工具名称和参数


def execute_tool(name, args):
    handler = TOOL_HANDLERS.get(name)
    if callable(handler):
        # 获取处理函数的参数签名
        sig = inspect.signature(handler)
        # 输入参数中 筛选出处理函数需要的有效参数，忽略无效参数，没用的过滤掉
        valid = {k: v for k, v in args.items() if k in sig.parameters}
        return handler(**valid)
    else:
        raise ValueError(f"Tool handler for {name} is not callable")


def run_spawn_subagent(description: str) -> str:
    print(f'当前子agent启动，{description}')
    # 创建子agent，新的上下文列表
    messages: list[ChatCompletionMessageParam] = [
        {
            'role': 'user',
            'content': description
        }
    ]
    # 最多30轮消息交互
    for _ in range(30):
        response = client.chat.completions.create(
            model=MODEL_ID,
            messages=[
                {
                    'role': 'system',
                    'content': SUB_SYSTEM
                },
                *messages,
            ],
            tools=BASE_TOOLS,
            max_tokens=DEFAULT_MAX_TOKENS,
        )
        assistant = response.choices[0].message
        messages.append(assistant_message_dict(assistant))
        # 没工具
        if not assistant.tool_calls:
            break

        for tool_call in assistant.tool_calls:
            tool_call = cast(ChatCompletionMessageFunctionToolCall, tool_call)
            name = tool_call.function.name
            args = json.loads(tool_call.function.arguments or '{}')
            blocked = trigger_hooks('PreToolUse', name, args)
            # 如果hook返回了值，则表示阻止使用该工具
            if blocked:
                messages.append({
                    'role': 'tool',
                    'tool_call_id': tool_call.id,
                    'content': str(blocked)
                })
                continue

            output = execute_tool(
                name, args) if name in TOOL_HANDLERS else f'未知工具 {name}'

            trigger_hooks('PostToolUse', name, args, output)
            print(f'子agent 使用工具 {name} 输出 {str(output)[:100]}')
            messages.append({
                'role': 'tool',
                'tool_call_id': tool_call.id,
                'content': str(output)
            })
    # 从最后一条消息中提取文本为最终结果
    result = extract_text(messages[-1].get('content'))
    # 如果返回结果
    if not result:
        # 取最后一条 ai 返回的消息
        for msg in reversed(messages):
            if msg.get('role') == 'assistant':
                result = extract_text(msg.get('content'))
                if result:
                    break
    print(f'子agent 返回结果 {result}')
    return result


TOOL_HANDLERS['spawn_subagent'] = run_spawn_subagent
