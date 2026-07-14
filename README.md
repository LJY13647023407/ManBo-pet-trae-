# 曼波仔 MamboZai 🐾

> 住在桌面上的 AI 宠物 —— 会饿、会吃文件、会陪你聊天的"曼波"风格数字生命

## ✨ 项目简介

曼波仔（MamboZai）是一款基于 Python + PyQt5 的桌面 AI 宠物应用。它以全网刷屏的"哈基米南北绿豆，曼波曼波"梗为灵感，把一只呆萌的数字宠物养在你的桌面上。

与传统桌面宠物不同，曼波仔是**真正"活"的**：
- 🐾 **自主生命周期**：8 种状态自由切换（待机/漫游/玩耍/饥饿/觅食/进食/开心/睡眠）
- 🧠 **AI 驱动对话**：接入 OpenAI 兼容 API，支持多轮聊天、记忆提取、气泡独白
- 🍽️ **吃文件互动**：拖拽文件即可喂食，清理桌面的同时和宠物互动
- 📊 **状态系统**：饥饿值/心情值实时衰减（离线也会衰减），影响行为和语气

## 🎯 核心功能

### 1. 程序化动效宠物
- 8 种状态独立动画：呼吸、跳动、咀嚼、颤抖、走路颠簸、被拎起拉伸、睡眠飘 Z
- 基于数学函数（正弦/余弦）实时计算，**无需逐帧动画素材**
- 每种状态有独立的旋转、位移、缩放参数

### 2. AI 驱动对话
- 接入任意 OpenAI 兼容 API（MiniMax / DeepSeek / 通义千问 / 智谱 GLM / Moonshot 等）
- 支持多轮上下文对话，自动提取记忆形成长期人设
- 气泡独白系统：饥饿、心情、时段、拖拽、喂食等场景 AI 自动生成个性化台词
- 支持自定义 API URL / Model / Key，内置测试连接功能

### 3. 文件喂食系统
- 拖拽任意文件到宠物身上即可"喂食"
- 支持自定义食物文件夹（批量投喂）
- 文件通过 Windows 回收站安全删除（不直接删除）
- AI 根据文件类型生成个性化进食反应
- 饮食日记完整记录投喂历史

### 4. 状态与成就
- 饥饿值/心情值实时衰减，工作中半速衰减（陪你加班）
- 离线期间按 1% 比例衰减
- 成就系统：首次喂食、首次聊天、连续在线等里程碑
- 跨重启状态持久化

### 5. 桌面集成
- 透明无边框窗口，置顶显示
- 系统托盘集成（双击显示、右键菜单退出）
- 单实例运行（mutex 互斥锁）
- 高 DPI 缩放支持
- 外观自定义（缩放、透明度）

## 🚀 快速开始

### 环境要求
- Windows 10/11
- Python 3.10+（推荐 3.12+）
- 网络连接（用于 AI 对话）

### 方式一：直接运行 exe（推荐普通用户）

1. 下载 `dist/曼波仔MamboZai.exe`
2. 双击运行
3. 右键宠物 → "🔑 AI 服务设置" → 填入 API 配置 → 保存

### 方式二：从源码运行（推荐开发者）

```bash
# 1. 克隆项目
git clone <repo-url>
cd manbo-pet

# 2. 安装依赖
pip install PyQt5 requests python-dotenv

# 3. 配置 AI 服务（二选一）
#    A. 创建 .env 文件
cp .env.example .env
# 编辑 .env 填入 MINIMAX_API_KEY=sk-xxx

#    B. 或运行后在 GUI 中配置（右键 → AI 服务设置）

# 4. 运行
python manbo_pet.py
```

## 🔧 AI 服务配置

曼波仔支持任意 OpenAI 兼容协议的 API。右键宠物 → "🔑 AI 服务设置"：

| 服务商 | API URL | 模型名示例 |
|--------|---------|-----------|
| MiniMax（默认） | `https://api.minimaxi.com/v1/chat/completions` | `MiniMax-M3` |
| DeepSeek | `https://api.deepseek.com/v1/chat/completions` | `deepseek-chat` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions` | `qwen-turbo` |
| 智谱 GLM | `https://open.bigmodel.cn/api/paas/v4/chat/completions` | `glm-4-flash` |
| Moonshot | `https://api.moonshot.cn/v1/chat/completions` | `moonshot-v1-8k` |
| OpenAI | `https://api.openai.com/v1/chat/completions` | `gpt-4o-mini` |

> 💡 **小贴士**：URL 只需填到 `/v1` 即可，代码会自动补全 `/chat/completions` 后缀。

配置完成后点击"🔌 测试连接"验证。

## 📖 使用指南

### 基本交互
| 操作 | 效果 |
|------|------|
| **单击宠物** | 摸头（增加心情值） |
| **双击宠物** | 打开聊天窗口 |
| **右键宠物** | 打开菜单 |
| **拖拽宠物** | 移动位置（宠物会表现出被拎起的反应） |
| **拖拽文件到宠物** | 喂食（文件移到回收站） |

### 右键菜单
- 💬 **和曼波仔聊天** — AI 多轮对话
- 🍽️ **饮食日记** — 查看投喂历史
- 🎨 **外观设置** — 调整缩放和透明度
- 🔑 **AI 服务设置** — 配置 API
- 🏆 **成就** — 查看里程碑
- 😴 **睡觉** — 强制进入睡眠
- 🚪 **退出** — 关闭程序

### 状态说明
| 状态 | 触发条件 | 表现 |
|------|----------|------|
| 待机 IDLE | 默认状态 | 呼吸 + 轻晃 |
| 漫游 WANDER | 随机触发 | 在屏幕上走动 |
| 饥饿 HUNGRY | 饥饿值低于阈值 | 颤抖 + 下垂 |
| 觅食 SEEK | 饥饿自动触发 | 寻找食物 |
| 进食 EATING | 喂食后 | 咀嚼动画 |
| 开心 HAPPY | 喂食后/摸头 | 蹦跳动画 |
| 睡眠 SLEEP | 30 分钟无互动 | 呼吸 + 飘 Z |
| 拖拽 DRAG | 被用户拎起 | 拉伸 + 晃动 |

## 📁 项目结构

```
manbo-pet/
├── manbo_pet.py          # 启动入口（单例检查 + 托盘 + DPI）
├── build_exe.py          # PyInstaller 打包脚本
├── 启动曼波仔.bat         # Windows 启动脚本
├── 打包exe.bat            # 一键打包脚本
├── .env.example          # 环境变量模板
├── config.json           # 用户配置
│
├── core/                 # 核心模块
│   ├── __init__.py
│   ├── config.py         # 全局配置（路径/参数/台词/Prompt）
│   ├── storage.py        # 数据持久化（JSON 读写 + 线程安全）
│   ├── behavior_sensor.py # 行为感知（工作/摸鱼/离开检测）
│   ├── ai_chat.py        # AI 对话（OpenAI 兼容 + 记忆 + 气泡生成）
│   └── pet_widget.py     # 主窗口（状态机 + 动效 + 交互 + 对话框）
│
├── assets/               # 立绘资源（PNG）
│   ├── manbo_idle.png    # 待机
│   ├── manbo_hungry.png  # 饥饿
│   ├── manbo_eating.png  # 进食
│   ├── manbo_happy.png   # 开心
│   ├── manbo_sleep.png   # 睡眠
│   └── food_cookie.png   # 食物图标
│
├── foods/                # 示例食物文件夹
│
├── .manbo_data/          # 用户数据（gitignore）
│   ├── profile.json      # 宠物档案
│   ├── memories.json     # AI 记忆
│   ├── stats.json        # 统计数据
│   ├── chat_history.json # 聊天历史
│   └── secrets.json      # API Key（加密存储）
│
├── .manbo_belly/         # 饮食日记数据
│   └── belly_log.json
│
└── dist/                 # 打包输出
    └── 曼波仔MamboZai.exe
```

## 🏗️ 打包成 exe

```bash
# 方式一：一键脚本
双击 打包exe.bat

# 方式二：命令行
python build_exe.py
```

打包脚本会自动：
1. 复制项目到英文临时目录（规避中文路径）
2. 创建独立 venv（规避环境污染）
3. 用 PyInstaller 打包成单文件 exe
4. 复制到 `dist/` 目录

## 🛠️ 技术栈

| 组件 | 技术 | 说明 |
|------|------|------|
| GUI 框架 | PyQt5 | 透明窗口 + 程序化绘制 |
| AI 对话 | OpenAI 兼容 API | requests 库异步调用 |
| 数据存储 | JSON | 线程安全读写 + 原子写入 |
| 行为感知 | Win32 API | 前台窗口检测 |
| 打包 | PyInstaller | 单文件 onefile 模式 |
| 单例控制 | Win32 Mutex | 命名互斥锁 |

## 🎨 设计理念

### 为什么做桌面宠物 + AI？
传统桌面宠物只有预设动画，看几天就腻。AI 聊天工具都是独立窗口，缺少陪伴感。曼波仔把两者结合——它不是等你问问题的工具，而是**主动和你互动的数字生命**。

### 为什么用程序化动效？
不依赖逐帧动画素材，用数学函数实时计算变换矩阵。好处：
- 体积小（不需要大量 GIF/PNG）
- 可扩展（加新状态只需写几行数学公式）
- 自然流畅（30fps 实时渲染）

### 为什么支持任意 OpenAI 兼容 API？
不同用户有不同 API 渠道（MiniMax/DeepSeek/通义千问等），统一用 OpenAI 协议接入，用户自由选择，代码自动适配各家的差异（如 MiniMax 的 `thinking` 字段）。

## 📝 开发笔记

### 关键设计决策
1. **状态机 + 不可打断状态**：进食/开心/睡眠不可被打断，保证动画完整
2. **线程安全 JSON 读写**：用 `threading.RLock()` + 原子写入（临时文件 + `os.replace`）
3. **离线衰减**：按 1% 比例衰减，避免长时间离线后宠物"饿死"
4. **API Key 加密存储**：Base64 编码存入 `secrets.json`，不暴露在配置文件
5. **中文路径规避**：打包时复制到英文临时目录，规避 PyInstaller 中文路径坑

### 踩坑记录
- Anaconda base 环境打包会失败 → 用独立 venv
- `pip.exe` 直接调用在某些 Python 版本会失败 → 改用 `python -m pip`
- `QDialog` 子窗口会继承父窗口的 `WindowStaysOnTopHint` → 用 `parent=None`
- `show()` 非模态窗口的局部变量会被 GC → 保存为实例变量
- 按钮焦点下按空格会触发点击 → 打开窗口时设焦点到输入框

## 📄 License

本项目用于 TRAE AI 创造力大赛参赛。

## 🙏 致谢

- 灵感来源：全网刷屏的"哈基米南北绿豆，曼波曼波"梗
- 开发工具：[TRAE IDE](https://www.trae.cn/)
- GUI 框架：[PyQt5](https://www.riverbankcomputing.com/software/pyqt/)
