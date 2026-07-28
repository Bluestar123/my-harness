import sys
from pathlib import Path
from hooks import trigger_user_prompt_hooks

# 将项目根目录加入 sys.path，以便导入 shared 包
# 注意：这行必须在 import shared 之前执行
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# isort: off
from agent import agent_loop  # noqa: E402
from shared import Role  # noqa: E402
# isort: on


def main():
    print('输入问题，回车发送，输入q 退出\n')

    # 初始化历史消息列表
    history = []
    # 递归变成 while true
    while True:
        try:
            # 获取用户输入
            query = input('\x1b[36m>> \x1b[0m')

        # ctrl + d 或 ctrl + c 报错 退出
        except (EOFError, KeyboardInterrupt):
            # 异常时退出
            break

        # 输入 q 退出
        if query.strip().lower() in ('q', 'quit'):
            break
        # 触发 user prompt submit 钩子，返回处理后的用户输入
        # 丰富用户输入
        query = trigger_user_prompt_hooks(query)

        history.append({
            'role': Role.user,
            'content': query
        })
        # 调用代理循环，处理历史消息
        agent_loop(history)

        # 获取最后一条消息
        final = history[-1]
        # 如果最后一条消息是助手的回复，并且有值，打印给用户，
        # 否则最终回答会被静默丢弃
        if final.get('role') == Role.assistant and final.get('content'):
            print(final['content'])


if __name__ == '__main__':
    main()
