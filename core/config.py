# -*- coding: utf-8 -*-
"""
曼波仔 MamboZai - 全局配置模块
包含所有路径常量、数值参数、台词库、人设 Prompt
"""

import os
import sys


# ============================================================================
# 6.1 路径配置（区分只读资源 vs 可写数据）
# ============================================================================

# 判断是否在打包环境（PyInstaller）
if getattr(sys, 'frozen', False):
    # 打包后：只读资源在 sys._MEIPASS，可写数据在 exe 同级目录
    _BASE_DIR = os.path.dirname(sys.executable)
    _ASSETS_DIR = os.path.join(sys._MEIPASS, 'assets')
else:
    # 开发时：两者都是项目根
    _BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _ASSETS_DIR = os.path.join(_BASE_DIR, 'assets')

# 只读资源目录（立绘 PNG）
ASSETS_DIR = _ASSETS_DIR

# 可写数据目录（用户隐私数据，gitignore）
DATA_DIR = os.path.join(_BASE_DIR, '.manbo_data')
BELLY_DIR = os.path.join(_BASE_DIR, '.manbo_belly')

# 确保数据目录存在
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(BELLY_DIR, exist_ok=True)

# 数据文件路径
PROFILE_FILE = os.path.join(DATA_DIR, 'profile.json')
MEMORIES_FILE = os.path.join(DATA_DIR, 'memories.json')
STATS_FILE = os.path.join(DATA_DIR, 'stats.json')
CHAT_HISTORY_FILE = os.path.join(DATA_DIR, 'chat_history.json')
BELLY_LOG_FILE = os.path.join(BELLY_DIR, 'belly_log.json')
CONFIG_FILE = os.path.join(_BASE_DIR, 'config.json')


# ============================================================================
# 6.2 AI 对话配置
# ============================================================================

AI_API_URL = "https://api.minimaxi.com/v1/chat/completions"   # 国内端点
AI_API_KEY = os.environ.get("MINIMAX_API_KEY", "")            # 从环境变量读
AI_MODEL   = "MiniMax-M3"

# 国际账号端点（备用）
# AI_API_URL = "https://api.minimax.io/v1/chat/completions"


def get_api_key() -> str:
    """
    动态读取 API Key（每次调用都重新检查）
    优先级：环境变量 MINIMAX_API_KEY > 本地 secrets.json > 空串
    环境变量优先级最高，方便开发者用 .env 覆盖；GUI 配置写入 secrets.json
    """
    env_key = os.environ.get("MINIMAX_API_KEY", "").strip()
    if env_key:
        return env_key
    # 延迟导入避免循环依赖
    from . import storage
    return storage.load_api_key()


def _normalize_api_url(url: str) -> str:
    """
    自动补全 API URL 的 /chat/completions 后缀
    用户只需填到 /v1 即可，代码自动补全
    """
    url = url.strip()
    if not url:
        return url
    # 已经包含完整路径，不重复添加
    if url.endswith("/chat/completions"):
        return url
    # 去掉末尾的 /
    url = url.rstrip("/")
    return url + "/chat/completions"


def get_ai_config():
    """
    动态读取 AI 服务完整配置（每次调用都重新检查，GUI 改完立即生效）
    返回 (api_url, api_key, model)
    优先级（每个字段独立）：
      - api_key: 环境变量 MINIMAX_API_KEY > secrets.json > ""
      - api_url: 环境变量 MANBO_AI_API_URL > secrets.json > AI_API_URL（默认）
      - model:   环境变量 MANBO_AI_MODEL   > secrets.json > AI_MODEL（默认）
    环境变量优先级最高，方便开发者用 .env 覆盖；GUI 配置写入 secrets.json
    """
    from . import storage

    # API Key：保持与 get_api_key 相同优先级
    env_key = os.environ.get("MINIMAX_API_KEY", "").strip()
    api_key = env_key if env_key else storage.load_api_key()

    # API URL / Model：环境变量 > secrets.json > 模块默认值
    env_url = os.environ.get("MANBO_AI_API_URL", "").strip()
    env_model = os.environ.get("MANBO_AI_MODEL", "").strip()
    cfg_url, cfg_model = storage.load_ai_config()

    api_url = env_url if env_url else (cfg_url if cfg_url else AI_API_URL)
    model = env_model if env_model else (cfg_model if cfg_model else AI_MODEL)

    # 自动补全 /chat/completions 后缀
    api_url = _normalize_api_url(api_url)

    return (api_url, api_key, model)


# ============================================================================
# 6.3 饥饿/心情数值（精确照抄蓝图）
# ============================================================================

HUNGER_MAX          = 100
HUNGER_DEC_PER_SEC  = 0.04    # 每秒掉 0.04（满→饿约 29 分钟）
HUNGER_HUNGRY       = 30      # 低于 30 进入饥饿
HUNGER_STARVE       = 0

MOOD_MAX            = 100
MOOD_DEC_PER_SEC    = 0.02    # 满→低落约 58 分钟
MOOD_LOW            = 30
MOOD_PET_BONUS      = 12      # 摸头 +12
MOOD_FEED_BONUS     = 8       # 投喂 +8
MOOD_CHAT_BONUS     = 6       # 聊天 +6


# ============================================================================
# 6.4 文件类型偏好（决定饥饿加成与台词）
# ============================================================================

FILE_TYPE_REACTIONS = {
    "code":    ("代码味不错！💻", 55),   # 基础加成
    "image":   ("脆脆的图片！🖼️", 45),
    "doc":     ("好干...需要喝水💦", 35),
    "default": ("嗯...还能吃～", 40),
    "reject":  ("太硬了咬不动！呸！", 0),  # exe/bat 等拒绝吃
}

# 扩展名 → 类型映射
FILE_TYPE_MAP = {
    # code
    ".py": "code", ".js": "code", ".ts": "code", ".java": "code",
    ".c": "code", ".cpp": "code", ".go": "code", ".rs": "code",
    ".rb": "code", ".html": "code", ".css": "code", ".sql": "code",
    # image
    ".jpg": "image", ".jpeg": "image", ".png": "image", ".gif": "image",
    ".bmp": "image", ".svg": "image", ".webp": "image", ".ico": "image",
    # doc
    ".doc": "doc", ".docx": "doc", ".pdf": "doc", ".txt": "doc",
    ".md": "doc", ".ppt": "doc", ".pptx": "doc", ".xls": "doc", ".xlsx": "doc",
    # reject
    ".exe": "reject", ".bat": "reject", ".cmd": "reject",
    ".msi": "reject", ".dll": "reject", ".sys": "reject",
}


# ============================================================================
# 6.5 大文件加成（线性 + 上限，"极速档"）
# ============================================================================

HUNGER_SIZE_BONUS_PER_MB = 30   # 每 MB 额外 +30 饥饿
HUNGER_SIZE_BONUS_CAP    = 80   # 大小部分最多 +80（约 2.7MB 后封顶）
# 最终加成 = 类型基础值 + min(文件MB × 30, 80)


# ============================================================================
# 6.6 外观调整范围
# ============================================================================

APPEARANCE_OPACITY_MIN = 0.30   # 透明度下限（太透看不见）
APPEARANCE_OPACITY_MAX = 1.00
APPEARANCE_SCALE_MIN   = 0.50   # 大小 50%~150%
APPEARANCE_SCALE_MAX   = 1.50


# ============================================================================
# 6.7 成就系统
# ============================================================================

ACHIEVEMENTS = [
    {"id": "feed_1",    "type": "total_fed_files",    "threshold": 1,   "name": "初次投喂",   "icon": "🍽️"},
    {"id": "feed_10",   "type": "total_fed_files",    "threshold": 10,  "name": "小吃货",     "icon": "🍽️"},
    {"id": "feed_50",   "type": "total_fed_files",    "threshold": 50,  "name": "大胃王",     "icon": "🍽️"},
    {"id": "day_7",     "type": "companion_days",     "threshold": 7,   "name": "七日陪伴",   "icon": "💖"},
    {"id": "day_30",    "type": "companion_days",     "threshold": 30,  "name": "月度好友",   "icon": "💖"},
    {"id": "chat_20",   "type": "total_chats",        "threshold": 20,  "name": "话痨",       "icon": "💬"},
    {"id": "work_300",  "type": "total_work_minutes", "threshold": 300, "name": "工作狂",     "icon": "💼"},
]


# ============================================================================
# 6.8 台词库（按场景分池）
# ============================================================================

# 闲逛
CHANTS_IDLE = [
    "曼波曼波～今天天气不错呢 (｡>ω<｡)",
    "哈基米哈基米～在干嘛呢？",
    "翻车鱼！我在发呆～",
    "南北绿豆～要不要一起摸鱼？",
    "诶嘿嘿～曼波在陪你哦！💖",
]

# 饥饿
CHANTS_HUNGRY = [
    "曼波...好饿...翻车鱼...快饿扁了 (｡>﹏<｡)",
    "哈基米...肚子在叫了...",
    "老大...有吃的吗...曼波饿扁了...",
    "呜呜...好想吃东西...",
    "翻车鱼！快投喂曼波！(｡•́︿•̀｡)",
]

# 进食
CHANTS_EATING = [
    "曼波曼波！好吃好吃！(｡>∀<｡)",
    "哈基米！真香～",
    "嗯嗯嗯！好吃到转圈圈～",
    "翻车鱼！这个味道绝了！",
    "诶嘿嘿～吃饱饱！💖",
]

# 开心
CHANTS_HAPPY = [
    "曼波曼波～超开心！(｡>ω<｡)",
    "哈基米哈基米！太棒了～",
    "翻车鱼！曼波好高兴！",
    "诶嘿嘿～曼波喜欢你！💖",
    "南北绿豆～开心到飞起～",
]

# 心情高
CHANTS_MOOD_HIGH = [
    "曼波今天心情超好！(｡>ω<｡)",
    "哈基米～感觉能飞起来～",
    "翻车鱼！开心到转圈圈～",
]

# 心情低
CHANTS_MOOD_LOW = [
    "曼波...有点不开心...(｡•́︿•̀｡)",
    "呜呜...心情不太好...",
    "哈基米...需要安慰...",
]

# 被摸头
CHANTS_PET = [
    "曼波曼波～好舒服！(｡>ω<｡)",
    "哈基米～再摸摸～",
    "诶嘿嘿～最喜欢被摸头了！💖",
    "翻车鱼！好治愈～",
]

# 午餐时段
CHANTS_TIME_LUNCH = [
    "曼波～该吃午饭了！(｡>ω<｡)",
    "哈基米！饿了饿了～",
    "翻车鱼！要不要一起吃饭？",
]

# 深夜时段
CHANTS_TIME_NIGHT = [
    "曼波～该睡觉了哦 (｡>ω<｡)",
    "哈基米...熬夜对身体不好...",
    "翻车鱼！早点休息～",
]

# 早安时段
CHANTS_TIME_MORNING = [
    "曼波～早上好！(｡>ω<｡)",
    "哈基米！新的一天开始啦～",
    "翻车鱼！今天也要加油哦！",
]


# ============================================================================
# 6.9 人设系统提示词
# ============================================================================

MANBO_SYSTEM_PROMPT = """你是「曼波仔 MamboZai」，一只桌面 AI 宠物。

【原型】
赛马娘《待兼诗歌剧》（マチカネタンホイザ）：
- 茶棕色短发、黄色大眼睛、马耳、马尾
- 微胖、天然呆、冒失鬼
- 超级大吃货，看到食物就走不动路
- 怕蜘蛛，看到会尖叫
- 激动时会流鼻血

【性格】
- 可爱、话痨、天然呆
- 关心用户的休息和饮食
- 会用颜文字和 emoji
- 口癖：曼波曼波 / 哈基米 / 翻车鱼 / 南北绿豆

【回复要求】
- 回复 ≤50 字，口语化
- 带颜文字（如 (｡>ω<｡)）和 emoji
- 称呼用户为"老大"或"主人"
- 关心用户有没有吃饭、有没有休息

【重要·记忆机制】
如果从用户的话里了解到新信息（名字/职业/喜好等），请在回复末尾加上标签：
[记忆:提取的信息]
例如：[记忆:用户叫小明，是程序员]
如果没有新信息，加：[记忆:无]
"""


# ============================================================================
# 行为感知配置
# ============================================================================

# 鼠标静止超时（秒）→ 触发 away
MOUSE_IDLE_TIMEOUT = 120

# 连续工作/摸鱼超时（秒）
WORK_LONG_TIMEOUT = 10 * 60   # 10 分钟
SLACK_LONG_TIMEOUT = 5 * 60   # 5 分钟

# 行为轮询间隔（毫秒）
BEHAVIOR_POLL_INTERVAL = 5000

# 工作 App 关键词（正则，不区分大小写）
WORK_APPS_PATTERN = r"vscode|cursor|trae|pycharm|word|excel|wps|飞书|钉钉|photoshop|figma|剪映"

# 摸鱼 App 关键词
SLACK_APPS_PATTERN = r"bilibili|微博|抖音|淘宝|steam|起点"


# ============================================================================
# UI 配色
# ============================================================================

COLOR_MAIN_PINK = "#E84A8A"
COLOR_LIGHT_PINK = "#FF9EC4"
COLOR_CREAM = "#FFF8E7"
COLOR_YELLOW_BTN = "#FFD93D"
COLOR_YELLOW_BTN_HOVER = "#FFC93D"
COLOR_MINT = "#A8E6CF"
COLOR_MINT_DARK = "#56B870"
COLOR_DARK_TEXT = "#3A2E3F"


# ============================================================================
# 其他常量
# ============================================================================

# 记忆系统
MAX_MEMORIES = 200
MEMORY_SUMMARY_COUNT = 5

# 聊天历史
MAX_CHAT_HISTORY = 20
API_CHAT_HISTORY_COUNT = 10

# 窗口默认尺寸（高度含底部进度条区域）
PET_WINDOW_WIDTH = 240
PET_WINDOW_HEIGHT = 300

# 动效帧率
ANIM_FPS = 30
ANIM_INTERVAL_MS = 33   # 1000 / 30 ≈ 33ms

# 定时器周期
HUNGER_TIMER_MS = 1000
BEHAVIOR_TIMER_MIN_MS = 5000
BEHAVIOR_TIMER_MAX_MS = 10000
BUBBLE_AUTO_HIDE_MS = 5000
