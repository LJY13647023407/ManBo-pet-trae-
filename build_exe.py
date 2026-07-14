# -*- coding: utf-8 -*-
"""
曼波仔 MamboZai - PyInstaller 打包脚本
规避两大坑：中文路径 + venv 污染
"""

import os
import sys
import shutil
import subprocess
import tempfile
from pathlib import Path


def check_environment():
    """检查打包环境"""
    print("=" * 60)
    print("曼波仔打包脚本")
    print("=" * 60)
    
    # 检查 Python 版本
    print(f"Python 版本: {sys.version}")
    
    # 检查是否在项目根目录
    script_dir = Path(__file__).parent
    os.chdir(script_dir)
    print(f"工作目录: {script_dir}")
    
    # 检查必要文件
    required_files = [
        "manbo_pet.py",
        "core/config.py",
        "core/storage.py",
        "core/behavior_sensor.py",
        "core/ai_chat.py",
        "core/pet_widget.py",
    ]
    
    missing = [f for f in required_files if not os.path.exists(f)]
    if missing:
        print(f"❌ 缺少必要文件: {', '.join(missing)}")
        sys.exit(1)
    
    print("✅ 环境检查通过")
    print()


def copy_to_temp_dir():
    """复制项目到英文临时目录（规避中文路径坑）"""
    print("复制项目到英文临时目录...")
    
    # 临时目录
    temp_dir = Path(tempfile.gettempdir()) / "manbo-pet-pkg"
    
    # 清理旧的临时目录
    if temp_dir.exists():
        shutil.rmtree(temp_dir, ignore_errors=True)
    
    # 创建临时目录
    temp_dir.mkdir(parents=True, exist_ok=True)
    
    # 排除的目录和文件
    ignore_patterns = shutil.ignore_patterns(
        '.git', '.venv', 'venv', 'build', 'dist', 
        '__pycache__', '.manbo_data', '.manbo_belly', 
        '.manbo_tmp', '*.pyc', '*.pyo', '.env'
    )
    
    # 复制项目文件
    script_dir = Path(__file__).parent
    shutil.copytree(
        script_dir, 
        temp_dir, 
        ignore=ignore_patterns,
        dirs_exist_ok=True
    )
    
    print(f"  临时目录: {temp_dir}")
    print("✅ 复制完成")
    print()
    
    return temp_dir


def create_venv(temp_dir: Path):
    """在临时目录创建独立 venv（规避环境污染坑）"""
    print("创建独立 venv...")
    
    venv_dir = temp_dir / ".venv"
    
    # 创建 venv
    subprocess.run(
        [sys.executable, "-m", "venv", str(venv_dir)],
        check=True,
        capture_output=True
    )
    
    # 确定 python 路径（统一用 python -m pip，比 pip.exe 更可靠）
    if sys.platform == "win32":
        python_path = venv_dir / "Scripts" / "python.exe"
    else:
        python_path = venv_dir / "bin" / "python"
    
    print("  安装依赖...")
    
    # 升级 pip（非致命，失败也继续）
    print("  升级 pip...")
    result = subprocess.run(
        [str(python_path), "-m", "pip", "install", "--upgrade", "pip"],
        capture_output=True,
        text=True
    )
    if result.returncode != 0:
        print(f"  ⚠️ pip 升级失败（不影响后续），错误: {result.stderr[:200]}")
    else:
        print("  ✅ pip 已是最新")
    
    # 安装依赖
    print("  安装项目依赖...")
    result = subprocess.run(
        [str(python_path), "-m", "pip", "install", "PyQt5", "requests", "python-dotenv", "pyinstaller"],
        capture_output=True,
        text=True
    )
    if result.returncode != 0:
        print(f"❌ 依赖安装失败:")
        print(result.stderr[-500:])
        sys.exit(1)
    
    print("✅ venv 创建完成")
    print()
    
    return python_path


def build_exe(temp_dir: Path, python_path: Path):
    """在临时目录执行 PyInstaller 打包"""
    print("开始打包...")
    print()
    
    # 设置环境变量
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    
    # PyInstaller 参数
    args = [
        str(python_path),
        "-m", "PyInstaller",
        "--name=曼波仔MamboZai",
        "--windowed",  # 无控制台窗口
        "--onefile",  # 单文件模式
        "--add-data=assets;assets",  # 添加资源目录
        "--add-data=core;core",  # 添加 core 目录
        "--hidden-import=PyQt5",
        "--hidden-import=PyQt5.QtWidgets",
        "--hidden-import=PyQt5.QtCore",
        "--hidden-import=PyQt5.QtGui",
        "--hidden-import=requests",
        "--hidden-import=dotenv",
        "manbo_pet.py",
    ]
    
    # 执行打包
    print(f"执行命令: {' '.join(args)}")
    print()
    
    try:
        result = subprocess.run(
            args, 
            check=True, 
            cwd=str(temp_dir),
            env=env
        )
        print()
        print("✅ 打包成功！")
    except subprocess.CalledProcessError as e:
        print()
        print(f"❌ 打包失败，错误码: {e.returncode}")
        sys.exit(1)
    except FileNotFoundError:
        print()
        print("❌ 找不到 PyInstaller")
        sys.exit(1)


def copy_back(temp_dir: Path):
    """把生成的 exe 拷回原项目 dist/"""
    print()
    print("复制 exe 到 dist/...")
    
    # 检查输出文件
    exe_path = temp_dir / "dist" / "曼波仔MamboZai.exe"
    if not exe_path.exists():
        # 尝试其他可能的名称
        exe_path = temp_dir / "dist" / "曼波仔.exe"
        if not exe_path.exists():
            print(f"❌ 输出文件不存在")
            sys.exit(1)
    
    # 创建 dist 目录
    script_dir = Path(__file__).parent
    dist_dir = script_dir / "dist"
    dist_dir.mkdir(exist_ok=True)
    
    # 复制 exe
    target_exe = dist_dir / "曼波仔MamboZai.exe"
    shutil.copy2(exe_path, target_exe)
    print(f"  复制到: {target_exe}")
    
    # 复制 .env.example
    env_example = script_dir / ".env.example"
    if env_example.exists():
        shutil.copy2(env_example, dist_dir / ".env.example")
        print("  复制 .env.example 到 dist/")
    
    print()
    print("=" * 60)
    print("✅ 打包完成！")
    print(f"输出文件: {target_exe}")
    print("=" * 60)
    print()
    print("下一步:")
    print("  1. 复制 .env.example 为 .env 并填入 API Key")
    print("  2. 运行 dist/曼波仔MamboZai.exe 测试")
    print("  3. 将整个 dist 目录分发给用户")


def cleanup(temp_dir: Path):
    """清理临时目录"""
    print()
    print("清理临时目录...")
    try:
        shutil.rmtree(temp_dir, ignore_errors=True)
        print("✅ 清理完成")
    except Exception as e:
        print(f"⚠️  清理失败: {e}")


def main():
    """主函数"""
    temp_dir = None
    try:
        check_environment()
        temp_dir = copy_to_temp_dir()
        python_path = create_venv(temp_dir)
        build_exe(temp_dir, python_path)
        copy_back(temp_dir)
    except KeyboardInterrupt:
        print()
        print("⚠️  用户取消打包")
        sys.exit(0)
    except Exception as e:
        print()
        print(f"❌ 发生错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        if temp_dir:
            cleanup(temp_dir)


if __name__ == "__main__":
    main()
