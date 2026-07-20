# 定义提示词 字典
PROMPT_SECTIONS = {
    "identity": (
        f"你是一个编程agent，直接行动，不要解释"
    ),
}


def get_system_prompt() -> str:
    return PROMPT_SECTIONS["identity"]


# msg = (
#     'xxx'  # 没逗号
#     'asdfasdf'
# ) msg 是字符串类型
