# 定义禁止执行的命令列表
from config import WORKDIR


class PermissionAborted(Exception):
    # 用户手动拒绝危险操作，需要终止整个任务流程
    pass


DENY_LIST = ['rm -rf /', 'sudo', 'shutdown',
             'reboot', 'mkfs', 'dd if=","> /dev/sda']

# 定义需要用户确认的命令列表
DESTRUCTIVE = ['rm', '> /etc/', 'chmod 777', 'del ', 'erase ']


def check_permission(tool_name, args) -> tuple[str | None, bool]:
    # 返回 (拒绝原因, 是否中止)；原因为 None 表示通过检查
    # 中止为 True 表示用户手动拒绝，需要终止整个任务；
    # 中止为 False 表示策略禁止，可将原因反馈给模型继续处理
    if tool_name == 'bash':
        for pattern in DENY_LIST:
            if pattern in args.get('command', ''):
                return f"禁止执行命令：{pattern}", False
        for kw in DESTRUCTIVE:
            if kw in args.get('command', ''):
                choice = input(f"是否执行可能造成破坏的命令：{kw}？(y/n)").strip().lower()
                if choice not in ('y', 'yes'):
                    return f"用户拒绝执行命令：{kw}", True

    if tool_name in ('write_file', 'edit_file'):
        # 工具 schema 里定义的参数名是 file_path
        path = args.get('file_path', '')
        # 检查文件路径是否在工作目录下
        if path and not (WORKDIR/path).resolve().is_relative_to(WORKDIR):
            choice = input(f"文件路径{path}不在工作目录下，是否继续？(y/n)").strip().lower()
            if choice not in ('y', 'yes'):
                return f"用户拒绝执行命令：{path}不在工作目录下", True
    return None, False
