# -*- coding: utf-8 -*-
"""
曼波仔 MamboZai - 持久化模块（阶段 3）
线程安全 JSON + MemoryManager
"""

import base64
import hashlib
import json
import os
import subprocess
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from . import config


# ============================================================================
# 7.4 文件送入回收站（核心特性，必保可还原）
# ============================================================================

def send_to_recycle_bin(file_path: str) -> bool:
    """
    将文件送入回收站（可还原）
    铁律：必须用回收站（SendToRecycleBin），不能永久删除
    """
    try:
        abs_path = os.path.abspath(file_path).replace('/', '\\')
        # 文件不存在直接失败（避免误报成功写进饮食日记）
        if not os.path.exists(abs_path):
            print(f"[storage] 文件不存在，无法送入回收站: {abs_path}")
            return False
        # 转义单引号：PowerShell 单引号字符串中 '' 表示一个字面单引号
        # 防止文件名含单引号导致脚本断裂 / 命令注入
        safe_path = abs_path.replace("'", "''")
        # PowerShell 脚本：使用 Microsoft.VisualBasic 送入回收站
        script = f'''
Add-Type -AssemblyName Microsoft.VisualBasic
[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile(
    '{safe_path}',
    'OnlyErrorDialogs',
    'SendToRecycleBin'
)
'''
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            timeout=10
        )
        return result.returncode == 0
    except Exception as e:
        print(f"[storage] 送入回收站失败 {file_path}: {e}")
        return False


# ============================================================================
# 7.1 线程安全 JSON 读写（铁律）
# ============================================================================

# 模块级锁（RLock 可重入），GUI 线程和 AI 后台线程共享
# 同时保护：1) 文件 I/O 原子性  2) MemoryManager 内存结构的 read-modify-write
_json_lock = threading.RLock()


def save_json(file_path: str, data: Any) -> bool:
    """
    线程安全地保存 JSON
    原子写：先写 .tmp 临时文件，再 os.replace 替换，避免中途崩溃留下半截损坏文件
    """
    with _json_lock:
        tmp_path = f"{file_path}.tmp"
        try:
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            # os.replace 在同盘内原子替换（Windows 也支持）
            os.replace(tmp_path, file_path)
            return True
        except Exception as e:
            print(f"[storage] 保存失败 {file_path}: {e}")
            # 失败时清理残留临时文件（本模块自身创建的内部文件，非用户数据）
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except Exception:
                pass
            return False


def load_json(file_path: str, default: Any = None) -> Any:
    """
    线程安全地加载 JSON，失败返回默认值
    若文件存在但损坏（解析失败）：用默认值覆盖写回，避免每次启动都读到坏文件
    """
    with _json_lock:
        if not os.path.exists(file_path):
            return default
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"[storage] 加载失败 {file_path}: {e}，将用默认值覆盖损坏文件")
            # 仅当提供了有意义的默认值才覆盖（避免把 None 写成 "null"）
            if default is not None:
                try:
                    with open(file_path, 'w', encoding='utf-8') as f:
                        json.dump(default, f, ensure_ascii=False, indent=2)
                except Exception as e2:
                    print(f"[storage] 覆盖损坏文件失败 {file_path}: {e2}")
            return default


# ============================================================================
# MemoryManager - 记忆管理器
# ============================================================================

class MemoryManager:
    """
    记忆管理器
    负责用户画像、事件记忆、统计数据、聊天历史、vitals 持久化
    线程安全：所有公开方法在 _json_lock 保护下完成 read-modify-write-save
    """

    def __init__(self):
        # 首次启动判定
        self._first_ever_boot = not os.path.exists(config.PROFILE_FILE)

        # 加载数据
        self.profile = self._load_profile()
        self.memories = self._load_memories()
        self.stats = self._load_stats()
        self.chat_history = self._load_chat_history()
        self.belly_log = self._load_belly_log()

        # 首次启动立即落盘默认 profile
        if self._first_ever_boot:
            self._save_profile()

    # ========================================================================
    # Profile（用户画像）
    # ========================================================================

    def _load_profile(self) -> Dict:
        """加载用户画像"""
        default = {
            "name": "",
            "nickname": "",
            "job": "",
            "schedule": "",
            "likes": [],
            "dislikes": [],
            "first_seen": datetime.now().strftime("%Y-%m-%d"),
        }
        data = load_json(config.PROFILE_FILE, default)
        if not isinstance(data, dict):
            data = dict(default)
        # 确保所有字段存在
        for key, val in default.items():
            if key not in data:
                data[key] = val
        return data

    def _save_profile(self):
        """保存用户画像"""
        save_json(config.PROFILE_FILE, self.profile)

    def update_profile(self, key: str, val: Any):
        """更新画像字段"""
        with _json_lock:
            if key in self.profile:
                self.profile[key] = val
                self._save_profile()

    def add_like(self, item: str):
        """添加喜好（去重）"""
        with _json_lock:
            if item and item not in self.profile["likes"]:
                self.profile["likes"].append(item)
                self._save_profile()

    def add_dislike(self, item: str):
        """添加厌恶（去重）"""
        with _json_lock:
            if item and item not in self.profile["dislikes"]:
                self.profile["dislikes"].append(item)
                self._save_profile()

    def get_profile_summary(self) -> str:
        """获取画像摘要（喂给 AI）"""
        with _json_lock:
            parts = []
            if self.profile["name"]:
                parts.append(f"名字：{self.profile['name']}")
            if self.profile["job"]:
                parts.append(f"职业：{self.profile['job']}")
            if self.profile["likes"]:
                parts.append(f"喜好：{', '.join(self.profile['likes'][:5])}")
            if self.profile["dislikes"]:
                parts.append(f"厌恶：{', '.join(self.profile['dislikes'][:3])}")
        return "；".join(parts) if parts else "暂无了解"

    # ========================================================================
    # Memories（事件记忆）
    # ========================================================================

    def _load_memories(self) -> List[Dict]:
        """加载事件记忆"""
        data = load_json(config.MEMORIES_FILE, [])
        if not isinstance(data, list):
            data = []
        return data

    def _save_memories(self):
        """保存事件记忆"""
        save_json(config.MEMORIES_FILE, self.memories)

    def add_memory(self, content: str, mem_type: str = "general"):
        """添加记忆（超 200 截尾）"""
        with _json_lock:
            now = datetime.now()
            memory = {
                "content": content,
                "type": mem_type,
                "time": now.strftime("%Y-%m-%d %H:%M:%S"),
                "date": now.strftime("%Y-%m-%d"),
            }
            self.memories.append(memory)

            # 超 200 条截尾
            if len(self.memories) > config.MAX_MEMORIES:
                self.memories = self.memories[-config.MAX_MEMORIES:]

            self._save_memories()

    def get_recent_memories(self, n: int = 5) -> List[Dict]:
        """获取最近 n 条记忆（返回新列表副本，防止外部修改内部状态）"""
        with _json_lock:
            if n <= 0:
                return []
            return list(self.memories[-n:])

    def get_memory_summary(self) -> str:
        """获取记忆摘要（最近 5 条，喂给 AI）"""
        recent = self.get_recent_memories(config.MEMORY_SUMMARY_COUNT)
        if not recent:
            return "暂无回忆"
        return "\n".join([f"- {m['content']}（{m['time']}）" for m in recent])

    # ========================================================================
    # Stats（统计数据）
    # ========================================================================

    def _load_stats(self) -> Dict:
        """加载统计数据"""
        default = {
            "total_work_minutes": 0,
            "total_slack_minutes": 0,
            "total_slack_count": 0,
            "total_fed_files": 0,
            "total_chats": 0,
            "last_active_date": datetime.now().strftime("%Y-%m-%d"),
            "companion_days": 1,
            "hunger": None,
            "mood": None,
            "last_seen": None,
        }
        data = load_json(config.STATS_FILE, default)
        if not isinstance(data, dict):
            data = dict(default)
        # 确保所有字段存在
        for key, val in default.items():
            if key not in data:
                data[key] = val
        return data

    def _save_stats(self):
        """保存统计数据"""
        save_json(config.STATS_FILE, self.stats)

    def _check_new_day(self):
        """检查新的一天，更新陪伴天数"""
        today = datetime.now().strftime("%Y-%m-%d")
        if self.stats["last_active_date"] != today:
            try:
                first_seen = datetime.strptime(str(self.profile["first_seen"]), "%Y-%m-%d")
                today_dt = datetime.strptime(today, "%Y-%m-%d")
                # 系统时钟回拨会导致负数，保底为 1
                delta_days = (today_dt - first_seen).days + 1
                self.stats["companion_days"] = max(1, delta_days)
            except (ValueError, TypeError) as e:
                print(f"[storage] 解析 first_seen 失败，保留原 companion_days: {e}")
                self.stats["companion_days"] = max(1, int(self.stats.get("companion_days", 1) or 1))
            self.stats["last_active_date"] = today
            self._save_stats()

    def add_work_time(self, minutes: int):
        """增加工作时间"""
        with _json_lock:
            self.stats["total_work_minutes"] += minutes
            self._check_new_day()
            self._save_stats()

    def add_slack_time(self, minutes: int):
        """增加摸鱼时间"""
        with _json_lock:
            self.stats["total_slack_minutes"] += minutes
            self.stats["total_slack_count"] += 1
            self._check_new_day()
            self._save_stats()

    def add_feed(self, count: int = 1):
        """增加投喂次数"""
        with _json_lock:
            self.stats["total_fed_files"] += count
            self._check_new_day()
            self._save_stats()

    def add_chat(self):
        """增加聊天次数"""
        with _json_lock:
            self.stats["total_chats"] += 1
            self._check_new_day()
            self._save_stats()

    def get_stats_summary(self) -> str:
        """获取统计摘要（喂给 AI）"""
        with _json_lock:
            return (
                f"陪伴 {self.stats['companion_days']} 天，"
                f"投喂 {self.stats['total_fed_files']} 次，"
                f"聊天 {self.stats['total_chats']} 次，"
                f"工作 {self.stats['total_work_minutes']} 分钟"
            )

    # ========================================================================
    # Chat History（聊天历史）
    # ========================================================================

    def _load_chat_history(self) -> List[Dict]:
        """加载聊天历史"""
        data = load_json(config.CHAT_HISTORY_FILE, [])
        if not isinstance(data, list):
            data = []
        return data

    def _save_chat_history(self):
        """保存聊天历史"""
        save_json(config.CHAT_HISTORY_FILE, self.chat_history)

    def add_chat_message(self, role: str, content: str):
        """添加聊天消息"""
        with _json_lock:
            self.chat_history.append({"role": role, "content": content})

            # 超 20 条截尾
            if len(self.chat_history) > config.MAX_CHAT_HISTORY:
                self.chat_history = self.chat_history[-config.MAX_CHAT_HISTORY:]

            self._save_chat_history()

    def get_recent_chat_history(self, n: int = 10) -> List[Dict]:
        """获取最近 n 条聊天历史（发给 API，返回新列表副本）"""
        with _json_lock:
            if n <= 0:
                return []
            return list(self.chat_history[-n:])

    # ========================================================================
    # Vitals（饥饿/心情持久化）
    # ========================================================================

    def save_vitals(self, hunger: float, mood: float):
        """保存当前饥饿/心情值 + 时间戳"""
        with _json_lock:
            self.stats["hunger"] = hunger
            self.stats["mood"] = mood
            self.stats["last_seen"] = time.time()
            self._save_stats()

    def load_vitals(self) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        """加载上次退出时的饥饿/心情值 + 时间戳"""
        with _json_lock:
            return (
                self.stats.get("hunger"),
                self.stats.get("mood"),
                self.stats.get("last_seen"),
            )

    def restore_vitals(self) -> Tuple[float, float]:
        """
        恢复饥饿/心情值（离线 1% 衰减）
        返回 (hunger, mood)
        恢复后立即落盘，避免启动后崩溃导致下次重复衰减
        """
        last_hunger, last_mood, last_seen = self.load_vitals()

        # 首次启动
        if last_hunger is None or last_mood is None or last_seen is None:
            hunger = config.HUNGER_MAX
            mood = config.MOOD_MAX
        else:
            # 计算离线时长
            offline = max(0, time.time() - last_seen)
            # 离线按 1% 速率衰减
            hunger = last_hunger - offline * config.HUNGER_DEC_PER_SEC * 0.01
            mood = last_mood - offline * config.MOOD_DEC_PER_SEC * 0.01

        # clamp 到 [0, MAX]，防止手改 stats.json 写入越界值
        hunger = max(0.0, min(config.HUNGER_MAX, hunger))
        mood = max(0.0, min(config.MOOD_MAX, mood))

        # 立即落盘：刷新 last_seen，避免启动后崩溃导致下次重复衰减
        self.save_vitals(hunger, mood)

        return (hunger, mood)

    # ========================================================================
    # 饮食日记（Belly Log）
    # ========================================================================

    def _load_belly_log(self) -> List[Dict]:
        """加载饮食日记"""
        data = load_json(config.BELLY_LOG_FILE, [])
        if not isinstance(data, list):
            data = []
        return data

    def _save_belly_log(self):
        """保存饮食日记"""
        save_json(config.BELLY_LOG_FILE, self.belly_log)

    def append_belly_log(self, name: str, origin_path: str, belly_path: str = "", recycled: bool = True):
        """
        添加饮食记录
        name: 文件名
        origin_path: 原始路径
        belly_path: 肚子里的路径（已废弃，保留字段）
        recycled: 是否成功送入回收站
        """
        with _json_lock:
            entry = {
                "name": name,
                "origin_path": origin_path,
                "belly_path": belly_path,
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "recycled": recycled,
            }
            self.belly_log.append(entry)
            self._save_belly_log()

    def get_belly_log(self) -> List[Dict]:
        """获取饮食日记（返回新列表副本）"""
        with _json_lock:
            return list(self.belly_log)

    def clear_belly_log(self):
        """清空饮食日记（只清日志，回收站文件不受影响）"""
        with _json_lock:
            self.belly_log = []
            self._save_belly_log()

    # ========================================================================
    # 外观设置（Appearance Settings）
    # ========================================================================

    def _load_appearance(self) -> Dict:
        """加载外观设置"""
        default = {
            "opacity": 100,  # 透明度百分比
            "scale": 100,    # 大小百分比
        }
        data = load_json(config.CONFIG_FILE, default)
        if not isinstance(data, dict):
            data = dict(default)
        # 确保字段存在
        for key, val in default.items():
            if key not in data:
                data[key] = val
        return data

    def save_appearance(self, opacity: int, scale: int):
        """保存外观设置（clamp 到合法范围）"""
        data = {
            "opacity": _clamp_appearance_value(opacity, 30, 100),
            "scale": _clamp_appearance_value(scale, 50, 150),
        }
        save_json(config.CONFIG_FILE, data)

    def load_appearance(self) -> Tuple[int, int]:
        """加载外观设置，返回 (opacity, scale)，并 clamp 防止手改 config.json 越界"""
        data = self._load_appearance()
        opacity = _clamp_appearance_value(data.get("opacity", 100), 30, 100)
        scale = _clamp_appearance_value(data.get("scale", 100), 50, 150)
        return (opacity, scale)


# ============================================================================
# 辅助函数
# ============================================================================

def _clamp_appearance_value(value: Any, lo: int, hi: int) -> int:
    """把外观值 clamp 到 [lo, hi] 整数范围，非法类型回退到 hi"""
    try:
        v = int(value)
    except (ValueError, TypeError):
        return hi
    return max(lo, min(hi, v))


# ============================================================================
# 全局实例（双重检查锁，线程安全）
# ============================================================================

_memory_manager: Optional[MemoryManager] = None
_singleton_lock = threading.Lock()


def get_memory_manager() -> MemoryManager:
    """获取全局 MemoryManager 实例（线程安全单例，双重检查锁）"""
    global _memory_manager
    if _memory_manager is None:
        with _singleton_lock:
            if _memory_manager is None:
                _memory_manager = MemoryManager()
    return _memory_manager


# ============================================================================
# API Key 持久化（XOR 混淆，非明文存储）
# ============================================================================

# 混淆用密钥种子（基于机器名 + 固定盐，让 Key 在不同机器上不可互换）
_SECRET_SALT = "MamboZai_v1_2026"

# secrets.json 内部结构：
# {
#   "key_b64": "<XOR+base64 混淆后的 API Key>",
#   "api_url": "<明文 API URL>",      # 自定义端点（OpenAI/MiniMax 兼容协议）
#   "model":   "<明文模型名>"          # 自定义模型名
# }


def _get_machine_seed() -> bytes:
    """生成机器相关种子，用于 XOR 混淆"""
    machine = os.environ.get("COMPUTERNAME", "default") or "default"
    user = os.environ.get("USERNAME", "user") or "user"
    raw = f"{machine}:{user}:{_SECRET_SALT}"
    return hashlib.sha256(raw.encode("utf-8")).digest()  # 32 字节


def _xor_bytes(data: bytes, key: bytes) -> bytes:
    """XOR 字节流（可逆）"""
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def _load_secrets() -> Dict:
    """读取 secrets.json 全部内容（线程安全）"""
    secrets_path = os.path.join(config.DATA_DIR, "secrets.json")
    with _json_lock:
        if not os.path.exists(secrets_path):
            return {}
        try:
            with open(secrets_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            if not isinstance(payload, dict):
                return {}
            return payload
        except Exception as e:
            print(f"[storage] 读取 secrets 失败: {e}")
            return {}


def _save_secrets(payload: Dict) -> bool:
    """原子写 secrets.json（线程安全）"""
    secrets_path = os.path.join(config.DATA_DIR, "secrets.json")
    with _json_lock:
        tmp_path = f"{secrets_path}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, secrets_path)
            return True
        except Exception as e:
            print(f"[storage] 保存 secrets 失败: {e}")
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except Exception:
                pass
            return False


def save_api_key(api_key: str) -> bool:
    """
    保存 API Key 到 secrets.json（XOR + base64 混淆）
    输入空串等价于删除；保留 secrets.json 中其他字段（api_url/model）
    """
    api_key = (api_key or "").strip()
    payload = _load_secrets()
    if api_key:
        enc = _xor_bytes(api_key.encode("utf-8"), _get_machine_seed())
        payload["key_b64"] = base64.b64encode(enc).decode("ascii")
    else:
        payload.pop("key_b64", None)
    return _save_secrets(payload)


def load_api_key() -> str:
    """从 secrets.json 读取 API Key，失败或无文件返回空串"""
    payload = _load_secrets()
    b64 = payload.get("key_b64", "")
    if not b64:
        return ""
    try:
        enc = base64.b64decode(b64)
        dec = _xor_bytes(enc, _get_machine_seed())
        return dec.decode("utf-8", errors="replace")
    except Exception as e:
        print(f"[storage] 解析 API Key 失败: {e}")
        return ""


def save_ai_config(api_url: str, model: str) -> bool:
    """
    保存 AI 服务配置（API URL + 模型名）到 secrets.json
    非敏感信息，明文存储；保留 key_b64 等其他字段
    """
    payload = _load_secrets()
    payload["api_url"] = (api_url or "").strip()
    payload["model"] = (model or "").strip()
    return _save_secrets(payload)


def load_ai_config() -> Tuple[str, str]:
    """
    读取 AI 服务配置
    返回 (api_url, model)；缺失字段返回空串，由调用方决定是否回退到默认值
    """
    payload = _load_secrets()
    api_url = (payload.get("api_url") or "").strip()
    model = (payload.get("model") or "").strip()
    return (api_url, model)
