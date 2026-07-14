# -*- coding: utf-8 -*-
"""
曼波仔 MamboZai - AI 对话模块（阶段 6）
异步 MiniMax 调用 + 聊天窗口 + 记忆/画像提取
"""

import re
import threading
import time
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTextEdit, QLineEdit,
    QPushButton, QLabel
)
from PyQt5.QtCore import QObject, pyqtSignal, Qt
from PyQt5.QtGui import QFont

from . import config
from .storage import MemoryManager
from .behavior_sensor import BehaviorSensor

# 防御式导入 requests
try:
    import requests
except ImportError:
    requests = None


# ============================================================================
# 正则：剥离  IMDict 标签（坑1）
# ============================================================================

_THINK_RE = re.compile(r" IMDict.*? IMDict:", re.DOTALL)

# 正则：提取记忆标签
_MEMORY_RE = re.compile(r"\[记忆:(.+?)\]")


def _is_minimax_api(api_url: str) -> bool:
    """
    判断 API URL 是否是 MiniMax 端点
    MiniMax 端点支持 thinking 字段（关闭 thinking 可节省 tokens）；
    其他 OpenAI 兼容 API 不识别该字段，会返回 400 错误
    """
    if not api_url:
        return False
    return "minimax" in api_url.lower()


def _build_request_body(api_url: str, model: str, messages: list,
                        max_tokens: int) -> dict:
    """
    构建 API 请求体
    - MiniMax 端点：带 thinking: {type: disabled} 关闭 thinking，节省 tokens
    - 其他端点：不带 thinking 字段，避免 400 错误
    """
    body = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
    }
    if _is_minimax_api(api_url):
        body["thinking"] = {"type": "disabled"}
    return body

# 画像提取分隔符
_SEPS = ["，", ",", "。", "！", " ", "的", ";", "；", "~"]


def _cut(s: str, max_len: int) -> str:
    """
    画像提取辅助函数（坑3）
    先按分隔符截断到第一段，再判长度
    """
    s = s.strip().rstrip("。，！~;；")
    for sep in _SEPS:
        if sep in s:
            s = s[:s.find(sep)]
            break
    s = s.strip().rstrip("。，！~;；")
    return s if (s and len(s) <= max_len) else ""


# ============================================================================
# AIChatWorker - 异步 AI 对话（铁律：绝不阻塞 GUI 线程）
# ============================================================================

class AIChatWorker(QObject):
    """
    AI 对话 Worker
    把 API 调用放进 daemon threading.Thread，结果通过 Qt 信号回传主线程
    """
    
    # 信号
    reply_ready = pyqtSignal(str)      # 回复完成
    error_ready = pyqtSignal(str)      # 发生错误
    thinking_started = pyqtSignal()    # 开始思考
    thinking_finished = pyqtSignal()   # 思考结束
    
    def __init__(self, memory: MemoryManager, sensor: BehaviorSensor, parent=None):
        super().__init__(parent)
        self.memory = memory
        self.sensor = sensor
    
    def chat(self, user_text: str):
        """
        发起聊天（异步）
        1. 第一轮：正常聊天
        2. 第二轮：独立提取记忆（坑2）
        """
        if requests is None:
            self.reply_ready.emit("曼波仔还没学会说话呢～（缺少 requests 库）")
            return

        # 动态读取 AI 配置（GUI 配置后立即生效，无需重启）
        api_url, api_key, model = config.get_ai_config()
        if not api_key:
            # 没有 API Key，降级为罐头回复
            self.reply_ready.emit(self._canned_reply(user_text))
            return

        # 启动 daemon 线程
        thread = threading.Thread(
            target=self._chat_thread,
            args=(user_text, api_url, api_key, model),
            daemon=True
        )
        self.thinking_started.emit()
        thread.start()
    
    def _safe_emit(self, signal_name, *args):
        """安全 emit：worker 被 Qt 销毁时不崩线程（用名字访问信号，避免参数求值阶段抛异常）"""
        try:
            getattr(self, signal_name).emit(*args)
        except (RuntimeError, AttributeError):
            # C++ 对象已删除（对话框已关闭销毁），静默放弃
            pass

    def _chat_thread(self, user_text: str, api_url: str, api_key: str, model: str):
        """聊天线程（在后台执行）"""
        try:
            # ---- 第一轮：正常聊天 ----
            system_prompt = self._build_system_prompt()

            # 构建消息列表
            messages = [{"role": "system", "content": system_prompt}]
            messages.extend(self.memory.get_recent_chat_history(config.API_CHAT_HISTORY_COUNT))
            messages.append({"role": "user", "content": user_text})

            # 调用 API
            resp = requests.post(
                api_url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=_build_request_body(api_url, model, messages, 150),
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()
            reply = data["choices"][0]["message"]["content"].strip()

            # ★ 坑1：防御性剥离  IMDict 标签
            reply = _THINK_RE.sub("", reply).strip()

            if not reply:
                reply = "曼波仔走神了...再说一次嘛～(｡•́︿•̀｡)"

            # 保存聊天历史
            self.memory.add_chat_message("user", user_text)
            self.memory.add_chat_message("assistant", reply)
            self.memory.add_chat()

            # 发送回复（安全 emit，防 worker 被销毁后崩线程）
            self._safe_emit('reply_ready', reply)

            # ---- 第二轮：独立提取记忆（坑2） ----
            self._extract_memory(user_text, api_url, api_key, model)

        except Exception as e:
            self._safe_emit('error_ready', f"曼波仔脑子卡住了...{e}")
            # API 失败时 pop 掉刚追加的 user 消息（避免 dangling 上下文）
            if self.memory.chat_history and self.memory.chat_history[-1]["role"] == "user":
                self.memory.chat_history.pop()
        finally:
            self._safe_emit('thinking_finished')
    
    def _build_system_prompt(self) -> str:
        """构建系统提示词（含动态上下文）"""
        parts = [config.MANBO_SYSTEM_PROMPT]
        
        # 动态上下文
        parts.append(f"\n【你对用户的了解】{self.memory.get_profile_summary()}")
        parts.append(f"【你们的回忆】{self.memory.get_memory_summary()}")
        parts.append(f"【陪伴数据】{self.memory.get_stats_summary()}")
        
        if self.sensor:
            parts.append(f"【用户当前状态】{self.sensor.get_current_status()}")
        
        # 记忆机制说明（虽然实际用第二轮提取，但保留以兼容）
        parts.append("\n【重要·记忆机制】如果从用户的话里了解到新信息，请在回复末尾加上标签：[记忆:提取的信息]")
        
        return "\n".join(parts)
    
    def _extract_memory(self, user_text: str, api_url: str, api_key: str, model: str):
        """
        ★★ 坑2：独立第二轮提取调用
        比边聊天边自加标签稳定得多
        """
        try:
            ex_resp = requests.post(
                api_url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=_build_request_body(
                    api_url, model,
                    [
                        {
                            "role": "system",
                            "content": (
                                "你是信息提取器。从用户的话里提取你了解到的关于用户的信息"
                                "(名字/职业/喜好/作息等)。只返回 [记忆:提取的内容] 或 [记忆:无]，"
                                "不要任何其他文字。"
                            ),
                        },
                        {"role": "user", "content": f"用户说：{user_text}"},
                    ],
                    80,
                ),
                timeout=15,
            )
            ex_resp.raise_for_status()
            ex_data = ex_resp.json()
            ex_reply = ex_data["choices"][0]["message"]["content"].strip()
            
            # 解析记忆标签
            if "[记忆:" in ex_reply:
                m = _MEMORY_RE.search(ex_reply)
                if m:
                    content = m.group(1).strip()
                    if content and content != "无":
                        self.memory.add_memory(content, "chat")
                        self._try_update_profile(content)
        except Exception:
            # 提取失败不影响聊天
            pass
    
    def _try_update_profile(self, content: str):
        """
        ★★★ 坑3：画像提取启发式
        必须先按分隔符截断到第一段，再判长度
        """
        profile = self.memory.profile
        
        # ---- 名字提取 ----
        if not profile.get("name"):
            name_patterns = ["叫", "名字是", "我是", "名字"]
            for pat in name_patterns:
                if pat in content:
                    idx = content.find(pat) + len(pat)
                    name_candidate = _cut(content[idx:], 10)
                    if name_candidate:
                        self.memory.update_profile("name", name_candidate)
                        break
        
        # ---- 职业提取 ----
        if not profile.get("job"):
            job_patterns = ["职业是", "工作是", "做"]
            for pat in job_patterns:
                if pat in content:
                    idx = content.find(pat) + len(pat)
                    job_candidate = _cut(content[idx:], 10)
                    if job_candidate:
                        self.memory.update_profile("job", job_candidate)
                        break
            
            # 直接命中关键词
            if not profile.get("job"):
                job_keywords = ["程序员", "设计师", "学生", "老师", "工程师", "产品经理"]
                for kw in job_keywords:
                    if kw in content:
                        self.memory.update_profile("job", kw)
                        break
        
        # ---- 喜好提取 ----
        like_patterns = ["喜欢", "爱吃", "爱喝", "最喜欢"]
        for pat in like_patterns:
            if pat in content:
                idx = content.find(pat) + len(pat)
                like_candidate = _cut(content[idx:], 15)
                if like_candidate:
                    self.memory.add_like(like_candidate)
                    break
    
    def _canned_reply(self, user_text: str) -> str:
        """没有 API Key 时的罐头回复"""
        import random
        replies = [
            "曼波曼波～（曼波仔还没配 API Key 呢）",
            "哈基米！你说啥？（没联网，听不见～）",
            "翻车鱼！曼波仔脑子没通电～",
            "诶嘿嘿～（先配 MINIMAX_API_KEY 嘛）",
        ]
        return random.choice(replies)


# ============================================================================
# MonologueWorker - 异步 AI 生成气泡独白（接入 API Key 后气泡内容用 AI 生成）
# ============================================================================

# 各事件对应的 prompt 描述，让 AI 按场景生成符合曼波性格的短句
_MONOLOGUE_PROMPTS = {
    "idle":       "曼波正在发呆/闲逛，随口说一句自言自语",
    "hungry":     "曼波肚子饿了，向主人撒娇要吃的",
    "eating":     "曼波正在吃东西，开心地哼哼",
    "happy":      "曼波心情超好，蹦蹦跳跳地说一句",
    "mood_high":  "曼波心情很好，开心地说一句",
    "mood_low":   "曼波心情低落，委屈巴巴地说一句",
    "pet":        "主人刚摸了曼波的头，曼波舒服地说一句",
    "time_morning": "现在是早上，曼波跟主人问早安",
    "time_lunch":   "现在是中午，曼波提醒主人吃饭",
    "time_night":   "现在是深夜，曼波提醒主人休息",
    "feed":       "主人刚投喂了曼波，曼波表示感谢",
    "feed_reject":"主人投喂了曼波不能吃的东西（如exe），曼波嫌弃地拒绝",
    "seek":       "曼波饿了正在找吃的，自言自语",
    # 用户行为事件
    "start_work_code": "主人开始写代码了，曼波在旁边加油",
    "start_work":      "主人开始工作了，曼波加油鼓励",
    "start_slack":     "主人开始摸鱼了，曼波调侃一句",
    "work_long":       "主人连续工作太久了，曼波担心地劝他休息",
    "slack_long":      "主人连续摸鱼太久了，曼波催他回去干活",
    "away":            "主人离开了电脑，曼波自言自语说要睡觉",
    "back":            "主人回来了，曼波高兴地打招呼",
    # 动作反馈
    "drag_start": "曼波被主人拎起来了，惊慌地喊一句",
    "drag_end":   "曼波被放下了，松了一口气",
    "pet_no_chants": "主人摸了曼波的头，曼波舒服地说一句",
    "companion_days": "曼波感叹和主人在一起的天数",
    # 启动问候
    "first_meet": "曼波第一次见到主人，开心地自我介绍",
    # 睡眠
    "sleep": "曼波要睡觉了，说一句晚安",
    # 食物文件夹
    "food_folder_added": "主人设置了新的食物文件夹，曼波开心地记住了",
    "food_folder_duplicate": "主人设置了已经加过的食物文件夹，曼波提醒已经加过了",
}

# 缓存最近一次生成结果 + 防并发：同事件类型 15 秒内不重复请求
_last_chant_time = {}
_CHANT_COOLDOWN_SEC = 15.0


class MonologueWorker(QObject):
    """
    AI 独白生成 Worker
    - 接入 API Key 时：异步调用 AI 生成短句，通过 chant_ready 信号回传
    - 无 API Key / 失败 / 冷却中：直接用 fallback 罐头回复（同步 emit）
    - 不阻塞 GUI
    """

    chant_ready = pyqtSignal(str, str)  # (event_type, text)

    def __init__(self, memory: MemoryManager, sensor: BehaviorSensor, parent=None):
        super().__init__(parent)
        self.memory = memory
        self.sensor = sensor

    def generate(self, event_type: str, fallback_text: str, context: str = ""):
        """
        请求生成一句气泡文字
        - 有 API Key 且不在冷却：异步调 AI
        - 否则：立即用 fallback_text 回退
        - context: 附加上下文（如"已连续工作 35 分钟"），拼入 prompt
        """
        # 动态读取 AI 配置（GUI 改完立即生效）
        api_url, api_key, model = config.get_ai_config()
        # 无 API Key → 直接回退
        if not api_key or requests is None:
            self.chant_ready.emit(event_type, fallback_text)
            return

        # 同事件冷却，避免气泡频繁时 API 调用炸刷
        now = time.time()
        last = _last_chant_time.get(event_type, 0)
        if now - last < _CHANT_COOLDOWN_SEC:
            self.chant_ready.emit(event_type, fallback_text)
            return
        _last_chant_time[event_type] = now

        # 启动后台线程
        thread = threading.Thread(
            target=self._gen_thread,
            args=(event_type, api_url, api_key, model, fallback_text, context),
            daemon=True,
        )
        thread.start()

    def _gen_thread(self, event_type: str, api_url: str, api_key: str, model: str,
                    fallback_text: str, context: str = ""):
        """后台线程：调用 AI 生成一句独白"""
        try:
            desc = _MONOLOGUE_PROMPTS.get(event_type, "曼波随口说一句")
            # 构建上下文
            context_parts = [config.MANBO_SYSTEM_PROMPT]
            context_parts.append(f"【你对用户的了解】{self.memory.get_profile_summary()}")
            if self.sensor:
                context_parts.append(f"【用户当前状态】{self.sensor.get_current_status()}")
            scene = f"\n场景：{desc}"
            if context:
                scene += f"\n附加信息：{context}"
            scene += (
                "\n请以曼波仔的口吻说一句话（不超过 25 字，含颜文字），"
                "只返回这句话本身，不要任何解释或标签。"
            )
            context_parts.append(scene)
            system_prompt = "\n".join(context_parts)

            resp = requests.post(
                api_url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=_build_request_body(
                    api_url, model,
                    [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": "说一句～"},
                    ],
                    60,
                ),
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"].strip()
            # 防御性剥离  IMDict
            text = _THINK_RE.sub("", text).strip()
            # 去掉可能的引号包裹
            text = text.strip("\"'""''")
            # 长度兜底：太长截断，空则回退
            if not text:
                text = fallback_text
            elif len(text) > 40:
                text = text[:40]
            self._safe_emit(event_type, text)
        except Exception:
            # 任何失败都回退到罐头，不崩
            self._safe_emit(event_type, fallback_text)

    def _safe_emit(self, event_type: str, text: str):
        """安全 emit：worker 被销毁时不崩"""
        try:
            self.chant_ready.emit(event_type, text)
        except RuntimeError:
            pass


# ============================================================================
# test_connection - 测试 AI 服务连接（用于设置窗口）
# ============================================================================

def test_connection(api_url: str, api_key: str, model: str) -> tuple:
    """
    测试 AI 服务连接是否可用
    同步调用，建议放在子线程中执行，避免阻塞 GUI
    返回 (success: bool, message: str)
    兼容 OpenAI / MiniMax / DeepSeek / 智谱 / Moonshot 等标准协议端点
    """
    if requests is None:
        return (False, "缺少 requests 库，请先安装：pip install requests")
    if not api_url:
        return (False, "API URL 为空")
    if not api_key:
        return (False, "API Key 为空")
    if not model:
        return (False, "模型名为空")

    # 自动补全 /chat/completions 后缀
    api_url = config._normalize_api_url(api_url)

    try:
        resp = requests.post(
            api_url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=_build_request_body(
                api_url, model,
                [{"role": "user", "content": "你好"}],
                16,
            ),
            timeout=15,
        )
        # 非 2xx → 提取服务端错误信息
        if resp.status_code >= 400:
            err_msg = _extract_error_message(resp)
            return (False, f"HTTP {resp.status_code}：{err_msg}")

        data = resp.json()
        # 兼容 OpenAI / MiniMax 标准响应结构
        choices = data.get("choices") or []
        if not choices:
            return (False, f"响应缺少 choices 字段：{str(data)[:200]}")
        reply = choices[0].get("message", {}).get("content", "")
        return (True, f"连接成功！模型 {model} 回复：{reply}")
    except requests.exceptions.ConnectionError as e:
        return (False, f"网络连接失败：{e}")
    except requests.exceptions.Timeout:
        return (False, "请求超时（15 秒）")
    except Exception as e:
        return (False, f"未知错误：{e}")


def _extract_error_message(resp) -> str:
    """
    从 HTTP 错误响应中提取人类可读的错误信息
    兼容各种 API 的错误格式：
      - OpenAI / DeepSeek / Moonshot: {"error": {"message": "...", "type": "..."}}
      - 智谱 GLM: {"error": {"code": "...", "message": "..."}}
      - MiniMax: {"base_resp": {"status_code": ..., "status_msg": "..."}}
      - Anthropic: {"type": "error", "error": {"type": "...", "message": "..."}}
      - 某些 API: {"message": "..."}
      - FastAPI: {"detail": "..."}
    """
    # 1. 先尝试解析 JSON
    try:
        err_data = resp.json()
    except Exception:
        # 非 JSON 响应（如 HTML 错误页 404），直接返回文本前 200 字符
        return (resp.text or "")[:200]

    # 2. 按优先级提取错误信息
    # OpenAI 风格：err_data["error"]["message"]
    err = err_data.get("error")
    if isinstance(err, dict):
        msg = err.get("message") or err.get("msg") or err.get("detail")
        if msg:
            return str(msg)
        # 整个 error dict 转字符串
        return str(err)[:200]
    if isinstance(err, str) and err:
        return err

    # MiniMax 风格：err_data["base_resp"]["status_msg"]
    base_resp = err_data.get("base_resp")
    if isinstance(base_resp, dict):
        msg = base_resp.get("status_msg") or base_resp.get("message")
        if msg:
            return str(msg)

    # 顶层 message / detail / msg
    for key in ("message", "detail", "msg", "error_msg"):
        v = err_data.get(key)
        if isinstance(v, str) and v:
            return v
        if isinstance(v, dict):
            inner = v.get("message") or v.get("msg")
            if inner:
                return str(inner)

    # 3. 都没匹配，返回原始 JSON 前 200 字符
    return str(err_data)[:200]


# ============================================================================
# ChatDialog - 聊天窗口 UI
# ============================================================================

class ChatDialog(QDialog):
    """
    聊天窗口
    380×480，奶油背景 + 粉边框
    """
    
    def __init__(self, memory: MemoryManager, sensor: BehaviorSensor, parent=None):
        super().__init__(parent)
        self.memory = memory
        self.sensor = sensor
        
        # 窗口属性
        self.setWindowTitle("💬 和曼波仔聊天")
        self.setWindowFlags(
            Qt.Window |
            Qt.WindowMinMaxButtonsHint
        )
        self.resize(380, 480)
        self.setMinimumSize(300, 380)
        
        # 样式
        self.setStyleSheet("""
            QDialog {
                background-color: #FFF8E7;
                border: 2px solid #FF9EC4;
                border-radius: 10px;
            }
            QTextEdit {
                background-color: #FFFFFF;
                border: 1px solid #FFB6C1;
                border-radius: 5px;
                padding: 8px;
                font-size: 13px;
            }
            QLineEdit {
                border: 1px solid #FFB6C1;
                border-radius: 5px;
                padding: 6px;
                font-size: 13px;
            }
            QPushButton {
                background-color: #FFD93D;
                border: none;
                border-radius: 5px;
                padding: 6px 12px;
                font-size: 13px;
                font-weight: bold;
                color: #3A2E3F;
            }
            QPushButton:hover {
                background-color: #FFC93D;
            }
            QPushButton:disabled {
                background-color: #DDD;
            }
        """)
        
        # 布局
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)
        
        # 标题
        title = QLabel("💬 和曼波仔聊天")
        title.setStyleSheet("""
            font-size: 16px;
            font-weight: bold;
            color: #E84A8A;
        """)
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        
        # 聊天历史显示
        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        self._load_history()
        layout.addWidget(self.chat_display)
        
        # 输入区域
        input_layout = QHBoxLayout()

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("说点什么吧～")
        self.input_box.returnPressed.connect(self._send_message)
        input_layout.addWidget(self.input_box)

        self.send_btn = QPushButton("发送")
        self.send_btn.setAutoDefault(False)  # 防 Enter 触发 accept
        self.send_btn.clicked.connect(self._send_message)
        input_layout.addWidget(self.send_btn)

        layout.addLayout(input_layout)

        # 关闭按钮
        close_btn = QPushButton("❌ 关闭")
        close_btn.setAutoDefault(False)  # 防 Enter 触发 accept
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)
        
        # 创建 Worker
        self.worker = AIChatWorker(memory, sensor, self)
        self.worker.reply_ready.connect(self._on_reply)
        self.worker.error_ready.connect(self._on_error)
        self.worker.thinking_started.connect(self._on_thinking_started)
        self.worker.thinking_finished.connect(self._on_thinking_finished)
        
        # 焦点设到输入框，防止按钮获得焦点后按空格触发点击
        self.input_box.setFocus()
    
    def showEvent(self, event):
        """每次显示时把焦点设到输入框"""
        self.input_box.setFocus()
        super().showEvent(event)
    
    def _load_history(self):
        """加载聊天历史（分层气泡：用户靠右绿，AI 靠左粉）"""
        history = self.memory.get_recent_chat_history(20)
        if not history:
            self.chat_display.setHtml("""
                <div style='text-align: center; color: #999; padding: 20px;'>
                    <p>还没有聊天记录呢～</p>
                    <p>开始聊天吧！</p>
                </div>
            """)
            return

        self.chat_display.clear()
        for msg in history:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            self._append_message_internal(role, content)

    def _append_message_internal(self, role: str, content: str):
        """内部：插入一条分层气泡消息"""
        safe = (content
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace("\n", "<br>"))

        if role == "user":
            # 用户：靠右，绿色气泡
            bubble = (
                f"<table width='100%' cellspacing='0' cellpadding='0'>"
                f"<tr><td width='20%'></td>"  # 左留白
                f"<td width='80%' align='right'>"
                f"<div style='display:inline-block; text-align:left;"
                f" background-color: #DCF8C6;"
                f" border: 2px solid #56B870;"
                f" border-radius: 10px;"
                f" padding: 8px 12px;"
                f" margin: 4px 0;'>"
                f"<b style='color: #2D7A4F;'>你</b><br>"
                f"<span style='color: #1A4D2E;'>{safe}</span>"
                f"</div></td></tr></table>"
            )
        else:
            # AI：靠左，粉色气泡
            bubble = (
                f"<table width='100%' cellspacing='0' cellpadding='0'>"
                f"<tr><td width='80%'>"
                f"<div style='display:inline-block;"
                f" background-color: #FFE4EC;"
                f" border: 2px solid #E84A8A;"
                f" border-radius: 10px;"
                f" padding: 8px 12px;"
                f" margin: 4px 0;'>"
                f"<b style='color: #E84A8A;'>曼波仔</b><br>"
                f"<span style='color: #3A2E3F;'>{safe}</span>"
                f"</div></td>"
                f"<td width='20%'></td></tr></table>"
            )

        cursor = self.chat_display.textCursor()
        cursor.movePosition(cursor.End)
        cursor.insertHtml(bubble)

    def keyPressEvent(self, event):
        """拦截 Enter/Space 键，防止 QDialog 默认行为关闭窗口"""
        from PyQt5.QtCore import Qt as _Qt
        if event.key() in (_Qt.Key_Return, _Qt.Key_Enter):
            # 如果焦点在输入框，发消息；否则不处理
            if self.input_box.hasFocus():
                self._send_message()
            event.accept()
            return
        if event.key() == _Qt.Key_Space:
            # Space 键不触发 QDialog 默认按钮行为
            event.accept()
            return
        super().keyPressEvent(event)
    
    def _send_message(self):
        """发送消息"""
        user_text = self.input_box.text().strip()
        if not user_text:
            return
        
        # 清空输入
        self.input_box.clear()
        
        # 显示用户消息
        self._append_message("你", user_text, "#56B870")
        
        # 发起聊天
        self.worker.chat(user_text)
    
    def _on_reply(self, reply: str):
        """收到回复"""
        self._append_message("曼波仔", reply, "#E84A8A")
    
    def _on_error(self, error: str):
        """发生错误"""
        self._append_message("系统", error, "#999")
    
    def _on_thinking_started(self):
        """开始思考"""
        self.send_btn.setEnabled(False)
        self.send_btn.setText("曼波思考中...")
        self.input_box.setEnabled(False)
    
    def _on_thinking_finished(self):
        """思考结束"""
        self.send_btn.setEnabled(True)
        self.send_btn.setText("发送")
        self.input_box.setEnabled(True)
    
    def _append_message(self, sender: str, content: str, color: str):
        """追加消息到显示区（转换为 role 调用分层气泡）"""
        role = "assistant" if "曼波" in sender else "user"
        self._append_message_internal(role, content)
        # 滚动到底部
        scrollbar = self.chat_display.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
