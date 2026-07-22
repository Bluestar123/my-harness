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
