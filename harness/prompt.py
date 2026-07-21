# 定义提示词 字典
PROMPT_SECTIONS = {
    "identity": (
        f"你是一个编程agent，直接行动，不要解释"
        f"所有破坏性的操作需要用户批准"
        f"开始多步骤任务前，先用 todo_write 规划步骤； 执行过程中及时更新状态"
    ),
}


def get_system_prompt() -> str:
    return PROMPT_SECTIONS["identity"]


# msg = (
#     'xxx'  # 没逗号
#     'asdfasdf'
# ) msg 是字符串类型
