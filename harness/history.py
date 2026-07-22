from config import MAX_BYTES, PERSIST_THRESHOLD, TEXT_ENCODING, TOOL_RESULT_DIR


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
    # 找到所有 tool 调用结果，记住索引位置
    indices = [index for index, message in enumerate(
        messages) if message.get('name') == 'tool']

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
