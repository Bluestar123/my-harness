import cron
from tasks import create_task, list_tasks, get_task, claim_task, complete_task, delete_task
import os
import subprocess

# 统一用扁平导入，避免 harness.utils 与 utils 被加载为两份独立模块
from utils import decode_subprocess_output, save_path
from config import TEXT_ENCODING, WORKDIR
import glob as g
from skills import run_load_skill
from cron import cron_lock, schedule_cron, scheduled_jobs, cancel_job


def run_bash(command: str):
    # 危险命令列表
    dangerous = ['rm -rf', 'sudo', 'shutdown', 'reboot', '> /dev/null']
    # 检查命令是否包含危险命令
    if any(dangerous_command in command for dangerous_command in dangerous):
        return '错误危险命令已被拦截'

    try:
        # 得到的stdout和stderr是二进制的字节序列，需要解码成字符串
        result = subprocess.run(command,  # 要执行的命令
                                shell=True,  # shell 中执行
                                cwd=os.getcwd(),  # 当前工作目录是当前目录
                                capture_output=True,  # 捕获标准输出和错误输出
                                timeout=120)
        # 二进制变字符串
        out = decode_subprocess_output(
            (result.stdout or b'') + (result.stderr or b'')).strip()
        return out[:50000] if out else '无输出'
    except subprocess.TimeoutExpired:
        return '错误命令执行超时'
    except (FileNotFoundError, OSError) as e:
        return f'错误命令执行出错: {e}'


def run_write(file_path: str, content: str):
    try:
        path = save_path(file_path)
        # 确保父母路径存在，不存在创建
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding=TEXT_ENCODING)
        return f'成功写入文件 {path},总共 {len(content)} 字节'
    except Exception as e:
        return f'错误写入文件出错: {e}'


def run_edit(file_path: str, old: str, new: str):
    try:
        path = save_path(file_path)
        content = path.read_text(TEXT_ENCODING)
        if old not in content:
            return f'错误,旧内容不存在于文件{path},无法编辑'
        content = content.replace(old, new, 1)
        path.write_text(content, encoding=TEXT_ENCODING)
        return f'成功编辑文件 {path}'
    except Exception as e:
        return f'错误编辑文件出错: {e}'


def run_glob(pattern: str) -> str:
    try:
        results = []
        # 使用 glob 模式匹配文件，当前目录
        for match in g.glob(pattern, root_dir=WORKDIR):
            # 检查匹配到的路径是否是 workdir 的子路径
            if (WORKDIR / match).resolve().is_relative_to(WORKDIR):
                results.append(str(match))
        return '\n'.join(results) if results else '无匹配文件'
    except Exception as e:
        return f'错误glob出错: {e}'


def run_read(file_path: str, limit: int | None = None):
    try:
        lines = save_path(file_path).read_text(
            TEXT_ENCODING, errors='replace').splitlines()
        if limit and limit < len(lines):
            lines = lines[:limit] + [f"...(还有{len(lines) - limit}行)"]
        return '\n'.join(lines)
    except Exception as e:
        return f'错误读取文件出错: {e}'


# 定义更新 CURRENT_TODOS 的函数,接受新的 todos，返回字符串
CURRENT_TODOS: list[dict] = []


# eg 重构 example/hello.py, 添加类型注解，文档字符串 和 main 保护 （先列出三个步骤再执行)
def run_todo_write(todos: list):
    global CURRENT_TODOS
    for index, todo in enumerate(todos):
        if 'content' not in todo or 'status' not in todo:
            return f'错误todos格式错误 index: {index}, todo: {todo}'
        if todo['status'] not in ('pending', 'in_progress', 'completed'):
            return f'错误todos状态错误 index: {index}, todo: {todo}'

    CURRENT_TODOS = todos
    lines = ['\n当前任务列表:']
    for index, todo in enumerate(CURRENT_TODOS):
        icon = {
            'pending': '等待中...',
            'in_progress': '进行中...',
            'completed': '已完成'
        }

        lines.append(
            f"[{index + 1}. {icon[todo['status']]}] {todo['content']}")

    print('\n'.join(lines))
    return f"已更新{len(CURRENT_TODOS)}个任务"


def run_create_tasks(subject: str, description: str, blockedBy: list[str] | None = None):
    task = create_task(subject, description, blockedBy)
    deps = f"(blockedBy:){','.join(blockedBy) if blockedBy else ''}"

    print(f"已创建任务 {task.subject}: {task.description} {deps}")
    return f"已经创建了任务 {task.id}:{task.subject}"


def run_list_tasks():
    tasks = list_tasks()
    if not tasks:
        return '无任务,可以使用 create_task 创建任务'
    lines = []
    for t in tasks:
        icon = {
            'pending': '等待中...',
            'in_progress': '进行中...',
            'completed': '已完成'
        }.get(t.status, '?')

        deps = f"(blockedBy:){','.join(t.blockedBy) if t.blockedBy else ''}"
        owner = f"[{t.owner}]" if t.owner else ''
        lines.append(
            f"- {icon} {t.id}:  {t.subject}. [{t.status}] {deps} {owner}")

    return '\n'.join(lines)


def run_get_task(task_id: str):
    # 工具输出必须是字符串，直接返回 Task 对象会在下一次 LLM 请求时
    # 因 JSON 序列化失败报 TypeError
    task = get_task(task_id)
    if not task:
        return f'错误，任务 {task_id} 不存在'

    return task


def run_claim_task(task_id: str):
    return claim_task(task_id, owner='agent')


def run_complete_task(task_id: str):
    return complete_task(task_id)


def run_delete_task(task_id: str):
    return delete_task(task_id)


# recurring/durable 在 schema 中非必填，必须给默认值，否则模型不传时缺参报错
def run_schedule_cron(cron: str, prompt: str, recurring: bool = False, durable: bool = False):
    result = schedule_cron(cron, prompt, recurring, durable)
    # 校验失败时返回的是错误字符串，直接透传给模型
    if isinstance(result, str):
        return result
    return f"已调度任务 {result.id}：{cron} -> {prompt}"


def run_list_crons():
    # 使用锁保证安全，读取所有的scheduledjobs
    with cron_lock:
        jobs = list(scheduled_jobs.values())
    if not jobs:
        return '无任务,可以使用 schedule_cron 创建调度任务'
    lines = []
    for job in jobs:
        tag = '循环' if job.recurring else '一次性'
        dur = '持久' if job.durable else '会话'
        lines.append(f"- {job.id}: {job.cron} -> {job.prompt} ({tag}, {dur})")
    return '\n'.join(lines)


def run_cancel_cron(cron_id: str):
    return cancel_job(cron_id)


TOOL_HANDLERS = {
    "bash": run_bash,
    "read_file": run_read,
    "write_file": run_write,
    "edit_file": run_edit,
    "glob": run_glob,
    "todo_write": run_todo_write,
    "load_skill": run_load_skill,
    "create_task": run_create_tasks,
    "list_tasks": run_list_tasks,
    "get_task": run_get_task,
    "claim_task": run_claim_task,
    "complete_task": run_complete_task,
    "delete_task": run_delete_task,
    "schedule_cron": run_schedule_cron,
    "list_crons": run_list_crons,
    "cancel_cron": run_cancel_cron,

}


def todo_update_reminder(rounds_since_todo: int, threshold: int):
    # 当前轮数小于阈值或没有待办事项，则不提醒
    if rounds_since_todo < threshold or not CURRENT_TODOS:
        return ''

    active = [todo for todo in CURRENT_TODOS if todo.get('status')
              in ('pending', 'in_progress')]

    # 如果没有尚未完成的，返回 None
    if not active:
        return ''

    lines = [
        f"[TODO提醒] 有未完成的任务，且连续{rounds_since_todo}轮未调用 todo_write, 请更新进度\n"
        '当前的任务：\n'
    ]
    for todo in CURRENT_TODOS:
        lines.append(f"- {todo.get('status', '')} {todo.get('content', '')}")
    return '\n'.join(lines)
