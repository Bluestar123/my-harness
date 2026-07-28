
from dataclasses import dataclass, asdict
import json
import random
import time
from config import TASKS_DIR, TEXT_ENCODING


@dataclass
class Task:
    id: str
    subject: str
    description: str
    status: str
    owner: str | None = None
    blockedBy: list[str] | None = None


def _task_path(task_id: str):
    return TASKS_DIR / f"{task_id}.json"


# asdict 把 Task 实例转为字典
def save_task(task: Task):
    _task_path(task.id).write_text(
        json.dumps(asdict(task), indent=2,
                   ensure_ascii=False,),

        encoding=TEXT_ENCODING
    )


def create_task(subject: str, description: str, blockedBy: list[str] | None = None) -> Task:
    task = Task(
        id=f"task_{int(time.time())}_{random.randint(0, 9999):04d}",
        subject=subject,
        description=description,
        status="pending",
        owner=None,
        blockedBy=blockedBy or [])

    save_task(task)
    return task


def list_tasks():
    return [
        Task(**json.loads(p.read_text(encoding=TEXT_ENCODING)))
        for p in sorted(TASKS_DIR.glob("task_*.json"))
    ]


def load_task(task_id: str) -> Task | None:
    p = _task_path(task_id)
    if p.exists():
        return Task(**json.loads(p.read_text(encoding=TEXT_ENCODING)))
    return None


def get_task(task_id: str) -> str | None:
    task = load_task(task_id)
    if not task:
        return None
    return json.dumps(asdict(task), indent=2, ensure_ascii=False)


def can_start(task_id: str):
    task = load_task(task_id)
    if not task:
        return False
    # 没有任何依赖，随时可以开始
    if not task.blockedBy:
        return True
    for dep_id in task.blockedBy:
        # 依赖任务不存在
        if not _task_path(dep_id).exists():
            return False
        # 依赖任务未完成，依赖任务异常
        dep_task = load_task(dep_id)
        if not dep_task or dep_task.status != "completed":
            return False

    return True


# 认领任务
def claim_task(task_id: str, owner: str):
    task = load_task(task_id)
    if not task:
        return f"任务 {task_id} 不存在"
    if task.status != "pending":
        return f"任务 {task_id} 不是 pending 状态，无法认领"

    # 如果任务被依赖阻塞，无法认领
    if not can_start(task_id):
        # 找出所有 未完成的 依赖的任务 列表
        deps = [
            dep
            for dep in task.blockedBy or []
            if (dep_task := load_task(dep)) is None or dep_task.status != "completed"
        ]
        return f"任务 {task_id} 被阻塞无法开始，依赖任务: {', '.join(deps)}"

    task.owner = owner
    task.status = "in_progress"
    save_task(task)
    return f"任务 {task_id} 认领成功, 状态: {task.status}, owner: {owner}"


def complete_task(task_id: str):
    task = load_task(task_id)
    if not task:
        return f"任务 {task_id} 不存在"

    if task.status != 'in_progress':
        return f"任务 {task_id} 不是 in_progress 状态，无法完成"

    task.status = 'completed'
    save_task(task)
    # 通知下游 执行// 找到因本任务解锁，现在可以开始的任务
    unblocked = [
        t.subject for t in list_tasks()
        if t.status == 'pending' and t.blockedBy and can_start(t.id)
    ]
    print(f"任务 {task_id} 完成，解锁下游任务: {', '.join(unblocked)}")
    msg = f"已完成 {task_id}({task.subject})"
    if unblocked:
        msg += f",\n 解锁下游任务: {', '.join(unblocked)}"
    return msg


# 删除任务， 我感觉应该完成后统一删除，不应该一个一个删除。。
def delete_task(task_id: str):
    task_path = _task_path(task_id)
    task = load_task(task_id)

    if not task_path.exists() or not task:
        return f"任务 {task_id} 不存在"

    deps = []
    for t in list_tasks():
        if not t.blockedBy:
            continue
        if task_id in t.blockedBy:
            deps.append(t)
    # 存在依赖任务，无法删除
    if deps:
        incompleted_deps = [t for t in deps if t.status != "completed"]
        if incompleted_deps:
            return f"任务 {task_id} 存在未完成的依赖任务，无法删除: {', '.join(incompleted_deps)}"

        print(f'[提醒]任务 {task_id} 存在依赖任务，无法删除: {", ".join(deps)}')
        for t in deps:
            t.blockedBy = [dep for dep in t.blockedBy if dep != task_id]
            save_task(t)
            print(f'更新依赖任务 {t.id} 的 blockedBy 列表')

    task_path.unlink()

    msg = f"任务 {task_id}({task.subject}) 删除成功"
    return msg
