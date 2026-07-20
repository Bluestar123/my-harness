import os
from dotenv import load_dotenv

from openai import OpenAI
# Load environment variables from .env file
load_dotenv(override=True)

MODEL_ID = os.environ["MODEL_ID"]

client = OpenAI(base_url=os.environ["BASE_URL"],
                api_key=os.environ["DASHSCOPE_API_KEY"])

# 默认最大token返回数量
DEFAULT_MAX_TOKENS = 8000
