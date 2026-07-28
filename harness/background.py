import re
import threading
import time
from tools.executor import execute_tool

# 定义一组代表“慢操作”的正则模式
_SLOW_PATTERNS = [
    r"pip\s+install",        # 匹配 pip install 命令
    r"npm\s+install",        # 匹配 npm install 命令
    r"npm\s+ci",             # 匹配 npm ci 命令
    r"yarn\s+install",       # 匹配 yarn install 命令
    r"docker\s+build",       # 匹配 docker build 命令
    r"cargo\s+build",        # 匹配 cargo build 命令
    r"go\s+build",           # 匹配 go build 命令
    r"python\s+-m\s+pytest",  # 匹配 python -m pytest 命令
    r"python\s+-m\s+build",  # 匹配 python -m build 命令
    r"\bpytest\b",           # 匹配独立 pytest 命令
    r"\bmake\b",             # 匹配独立 make 命令
    r"\bdeploy\b",           # 匹配独立 deploy 命令
    r"npm\s+run\s+build",    # 匹配 npm run build 命令
    r"npm\s+run\s+test",     # 匹配 npm run test 命令
]

# 后台任务计数器，默认 0
_bg_counter = 0

# 创建线程锁,保证共享资源的操作是安全的
background_lock = threading.Lock()
# 存储所有后台任务，key 为任务 id，value 为任务对象
background_tasks = {}

# 存储所有后台任务结果，key 为任务 id，value 为任务结果
background_results = {}


def is_slow_operation(name: str, args: dict):
    if name != 'bash':
        return False
    cmd = args.get('command', '').lower()

    # 使用正则表达式匹配命令，如果匹配到，就是慢操作，需要后台运行
    return any(re.search(pattern, cmd) for pattern in _SLOW_PATTERNS)


def should_run_in_background(name: str, args: dict):
    if args.get("run_in_background", False):
        return True

    return is_slow_operation(name, args)


# 启动后台任务
def start_background_task(tool_call_id: str, name: str, args: dict):
    global _bg_counter
    _bg_counter += 1
    # 后台任务 id
    bg_id = f"bg_{_bg_counter:04d}"
    cmd = args.get('command', '')

    def worker():
        try:
            result = execute_tool(name, args)
        except Exception as e:
            print(f"Error in background task {bg_id}: {e}")
            result = f"后台执行失败：{type(e).__name__} {e}"

        # 对共享资源加锁，修改任务状态和记录任务执行结果
        with background_lock:
            # 执行完后，修改任务状态和记录任务执行结果
            background_results[bg_id] = result
            background_tasks[bg_id]["status"] = 'completed'

# with background_lock 是上下文管理器，自动获取和释放锁
# 等同于 background_lock.acquire() 和 background_lock.release()
# 如果没等到锁就一直等着

    # 定义任务对象，加锁
    # 保证同一时刻只有一个线程可以修改 background_tasks
    with background_lock:
        background_tasks[bg_id] = {
            "tool_call_id": tool_call_id,
            "command": cmd,
            "status": 'running',
        }

    # 后台创建并启动线程，前面创建，start是开启
    # daemon 主程序退出，线程会自动退出
    threading.Thread(
        target=worker,
        daemon=True).start()

    print(f"后台任务 {bg_id} 已启动，cmd：{cmd} 请稍候...")
    return bg_id


# 是否还有运行中的后台任务
def has_running_tasks():
    with background_lock:
        return any(task["status"] == 'running' for task in background_tasks.values())


# 轮询等待后台任务完成；bash 命令自带 120s 超时兜底，这里留一点余量防止无限等待
def wait_for_background_tasks(timeout: float = 180.0, poll_interval: float = 1.0):
    deadline = time.time() + timeout
    while has_running_tasks() and time.time() < deadline:
        time.sleep(poll_interval)


# 收集后台任务执行结果
def collect_background_results():
    # 加锁，获取完成的后台任务列表
    with background_lock:
        ready_ids = [
            bg_id
            for bg_id, task in background_tasks.items()
            if task["status"] == 'completed'
        ]
    notifications = []
    for bg_id in ready_ids:
        with background_lock:
            # 取出值 同时删除，避免下一轮重复通知
            task = background_tasks.pop(bg_id)
            output = background_results.pop(bg_id, '')

        summary = output[:200] if len(output) > 200 else output
        notifications.append(
            f"<task_notification>\n"
            f"  <task_id>{bg_id}</task_id>\n"
            f"  <status>completed</status>\n"
            f"  <summary>{summary}</summary>\n"
            f"  <command>{task['command']}</command>\n"
            f"</task_notification>"
        )
    return notifications
