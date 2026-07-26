import os
from pathlib import Path
from dotenv import load_dotenv

from openai import OpenAI
# Load environment variables from .env file
load_dotenv(override=True)

MODEL_ID = os.environ["MODEL_ID"]

client = OpenAI(base_url=os.environ["BASE_URL"],
                api_key=os.environ["DASHSCOPE_API_KEY"])

# 默认最大token返回数量
DEFAULT_MAX_TOKENS = 8000
# 当前工作目录
WORKDIR = Path.cwd()
# chcp. change code page 设置命令行编码为 utf-8
# utf8 代码页编号 65001
os.system('chcp 65001')

# 读写文件的编码
TEXT_ENCODING = 'utf-8'


# 技能目录
SKILLS_DIR = WORKDIR / "skills"


# tool结果最大字节数 10000
MAX_BYTES = 10000
# 每个工具结果最大字节数 1000
PERSIST_THRESHOLD = 1000


# 存放工具结果 原内容的位置
TOOL_RESULT_DIR = WORKDIR / ".task_outputs" / "tool_results"

# 最大消息长度 50
MAX_MESSAGES_LENGTH = 50

# 保留最近的工具结果数量
KEEP_RECENT = 3

# 上下文限制大小
CONTEXT_LIMIT = 100000
# 设置 转录目录，全内容，jsonl
TRANSCRIPTS_DIR = WORKDIR / '.transcripts'

# 存放记忆文件的目录
MEMORY_DIR = WORKDIR / ".memory"
# 保证目录存在，没有就创建
MEMORY_DIR.mkdir(parents=True, exist_ok=True)
# 索引文件 .memory / MEMORY.md
MEMORY_INDEX = MEMORY_DIR / "MEMORY.md"
# 设置需要整理的记忆文件数量阈值,超过10条 进行整理
CONSOLIDATE_THRESHOLD = 10
# 记忆整理最小间隔：24小时（秒），仿 claude 周期性整理
CONSOLIDATE_INTERVAL = 24 * 3600
# 记录上次整理时间的时间戳文件
CONSOLIDATE_STAMP = MEMORY_DIR / ".last_consolidated"

# 有尚未完成的todo且连续3轮未调用todo，则提醒，向当前的system添加提醒
TODO_REMINDER_ROUNDS = 3
