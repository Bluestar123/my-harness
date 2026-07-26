from pathlib import Path
import json
import re
import time

from config import MEMORY_DIR, MEMORY_INDEX, MODEL_ID, TEXT_ENCODING, client
from utils import message_text, parse_frontmatter, llm_text

# 找到与对话相关的记忆文件


def select_relevant_memories(messages: list, max_items: int = 5):
    # 1. 获取所有记忆文件
    files = list_memory_files()
    if not files:
        return []
    # 最近用户消息内容列表
    recent_texts = []
    for msg in reversed(messages):
        if msg.get("role", "") == "user":
            text = message_text(msg).strip()
            if text:
                recent_texts.append(text)
            if len(recent_texts) >= 3:
                break
    # 消息正序调整
    recent = ' '.join(reversed(recent_texts))[:2000]
    if not recent.strip():
        return []

    catelog = '\n'.join(
        f"{i}: {f['name']} - {f['description']}"
        for i, f in enumerate(files)
    )
    prompt = (
        f"根据最近对话和下发记忆的目录，选出明显相关的记忆索引"
        "仅返回json整数数组，例如[0,3]，若无相关则返回[]\n\n"
        f"近期对话：{recent}\n"
        f"记忆目录：\n{catelog}\n"
    )
    try:
        response = client.chat.completions.create(
            model=MODEL_ID,

            messages=[
                {"role": "user", "content": prompt}
            ],
        )
        text = llm_text(response)
        match = re.search(r'\[.*\]', text, re.DOTALL)
        if not match:
            return []
        # 解析 content
        indices = json.loads(match.group())  # [{"name": "xx"}]
        selected = []  # 每一项是一个文件对象

        # 遍历相关的索引列表
        for index in indices:
            if isinstance(index, int) and 0 <= index < len(files):
                selected.append(files[index]['filename'])

            if len(selected) >= max_items:
                break
        return selected
    except Exception as e:
        print(f"Error: {e}")
        return []


# 加载与对话相关的记忆，拼成字符串返回
def load_memories(messages: list):
    # 选出对话相关记忆文件
    selected_files = select_relevant_memories(messages)
    if not selected_files:
        return ""
    parts = ["<relevant_memories>"]
    for filename in selected_files:
        content = read_memory_file(filename)
        if content:
            parts.append(content)

    parts.append("</relevant_memories>")
    return '\n'.join(parts)


def read_memory_file(filename: str):
    filepath = MEMORY_DIR / filename
    if not filepath.exists():
        return None
    return filepath.read_text(encoding=TEXT_ENCODING, errors='replace')


# 列出所有记忆文件，返回记忆文件的元数据列表
def list_memory_files():
    result = []
    # 遍历记忆文件目录下所有 md 文件，按名称排序，排序为了保证顺序不变，kv缓存
    for file in sorted(MEMORY_DIR.glob("*.md")):
        if file.name == 'MEMORY.md':
            continue
        raw = file.read_text(encoding=TEXT_ENCODING, errors='replace')
        meta, body = parse_frontmatter(raw)
        result.append({
            'filename': file.name,
            'name': meta.get('name', file.stem),  # 去掉后缀的文件名
            'description': meta.get('description', ''),
            'type': meta.get('type', 'user'),
            'body': body
        })
    return result


def rebuild_index():
    lines = []
    for f in sorted(MEMORY_DIR.glob("*.md")):
        if f.name == 'MEMORY.md':
            continue

        raw = f.read_text(encoding=TEXT_ENCODING, errors='replace')
        meta, body = parse_frontmatter(raw)
        name = meta.get('name', f.stem)
        description = meta.get('description', body.split('\n')[0][:80])
        lines.append(f"- [{name}]({f.name}) - {description}")
    # 重新写入索引文件
    MEMORY_INDEX.write_text(
        '\n'.join(lines)+'\n' if lines else '', encoding=TEXT_ENCODING)


def write_memory_file(name: str, mem_type: str, description: str, body: str):
    # 文件名
    slug = name.lower().replace(' ', '-').replace('/', '-')
    # 完整文件路径，路径一定有，config 已经创建了
    filepath = MEMORY_DIR / f"{slug}.md"
    # 按照 frontmatter 格式写入
    filepath.write_text(
        f"---\nname: {name}\ntype: {mem_type}\ndescription: {description}\n---\n{body}"
    )
    # 重建索引
    rebuild_index()
    return filepath


# 从最近对话中 提取与对话相关的记忆，存入.memory
def extract_memories(messages: list):
    # 保留对话片段
    dialogue_parts = []
    # 只处理最近10条消息
    for msg in messages[-10:]:
        role = msg.get("role", '?')
        text = message_text(msg).strip()
        # 如果有内容放到列表中
        if text:
            dialogue_parts.append(f"{role}: {text}")

    dialogue = "\n".join(dialogue_parts)
    if not dialogue.strip():
        return

    # 获取已经存在的记忆列表
    existing = list_memory_files()
    # 构建存在的记忆描述, 最近10条信息 （是否应该只获取 user 的？）
    existing_desc = (
        '\n'.join(
            [f"- {item['name']}:{item['description']}" for item in existing])
        if existing else '(无)'
    )

    # kebab-case: user-text 小写连字符
    prompt = (
        '从对话中提取用户的偏好，约束或项目事实'
        '返回json数组，每项{name, type, description, body}\n'
        '- name：短标识符kebab-case \n'
        '- type：记忆类型，可选值：user|reference|project|feedback\n'
        '- description：行摘要，供索引检索\n'
        '- body：记忆文件内容\n'
        '若无新内容或已被现有的记忆覆盖，则返回空数组\n'
        '现有记忆：\n'
        f'{existing_desc}\n 对话内容：{dialogue}'
    )

    try:
        response = client.chat.completions.create(
            model=MODEL_ID,

            messages=[
                {"role": "user", "content": prompt}
            ],
        )
        text = llm_text(response)
        match = re.search(r'\[.*\]', text, re.DOTALL)
        if not match:
            return
        # 解析 content
        items = json.loads(match.group())  # [{"name": "xx"}]
        if not items:
            return
        count = 0
        for mem in items:
            name = mem.get('name', f'memory_{int(time.time())}')
            mem_type = mem.get('type', 'user')
            description = mem.get('description', '')
            body = mem.get('body', '')

            if description and body:
                write_memory_file(name, mem_type, description, body)
                count += 1
        if count:
            print(f"提取了 {count} 条记忆")

    except Exception as e:
        print(f"Error: {e}")
        return
