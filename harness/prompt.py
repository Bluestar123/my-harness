from config import WORKDIR

# 定义提示词 字典
PROMPT_SECTIONS = {
    "identity": (
        f"你是一个编程agent，直接行动，不要解释"
        f"所有破坏性的操作需要用户批准"
        f"开始多步骤任务前，先用 todo_write 规划步骤； 执行过程中及时更新状态"
        f"遇到复杂问题时，使用 spawn_subagent 启动子agent处理复杂子任务，返回最终结论"
    ),
}


def get_system_prompt() -> str:
    return PROMPT_SECTIONS["identity"]


# 定义子系统提示词
SUB_SYSTEM = (
    f"你是一个位于{WORKDIR}目录下的编程agent，直接行动，不要解释"
    f"完成分配给你的任务后，返回简介摘要，不要继续委派子Agent"
)

# msg = (
#     'xxx'  # 没逗号
#     'asdfasdf'
# ) msg 是字符串类型
