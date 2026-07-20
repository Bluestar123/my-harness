
def fn_tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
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
    )
]
