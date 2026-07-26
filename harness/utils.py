# 工具函数，pydantic 模型转换为字典
from pathlib import Path
from typing import cast
from openai.types.chat import ChatCompletionMessageParam
from config import TEXT_ENCODING, WORKDIR


def assistant_message_dict(assistant_message) -> ChatCompletionMessageParam:
    # model_dump 对象转字典，排除 None
    data = assistant_message.model_dump(exclude_none=True)
    data['role'] = 'assistant'
    return cast(ChatCompletionMessageParam, data)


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


# 函数接受路径，返回Path
def save_path(p: str) -> Path:
    # 拼接 resolve 方法，得到p的绝对路径
    path = (WORKDIR / p).resolve()
    # path不在工作目录下，抛出异常
    if not path.is_relative_to(WORKDIR):
        raise ValueError(f'路径 {path} 不在工作目录 {WORKDIR} 内')
    return path


def extract_text(text: object) -> str:
    if text is None:
        return ''
    if isinstance(text, str):
        return text
    return str(text)


# 解析 skill 前言
def parse_frontmatter(text: str):
    if not text.startswith('---'):
        return {}, text
    # 用 --- 分割文本，最多分割两次，得到三块内容
    parts = text.split('---', 2)
    # 文档格式有问题
    if len(parts) < 3:
        return {}, text

    # 创建空字典，存储 frontmatter 键值对
    meta = {}
    # 遍历frontmatter，每行内容
    for line in parts[1].strip().splitlines():
        if ':' in line:
            # name:  description:
            key, value = line.split(':', 1)
            # 去掉name。description 可能存在的引号
            meta[key.strip()] = value.strip().strip('"').strip("'")

    return meta, parts[2].strip()


def message_text(msg: dict):
    # 获取消息内容，没有内容返回空字符串
    content = msg.get('content', '')
    if isinstance(content, str):
        return content
    return str(content)


# 获取 LLM 生成文本
def llm_text(response):
    # ChatCompletion 是 pydantic 对象，只能属性访问，不能下标访问
    content = response.choices[0].message.content
    return content.strip() if content else ''
