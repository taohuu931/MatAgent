# MatAgent — Substance Painter 智能材质生成插件
#
# 安装方式：pip install -r requirements.txt 到 SP 可访问的 Python 环境
# 安装路径：%USERPROFILE%\Documents\Adobe\Adobe Substance 3D Painter\python\
#
# 热重载：在 SP Python Console 中输入:
#   import matagent; matagent.reload_plugin()
#

import os
import sys
import json
import time
import threading
import substance_painter.ui
from PySide2 import QtWidgets, QtCore, QtGui

PLUGIN_NAME = "MatAgent"
VERSION = "0.1.0"

# 全局 UI 元素引用
_substance_ui_elements = []
_main_dock_widget = None

# 热重载相关
_watcher_thread = None
_watcher_stop = threading.Event()
# 记录各模块文件的修改时间
_module_mtimes = {}


def _get_plugin_dir():
    """获取插件目录路径"""
    return os.path.dirname(os.path.abspath(__file__))


def _load_config():
    """加载 config.json 配置"""
    config_path = os.path.join(_get_plugin_dir(), "config.json")
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _collect_module_files():
    """收集 matagent 包下所有 .py 文件的路径和修改时间"""
    plugin_dir = _get_plugin_dir()
    files = {}
    for root, dirs, names in os.walk(plugin_dir):
        # 跳过 __pycache__
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in names:
            if name.endswith(".py"):
                fullpath = os.path.join(root, name)
                try:
                    files[fullpath] = os.path.getmtime(fullpath)
                except OSError:
                    pass
    return files


def _get_submodules():
    """递归获取 matagent 包下所有子模块名"""
    import matagent
    import pkgutil

    modules = [matagent]
    for _, name, is_pkg in pkgutil.walk_packages(
        matagent.__path__, prefix="matagent."
    ):
        try:
            mod = sys.modules.get(name)
            if mod:
                modules.append(mod)
        except Exception:
            pass
    return modules


def reload_plugin():
    """热重载：停止插件 → 重载所有模块 → 重新启动"""
    import importlib

    print("[MatAgent] 热重载中...")

    # 1. 停止旧插件
    stop_plugin()

    # 2. 重载所有 matagent 子模块（从叶子到根）
    submodules = _get_submodules()
    # 按深度倒序，先重载深层模块
    submodules.sort(key=lambda m: m.__name__.count("."), reverse=True)
    for mod in submodules:
        try:
            importlib.reload(mod)
        except Exception as e:
            print(f"[MatAgent] 重载 {mod.__name__} 失败: {e}")

    # 3. 重置文件修改时间快照
    global _module_mtimes
    _module_mtimes = _collect_module_files()

    # 4. 重新启动
    start_plugin()
    print("[MatAgent] 热重载完成 ✓")


def _start_file_watcher():
    """启动文件监控线程（每 2 秒轮询文件修改时间）"""
    global _watcher_thread, _watcher_stop, _module_mtimes

    _module_mtimes = _collect_module_files()

    def _watch_loop():
        while not _watcher_stop.is_set():
            current_mtimes = _collect_module_files()
            for path, mtime in current_mtimes.items():
                old_mtime = _module_mtimes.get(path, 0)
                if mtime > old_mtime:
                    print(f"[MatAgent] 检测到文件变更: {os.path.basename(path)}")
                    # 用 Qt 信号在主线程执行重载
                    QtCore.QTimer.singleShot(500, reload_plugin)
                    _module_mtimes = current_mtimes
                    break
            _module_mtimes = current_mtimes
            _watcher_stop.wait(2.0)

    _watcher_thread = threading.Thread(target=_watch_loop, daemon=True)
    _watcher_thread.start()
    print("[MatAgent] 文件监控已启动（每 2s 检测变更）")


def start_plugin():
    """SP 插件入口：注册菜单和 Dock Widget"""
    from matagent.ui.main_panel import MainPanel

    global _main_dock_widget
    parent = substance_painter.ui.get_main_window()

    # 创建主面板
    _main_dock_widget = MainPanel(parent=parent, config=_load_config())

    # 注册为 Dock Widget
    dock = substance_painter.ui.add_dock_widget(_main_dock_widget)
    dock.show()

    # 在菜单栏添加入口
    action = QtGui.QAction("MatAgent", triggered=lambda: dock.show())
    substance_painter.ui.add_action(
        substance_painter.ui.ApplicationMenu.Window, action
    )
    _substance_ui_elements.append(action)
    _substance_ui_elements.append(dock)

    # 启动文件监控（自动热重载）
    _start_file_watcher()


def stop_plugin():
    """SP 插件退出：清理 UI + 停止文件监控"""
    global _watcher_thread

    # 停止文件监控
    _watcher_stop.set()

    # 清理 UI
    for elem in _substance_ui_elements:
        try:
            substance_painter.ui.delete_ui_element(elem)
        except Exception:
            pass
    _substance_ui_elements.clear()
