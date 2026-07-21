from openai.types.chat import ChatCompletionToolParam


def fn_tool(name: str, description: str, properties: dict, required: list[str]) -> ChatCompletionToolParam:
    return {
        "type": "function",  # 工具类型是 函数
        "function": {  # 函数具体内容
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required
            }
        }
    }

 # 告诉大模型有哪些工具
TOOLS = [
    fn_tool(
        'bash',
        '执行shell命令',
        {
            "command": {"type": "string", "description": "要执行的shell命令"}
        },
        ['command']
    ),
    fn_tool(
        'read_file',
        '读取文件内容',
        {
            "file_path": {"type": "string", "description": "要读取的文件路径"},
            "limit": {"type": "integer", "description": "文件内容限制"}
        },
        ['file_path']
    ),
    fn_tool(
        'write_file',
        '写入文件内容',
        {
            "file_path": {"type": "string", "description": "要写入的文件路径"},
            "content": {"type": "string", "description": "要写入的文件内容"}
        },
        ['file_path', 'content']
    ),
    fn_tool(
        'edit_file',
        '在文件中精确替换一段文本，仅替换一次',
        {
            "file_path": {"type": "string", "description": "要编辑的文件路径"},
            "old": {"type": "string", "description": "要替换的文本"},
            "new": {"type": "string", "description": "替换后的文本"}
        },
        ['file_path', 'old', 'new']
    ),
    fn_tool(
        'glob',
        '使用glob模式匹配文件',
        {
            "pattern": {"type": "string", "description": "glob规则"},
        },
        ['pattern']
    ),
    fn_tool(
        'todo_write',
        '创建并管理当前编码会话的任务列表',
        {
            "todos": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "content": {"type": "string"},
                    "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]}
                },
                "required": ["content", "status"]
            }},
        },
        ['todos']
    ),
]
