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

 # 告诉大模型有哪些工具，子代理使用 只有这些
BASE_TOOLS = [
    fn_tool(
        'bash',
        '执行shell命令，执行耗时操作时可以设置 run_in_background=true 参数以在后台运行',
        {
            "run_in_background": {"type": "boolean", "default": False, "description": "是否在后台运行"},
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
        'schedule_cron',
        '调度cron任务，cron为5段：分 时 日 月 周',
        {
            "cron": {"type": "string", "description": "5段cron规则"},
            "prompt": {"type": "string", "description": "触发时注入的消息"},
            "recurring": {"type": "boolean", "description": "True 循环执行，False 只执行一次"},
            "durable": {"type": "boolean", "description": "True 持久化任务到磁盘，False 任务完成即删除"}
        },
        ['cron', 'prompt']
    ),
    fn_tool(
        'list_crons',
        '列出注册的所有cron任务',
        {},
        []

    ),
    fn_tool(
        'cancel_cron',
        '按照id取消一个cron任务',
        {
            "cron_id": {"type": "string", "description": "cron任务ID"},
        },
        ['cron_id']
    )
]

# 主agent使用
TOOLS = [
    *BASE_TOOLS,
    # fn_tool(
    #     'todo_write',
    #     '创建并管理当前编码会话的任务列表',
    #     {
    #         "todos": {"type": "array", "items": {
    #             "type": "object",
    #             "properties": {
    #                 "content": {"type": "string"},
    #                 "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]}
    #             },
    #             "required": ["content", "status"]
    #         }},
    #     },
    #     ['todos']
    # ),
    fn_tool(
        'spawn_subagent',
        '启动子agent处理复杂子任务，请返回最终结论',
        {
            "description": {"type": "string", "description": "子任务描述,具体要做的事"},
        },
        ['description']
    ),
    fn_tool(
        'load_skill',
        '按名称加载技能的完整内容',
        {
            "name": {"type": "string", "description": "技能名称"},
        },
        ['name']
    ),
    fn_tool(
        'compact',
        '摘要较早的对话，以释放上下文空间',
        {
            "focus": {"type": "string", "description": "聚焦的对话内容"},
        },
        []
    ),
    # 任务视图
    fn_tool(
        'create_task',
        '创建新任务，可选 blockedBy 依赖',
        {
            "subject": {"type": "string"},
            "description": {"type": "string"},
            "blockedBy": {"type": "array", "items": {"type": "string"}, "description": "依赖的任务ID"}
        },
        ['subject']
    ),
    fn_tool(
        'list_tasks',
        '列出所有任务',
        {},
        []
    ),
    fn_tool(
        'get_task',
        '根据任务id获取任务详情',
        {
            "task_id": {"type": "string", "description": "任务ID"},
        },
        ['task_id']
    ),
    fn_tool(
        'claim_task',
        '认领pending状态的任务，设置owner并把状态改为in_progress',
        {
            "task_id": {"type": "string", "description": "任务ID"},
        },
        ['task_id']
    ),
    fn_tool(
        'complete_task',
        '完成in_progress状态的任务，并报告下游解阻任务',
        {
            "task_id": {"type": "string", "description": "任务ID"},
        },
        ['task_id']
    ),
    fn_tool(
        'delete_task',
        '删除已完成的任务',
        {
            "task_id": {"type": "string", "description": "任务ID"},
        },
        ['task_id']
    ),
]
