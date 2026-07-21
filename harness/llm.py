from openai.types.chat import ChatCompletionMessageParam

from config import client
from tools.schema import TOOLS


def call_llm(system: str, messages: list[ChatCompletionMessageParam], max_tokens: int, model: str):
    return client.chat.completions.create(
        model=model,
        # 系统提示词 和详细列表组合
        messages=[
            {"role": "system", "content": system},
            *messages
        ],
        tools=TOOLS,
        max_tokens=max_tokens,
    )
