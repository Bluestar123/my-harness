import json
from config import MODEL_ID, DEFAULT_MAX_TOKENS, client
from llm import call_llm
from prompt import get_system_prompt
from utils import assistant_message_dict
from tools.executor import execute_tool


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
            return

        # 遍历工具调用列表
        for tool_call in assistant_message.tool_calls:
            # 获取工具调用名称
            name = tool_call.function.name
            args = json.loads(tool_call.function.arguments or '{}')
            print(f"Tool call: {name}, Args: {args}")
            # 执行工具，获取工具输出
            output = execute_tool(name, args)
            messages.append({
                "role": 'tool',
                "tool_call_id": tool_call.id,
                "content": output
            })
