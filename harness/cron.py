import json
import random
import threading
from dataclasses import asdict, dataclass
import time
from config import DURABLE_PATH, TEXT_ENCODING
from datetime import datetime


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

# 定时任务当前要执行队列，存储等待消息的cronjob
cron_queue: list[CronJob] = []

# 记录各个任务上次出发的时间，key 为任务ID，value 为时间戳
_last_run: dict[str, str] = {}


def save_durable_jobs():
    # 锁内拷贝快照，避免遍历时其他线程增删任务导致遍历报错
    with cron_lock:

        durable = [
            asdict(job)
            for job in scheduled_jobs.values()
            if job.durable
        ]
    DURABLE_PATH.write_text(json.dumps(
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


def load_durable_jobs():
    if not DURABLE_PATH.exists():
        return
    jobs = json.loads(DURABLE_PATH.read_text(encoding=TEXT_ENCODING))
    for job in jobs:
        job = CronJob(**job)
        err = validate_cron(job.cron)
        if err:
            print(f"跳过无效的任务 {job.id}")
            continue
        scheduled_jobs[job.id] = job

    valid_jobs = [job for job in jobs if job['id'] in scheduled_jobs]
    if valid_jobs:
        print(f'加载 {len(valid_jobs)} 个持久化任务')


# 判断每个位置的值 是否合法
def _cron_field_match(field: str, value: int):
    if field == '*':
        return True
    if field.startswith('*/'):
        step = int(field[2:])
        # */5, value = 20 符合执行， value = 21 不行
        return step > 0 and value % step == 0
    if ',' in field:
        return any(_cron_field_match(part.strip(), value) for part in field.split(','))
    if '-' in field:
        start, end = map(int, field.split('-'))
        return start <= value <= end
    return int(field) == value


# 检查给定的时间和当前时间是否匹配
def cron_matches(cron: str, dt: datetime):
    # 拆分 cron 表达式，按空格分割
    fields = cron.strip().split()
    if len(fields) != 5:
        return False

    minute_field, hour_field, day_field, month_field, weekday_field = fields
    day_of_week_val = (dt.weekday() + 1) % 7
    minute_match = _cron_field_match(minute_field, dt.minute)
    hour_match = _cron_field_match(hour_field, dt.hour)
    day_match = _cron_field_match(day_field, dt.day)
    month_match = _cron_field_match(month_field, dt.month)
    weekday_match = _cron_field_match(weekday_field, day_of_week_val)

    if not (minute_match and hour_match and month_match):
        return False

    # day 和 week 特殊处理
    day_unconstrained = day_field == '*'
    week_unconstrained = weekday_field == '*'
    if (day_unconstrained and week_unconstrained):
        return True
    if day_unconstrained:
        return weekday_match

    if week_unconstrained:
        return day_match

    return day_match or weekday_match


# cron 调度循环
def cron_scheduler_loop():
    while True:
        # 每秒调度一次
        time.sleep(1)
        # 获取当前时间
        now = datetime.now()
        # 获取分钟粒度时间戳标识
        minute_marker = now.strftime('%Y-%m-%d %H:%M')
        need_save = False
        with cron_lock:
            # 遍历所有任务
            for job in list(scheduled_jobs.values()):
                # 判断当前时间和 cron 表达式对比，是否到期
                if cron_matches(job.cron, now):
                    # 如果任务上次运行时间不是当前分钟，则加入队列，避免重复添加执行
                    if _last_run.get(job.id) != minute_marker:
                        cron_queue.append(job)
                        _last_run[job.id] = minute_marker
                        print(
                            f'\x1b[1;36m[Cron 触发]{job.id} {job.cron} -> {job.prompt}\x1b[0m')
                    # 如果任务不需要重复执行，执行一次就行，则从调度列表中删除
                    # 因为上面已经加入队列，所以这里直接删除就行
                    if not job.recurring:
                        scheduled_jobs.pop(job.id, None)
                        if job.durable:
                            need_save = True

        if need_save:
            save_durable_jobs()


# 查看任务并启动
def start_cron_scheduler():
    # 加载持久化任务
    load_durable_jobs()

    # 开发调度线程
    threading.Thread(
        target=cron_scheduler_loop, daemon=True
    ).start()


# 判断队列是否有值
def has_cron_queue():
    with cron_lock:
        return bool(cron_queue)


# 定义队列处理器住循环函数，参数为调度执行函数和锁
def _queue_processor_loop(dispatch_fn, agent_lock):
    while True:
        time.sleep(0.2)
        # 如果队列没 cron ，跳过 继续监听
        if not has_cron_queue():
            continue
        # 如果未能获取 agent 锁跳过本次循环
        # 非阻塞获取锁，尝试获取，立刻返回不等待，获取成功返回true，失败返回false
        if not agent_lock.acquire(blocking=False):
            continue
        try:
            # 可能时间差
            if not has_cron_queue():
                continue
            print(f"\x1b[32m[cron队列处理]投递定时任务\x1b[0m")
            # 执行传入的分发函数
            dispatch_fn()
        finally:
            agent_lock.release()


# 消费队列 执行cron
def start_queue_processor(run_agent_turn_locked, agent_lock):
    threading.Thread(
        target=_queue_processor_loop,
        args=(run_agent_turn_locked, agent_lock),  # 参数给 target 用
        daemon=True
    ).start()
    print(f"\x1b[33m队列处理器已经启动\x1b[0m")


# 消费 cron 队列
def consume_cron_queue():
    with cron_lock:
        # clone 一份
        jobs = list(cron_queue)
        cron_queue.clear()  # 清空
    return jobs


def cancel_job(job_id: str):
    # 从任务池中移除任务
    with cron_lock:
        job = scheduled_jobs.pop(job_id, None)
    if not job:
        return f"任务 {job_id} 不存在"
    if job.durable:
        save_durable_jobs()
    print(f"已取消任务 {job_id} {job.cron} -> {job.prompt}")
    return f"已取消任务 {job_id}"
