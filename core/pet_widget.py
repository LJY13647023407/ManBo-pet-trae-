# -*- coding: utf-8 -*-
"""
曼波仔 MamboZai - 主窗口（完整实现）
状态机 + 4 定时器 + 程序化动效 + 右键菜单 + 行为感知集成
"""

import os
import math
import random
import subprocess
import time
from enum import Enum
from datetime import datetime
from PyQt5.QtWidgets import (
    QWidget, QApplication, QLabel, QVBoxLayout, QHBoxLayout, QProgressBar,
    QFileDialog, QMessageBox, QDialog, QTextEdit, QPushButton, QSlider,
    QSystemTrayIcon, QMenu, QAction, QLineEdit
)
from PyQt5.QtCore import (
    Qt, QTimer, QPoint, QRect, QMimeData, QObject, pyqtSignal
)
from PyQt5.QtGui import (
    QPixmap, QPainter, QPaintEvent, QFont, QColor, QDragEnterEvent, QDropEvent
)

from . import config
from .storage import get_memory_manager, send_to_recycle_bin, load_api_key, save_api_key, save_ai_config
from .behavior_sensor import BehaviorSensor
from .ai_chat import ChatDialog


# ============================================================================
# 状态机（8 态）
# ============================================================================

class PetState(Enum):
    IDLE = "idle"
    WANDER = "wander"
    PLAY = "play"
    HUNGRY = "hungry"
    SEEK = "seek"
    EATING = "eating"
    HAPPY = "happy"
    SLEEP = "sleep"
    DRAG = "drag"  # 被拎起状态

# 不可打断状态（必须 force=True 才能切换）
_UNINTERRUPTIBLE = {PetState.EATING, PetState.HAPPY, PetState.SLEEP}


# ============================================================================
# PetCanvas - 程序化动效画布
# ============================================================================

class PetCanvas(QWidget):
    """
    宠物画布 - 负责绘制立绘 PNG 并施加程序化动效
    按状态施加不同变换矩阵
    """
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        # 透明背景关键属性
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        
        # 加载立绘
        self._load_image("idle")
        
        # 当前状态
        self.state = PetState.IDLE
        
        # 用户缩放（不影响动效幅度）
        self.user_scale = 1.0
        
        # 动效相位
        self.phase = 0.0
        
        # 动效定时器（33ms ≈ 30fps）
        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._tick_anim)
        self.anim_timer.start(config.ANIM_INTERVAL_MS)
    
    def _load_image(self, state: str):
        """
        加载状态立绘
        缺失的 state 立绘回退到 manbo_idle.png，
        避免 DRAG/WANDER/PLAY/SEEK 等无图状态变成全透明占位导致宠物"消失"
        """
        img_path = os.path.join(config.ASSETS_DIR, f'manbo_{state}.png')
        if os.path.exists(img_path):
            self.pixmap = QPixmap(img_path)
            if not self.pixmap.isNull():
                return
            # 图片存在但读取失败，继续走回退逻辑
            print(f"[pet_canvas] 立绘读取失败: {img_path}")

        # 回退：先尝试 idle.png（DRAG/WANDER/PLAY/SEEK 等状态共用 idle 立绘）
        idle_path = os.path.join(config.ASSETS_DIR, 'manbo_idle.png')
        if os.path.exists(idle_path):
            self.pixmap = QPixmap(idle_path)
            if not self.pixmap.isNull():
                return

        # 最终兜底：可见占位图（粉色块），绝不能是透明（否则宠物隐形）
        self.pixmap = QPixmap(120, 140)
        self.pixmap.fill(QColor(232, 74, 138, 200))  # COLOR_MAIN_PINK 半透明
    
    def set_state(self, state: PetState):
        """切换状态立绘"""
        self.state = state
        self._load_image(state.value)
        self.update()
    
    def set_scale(self, scale: float):
        """设置用户缩放（不影响动效幅度）"""
        self.user_scale = max(config.APPEARANCE_SCALE_MIN, 
                             min(scale, config.APPEARANCE_SCALE_MAX))
        self.update()
    
    def _tick_anim(self):
        """动效定时器回调 - 更新相位"""
        self.phase += 0.09
        self.update()
    
    def paintEvent(self, event: QPaintEvent):
        """绘制事件 - 按状态施加不同动效"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        
        # 画布中心
        cx = self.width() / 2
        cy = self.height() / 2
        
        # 按状态计算动效参数
        rot = 0.0
        dy = 0.0
        scale_x = 1.0
        scale_y = 1.0
        draw_z = False  # 是否绘制睡眠 Z
        
        if self.state == PetState.SLEEP:
            # 睡眠：极慢呼吸 + 轻摇 + 飘 Z
            breath = math.sin(0.32 * self.phase)
            rot = 1.8 * math.sin(0.22 * self.phase)
            dy = 2 * breath
            draw_z = True
        elif self.state == PetState.HAPPY:
            # 开心：正弦正半周蹦跳
            hop = max(0, math.sin(0.6 * self.phase))
            dy = -16 * hop
            # 离地拉长、落地压扁
            if hop > 0:
                scale_y = 1.0 + 0.15 * hop
                scale_x = 1.0 - 0.08 * hop
            else:
                scale_y = 1.0 - 0.1 * hop
                scale_x = 1.0 + 0.05 * hop
        elif self.state == PetState.EATING:
            # 进食：快速咀嚼脉冲
            chew = math.sin(3.5 * self.phase)
            dy = 2 * chew
            scale_y = 1.0 + 0.05 * chew
        elif self.state == PetState.HUNGRY:
            # 饥饿：无力轻颤 + 略下垂
            tremble = math.sin(2.0 * self.phase) * 0.5
            rot = tremble
            dy = 3
        elif self.state == PetState.WANDER:
            # 漫游：呼吸 + 晃动 + 走路颠簸
            breath = math.sin(0.7 * self.phase)
            rot = 2.5 * math.sin(0.45 * self.phase)
            dy = 3 * math.sin(0.45 * self.phase)
            # 走路颠簸
            bounce = abs(math.sin(1.5 * self.phase)) * 2
            dy -= bounce
        elif self.state == PetState.DRAG:
            # 被拎起：身体拉伸 + 轻微晃动 + 四肢下垂
            stretch = math.sin(0.5 * self.phase) * 0.1
            scale_y = 1.0 + stretch
            scale_x = 1.0 - stretch * 0.5
            rot = math.sin(0.8 * self.phase) * 3
            dy = -5  # 略微上移，模拟被提起
        else:
            # idle / play / seek：呼吸 + 晃动
            breath = math.sin(0.7 * self.phase)
            rot = 2.5 * math.sin(0.45 * self.phase)
            dy = 3 * math.sin(0.45 * self.phase)
        
        # 变换矩阵
        painter.translate(cx, cy)
        painter.rotate(rot)
        painter.scale(self.user_scale * scale_x, self.user_scale * scale_y)
        painter.translate(-cx, -cy + dy)
        
        # 绘制立绘（居中）
        if not self.pixmap.isNull():
            pw = self.pixmap.width()
            ph = self.pixmap.height()
            x = cx - pw / 2
            y = cy - ph / 2
            painter.drawPixmap(int(x), int(y), self.pixmap)
        
        # 睡眠状态绘制飘升淡出的 Z
        if draw_z:
            self._draw_sleep_z(painter, cx, cy)
        
        painter.end()
    
    def _draw_sleep_z(self, painter: QPainter, cx: float, cy: float):
        """绘制睡眠飘升淡出的 Z"""
        # Z 的位置随时间飘升
        z_progress = (self.phase * 0.3) % 3.0  # 0~3 循环
        z_x = cx + 30 + z_progress * 10
        z_y = cy - 40 - z_progress * 20
        z_alpha = max(0, 255 - int(z_progress * 85))  # 淡出
        
        painter.setPen(QColor(100, 100, 200, z_alpha))
        font = QFont()
        font.setPointSize(int(16 - z_progress * 2))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(int(z_x), int(z_y), "Z")


# ============================================================================
# BubbleLabel - 气泡标签
# ============================================================================

class BubbleLabel(QLabel):
    """气泡标签 - 白底盒子 + 粗粉边框 + 圆角"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("""
            QLabel {
                background-color: #FFFFFF;
                border: 3px solid #E84A8A;
                border-radius: 12px;
                padding: 8px 12px;
                font-size: 13px;
                font-weight: bold;
                color: #E84A8A;
            }
        """)


# ============================================================================
# PetWidget - 主窗口
# ============================================================================

class PetWidget(QWidget):
    """
    曼波仔主窗口
    无边框、置顶、透明背景、可接收拖拽
    """
    
    def __init__(self):
        super().__init__()
        
        # 窗口属性
        self.setWindowFlags(
            Qt.FramelessWindowHint |
            Qt.WindowStaysOnTopHint |
            Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAcceptDrops(True)
        
        # 默认尺寸
        self.scale = 1.0
        self.resize(
            int(config.PET_WINDOW_WIDTH * self.scale),
            int(config.PET_WINDOW_HEIGHT * self.scale)
        )
        
        # 初始位置：屏幕右下角
        screen = QApplication.primaryScreen().geometry()
        self.move(
            screen.width() - self.width() - 50,
            screen.height() - self.height() - 100
        )
        
        # 布局
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # 宠物画布
        self.pet_canvas = PetCanvas(self)
        self.pet_canvas.setGeometry(self.rect())
        
        # 状态机
        self.state = PetState.IDLE
        self._wander_target = None  # 漫游目标位置
        
        # 记忆管理器
        self.memory = get_memory_manager()
        
        # 行为感知器
        self.sensor = BehaviorSensor(self)
        self.sensor.event_triggered.connect(self._on_behavior_event)
        
        # 饥饿/心情值（跨重启恢复，离线 1% 衰减）
        self.hunger, self.mood = self.memory.restore_vitals()
        
        # 拖动相关
        self._drag_pos = None
        self._drag_start_pos = None
        
        # 4 个定时器
        self._init_timers()
        
        # 显示进度条（饥饿/心情）
        self._init_progress_bars()
        
        # 加载外观设置
        self._load_appearance()
        
        # 首次见面问候
        self._first_greeting()
    
    def _init_timers(self):
        """初始化 4 个定时器"""
        # 1. state_timer（33ms）：朝漫游目标移动 + 刷新进度条
        self.state_timer = QTimer(self)
        self.state_timer.timeout.connect(self._tick)
        self.state_timer.start(config.ANIM_INTERVAL_MS)
        
        # 2. hunger_timer（1000ms）：饥饿/心情衰减
        self.hunger_timer = QTimer(self)
        self.hunger_timer.timeout.connect(self._hunger_decay)
        self.hunger_timer.start(config.HUNGER_TIMER_MS)
        
        # 3. behavior_timer（5-10s 随机）：随机漫游/冒泡
        self.behavior_timer = QTimer(self)
        self.behavior_timer.timeout.connect(self._random_behavior)
        self._reset_behavior_timer()
        
        # 4. bubble_timer（单次）：自动隐藏气泡
        self.bubble_timer = QTimer(self)
        self.bubble_timer.setSingleShot(True)
        self.bubble_timer.timeout.connect(self._hide_bubble)
        
        # 5. sleep_timer（30分钟后进入睡眠）
        self.sleep_timer = QTimer(self)
        self.sleep_timer.setSingleShot(True)
        self.sleep_timer.timeout.connect(self._enter_sleep)
        self.sleep_timer.start(30 * 60 * 1000)  # 30分钟
    
    def _init_progress_bars(self):
        """初始化饥饿/心情进度条（位于曼波下方，居中）"""
        # 饥饿条
        self.hunger_bar = QProgressBar(self)
        self.hunger_bar.setRange(0, config.HUNGER_MAX)
        self.hunger_bar.setValue(int(self.hunger))
        self.hunger_bar.setTextVisible(False)
        self.hunger_bar.setStyleSheet("""
            QProgressBar {
                border: 2px solid #8B2D5C;
                border-radius: 6px;
                background-color: #FFFFFF;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #E84A8A, stop:1 #FF6B9D);
                border-radius: 4px;
                margin: 1px;
            }
        """)

        # 心情条
        self.mood_bar = QProgressBar(self)
        self.mood_bar.setRange(0, config.MOOD_MAX)
        self.mood_bar.setValue(int(self.mood))
        self.mood_bar.setTextVisible(False)
        self.mood_bar.setStyleSheet("""
            QProgressBar {
                border: 2px solid #2D7A4F;
                border-radius: 6px;
                background-color: #FFFFFF;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #56B870, stop:1 #A8E6CF);
                border-radius: 4px;
                margin: 1px;
            }
        """)

        # 定位到底部（居中）
        self._reposition_progress_bars()
        # 确保进度条在画布之上
        self.hunger_bar.raise_()
        self.mood_bar.raise_()

    def _reposition_progress_bars(self):
        """根据当前窗口尺寸和缩放重定位进度条到底部居中"""
        bar_w = int(180 * self.scale)
        bar_h = 12
        bar_x = (self.width() - bar_w) // 2
        # 底部留 4px 边距，两条紧挨
        y2 = self.height() - 4 - bar_h              # 心情条（下）
        y1 = y2 - bar_h - 3                          # 饥饿条（上）
        self.hunger_bar.setGeometry(bar_x, y1, bar_w, bar_h)
        self.mood_bar.setGeometry(bar_x, y2, bar_w, bar_h)
    
    def _load_appearance(self):
        """加载外观设置"""
        opacity, scale = self.memory.load_appearance()
        self.setWindowOpacity(opacity / 100.0)
        self._apply_scale(scale / 100.0)
    
    def _reset_behavior_timer(self):
        """重置行为定时器（5-10s 随机）"""
        interval = random.randint(
            config.BEHAVIOR_TIMER_MIN_MS,
            config.BEHAVIOR_TIMER_MAX_MS
        )
        self.behavior_timer.start(interval)
    
    # ========================================================================
    # 状态机
    # ========================================================================
    
    def _change_state(self, new_state: PetState, force: bool = False):
        """切换状态"""
        # 不可打断检查
        if not force and self.state in _UNINTERRUPTIBLE:
            return
        
        # 相同状态不切换
        if self.state == new_state:
            return
        
        old_state = self.state
        self.state = new_state
        
        # 切换画布状态（换立绘 + 动效）
        self.pet_canvas.set_state(new_state)
        
        # 状态进入逻辑
        if new_state == PetState.WANDER:
            # 设置漫游目标（考虑屏幕边界）
            screen = QApplication.primaryScreen().availableGeometry()
            self._wander_target = QPoint(
                random.randint(50, max(51, screen.width() - self.width() - 50)),
                random.randint(50, max(51, screen.height() - self.height() - 50))
            )
        elif new_state == PetState.IDLE:
            self._wander_target = None
    
    # ========================================================================
    # 定时器回调
    # ========================================================================
    
    def _tick(self):
        """state_timer 回调（33ms）"""
        # 漫游状态：朝目标移动
        if self.state == PetState.WANDER and self._wander_target:
            current = self.pos()
            target = self._wander_target
            
            # 计算方向
            dx = target.x() - current.x()
            dy = target.y() - current.y()
            dist = math.sqrt(dx * dx + dy * dy)
            
            if dist < 5:
                # 到达目标，切回 IDLE
                self._change_state(PetState.IDLE)
            else:
                # 移动
                speed = 2
                new_x = current.x() + int(dx / dist * speed)
                new_y = current.y() + int(dy / dist * speed)
                
                # 边界检查：确保宠物不会移出屏幕
                screen = QApplication.primaryScreen().availableGeometry()
                new_x = max(0, min(new_x, screen.width() - self.width()))
                new_y = max(0, min(new_y, screen.height() - self.height()))
                
                self.move(new_x, new_y)
                
                # 更新气泡位置（如果可见）
                self._update_bubble_position()
        
        # 每 15 帧刷新进度条
        if hasattr(self, '_tick_count'):
            self._tick_count += 1
        else:
            self._tick_count = 0
        
        if self._tick_count % 15 == 0:
            self.hunger_bar.setValue(int(self.hunger))
            self.mood_bar.setValue(int(self.mood))
            
            # 饥饿低于阈值切 HUNGRY
            if self.hunger <= config.HUNGER_HUNGRY and self.state not in _UNINTERRUPTIBLE:
                self._change_state(PetState.HUNGRY)
    
    def _hunger_decay(self):
        """hunger_timer 回调（1000ms）：饥饿/心情衰减"""
        # 离开状态暂停衰减
        if self.sensor.is_away:
            return
        
        # 衰减率
        rate = config.HUNGER_DEC_PER_SEC
        # 工作中半速衰减（陪你加班）
        if self.sensor.work_start_time:
            rate *= 0.5
        
        self.hunger = max(0, self.hunger - rate)
        self.mood = max(0, self.mood - config.MOOD_DEC_PER_SEC)
        
        # 饥饿低于阈值时
        if self.hunger <= config.HUNGER_HUNGRY:
            # 30% 概率冒饥饿泡
            if random.random() < 0.3:
                self.show_bubble(random.choice(config.CHANTS_HUNGRY), ai_event="hungry")
            
            # 自动觅食
            if self.state not in {PetState.SEEK, PetState.EATING, PetState.HAPPY}:
                if random.random() < 0.3:
                    self._change_state(PetState.SEEK, force=True)
                    # 2 秒后自动觅食
                    QTimer.singleShot(2000, self._auto_seek_food)
    
    def _random_behavior(self):
        """behavior_timer 回调：随机漫游/冒泡"""
        # 重置定时器
        self._reset_behavior_timer()
        
        # 不可打断状态不触发
        if self.state in _UNINTERRUPTIBLE:
            return
        
        # 30% 概率漫游
        if random.random() < 0.3:
            self._change_state(PetState.WANDER)
        
        # 20% 概率冒泡
        elif random.random() < 0.2:
            # 时段感知
            time_chant, time_ai = self._get_time_chant()
            if time_chant:
                self.show_bubble(time_chant, ai_event=time_ai)
            else:
                # 普通冒泡
                if self.hunger <= config.HUNGER_HUNGRY:
                    self.show_bubble(random.choice(config.CHANTS_HUNGRY), ai_event="hungry")
                elif self.mood >= 80:
                    self.show_bubble(random.choice(config.CHANTS_MOOD_HIGH), ai_event="mood_high")
                elif self.mood <= config.MOOD_LOW:
                    self.show_bubble(random.choice(config.CHANTS_MOOD_LOW), ai_event="mood_low")
                else:
                    self.show_bubble(random.choice(config.CHANTS_IDLE), ai_event="idle")
    
    def _hide_bubble(self):
        """bubble_timer 回调：隐藏气泡"""
        if hasattr(self, '_bubble_label'):
            self._bubble_label.hide()
    
    def _enter_sleep(self):
        """sleep_timer 回调：30分钟无互动进入睡眠"""
        if self.state not in _UNINTERRUPTIBLE:
            self._change_state(PetState.SLEEP, force=True)
            self.show_bubble("曼波...先睡了...💤", event_type="sleep", ai_event="sleep")
    
    # ========================================================================
    # 交互
    # ========================================================================
    
    def mousePressEvent(self, event):
        """鼠标按下"""
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
            self._drag_start_pos = event.globalPos()
            # 保存拖动前的状态，用于释放时恢复
            self._pre_drag_state = self.state
            self._is_dragging = False
            event.accept()
    
    def mouseMoveEvent(self, event):
        """鼠标移动"""
        if event.buttons() & Qt.LeftButton and self._drag_pos:
            # 判断是否真的在拖动（移动距离超过阈值）
            if not self._is_dragging:
                drag_dist = (event.globalPos() - self._drag_start_pos).manhattanLength()
                if drag_dist > 6:
                    # 切换到被拎起状态
                    self._is_dragging = True
                    self._change_state(PetState.DRAG, force=True)
                    self.show_bubble(random.choice([
                        "哎呀！被拎起来了！(｡>﹏<｡)",
                        "曼波在飞～✈️",
                        "放我下来啦！(╥_╥)",
                        "哇啊啊啊～要掉下去了！(｡°o°)",
                    ]), ai_event="drag_start")
            
            if self._is_dragging:
                new_pos = event.globalPos() - self._drag_pos
                
                # 边界检查：确保宠物不会移出屏幕
                screen = QApplication.primaryScreen().availableGeometry()
                new_x = max(0, min(new_pos.x(), screen.width() - self.width()))
                new_y = max(0, min(new_pos.y(), screen.height() - self.height()))
                
                self.move(new_x, new_y)
                
                # 更新气泡位置（如果可见）
                self._update_bubble_position()
                event.accept()
    
    def moveEvent(self, event):
        """窗口移动事件 - 强制刷新透明窗口 + 气泡跟随"""
        # 透明无边框窗口在 move() 后系统不自动触发 paintEvent
        # 必须手动强制刷新 PetCanvas，否则立绘会"消失"
        if hasattr(self, 'pet_canvas'):
            self.pet_canvas.update()
        # 统一入口：无论漫游/拖动/外部 move()，气泡都跟随
        if hasattr(self, '_bubble_label'):
            self._update_bubble_position()
        super().moveEvent(event)
    
    def mouseReleaseEvent(self, event):
        """鼠标释放"""
        # 判断是单击还是拖动
        if self._drag_start_pos:
            drag_dist = (event.globalPos() - self._drag_start_pos).manhattanLength()
            if drag_dist < 6:
                # 单击：摸头
                self._pet_head()
            elif self._is_dragging:
                # 拖动结束：恢复之前的状态
                if hasattr(self, '_pre_drag_state'):
                    self._change_state(self._pre_drag_state, force=True)
                    self.show_bubble(random.choice([
                        "呼～终于落地了！(｡•́︿•̀｡)",
                        "曼波安全了！💖",
                        "下次轻点拎嘛～(｡>﹏<｡)",
                    ]), ai_event="drag_end")
        
        self._drag_pos = None
        self._drag_start_pos = None
        self._is_dragging = False
        event.accept()
    
    def mouseDoubleClickEvent(self, event):
        """鼠标双击：打开聊天窗口"""
        if event.button() == Qt.LeftButton:
            self._show_chat()
        event.accept()
    
    def contextMenuEvent(self, event):
        """右键菜单"""
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #FFF8E7;
                border: 2px solid #FF9EC4;
                border-radius: 8px;
                padding: 5px;
            }
            QMenu::item {
                padding: 8px 20px;
                font-size: 13px;
                color: #3A2E3F;
            }
            QMenu::item:selected {
                background-color: #FFD93D;
                border-radius: 5px;
            }
        """)
        
        # 聊天
        chat_action = menu.addAction("💬 聊天")
        chat_action.triggered.connect(self._show_chat)
        
        # 饮食日记
        belly_action = menu.addAction("🍽️ 饮食日记")
        belly_action.triggered.connect(self._show_belly_log)
        
        # 成就
        achievement_action = menu.addAction("🏆 成就")
        achievement_action.triggered.connect(self._show_achievements)
        
        menu.addSeparator()
        
        # 外观设置
        appearance_action = menu.addAction("🎨 外观设置")
        appearance_action.triggered.connect(self._show_appearance)

        # API Key 设置
        apikey_action = menu.addAction("🔑 AI 服务设置")
        apikey_action.triggered.connect(self._show_apikey_settings)

        # 设置食物文件夹
        food_folder_action = menu.addAction("📂 设置食物文件夹")
        food_folder_action.triggered.connect(self._set_food_folders)
        
        menu.addSeparator()
        
        # 安静一下（进入睡眠）
        if self.state != PetState.SLEEP:
            sleep_action = menu.addAction("🤫 安静一下")
            sleep_action.triggered.connect(lambda: self._force_sleep())
        else:
            wake_action = menu.addAction("✨ 醒醒")
            wake_action.triggered.connect(lambda: self._change_state(PetState.IDLE, force=True))
        
        menu.addSeparator()
        
        # 关于
        about_action = menu.addAction("ℹ️ 关于")
        about_action.triggered.connect(self._show_about)
        
        # 退出
        quit_action = menu.addAction("❌ 退出")
        quit_action.triggered.connect(QApplication.instance().quit)
        
        menu.exec_(event.globalPos())
    
    def _pet_head(self):
        """摸头：心情 +12"""
        self.mood = min(config.MOOD_MAX, self.mood + config.MOOD_PET_BONUS)
        # 显示摸头气泡
        if hasattr(config, 'CHANTS_PET') and config.CHANTS_PET:
            self.show_bubble(random.choice(config.CHANTS_PET), ai_event="pet")
        else:
            self.show_bubble("诶嘿嘿～摸头好舒服！(｡>ω<｡)", ai_event="pet_no_chants")
    
    # ========================================================================
    # 布局与缩放
    # ========================================================================
    
    def _apply_layout(self):
        """应用布局"""
        w = int(config.PET_WINDOW_WIDTH * self.scale)
        h = int(config.PET_WINDOW_HEIGHT * self.scale)
        self.resize(w, h)
        self.pet_canvas.setGeometry(0, 0, w, h)
        # 同步重定位进度条到底部
        if hasattr(self, 'hunger_bar'):
            self._reposition_progress_bars()
    
    def _apply_scale(self, scale: float):
        """应用缩放（必须调这个，不能只调 _apply_layout）"""
        self.scale = scale
        self.pet_canvas.set_scale(scale)
        self._apply_layout()
    
    def save_vitals(self):
        """保存当前饥饿/心情值（退出时调用）"""
        self.memory.save_vitals(self.hunger, self.mood)
    
    # ========================================================================
    # 首次见面问候
    # ========================================================================
    
    def _first_greeting(self):
        """首次启动问候"""
        if self.memory._first_ever_boot:
            self.show_bubble("初次见面！我是曼波仔～曼波曼波！(｡>ω<｡)",
                             ai_event="first_meet")
        else:
            name = self.memory.profile.get("name", "")
            if name:
                self.show_bubble(f"欢迎回来，{name}！曼波想你啦～💖",
                                 ai_event="back", ai_context=f"用户名字：{name}")
            else:
                days = self.memory.stats.get("companion_days", 1)
                self.show_bubble(f"曼波曼波～第 {days} 天啦！(｡>ω<｡)",
                                 ai_event="companion_days", ai_context=f"今天是陪伴第 {days} 天")
    
    def show_bubble(self, text: str, duration_ms: int = 5000, event_type: str = "",
                    ai_event: str = "", ai_context: str = ""):
        """
        显示气泡
        event_type: 事件类型（away/back 等），用于睡眠状态抑制判断
        ai_event: 若提供且配置了 API Key，则用 AI 生成内容替代 text（fallback=text）
                  取值见 _MONOLOGUE_PROMPTS（idle/hungry/eating/happy/...）
        ai_context: 附加上下文（如"已连续工作 35 分钟"），拼入 AI prompt
        """
        # 睡眠状态抑制随机冒泡（away/back 除外）
        if self.state == PetState.SLEEP and event_type not in ("away", "back"):
            return

        # 创建或复用气泡标签
        if not hasattr(self, '_bubble_label'):
            self._bubble_label = BubbleLabel(self)

        # 若指定 ai_event 且有 API Key，异步请求 AI 生成
        if ai_event:
            self._request_ai_chant(ai_event, text, duration_ms, event_type, ai_context)

        # 立即先显示 fallback（AI 回来后在 _on_ai_chant 替换）
        bubble = self._bubble_label
        bubble.setText(text)
        bubble.adjustSize()
        self._update_bubble_position()
        bubble.show()

        # 自动隐藏
        if hasattr(self, 'bubble_timer'):
            self.bubble_timer.start(duration_ms)

    def _request_ai_chant(self, ai_event: str, fallback: str, duration_ms: int,
                          sleep_event_type: str, context: str = ""):
        """异步请求 AI 生成气泡文字"""
        try:
            from .ai_chat import MonologueWorker
            if not hasattr(self, '_monologue_worker'):
                self._monologue_worker = MonologueWorker(
                    self.memory, getattr(self, 'sensor', None), self
                )
                self._monologue_worker.chant_ready.connect(self._on_ai_chant)
            self._monologue_worker.generate(ai_event, fallback, context)
        except Exception:
            # 任何异常都不影响气泡显示
            pass

    def _on_ai_chant(self, event_type: str, text: str):
        """AI 生成结果回调：替换当前气泡内容"""
        try:
            if not hasattr(self, '_bubble_label'):
                return
            bubble = self._bubble_label
            bubble.setText(text)
            bubble.adjustSize()
            self._update_bubble_position()
            bubble.show()
            # 重新计时，让 AI 生成的内容也能显示够时间
            if hasattr(self, 'bubble_timer'):
                self.bubble_timer.start(self.bubble_timer.interval() or 5000)
        except RuntimeError:
            # 气泡已被销毁
            pass
    
    def _update_bubble_position(self):
        """更新气泡位置（气泡贴在曼波头顶上方，跟随窗口移动）"""
        if not hasattr(self, '_bubble_label'):
            return

        bubble = self._bubble_label
        # 用窗口在屏幕中的绝对位置直接算，避免 mapToGlobal 在透明窗口上不准
        win = self.pos()
        # x：窗口水平中心 - 气泡半宽（动态读 width，兼容任意缩放）
        bubble_x = win.x() + (self.width() - bubble.width()) // 2
        # y：窗口顶部上方 10px
        bubble_y = win.y() - bubble.height() - 10
        bubble.move(bubble_x, bubble_y)
    
    # ========================================================================
    # 行为事件回调
    # ========================================================================
    
    def _on_behavior_event(self, event_type: str, detail: str):
        """
        行为感知事件回调
        把 BehaviorSensor 的信号翻译成气泡 + 记忆
        """
        # 睡眠抑制（away/back 例外）
        if self.state == PetState.SLEEP and event_type not in ("away", "back"):
            return
        
        if event_type == "start_work":
            # 开始工作
            if "code" in detail.lower() or any(kw in detail.lower() for kw in ["vscode", "cursor", "trae", "pycharm"]):
                self.show_bubble("老大在写代码！曼波不打扰～💻", event_type=event_type,
                                 ai_event="start_work_code", ai_context=detail)
            else:
                self.show_bubble("老大开始工作啦！加油！💼", event_type=event_type,
                                 ai_event="start_work", ai_context=detail)
            self.memory.add_memory(f"开始工作：{detail}", "work")

        elif event_type == "start_slack":
            # 开始摸鱼
            self.show_bubble(f"老大在摸鱼？曼波看到了！👀", event_type=event_type,
                             ai_event="start_slack", ai_context=detail)
            self.memory.add_memory(f"摸鱼：{detail}", "slack")

        elif event_type == "work_long":
            # 连续工作太久
            minutes = int(self.sensor.work_start_time and (time.time() - self.sensor.work_start_time) / 60 or 0)
            self.memory.add_work_time(minutes)
            self.memory.add_memory(f"连续工作 {minutes} 分钟", "work")
            self.show_bubble("老大！该休息了！眼睛会坏掉的！😭", event_type=event_type,
                             ai_event="work_long", ai_context=f"已连续工作 {minutes} 分钟")

        elif event_type == "slack_long":
            # 连续摸鱼太久
            minutes = int(self.sensor.slack_start_time and (time.time() - self.sensor.slack_start_time) / 60 or 0)
            self.memory.add_slack_time(minutes)
            self.memory.add_memory(f"连续摸鱼 {minutes} 分钟", "slack")
            self.show_bubble("老大！该回去干活了！🤫", event_type=event_type,
                             ai_event="slack_long", ai_context=f"已连续摸鱼 {minutes} 分钟")

        elif event_type == "away":
            # 离开
            self._change_state(PetState.SLEEP, force=True)
            self.show_bubble("主人去哪了...先睡了💤", event_type=event_type,
                             ai_event="away")

        elif event_type == "back":
            # 回来
            self._change_state(PetState.IDLE, force=True)
            name = self.memory.profile.get("name", "")
            if name:
                self.show_bubble(f"欢迎回来，{name}！💖", event_type=event_type,
                                 ai_event="back", ai_context=f"用户名字：{name}")
            else:
                self.show_bubble("欢迎回来！💖", event_type=event_type,
                                 ai_event="back")
    
    # ========================================================================
    # 时段感知
    # ========================================================================
    
    def _get_time_chant(self):
        """根据时段返回 (台词, ai_event) 元组，无时段则返回 ("", "")"""
        hour = datetime.now().hour

        if 11 <= hour <= 13:  # 午餐时段
            return random.choice(config.CHANTS_TIME_LUNCH), "time_lunch"
        elif 22 <= hour or hour <= 5:  # 深夜时段
            return random.choice(config.CHANTS_TIME_NIGHT), "time_night"
        elif 6 <= hour <= 9:  # 早安时段
            return random.choice(config.CHANTS_TIME_MORNING), "time_morning"
        else:
            return "", ""
    
    # ========================================================================
    # 吃文件功能
    # ========================================================================
    
    def _get_file_type(self, file_path: str) -> str:
        """根据扩展名获取文件类型"""
        ext = os.path.splitext(file_path)[1].lower()
        return config.FILE_TYPE_MAP.get(ext, "default")
    
    def _calculate_hunger_bonus(self, file_path: str, file_type: str) -> int:
        """计算饥饿加成 = 类型基础值 + min(文件MB × 30, 80)"""
        # 获取类型基础值
        reaction = config.FILE_TYPE_REACTIONS.get(file_type, config.FILE_TYPE_REACTIONS["default"])
        base_bonus = reaction[1]
        
        # 计算大小加成
        try:
            file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
            size_bonus = min(file_size_mb * config.HUNGER_SIZE_BONUS_PER_MB, 
                           config.HUNGER_SIZE_BONUS_CAP)
        except:
            size_bonus = 0
        
        return int(base_bonus + size_bonus)
    
    def _eat_file(self, file_path: str) -> bool:
        """
        吃文件核心逻辑
        返回 True 表示成功吃掉，False 表示拒绝或失败
        """
        # 1. 获取文件类型和反应
        file_type = self._get_file_type(file_path)
        reaction_text, base_bonus = config.FILE_TYPE_REACTIONS.get(
            file_type, config.FILE_TYPE_REACTIONS["default"]
        )
        
        # 2. 拒绝类型（exe/bat 等）
        if file_type == "reject":
            self.show_bubble(reaction_text, ai_event="feed_reject",
                             ai_context=f"文件：{os.path.basename(file_path)}")
            return False
        
        # 3. 计算饥饿加成
        hunger_bonus = self._calculate_hunger_bonus(file_path, file_type)
        
        # 4. 送入回收站
        file_name = os.path.basename(file_path)
        success = send_to_recycle_bin(file_path)
        
        if not success:
            self.show_bubble("呜呜...咬不动这个文件 (｡•́︿•̀｡)", ai_event="feed_reject")
            return False
        
        # 5. 记录饮食日记
        self.memory.append_belly_log(
            name=file_name,
            origin_path=file_path,
            belly_path="",  # 已废弃
            recycled=True
        )
        
        # 6. 更新统计
        self.memory.add_feed(1)
        self.memory.add_memory(f"吃掉了文件：{file_name}", "feed")
        
        # 7. 切换状态并更新数值
        self._change_state(PetState.EATING, force=True)
        self.hunger = min(config.HUNGER_MAX, self.hunger + hunger_bonus)
        self.mood = min(config.MOOD_MAX, self.mood + config.MOOD_FEED_BONUS)
        
        # 8. 显示反应
        self.show_bubble(reaction_text, ai_event="feed",
                         ai_context=f"吃了 {file_type} 类文件：{file_name}")
        
        # 9. 2 秒后切到 HAPPY，5 秒后切回 IDLE
        QTimer.singleShot(2000, lambda: self._change_state(PetState.HAPPY, force=True))
        QTimer.singleShot(5000, lambda: self._change_state(PetState.IDLE, force=True))
        
        return True
    
    def dragEnterEvent(self, event: QDragEnterEvent):
        """拖拽进入事件"""
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()
    
    def dropEvent(self, event: QDropEvent):
        """拖拽放下事件 - 处理文件投喂"""
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            eaten_count = 0
            
            for url in urls:
                file_path = url.toLocalFile()
                if os.path.isfile(file_path):
                    if self._eat_file(file_path):
                        eaten_count += 1
            
            if eaten_count > 0:
                self.show_bubble(f"哈基米！吃掉了 {eaten_count} 个文件～ (｡>∀<｡)", ai_event="feed")
            
            event.acceptProposedAction()
        else:
            event.ignore()
    
    def _auto_seek_food(self):
        """自动觅食 - 从食物文件夹随机吃一个文件"""
        # 读取 config.json 中的 food_folders
        food_folders = self._get_food_folders()
        
        if not food_folders:
            return
        
        # 随机选择一个文件夹
        folder = random.choice(food_folders)
        if not os.path.exists(folder):
            return
        
        # 收集可吃的文件
        edible_files = []
        for file_name in os.listdir(folder):
            file_path = os.path.join(folder, file_name)
            if os.path.isfile(file_path):
                file_type = self._get_file_type(file_path)
                if file_type != "reject":
                    edible_files.append(file_path)
        
        if edible_files:
            # 随机吃一个
            file_to_eat = random.choice(edible_files)
            self._eat_file(file_to_eat)
    
    def _get_food_folders(self) -> list:
        """获取食物文件夹列表（从 config.json）"""
        from .storage import load_json
        config_data = load_json(config.CONFIG_FILE, {})
        return config_data.get("food_folders", [])
    
    def _set_food_folders(self):
        """设置食物文件夹"""
        folder = QFileDialog.getExistingDirectory(self, "选择食物文件夹")
        if folder:
            from .storage import load_json
            config_data = load_json(config.CONFIG_FILE, {})
            if "food_folders" not in config_data:
                config_data["food_folders"] = []
            if folder not in config_data["food_folders"]:
                config_data["food_folders"].append(folder)
                from .storage import save_json
                save_json(config.CONFIG_FILE, config_data)
                self.show_bubble("好的！曼波记住这个文件夹了！", ai_event="food_folder_added")
            else:
                self.show_bubble("这个文件夹已经加过了！📂")
    
    def _force_sleep(self):
        """强制进入睡眠"""
        self._change_state(PetState.SLEEP, force=True)
        self.show_bubble("曼波...先睡了...💤", event_type="sleep")
    
    # ========================================================================
    # 对话框
    # ========================================================================

    def _show_chat(self):
        """打开聊天窗口（非模态，复用实例避免 worker 被 GC）"""
        if not hasattr(self, '_chat_dialog') or self._chat_dialog is None:
            self._chat_dialog = ChatDialog(self.memory, self.sensor, None)
        self._chat_dialog.show()
        self._chat_dialog.raise_()
        self._chat_dialog.activateWindow()
    
    def _show_belly_log(self):
        """打开饮食日记窗口"""
        self._belly_dialog = BellyLogDialog(self.memory, None)
        self._belly_dialog.show()
    
    def _show_appearance(self):
        """打开外观设置窗口"""
        self._appearance_dialog = AppearanceDialog(self, None)
        self._appearance_dialog.show()

    def _show_apikey_settings(self):
        """打开 API Key 设置窗口"""
        self._apikey_dialog = ApiKeyDialog(self, None)
        self._apikey_dialog.show()
    
    def _show_achievements(self):
        """打开成就窗口"""
        self._achievement_dialog = AchievementDialog(self.memory, None)
        self._achievement_dialog.show()
    
    def _show_about(self):
        """显示关于对话框"""
        QMessageBox.about(
            self,
            "关于曼波仔",
            "曼波仔 MamboZai v1.0\n\n"
            "一只住在桌面上的 AI 宠物\n"
            "会饿、会吃文件、会记住你\n\n"
            "技术栈：Python + PyQt5\n"
            "AI 后端：MiniMax-M3\n\n"
            "曼波曼波～(｡>ω<｡)"
        )


# ============================================================================
# BellyLogDialog - 饮食日记窗口
# ============================================================================

class BellyLogDialog(QDialog):
    """饮食日记窗口 - 展示曼波仔吃过的文件记录"""
    
    def __init__(self, memory_manager, parent=None):
        super().__init__(parent)
        self.memory = memory_manager
        
        # 窗口属性
        self.setWindowTitle("🍽️ 曼波仔的饮食日记")
        self.setWindowFlags(
            Qt.Window |
            Qt.WindowMinMaxButtonsHint
        )
        self.resize(400, 500)
        self.setMinimumSize(320, 380)
        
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
                padding: 10px;
                font-size: 13px;
            }
            QPushButton {
                background-color: #FFD93D;
                border: none;
                border-radius: 5px;
                padding: 8px 16px;
                font-size: 13px;
                font-weight: bold;
                color: #3A2E3F;
            }
            QPushButton:hover {
                background-color: #FFC93D;
            }
        """)
        
        # 布局
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)
        
        # 标题
        title = QLabel("🍽️ 曼波仔的饮食日记")
        title.setStyleSheet("""
            font-size: 18px;
            font-weight: bold;
            color: #E84A8A;
            padding: 5px;
        """)
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        
        # 日记内容
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self._refresh_log()
        layout.addWidget(self.log_text)
        
        # 按钮区域
        btn_layout = QVBoxLayout()
        btn_layout.setSpacing(8)
        
        # 刷新按钮
        refresh_btn = QPushButton("🔄 刷新")
        refresh_btn.clicked.connect(self._refresh_log)
        btn_layout.addWidget(refresh_btn)
        
        # 打开回收站按钮
        recycle_btn = QPushButton("🗑️ 打开回收站")
        recycle_btn.clicked.connect(self._open_recycle_bin)
        btn_layout.addWidget(recycle_btn)
        
        # 清空日记按钮
        clear_btn = QPushButton("✨ 清空日记")
        clear_btn.clicked.connect(self._clear_log)
        btn_layout.addWidget(clear_btn)
        
        # 关闭按钮
        close_btn = QPushButton("❌ 关闭")
        close_btn.clicked.connect(self.close)
        btn_layout.addWidget(close_btn)
        
        layout.addLayout(btn_layout)
    
    def _refresh_log(self):
        """刷新日记内容"""
        belly_log = self.memory.get_belly_log()
        
        if not belly_log:
            self.log_text.setHtml("""
                <div style='text-align: center; color: #999; padding: 20px;'>
                    <p style='font-size: 16px;'>🍽️</p>
                    <p>曼波仔还没有吃过东西呢～</p>
                    <p>拖拽文件到曼波仔身上投喂它吧！</p>
                </div>
            """)
            return
        
        # 构建 HTML 内容
        html_content = "<div style='font-family: sans-serif;'>"
        
        # 倒序显示（最新的在前）
        for entry in reversed(belly_log):
            name = entry.get("name", "未知文件")
            time_str = entry.get("time", "未知时间")
            recycled = entry.get("recycled", False)
            
            status_icon = "✅" if recycled else "❌"
            status_text = "已回收" if recycled else "失败"
            
            html_content += f"""
                <div style='border-bottom: 1px solid #FFE4E1; padding: 8px 0;'>
                    <div style='font-size: 14px; color: #3A2E3F;'>
                        {status_icon} <b>{name}</b>
                    </div>
                    <div style='font-size: 11px; color: #999; margin-top: 3px;'>
                        {time_str} · {status_text}
                    </div>
                </div>
            """
        
        html_content += "</div>"
        self.log_text.setHtml(html_content)
    
    def _open_recycle_bin(self):
        """打开回收站"""
        try:
            subprocess.run(["explorer.exe", "shell:RecycleBinFolder"], check=True)
        except Exception as e:
            QMessageBox.warning(self, "错误", f"无法打开回收站：{e}")
    
    def _clear_log(self):
        """清空日记"""
        reply = QMessageBox.question(
            self,
            "确认清空",
            "确定要清空饮食日记吗？\n（回收站中的文件不会被删除）",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.memory.clear_belly_log()
            self._refresh_log()
            QMessageBox.information(self, "成功", "饮食日记已清空！")


# ============================================================================
# AppearanceDialog - 外观设置对话框
# ============================================================================

class AppearanceDialog(QDialog):
    """外观设置对话框 - 调整透明度和大小"""
    
    def __init__(self, pet_widget, parent=None):
        super().__init__(parent)
        self.pet = pet_widget
        
        self.setWindowTitle("🎨 外观设置")
        self.setWindowFlags(
            Qt.Window |
            Qt.WindowMinMaxButtonsHint
        )
        self.resize(350, 250)
        self.setMinimumSize(300, 220)
        
        self.setStyleSheet("""
            QDialog {
                background-color: #FFF8E7;
                border: 2px solid #FF9EC4;
                border-radius: 10px;
            }
            QLabel {
                font-size: 13px;
                color: #3A2E3F;
            }
            QSlider::groove:horizontal {
                border: 1px solid #FFB6C1;
                height: 8px;
                background: #FFF;
                border-radius: 4px;
            }
            QSlider::handle:horizontal {
                background: #E84A8A;
                border: 2px solid #FF9EC4;
                width: 16px;
                margin: -5px 0;
                border-radius: 8px;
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
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        # 标题
        title = QLabel("🎨 外观设置")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #E84A8A;")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        
        # 透明度滑块
        opacity_layout = QVBoxLayout()
        opacity_label = QLabel(f"透明度：{int(self.pet.windowOpacity() * 100)}%")
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(
            int(config.APPEARANCE_OPACITY_MIN * 100),
            int(config.APPEARANCE_OPACITY_MAX * 100)
        )
        self.opacity_slider.setValue(int(self.pet.windowOpacity() * 100))
        self.opacity_slider.valueChanged.connect(
            lambda v: self._update_opacity(v, opacity_label)
        )
        opacity_layout.addWidget(opacity_label)
        opacity_layout.addWidget(self.opacity_slider)
        layout.addLayout(opacity_layout)
        
        # 大小滑块
        scale_layout = QVBoxLayout()
        scale_label = QLabel(f"大小：{int(self.pet.scale * 100)}%")
        self.scale_slider = QSlider(Qt.Horizontal)
        self.scale_slider.setRange(
            int(config.APPEARANCE_SCALE_MIN * 100),
            int(config.APPEARANCE_SCALE_MAX * 100)
        )
        self.scale_slider.setValue(int(self.pet.scale * 100))
        self.scale_slider.valueChanged.connect(
            lambda v: self._update_scale(v, scale_label)
        )
        scale_layout.addWidget(scale_label)
        scale_layout.addWidget(self.scale_slider)
        layout.addLayout(scale_layout)
        
        # 按钮
        btn_layout = QHBoxLayout()
        
        reset_btn = QPushButton("🔄 重置")
        reset_btn.clicked.connect(self._reset)
        btn_layout.addWidget(reset_btn)
        
        close_btn = QPushButton("✅ 完成")
        close_btn.clicked.connect(self._save_and_close)
        btn_layout.addWidget(close_btn)
        
        layout.addLayout(btn_layout)
    
    def _update_opacity(self, value, label):
        """实时更新透明度"""
        opacity = value / 100.0
        self.pet.setWindowOpacity(opacity)
        label.setText(f"透明度：{value}%")
    
    def _update_scale(self, value, label):
        """实时更新大小"""
        scale = value / 100.0
        self.pet._apply_scale(scale)
        label.setText(f"大小：{value}%")
    
    def _reset(self):
        """重置为默认值"""
        self.opacity_slider.setValue(100)
        self.scale_slider.setValue(100)
    
    def _save_and_close(self):
        """保存并关闭"""
        # 持久化到 config.json
        opacity = self.opacity_slider.value()
        scale = self.scale_slider.value()
        self.pet.memory.save_appearance(opacity, scale)
        self.close()


# ============================================================================
# AchievementDialog - 成就对话框
# ============================================================================

class AchievementDialog(QDialog):
    """成就对话框 - 展示解锁的成就"""
    
    def __init__(self, memory_manager, parent=None):
        super().__init__(parent)
        self.memory = memory_manager
        
        self.setWindowTitle("🏆 成就")
        self.setWindowFlags(
            Qt.Window |
            Qt.WindowMinMaxButtonsHint
        )
        self.resize(400, 450)
        self.setMinimumSize(320, 360)
        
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
                padding: 10px;
                font-size: 13px;
            }
            QPushButton {
                background-color: #FFD93D;
                border: none;
                border-radius: 5px;
                padding: 8px 16px;
                font-size: 13px;
                font-weight: bold;
                color: #3A2E3F;
            }
            QPushButton:hover {
                background-color: #FFC93D;
            }
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)
        
        # 标题
        title = QLabel("🏆 成就系统")
        title.setStyleSheet("""
            font-size: 18px;
            font-weight: bold;
            color: #E84A8A;
            padding: 5px;
        """)
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        
        # 成就列表
        self.achievement_text = QTextEdit()
        self.achievement_text.setReadOnly(True)
        self._refresh_achievements()
        layout.addWidget(self.achievement_text)
        
        # 关闭按钮
        close_btn = QPushButton("❌ 关闭")
        close_btn.clicked.connect(self.close)
        layout.addWidget(close_btn)
    
    def _refresh_achievements(self):
        """刷新成就列表"""
        stats = self.memory.stats
        html = "<div style='font-family: sans-serif;'>"
        
        for ach in config.ACHIEVEMENTS:
            ach_id = ach["id"]
            ach_type = ach["type"]
            threshold = ach["threshold"]
            name = ach["name"]
            icon = ach["icon"]
            
            current = stats.get(ach_type, 0)
            unlocked = current >= threshold
            progress = min(current, threshold)
            
            if unlocked:
                color = "#E84A8A"
                status = "✅ 已解锁"
            else:
                color = "#999"
                status = f"🔒 {progress}/{threshold}"
            
            html += f"""
                <div style='border-bottom: 1px solid #FFE4E1; padding: 10px 0;'>
                    <div style='font-size: 15px; color: {color};'>
                        {icon} <b>{name}</b>
                    </div>
                    <div style='font-size: 12px; color: #666; margin-top: 3px;'>
                        {status}
                    </div>
                </div>
            """
        
        html += "</div>"
        self.achievement_text.setHtml(html)


# ============================================================================
# ApiKeyDialog - AI 服务设置窗口（API URL / 模型 / API Key + 测试连接）
# ============================================================================

class _TestConnWorker(QObject):
    """测试连接 worker：在后台线程跑 test_connection，结果通过信号回主线程"""
    result_ready = pyqtSignal(bool, str)
    finished_signal = pyqtSignal()

    def __init__(self, api_url: str, api_key: str, model: str, parent=None):
        super().__init__(parent)
        self._api_url = api_url
        self._api_key = api_key
        self._model = model

    def run(self):
        from .ai_chat import test_connection
        ok, msg = test_connection(self._api_url, self._api_key, self._model)
        # 安全 emit：对话框可能已关闭导致 C++ 对象被销毁
        try:
            self.result_ready.emit(ok, msg)
        except RuntimeError:
            pass
        try:
            self.finished_signal.emit()
        except RuntimeError:
            pass


class ApiKeyDialog(QDialog):
    """
    AI 服务设置窗口
    - 支持自定义 API URL、模型名、API Key（兼容 OpenAI/MiniMax 协议的端点）
    - API Key 默认掩码显示，眼睛图标切换可见
    - 状态标签显示当前是否已配置（不显示明文，只显示前后 4 位）
    - 保存时写入 secrets.json（Key XOR 混淆，URL/Model 明文），立即生效
    - 测试连接按钮：异步调用 API 验证配置是否可用
    - 清空按钮一键删除所有配置
    """

    def __init__(self, pet_widget, parent=None):
        super().__init__(parent)
        self.pet_widget = pet_widget
        self._test_worker = None

        self.setWindowTitle("🔑 AI 服务设置")
        self.setWindowFlags(
            Qt.Window |
            Qt.WindowMinMaxButtonsHint
        )
        self.resize(480, 400)
        self.setMinimumSize(380, 360)

        self.setStyleSheet("""
            QDialog {
                background-color: #FFF8E7;
            }
            QLabel {
                color: #3A2E3F;
                font-size: 13px;
            }
            QLineEdit {
                border: 1.5px solid #FFB6C1;
                border-radius: 5px;
                padding: 6px;
                font-size: 13px;
                background-color: #FFFFFF;
            }
            QPushButton {
                background-color: #FFD93D;
                border: none;
                border-radius: 5px;
                padding: 6px 14px;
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

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        # 标题
        title = QLabel("🔑 AI 服务设置")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #E84A8A;")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        # 当前状态
        self.status_label = QLabel()
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("color: #56B870; font-size: 12px;")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        # API URL 输入
        url_row = QHBoxLayout()
        url_label = QLabel("API URL：")
        url_label.setFixedWidth(70)
        url_row.addWidget(url_label)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://api.minimaxi.com/v1/chat/completions")
        url_row.addWidget(self.url_input, 1)
        layout.addLayout(url_row)

        # 模型名 输入
        model_row = QHBoxLayout()
        model_label = QLabel("模型名：")
        model_label.setFixedWidth(70)
        model_row.addWidget(model_label)
        self.model_input = QLineEdit()
        self.model_input.setPlaceholderText("MiniMax-M3")
        model_row.addWidget(self.model_input, 1)
        layout.addLayout(model_row)

        # API Key 输入 + 显示切换
        key_row = QHBoxLayout()
        key_label = QLabel("API Key：")
        key_label.setFixedWidth(70)
        key_row.addWidget(key_label)
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("粘贴 API Key（留空则不修改）")
        self.key_input.setEchoMode(QLineEdit.Password)
        key_row.addWidget(self.key_input, 1)

        self.toggle_btn = QPushButton("👁 显示")
        self.toggle_btn.setFixedWidth(70)
        self.toggle_btn.clicked.connect(self._toggle_visibility)
        key_row.addWidget(self.toggle_btn)
        layout.addLayout(key_row)

        # 提示文字
        hint = QLabel(
            "默认 MiniMax 国内端点；可改为 OpenAI 等兼容协议的端点<br>"
            "Key 会用机器相关盐值 XOR 混淆后存到本地 secrets.json<br>"
            "环境变量优先级最高（MINIMAX_API_KEY / MANBO_AI_API_URL / MANBO_AI_MODEL）"
        )
        hint.setStyleSheet("color: #999; font-size: 11px;")
        hint.setAlignment(Qt.AlignCenter)
        hint.setTextFormat(Qt.RichText)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # 按钮：保存 / 测试连接 / 清空 / 关闭
        btn_row = QHBoxLayout()

        save_btn = QPushButton("💾 保存")
        save_btn.clicked.connect(self._save)
        btn_row.addWidget(save_btn)

        self.test_btn = QPushButton("🔌 测试连接")
        self.test_btn.clicked.connect(self._test_connection)
        btn_row.addWidget(self.test_btn)

        clear_btn = QPushButton("🗑 清空")
        clear_btn.clicked.connect(self._clear)
        btn_row.addWidget(clear_btn)

        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.close)
        btn_row.addWidget(close_btn)

        layout.addLayout(btn_row)

        # 初始化状态显示
        self._refresh_status()

    def _refresh_status(self):
        """刷新当前配置状态显示"""
        api_url, api_key, model = config.get_ai_config()
        # 状态行
        if not api_key:
            self.status_label.setText("当前状态：未配置（API Key 为空）")
            self.status_label.setStyleSheet("color: #E84A8A; font-size: 12px;")
        else:
            n = len(api_key)
            if n <= 8:
                masked = "*" * n
            else:
                masked = f"{api_key[:4]}{'*' * (n - 8)}{api_key[-4:]}"
            self.status_label.setText(
                f"当前状态：已配置\n"
                f"Key：{masked}（共 {n} 字符）\n"
                f"模型：{model}\n"
                f"端点：{api_url}"
            )
            self.status_label.setStyleSheet("color: #56B870; font-size: 12px;")
        # 输入框预填当前 URL / Model（Key 留空让用户重新输入）
        self.url_input.setText(api_url)
        self.model_input.setText(model)
        self.key_input.clear()

    def _toggle_visibility(self):
        """切换 Key 输入框掩码/明文显示"""
        if self.key_input.echoMode() == QLineEdit.Password:
            self.key_input.setEchoMode(QLineEdit.Normal)
            self.toggle_btn.setText("🙈 隐藏")
        else:
            self.key_input.setEchoMode(QLineEdit.Password)
            self.toggle_btn.setText("👁 显示")

    def _save(self):
        """保存配置到本地（API URL / 模型名 / API Key）"""
        api_url = self.url_input.text().strip()
        model = self.model_input.text().strip()
        key = self.key_input.text().strip()

        # 如果用户输入了新 Key，做格式校验
        if key:
            if not key.startswith("eyJ") and not key.startswith("sk-") and len(key) < 20:
                ret = QMessageBox.warning(
                    self, "格式异常",
                    "API Key 通常以 'eyJ'（JWT）或 'sk-' 开头，且长度 ≥ 20 字符。\n"
                    "你输入的看起来不像有效的 Key，确定要保存吗？",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No
                )
                if ret != QMessageBox.Yes:
                    return
            if not save_api_key(key):
                QMessageBox.critical(self, "失败", "API Key 保存失败，请查看控制台日志")
                return

        # 保存 URL / Model（始终保存，即使没改）
        if not save_ai_config(api_url, model):
            QMessageBox.critical(self, "失败", "API URL/模型保存失败，请查看控制台日志")
            return

        QMessageBox.information(self, "成功", "AI 服务配置已保存，立即生效～")
        self._refresh_status()

    def _test_connection(self):
        """测试连接按钮：异步调用 API 验证配置是否可用"""
        api_url = self.url_input.text().strip()
        api_key = self.key_input.text().strip()
        # 如果 Key 输入框为空，使用已保存的 Key（避免每次测试都要重新粘贴）
        if not api_key:
            api_key = config.get_api_key()
        model = self.model_input.text().strip()

        if not api_url:
            QMessageBox.warning(self, "提示", "请输入 API URL")
            return
        if not api_key:
            QMessageBox.warning(self, "提示", "请输入 API Key，或先保存已有 Key")
            return
        if not model:
            QMessageBox.warning(self, "提示", "请输入模型名")
            return

        # 禁用按钮，显示等待
        self.test_btn.setEnabled(False)
        self.test_btn.setText("测试中...")

        # 启动后台线程（保持 worker 引用防止 GC）
        self._test_worker = _TestConnWorker(api_url, api_key, model)
        self._test_worker.result_ready.connect(self._on_test_result)
        self._test_worker.finished_signal.connect(self._on_test_finished)

        import threading as _t
        t = _t.Thread(target=self._test_worker.run, daemon=True)
        t.start()

    def _on_test_result(self, success: bool, message: str):
        """收到测试结果"""
        if success:
            QMessageBox.information(self, "连接成功 ✅", message)
        else:
            QMessageBox.critical(self, "连接失败 ❌", message)

    def _on_test_finished(self):
        """测试结束，恢复按钮"""
        self.test_btn.setEnabled(True)
        self.test_btn.setText("🔌 测试连接")

    def _clear(self):
        """清空本地存储的所有 AI 配置"""
        api_url, api_key, model = config.get_ai_config()
        if not api_key and not api_url and not model:
            QMessageBox.information(self, "提示", "当前未配置任何 AI 服务")
            return
        ret = QMessageBox.question(
            self, "确认清空",
            "确定要清空本地保存的所有 AI 服务配置吗？\n"
            "（API Key + API URL + 模型名，不影响环境变量）",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if ret == QMessageBox.Yes:
            save_api_key("")  # 空串等价于删除
            save_ai_config("", "")  # 清空 URL / Model
            QMessageBox.information(self, "已清空", "本地 AI 服务配置已清空")
            self._refresh_status()
