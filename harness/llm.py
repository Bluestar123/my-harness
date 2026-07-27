from openai.types.chat import ChatCompletionMessageParam

from config import FALLBACK_MODEL_ID, MAX_CONSECUTIVE_529, MAX_RETRIES, MODEL_ID, client, BASE_DELAY_MS
from tools.schema import TOOLS
from openai import APIStatusError, RateLimitError
import random
import json
import time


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


# 恢复状态
class RecoveryState:
    def __init__(self):
        # 是否尝试过升级或者变大 max_tokens
        self.has_escalated = False

        # 当前使用模型
        self.current_model = MODEL_ID

        # 529 失败次数
        self.consecutive_529 = 0

        # 是否尝试过压缩
        self.has_attempted_reactive_compact = False

        # 恢复尝试次数
        self.recovery_count = 0


# 1s 1次，超过报错
def is_rate_limit_error(e: Exception):
    if isinstance(e, RateLimitError):
        return True
    # 错误消息
    msg = str(e).lower()
    # 类的名称
    name = type(e).__name__.lower()
    # 如果类名包括ratelimit 或者错误中有 429；529 是过载错误，不能算在这里，
    # 否则 with_retry 会先命中本分支，导致切换备用模型的逻辑永远执行不到
    return 'ratelimit' in name or '429' in msg


def is_overloaded_error(e: Exception):
    if isinstance(e, APIStatusError) and e.status_code == 529:
        return True
    # 错误消息
    msg = str(e).lower()
    # 类的名称
    name = type(e).__name__.lower()
    # 如果类名包括overloaded或者错误中有 529
    return 'overloaded' in name or '529' in msg


# 计算重试延迟时间
def retry_delay(attempt: int, retry_after=None):
    # 如果指定时间了，按传入的时间处理
    if retry_after:
        try:
            return float(retry_after)
        except ValueError:
            pass

    # 指数退避
    base = min(BASE_DELAY_MS * 2 ** attempt, 32000)/1000
    # 随机增加 0 到 25% 的随机抖动，避免同时大量访问
    return base + random.uniform(0, base * 0.25)


# 为一个函数增加重试机制, 如果 请求 429，重试，或者尝试升级模型
def with_retry(fn, state: RecoveryState):
    # 记录最后一次的原始异常，重试耗尽时原样抛出，保留错误信息供上层分类
    last_error: Exception | None = None
    # 尝试次数
    for attempt in range(MAX_RETRIES):
        try:
            result = fn()
            return result
        except Exception as e:
            # 错误分类处理
            last_error = e

            # 服务端 529 过载：先于 429 判断，计数达阈值后切换备用模型再重试
            if is_overloaded_error(e):
                # 增加 529 失败次数
                state.consecutive_529 += 1
                if state.consecutive_529 >= MAX_CONSECUTIVE_529:
                    # 超过529失败次数阈值，切换到备用模型
                    if FALLBACK_MODEL_ID:
                        state.current_model = FALLBACK_MODEL_ID
                        state.consecutive_529 = 0
                        print(f'切换了备用模型{FALLBACK_MODEL_ID}')

                    else:
                        state.consecutive_529 = 0
                        print('没有配置备用模型，继续退避重试')
                time.sleep(retry_delay(attempt))
                continue

            # 429 请求过多服务器暂时不可用
            if is_rate_limit_error(e):
                # 等待 delay 秒后重试
                time.sleep(retry_delay(attempt))
                continue

            # 其他错误（prompt 过长、参数错误等）重试无法恢复，
            # 必须原样抛给上层，否则 is_prompt_too_long_error 永远判不到
            raise

    # 重试耗尽，抛出最后一次的原始异常而不是新 RuntimeError，避免吞掉错误类型
    if last_error is not None:
        raise last_error
    raise RuntimeError(f'达到最大重试次数 {MAX_RETRIES}，放弃')
