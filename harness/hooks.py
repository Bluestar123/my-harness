
from config import WORKDIR
from permission import check_permission, PermissionAborted
import json
# 字典，每个事件对应一个毁掉函数列表
HOOKS = {
    "UserPromptSubmit": [],  # 名字，回调函数
    "PreToolUse": [],
    "PostToolUse": [],
    "Stop": []
}


# 注册钩子函数，将回调函数添加到列表中
def register_hook(event: str, callback):
    HOOKS[event].append(callback)


# 触发用户输入相关的钩子链，上一个输出作为下一个输入
def trigger_user_prompt_hooks(query: str) -> str:
    # 当前待处理的查询
    current = query
    # 依次调用每个回调函数
    for callback in HOOKS["UserPromptSubmit"]:
        result = callback(current)
        if isinstance(result, str):
            current = result
    return current


def workspace_inject_hook(query: str) -> str:
    # query 增加工作区信息，限制理解
    return f"<workspace>\n当前工作目录: {WORKDIR}\n</workspace>\n\n{query}"


def permission_hook(name: str, args: dict):
    # check_permission 返回 (拒绝原因, 是否中止)
    # 中止为 True 表示用户手动拒绝，抛 PermissionAborted 终止整个任务；
    # 通过检查时 reason 为 None，工具正常执行；被策略拦截时返回原因字符串
    reason, abort = check_permission(name, args)
    if abort:
        raise PermissionAborted(reason)
    return reason


# 打印工具调用信息
def log_hook(name: str, args: dict):
    args_preview = str(list(args.values())[:2])[:60]
    return None


# 通过钩子 触发函数
def trigger_hooks(event: str, *args):
    # 按注册顺序 依次出发
    for callback in HOOKS[event]:
        result = callback(*args)
        if result is not None:
            return result

    return None


def large_output_hook(name: str, args: dict, output: str):
    if len(str(output)) > 1000:
        print(f"{name} 输出内容过长，{len(str(output))}请分段查看")

    return None


def summary_hook(messages: list):
    # 统计本次会话工具调用次数
    tool_count = sum(1 for m in messages if m.get('role') == 'tool')
    return None


    # 注册工作区注入钩子
register_hook("UserPromptSubmit", workspace_inject_hook)
register_hook("PreToolUse", permission_hook)
register_hook("PreToolUse", log_hook)
register_hook("PostToolUse", large_output_hook)

register_hook("Stop", summary_hook)
