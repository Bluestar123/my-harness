import sys
from pathlib import Path
from hooks import trigger_user_prompt_hooks
from cron import start_cron_scheduler, start_queue_processor
import threading
# 定义互斥锁，用于线程同步
agent_lock = threading.Lock()
# 定义会话历史消息 给定时任务的
history = []

# 定义 带锁执行agentloop，可选参数为用户输入


def run_agent_turn_locked(query: str | None = None):
    if query:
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


# 将项目根目录加入 sys.path，以便导入 shared 包
# 注意：这行必须在 import shared 之前执行
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# isort: off
from agent import agent_loop  # noqa: E402
from shared import Role  # noqa: E402
# isort: on


def main():
    # 定时投点拍的任务 作用是启动定时任务调度器，负责定时周期性的向任务队列投递任务
    # 命令行启动时 启动定时任务调度器
    start_cron_scheduler()

    # 消费 处理任务队列中的实际任务，作用时不断轮训检查任务队列，一旦有带处理的任务，就调用agent发放处理
    start_queue_processor(run_agent_turn_locked, agent_lock)

    print('输入问题，回车发送，输入q 退出\n')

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

        with agent_lock:
            run_agent_turn_locked(query)


if __name__ == '__main__':
    main()
