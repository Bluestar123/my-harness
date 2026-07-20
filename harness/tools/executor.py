import inspect
from tools.handlers import TOOL_HANDLERS


# 工具名称和参数
def execute_tool(name, args):
    handler = TOOL_HANDLERS.get(name)
    if callable(handler):
        # 获取处理函数的参数签名
        sig = inspect.signature(handler)
        # 输入参数中 筛选出处理函数需要的有效参数，忽略无效参数，没用的过滤掉
        valid = {k: v for k, v in args.items() if k in sig.parameters}
        return handler(**valid)
    else:
        raise ValueError(f"Tool handler for {name} is not callable")
