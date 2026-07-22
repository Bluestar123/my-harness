# 启动时 扫描目录
from config import SKILLS_DIR, TEXT_ENCODING
from utils import parse_frontmatter

# 定义全局字典，用于存放技能信息
# key 字符，值 字典
SKILL_REGISTRY = {}


def run_load_skill(name: str):
    skill = SKILL_REGISTRY.get(name)
    if not skill:
        return f"Skill {name} not found"
    print(f"技能 {name} 已加载")
    return skill['content']


def scan_skills():
    # 没有技能目录
    if not SKILLS_DIR.exists():
        return

    # 遍历技能目录, 获取所有技能目录
    for dir in sorted(SKILLS_DIR.iterdir()):
        # 不是目录跳过
        if not dir.is_dir():
            continue
        # 读取技能目录下的 SKILL.md 文件
        manifest = dir / "SKILL.md"
        # 如果 SKILL.md 文件不存在, 跳过
        if not manifest.exists():
            continue
        # 读取文件内容，如果解码错误， 把无法解码的字节替换 � 不抛错
        raw = manifest.read_text(encoding=TEXT_ENCODING, errors='replace')

        meta, _body = parse_frontmatter(raw)

        # 目录名字 和 name 一样
        name = meta.get("name", dir.name)
        # description 是必填项，如果没有，证明没有 frontmatter
        desc = meta.get("description", raw.split('\n')
                        [0].lstrip('#').strip())

        SKILL_REGISTRY[name] = {
            "description": desc,
            "name": name,
            "content": raw,
            "when_to_use": meta.get("when_to_use", "")
        }


scan_skills()
