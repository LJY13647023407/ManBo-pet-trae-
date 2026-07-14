# -*- coding: utf-8 -*-
"""
曼波仔 MamboZai - 行为感知模块（阶段 5）
通过 Windows API 检测前台窗口 + 鼠标活动
"""

import ctypes
import ctypes.wintypes
import re
import time
from PyQt5.QtCore import QObject, QTimer, pyqtSignal

from . import config


# ============================================================================
# Windows API 定义
# ============================================================================

user32 = ctypes.windll.user32

# 获取前台窗口句柄
_GetForegroundWindow = user32.GetForegroundWindow
# 获取窗口标题
_GetWindowTextW = user32.GetWindowTextW
_GetWindowTextW.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.LPWSTR, ctypes.c_int]
_GetWindowTextW.restype = ctypes.c_int
# 获取鼠标位置
_GetCursorPos = user32.GetCursorPos


# ============================================================================
# 预编译正则（所有关键词合成一个 pattern，re.IGNORECASE）
# ============================================================================

_WORK_RE = re.compile(config.WORK_APPS_PATTERN, re.IGNORECASE)
_SLACK_RE = re.compile(config.SLACK_APPS_PATTERN, re.IGNORECASE)


# ============================================================================
# BehaviorSensor - 行为感知器
# ============================================================================

class BehaviorSensor(QObject):
    """
    行为感知器
    5 秒轮询一次，通过 Windows API 检测：
    1. 鼠标活动（静止超过 120 秒 → away；动了 → back）
    2. 前台窗口分类（工作/摸鱼/其他）
    3. 连续时长（工作超 10 分钟 → work_long；摸鱼超 5 分钟 → slack_long）
    """
    
    # 信号：event_triggered(str, str) → (事件类型, 详情)
    event_triggered = pyqtSignal(str, str)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        # 鼠标活动检测
        self._last_cursor_pos = self._get_cursor_pos()
        self._last_mouse_move_time = time.time()
        self.is_away = False  # 用户是否离开
        
        # 前台窗口分类
        self._current_category = "other"  # work / slack / other
        self._current_title = ""
        
        # 连续时长检测
        self.work_start_time = None      # 工作开始时间（用于半速衰减）
        self.slack_start_time = None     # 摸鱼开始时间
        self._category_start_time = time.time()  # 当前类别开始时间
        
        # 去重：同一事件只触发一次
        self._triggered = set()
        
        # 轮询定时器（5 秒）
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start(config.BEHAVIOR_POLL_INTERVAL)
    
    def _get_cursor_pos(self):
        """获取当前鼠标位置"""
        try:
            point = ctypes.wintypes.POINT()
            if _GetCursorPos(ctypes.byref(point)):
                return (point.x, point.y)
        except Exception:
            pass
        return (0, 0)
    
    def _get_foreground_window_title(self) -> str:
        """获取前台窗口标题"""
        try:
            hwnd = _GetForegroundWindow()
            if not hwnd:
                return ""
            buf = ctypes.create_unicode_buffer(256)
            length = _GetWindowTextW(hwnd, buf, 256)
            if length > 0:
                return buf.value
        except Exception:
            pass
        return ""
    
    def _classify_window(self, title: str) -> str:
        """
        分类前台窗口
        返回：work / slack / other
        """
        if not title:
            return "other"
        
        if _WORK_RE.search(title):
            return "work"
        elif _SLACK_RE.search(title):
            return "slack"
        else:
            return "other"
    
    def _poll(self):
        """5 秒轮询一次"""
        now = time.time()
        
        # ---- 1. 鼠标活动检测 ----
        current_pos = self._get_cursor_pos()
        if current_pos != self._last_cursor_pos:
            # 鼠标动了
            self._last_mouse_move_time = now
            self._last_cursor_pos = current_pos
            
            if self.is_away:
                # 从 away 恢复
                self.is_away = False
                self._trigger_event("back", "用户回来了")
        else:
            # 鼠标没动
            idle_duration = now - self._last_mouse_move_time
            if idle_duration >= config.MOUSE_IDLE_TIMEOUT and not self.is_away:
                self.is_away = True
                self._trigger_event("away", "用户离开了")
        
        # ---- 2. 前台窗口分类 ----
        title = self._get_foreground_window_title()
        category = self._classify_window(title)
        
        # 类别切换检测
        if category != self._current_category:
            old_category = self._current_category
            self._current_category = category
            self._category_start_time = now
            
            # 重置连续时长触发标记
            if "work_long" in self._triggered:
                self._triggered.discard("work_long")
            if "slack_long" in self._triggered:
                self._triggered.discard("slack_long")
            
            # 更新工作/摸鱼开始时间
            if category == "work":
                self.work_start_time = now
                self.slack_start_time = None
                self._trigger_event("start_work", f"用户开始工作：{title[:30]}")
            elif category == "slack":
                self.slack_start_time = now
                self.work_start_time = None
                self._trigger_event("start_slack", f"用户在摸鱼：{title[:30]}")
            else:
                self.work_start_time = None
                self.slack_start_time = None
        
        # ---- 3. 连续时长检测 ----
        category_duration = now - self._category_start_time
        
        # 工作超 10 分钟
        if category == "work" and category_duration >= config.WORK_LONG_TIMEOUT:
            if "work_long" not in self._triggered:
                self._triggered.add("work_long")
                minutes = int(category_duration / 60)
                self._trigger_event("work_long", f"已连续工作 {minutes} 分钟")
        
        # 摸鱼超 5 分钟
        if category == "slack" and category_duration >= config.SLACK_LONG_TIMEOUT:
            if "slack_long" not in self._triggered:
                self._triggered.add("slack_long")
                minutes = int(category_duration / 60)
                self._trigger_event("slack_long", f"已连续摸鱼 {minutes} 分钟")
    
    def _trigger_event(self, event_type: str, detail: str):
        """触发事件信号"""
        self.event_triggered.emit(event_type, detail)
    
    def get_current_status(self) -> str:
        """
        获取当前行为状态摘要文本（喂给 AI 对话上下文）
        例如："用户当前在用 Visual Studio Code，归类 工作，已连续工作 15 分钟"
        """
        parts = []
        
        if self.is_away:
            return "用户当前不在电脑前"
        
        category = self._current_category
        title = self._current_title or self._get_foreground_window_title()
        
        if category == "work":
            parts.append(f"用户当前在用 {title[:20]}，归类 工作")
            if self.work_start_time:
                minutes = int((time.time() - self.work_start_time) / 60)
                parts.append(f"已连续工作 {minutes} 分钟")
        elif category == "slack":
            parts.append(f"用户当前在用 {title[:20]}，归类 摸鱼")
            if self.slack_start_time:
                minutes = int((time.time() - self.slack_start_time) / 60)
                parts.append(f"已连续摸鱼 {minutes} 分钟")
        else:
            parts.append(f"用户当前在用 {title[:20]}，归类 其他")
        
        return "，".join(parts)
