import json
import random
import threading
from dataclasses import asdict, dataclass
from config import DURABLE_FILE, TEXT_ENCODING


@dataclass
class CronJob:
    id: str
    cron: str
    prompt: str
    recurring: bool
    durable: bool


# 验证cron 表达式各个字段的合法性
def _validate_cron_field(field: str, low: int, high: int):
    # 允许 *，统配，直接通过
    if field == '*':
        return None

    # 每多长时间 一次
    if field.startswith('*/'):
        step_str = field[2:]  # 去掉前缀 */,拿到数字
        if not step_str.isdigit() or int(step_str) <= 0:
            return f"步长必须为正整数 {field}"
        return None

    if ',' in field:  # 0,10,20 * * * *     每小时的 0、10、20 分执行
        for part in field.split(','):
            err = _validate_cron_field(part.strip(), low, high)
            if err:
                return err
        return None

    if '-' in field:  # * 9 * * 1-5     周一到周五 每天9点执行
        start, end = field.split('-')
        if not start.isdigit() or not end.isdigit():
            return f"字段值必须为数字 {field}"
        if int(start) < low or int(start) > high or int(end) < low or int(end) > high:
            return f"字段值超出范围 {low}-{high}"
        if int(start) > int(end):
            return f"字段值顺序错误 {field}"
        return None
    # 以下都是 单个字段
    if not field.isdigit():
        return f"字段值必须为数字 {field}"
    if int(field) < low or int(field) > high:
        return f"字段值超出范围 {low}-{high}"
    return None


# * * * * *
def validate_cron(cron_expr: str):
    # 拆分表达式
    fields = cron_expr.strip().split()
    if len(fields) != 5:
        return f"无效的cron表达式，需要5个字段， 实际{len(fields)}"

    # 指定各个字段上下界
    bounds = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 6)]

    names = ["分钟", "小时", "日期", "月份", "星期"]
    for field, (low, high), name in zip(fields, bounds, names):
        err = _validate_cron_field(field, low, high)
        if err:
            return f"cron 错误 {name}：{err}"
    return None


# 定义锁对象，保证线程安全
cron_lock = threading.Lock()
# 调度任务列表，存储任务ID和任务对象的映射关系
scheduled_jobs: dict[str, CronJob] = {}


def save_durable_jobs():
    # 锁内拷贝快照，避免遍历时其他线程增删任务导致遍历报错
    with cron_lock:
        durable = [
            asdict(job)
            for job in scheduled_jobs.values()
            if job.durable
        ]
    DURABLE_FILE.write_text(json.dumps(
        durable, ensure_ascii=False, indent=2), encoding=TEXT_ENCODING)


def schedule_cron(cron: str, prompt: str, recurring: bool, durable: bool):
    # 校验cron 表达式是否正确
    err = validate_cron(cron)
    if err:
        return f"cron 表达式错误：{err}"

    job = CronJob(
        id=f"{random.randint(0, 999999):06d}",
        cron=cron,
        prompt=prompt,
        recurring=recurring,
        durable=durable)

    # 写入计划任务列表，线程安全；id 碰撞时重新生成，避免静默覆盖旧任务
    with cron_lock:
        while job.id in scheduled_jobs:
            job.id = f"{random.randint(0, 999999):06d}"
        scheduled_jobs[job.id] = job

    # 持久化写入磁盘
    if durable:
        save_durable_jobs()
    print(f'[Cron注册]{job.id} {cron} -> {prompt}')
    return job
