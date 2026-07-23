from config import WORKDIR
from skills import SKILL_REGISTRY
# 定义提示词 字典
PROMPT_SECTIONS = {
    "identity": (
        f"你是一个编程agent，直接行动，不要解释"
        f"所有破坏性的操作需要用户批准"
        f"开始多步骤任务前，先用 todo_write 规划步骤； 执行过程中及时更新状态"
        f"遇到复杂问题时，使用 spawn_subagent 启动子agent处理复杂子任务，返回最终结论"
        f'上下文过长时，可以使用 compact 工具'
    ),
    "workspace": f'工作目录 {WORKDIR}',
    "skill": "需要完整skill技术说明时，使用 load_skill加载相关的文档"
}


# skills 技能描述
def assemble_system_prompt(skills: str) -> str:
    sections = [
        PROMPT_SECTIONS["identity"],
        PROMPT_SECTIONS["workspace"],
    ]

    if skills:
        sections.append(f"可用skill技能：\n{skills}")
        sections.append(PROMPT_SECTIONS["skill"])

    return "\n\n".join(sections)


def skills_text() -> str:
    if not SKILL_REGISTRY:
        return ""
    return "\n".join([f"- **{skill['name']}**: {skill['description']} {skill['when_to_use']}" for skill in SKILL_REGISTRY.values()])


def get_system_prompt() -> str:
    return assemble_system_prompt(skills_text())  # PROMPT_SECTIONS["identity"]


# 定义子系统提示词
SUB_SYSTEM = (
    f"你是一个位于{WORKDIR}目录下的编程agent，直接行动，不要解释"
    f"完成分配给你的任务后，返回简介摘要，不要继续委派子Agent"
)

# msg = (
#     'xxx'  # 没逗号
#     'asdfasdf'
# ) msg 是字符串类型
