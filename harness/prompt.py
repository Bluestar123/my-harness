from config import MEMORY_INDEX, TEXT_ENCODING, WORKDIR
from skills import SKILL_REGISTRY
# 定义提示词 字典
PROMPT_SECTIONS = {
    "identity": (
        f"你是一个编程agent，直接行动，不要解释"
        f"所有破坏性的操作需要用户批准"
        # f"开始多步骤任务前，先用 todo_write 规划步骤； 执行过程中及时更新状态"
        f"遇到复杂问题时，使用 spawn_subagent 启动子agent处理复杂子任务，返回最终结论"
        f'上下文过长时，可以使用 compact 工具'
        f'bash 支持 run_in_background参数以在后台运行耗时命令'
        f'定时任务可以使用 schedule_cron/list_crons/cancel_cron'
    ),
    "workspace": f'工作目录 {WORKDIR}',
    "skill": "需要完整skill技术说明时，使用 load_skill加载相关的文档",
    "memory": "下方会注入相关记忆正文，请遵循记忆中的用户偏好。用户说记住或表达明确偏好时，应该提取为记忆"
}


last_prompt = None  # 最近的系统提示词
last_memory_mtime = None  # 记录记忆索引文件最近的修改时间


# skills 技能描述
def assemble_system_prompt(skills: str, memories: str) -> str:
    sections = [
        PROMPT_SECTIONS["identity"],
        PROMPT_SECTIONS["workspace"],
    ]

    if skills:
        sections.append(f"可用skill技能：\n{skills}")
        sections.append(PROMPT_SECTIONS["skill"])

    if memories:
        sections.append(f"可用记忆：\n{memories}")
        sections.append(PROMPT_SECTIONS["memory"])

    return "\n\n".join(sections)


def skills_text() -> str:
    if not SKILL_REGISTRY:
        return ""
    return "\n".join([f"- **{skill['name']}**: {skill['description']} {skill['when_to_use']}" for skill in SKILL_REGISTRY.values()])


def memory_index_text() -> str:
    if not MEMORY_INDEX.exists():
        return ""
    return MEMORY_INDEX.read_text(encoding=TEXT_ENCODING)


def get_system_prompt() -> str:
    global last_prompt, last_memory_mtime
    # 获取文件最后修改时间，秒级时间戳
    mtime = MEMORY_INDEX.stat().st_mtime if MEMORY_INDEX.exists() else 0
    # 如果缓存的系统提示词存在，且记忆索引文件的修改时间未变化，则返回缓存的系统提示词
    if last_prompt is not None and mtime == last_memory_mtime:
        print("Using cached system prompt")
        return last_prompt
    last_prompt = assemble_system_prompt(skills_text(), memory_index_text())
    last_memory_mtime = mtime
    return last_prompt


# 定义子系统提示词
SUB_SYSTEM = (
    f"你是一个位于{WORKDIR}目录下的编程agent，直接行动，不要解释"
    f"完成分配给你的任务后，返回简介摘要，不要继续委派子Agent"
)

# msg = (
#     'xxx'  # 没逗号
#     'asdfasdf'
# ) msg 是字符串类型
