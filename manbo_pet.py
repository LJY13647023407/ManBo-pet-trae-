# -*- coding: utf-8 -*-
"""
曼波仔 MamboZai - 启动入口（bootstrap）
单例 mutex + 系统托盘 + 高 DPI + .env 加载
"""

import os
import sys
import ctypes


# ============================================================================
# 1. 确定可写数据根目录（打包后用 sys.executable 所在目录，开发时用脚本目录）
# ============================================================================

if getattr(sys, 'frozen', False):
    # PyInstaller 打包后
    _SCRIPT_DIR = os.path.dirname(sys.executable)
else:
    # 开发时
    _SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

os.chdir(_SCRIPT_DIR)


# ============================================================================
# 2. 加载 .env（必须在 import core 之前执行）
# ============================================================================

try:
    from dotenv import load_dotenv
    _ENV_FILE = os.path.join(_SCRIPT_DIR, '.env')
    if os.path.exists(_ENV_FILE):
        load_dotenv(_ENV_FILE)
except ImportError:
    # python-dotenv 没装，跳过
    pass


# ============================================================================
# 3. 单例检查（关键）
# ============================================================================

# 互斥锁句柄必须存到模块级全局变量，否则被 GC 回收，锁立刻失效
_SINGLE_MUTEX = None

def _check_single_instance():
    """检查是否已有实例在运行"""
    global _SINGLE_MUTEX
    
    # 创建命名互斥锁
    _SINGLE_MUTEX = ctypes.windll.kernel32.CreateMutexW(
        None, 
        False, 
        "Local\\MamboZai_SingleInstance"
    )
    
    # 检查是否已存在
    last_error = ctypes.windll.kernel32.GetLastError()
    if last_error == 183:  # ERROR_ALREADY_EXISTS
        # 已有实例在跑，弹窗提示并退出
        ctypes.windll.kernel32.MessageBoxW(
            0,
            "曼波仔已经在运行啦～",
            "曼波仔 MamboZai",
            0x40  # MB_ICONINFORMATION
        )
        sys.exit(0)


# ============================================================================
# 4. 高 DPI 支持
# ============================================================================

def _enable_high_dpi():
    """启用高 DPI 缩放"""
    try:
        from PyQt5.QtCore import Qt
        from PyQt5.QtWidgets import QApplication
        
        # 高 DPI 缩放
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    except ImportError:
        # PyQt5 没装，后面会报错
        pass


# ============================================================================
# 5. 系统托盘
# ============================================================================

def _create_system_tray(app, pet_widget):
    """创建系统托盘图标"""
    from PyQt5.QtWidgets import QSystemTrayIcon, QMenu, QAction
    from PyQt5.QtGui import QIcon
    
    # 托盘图标
    icon_path = os.path.join(_SCRIPT_DIR, 'assets', 'manbo_idle.png')
    if not os.path.exists(icon_path):
        # 如果图标不存在，用默认图标
        icon = QIcon()
    else:
        icon = QIcon(icon_path)
    
    tray = QSystemTrayIcon(icon, app)
    tray.setToolTip("曼波仔 MamboZai")
    
    # 右键菜单
    menu = QMenu()
    
    show_action = QAction("显示", menu)
    show_action.triggered.connect(pet_widget.show)
    menu.addAction(show_action)
    
    quit_action = QAction("退出", menu)
    quit_action.triggered.connect(app.quit)
    menu.addAction(quit_action)
    
    tray.setContextMenu(menu)
    
    # 双击托盘图标显示宠物
    tray.activated.connect(
        lambda reason: pet_widget.show() if reason == QSystemTrayIcon.DoubleClick else None
    )
    
    tray.show()
    return tray


# ============================================================================
# 主函数
# ============================================================================

def main():
    """主入口"""
    # 单例检查
    _check_single_instance()
    
    # 高 DPI
    _enable_high_dpi()
    
    # 创建 QApplication
    from PyQt5.QtWidgets import QApplication
    app = QApplication(sys.argv)
    
    # 关窗口不能退出程序，只能托盘退出
    app.setQuitOnLastWindowClosed(False)
    
    # 创建宠物窗口
    try:
        from core.pet_widget import PetWidget
        pet = PetWidget()
        pet.show()
    except ImportError as e:
        # PetWidget 还没实现，给出友好提示
        ctypes.windll.kernel32.MessageBoxW(
            0,
            f"曼波仔核心模块未实现：\n{e}\n\n请先完成 core/pet_widget.py",
            "曼波仔 MamboZai",
            0x10  # MB_ICONERROR
        )
        sys.exit(1)
    
    # 退出时持久化当前饥饿/心情值
    app.aboutToQuit.connect(pet.save_vitals)
    
    # 系统托盘
    tray = _create_system_tray(app, pet)
    
    # 运行事件循环
    sys.exit(app.exec_())


# ============================================================================
# 入口
# ============================================================================

if __name__ == '__main__':
    main()
