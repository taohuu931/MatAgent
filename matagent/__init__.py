
# === vendor 依赖（内嵌纯 Python 库，零安装） ===
import sys as _sys, os as _os
_vendor_dir = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "vendor")
if _os.path.isdir(_vendor_dir) and _vendor_dir not in _sys.path:
    _sys.path.insert(0, _vendor_dir)# MatAgent - Substance Painter AI Material Generation Plugin

import os
import sys
import json

# SP 环境导入（测试环境自动降级）
try:
    import substance_painter.ui as _sp_ui
except ImportError:
    _sp_ui = None

try:
    from PySide2 import QtWidgets, QtCore
except ImportError:
    QtWidgets = None
    QtCore = None

PLUGIN_NAME = "MatAgent"
VERSION = "0.1.0"

_ui_elements = []
_dock_widget = None
_started = False
_watcher_timer = None
_watcher_skip = 0
_module_mtimes = {}


def _plugin_dir():
    return os.path.dirname(os.path.abspath(__file__))


def _load_config():
    path = os.path.join(_plugin_dir(), "config.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    return {}


def _collect_mtimes():
    d = {}
    for root, dirs, names in os.walk(_plugin_dir()):
        dirs[:] = [x for x in dirs if x != "__pycache__"]
        for name in names:
            if name.endswith(".py"):
                fp = os.path.join(root, name)
                try:
                    d[fp] = os.path.getmtime(fp)
                except OSError:
                    pass
    return d


def _get_submodules():
    import matagent
    import importlib
    import pkgutil
    mods = [matagent]
    for _, name, is_pkg in pkgutil.walk_packages(matagent.__path__, prefix="matagent."):
        m = sys.modules.get(name)
        if m:
            mods.append(m)
    return mods


def reload_plugin():
    """Hot reload: stop -> reload all -> restart"""
    if _sp_ui is None:
        return

    import importlib

    print("[MatAgent] Hot reloading...")

    stop_plugin()

    mods = _get_submodules()
    mods.sort(key=lambda m: m.__name__.count("."), reverse=True)
    for m in mods:
        try:
            importlib.reload(m)
        except Exception as e:
            print("[MatAgent] Reload skip {}: {}".format(m.__name__, e))

    global _module_mtimes
    _module_mtimes = _collect_mtimes()

    try:
        start_plugin()
        print("[MatAgent] Hot reload done")
    except Exception as e:
        print("[MatAgent] Start failed: {}".format(e))


def _watcher_tick():
    """QTimer 回调：检测文件变更并触发热重载（运行在主线程）"""
    global _watcher_skip, _module_mtimes

    _watcher_skip += 1
    if _watcher_skip <= 2:
        return

    cur = _collect_mtimes()
    for p, t in cur.items():
        if t > _module_mtimes.get(p, 0):
            print("[MatAgent] changed: {}".format(os.path.basename(p)))
            reload_plugin()
            return
    _module_mtimes.update(cur)


def _start_watcher():
    """启动主线程 QTimer 文件变更监视器"""
    if QtCore is None:
        return

    global _watcher_timer, _watcher_skip, _module_mtimes
    _module_mtimes = _collect_mtimes()
    _watcher_skip = 0
    _watcher_timer = QtCore.QTimer()
    _watcher_timer.timeout.connect(_watcher_tick)
    _watcher_timer.start(2000)


def _stop_watcher():
    """停止文件监视器"""
    global _watcher_timer
    if _watcher_timer is not None:
        _watcher_timer.stop()
        _watcher_timer = None


def start_plugin():
    global _started, _dock_widget

    if _started:
        return
    if _sp_ui is None:
        return

    from matagent.ui.main_panel import MainPanel

    parent = _sp_ui.get_main_window()
    _dock_widget = MainPanel(parent=parent, config=_load_config())
    dock = _sp_ui.add_dock_widget(_dock_widget)
    dock.show()

    action = QtWidgets.QAction("MatAgent", triggered=lambda: dock.show())
    _sp_ui.add_action(
        _sp_ui.ApplicationMenu.Window, action
    )
    _ui_elements.append(action)
    _ui_elements.append(dock)

    _start_watcher()
    _started = True

    print("[MatAgent] started")


def stop_plugin():
    global _started

    _stop_watcher()

    if _sp_ui is not None:
        for e in _ui_elements:
            try:
                _sp_ui.delete_ui_element(e)
            except Exception:
                pass
    _ui_elements.clear()

    _started = False


# SP 8.x 关闭插件时调用 close_plugin，别名到 stop_plugin
close_plugin = stop_plugin
