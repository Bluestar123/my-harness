# 工具函数，pydantic 模型转换为字典
def assistant_message_dict(assistant_message):
    # model_dump 对象转字典，排除 None
    data = assistant_message.model_dump(exclude_none=True)
    data['role'] = 'assistant'
    return data


# 参数data（字节类型 二进制）， 返回一个字符串
def decode_subprocess_output(data: bytes | None) -> str:
    if data is None:
        return ''
    for encoding in ('utf-8', 'gbk', 'cp936'):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    # 如果以上方法都失败了，使用 utf-8 编码，忽略错误
    return data.decode('utf-8', errors='replace')
