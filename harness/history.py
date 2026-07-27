from config import (
    DEFAULT_MAX_TOKENS, MAX_BYTES, KEEP_RECENT, MAX_MESSAGES_LENGTH,
    PERSIST_THRESHOLD, TEXT_ENCODING,
    TOOL_RESULT_DIR, TRANSCRIPTS_DIR,
    client, MODEL_ID
)
import time
import json


def persist_large_output(tool_id, output):
    if len(output) < PERSIST_THRESHOLD:
        return output

    # 创建工具结果目录，如果不存在则创建，父目录不存在 递归创建
    TOOL_RESULT_DIR.mkdir(parents=True, exist_ok=True)
    # 用tool_id 创建文件路径，存储原始内容
    path = TOOL_RESULT_DIR / f"{tool_id}.txt"
    if not path.exists():
        path.write_text(output, encoding=TEXT_ENCODING)

    # 返回一个提示信息，包含文件路径和内容预览,预览内容进行裁剪
    return f"<persisted_output>\n完整输出路径：{path} \n 预览：{output[:PERSIST_THRESHOLD]}...\n</persisted_output>"


# 定义函数，用于管理某些类型消息的总内容体积 限制
def tool_result_budget(messages, max_bytes: int = MAX_BYTES):
    # 找到所有 tool 调用结果，记住索引位置；tool 消息的标识是 role 字段
    indices = [index for index, message in enumerate(
        messages) if message.get('role') == 'tool']

    # 如果没有 tool 调用结果，则返回原始消息列表
    if not indices:
        return messages

    total = sum(len(str(messages[index].get('content', '')))
                for index in indices)

    # 总字节数位超过最大限制，直接返回原来的消息列表
    if total < max_bytes:
        return messages

    # 按内容长度排序，从长到短
    ranked = sorted(indices, key=lambda index: len(
        str(messages[index].get('content', ''))), reverse=True)

    for i in ranked:
        # 如果总数小于等于最大限制，则停止处理
        if total <= max_bytes:
            break
        msg = messages[i]
        content = str(msg.get('content', ''))
        # 如果内容长度小于等于阈值，则跳过 不用处理
        if len(content) <= PERSIST_THRESHOLD:
            continue
        # 获取工具调用 id
        tool_id = msg.get('tool_call_id', 'unknown')
        # 将大内容输出持久化存储到硬盘上，替换为间断的信息， 覆盖现在值
        msg['content'] = persist_large_output(tool_id, content)

        # 重新计算总数，是否还要处理， 如果 total <= max_bytes 退出
        total = sum(len(str(messages[index].get('content', '')))
                    for index in indices)
    return messages


# 修复消息链，确保消息链的完整性和一致性， assistant 和 tool_call 都可以收到tool的相应，同时一处孤立的tool消息
# 最终保证 tool_call 和 tool 一一对应

# <div>xx => <div>xx</div> 有前面的补充后面的
# xx</div> => xx  只有后面的，没前面的，直接删除
def repair_messages_chain(messages: list):
    if not messages:
        return messages
    # 修复后的消息列表
    repaired_messages = []
    # 等待 tool 相应的 tool_call_id 集合
    pending_call_ids = set()

    # 将当前正在等待的tool call id 用 reason 伪造tool消息并清空 pending_call_ids 集合
    def flush_pending(reason: str):
        nonlocal pending_call_ids
        for tool_call_id in pending_call_ids:
            repaired_messages.append({
                'role': 'tool',
                'tool_call_id': tool_call_id,
                'content': reason  # 伪造，tool消息
            })

    for message in messages:
        # 获取消息角色, 只关注 role 字段
        role = message.get('role')
        if role == 'assistant':  # 获取要处理的所有 tool call, 不确认是否删除了
            # 必须为之前等待的tool_call_id 补全消息相应
            flush_pending('[工具响应缺失，已自动补全]')
            repaired_messages.append(message)
            # 获取本次ai消息里的工具调用
            tool_calls = message.get('tool_calls', [])
            # 提取本次assistant 消息关联的所有的tool id，本轮 assistant 对应的所有 tool id
            pending_call_ids = {
                tool_call['id'] for tool_call in tool_calls if isinstance(tool_call, dict) and tool_call.get('id')
            }
            continue
        elif role == 'tool':
            tool_call_id = message.get('tool_call_id')
            # 如果 tool_call_id 有效 并且在待补全的id集合中
            # 如果没有assistant, 只有tool，不会走 append，就直接舍弃了， 没append 就是删除
            if tool_call_id and tool_call_id in pending_call_ids:  # 发现messages里有tool执行，就不用处理这项了
                # 添加到修复后的消息列表
                repaired_messages.append(message)
                # 此 id 已经完成，不需要等待配对了，可以移除 pending 了
                # 表示 已经成对了，不用在修复了，直接删了就行
                pending_call_ids.discard(tool_call_id)
            continue
        else:
            flush_pending('[工具响应缺失，已自动补全]')
            # 其他角色的消息，直接添加到修复后的消息列表
            repaired_messages.append(message)
    flush_pending('[工具响应缺失，已自动补全]')
    return repaired_messages


def snip_compact(messages: list, max_messages: int = MAX_MESSAGES_LENGTH):
    # 没超过最大限制直接返回
    if len(messages) <= max_messages:
        return messages

    # 保留头3尾47
    keep_head, keep_tail = 3, max_messages - 3
    # 计算需要裁剪的数量
    snipped = len(messages) - keep_head - keep_tail

    # 裁剪后的消息列表拼接
    compacted = messages[:keep_head] + [
        {
            "role": "user",
            "content": f"[已裁减{snipped}条消息]"
        }
    ] + messages[-keep_tail:]

    # 修复消息链，直接裁剪，会少信息，对不上
    return repair_messages_chain(compacted)


# role tool 表示工具执行
def collect_tool_messages(messages: list):
    return [(i, message) for i, message in enumerate(messages) if message.get('role') == 'tool']


def micro_compact(messages: list):
    # 收集所有tool类型消息和索引，都是工具执行
    tool_msgs = collect_tool_messages(messages)
    if len(tool_msgs) <= KEEP_RECENT:
        return messages

    # 排除最近的3的工具结果，遍历其他
    for i, message in tool_msgs[:-KEEP_RECENT]:
        content = str(message.get('content', ''))
        # 如果内容长度大于120，缩减
        if len(content) > 120:
            message['content'] = '[较早的工具结果被压缩了，需要时重新执行]'
    return messages


def estimate_size(messages: list):
    return len(str(messages))


def write_transcript(messages: list):
    # 没有的话创建目录
    TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    # 拼接文件
    path = TRANSCRIPTS_DIR / f"transcript_{int(time.time())}.jsonl"
    with open(path, 'w', encoding=TEXT_ENCODING) as f:
        for message in messages:
            f.write(json.dumps(message, default=str, ensure_ascii=False) + '\n')
    return path


def summarize_history(messages: list):
    # 消息列表转json，裁剪 8w 字符
    conversation = json.dumps(messages, default=str,
                              ensure_ascii=False)[:80000]

    prompt = (
        '总结以下agent对话，以便继续工作'
        '保留1.当前目标 2.关键发现、决策 3.读和改过的文件 4.剩余工作 5. 用户约束 \n简洁但具体。\n\n'
        + conversation
    )

    response = client.chat.completions.create(
        model=MODEL_ID,
        messages=[{'role': 'user', 'content': prompt}],
        max_tokens=DEFAULT_MAX_TOKENS,
    )

    return response.choices[0].message.content or '空摘要'


def compact_history(messages: list):
    # 原始内容写到硬盘
    transcript_path = write_transcript(messages)
    print(f'原始内容以保存： {transcript_path}')
    # 压缩历史消息
    summary = summarize_history(messages)
    # 返回压缩后的消息，属于用户操作
    return [{
        'role': 'user',
        'content': f"[已压缩]\n\n{summary}"
    }]


def is_prompt_too_long_error(e):
    msg = str(e).lower()
    return (('prompt' in msg and 'long' in msg)
            or ('prompt_is_too_long' in msg)
            or ('context_length_exceeded' in msg)
            or 'context_length' in msg
            or 'maximum content' in msg
            )


def reactive_compact(messages: list):
    # 写到硬盘
    write_transcript(messages)
    summary = summarize_history(messages)

    # 工具链 修复处理
    return repair_messages_chain(
        [
            {
                'role': 'user',
                'content': f"[响应式压缩]\n\n{summary}"
            },
            *messages[-5:]  # 保留最新的五条消息
        ]
    )
