import os
import subprocess

from harness.utils import decode_subprocess_output


def run_bash(command: dict):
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


TOOL_HANDLERS = {
    "bash": run_bash
}
