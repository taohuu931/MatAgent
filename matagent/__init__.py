# MatAgent - Substance Painter AI Material Generation Plugin

import os
import sys
import json
import threading
import substance_painter.ui
from PySide2 import QtWidgets, QtCore

PLUGIN_NAME = "MatAgent"
VERSION = "0.1.0"

_ui_elements = []
_dock_widget = None
_started = False
_watcher_thread = None
_watcher_stop = threading.Event()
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
    import importlib

    print("[MatAgent] Hot reloading...")

    stop_plugin()

    mods = _get_submodules()
    mods.sort(key=lambda m: m.__name__.count("."), reverse=True)
    for m in mods:
        try:
            importlib.reload(m)
        except Exception as e:
            print(f"[MatAgent] Reload skip {m.__name__}: {e}")

    global _module_mtimes
    _module_mtimes = _collect_mtimes()

    try:
        start_plugin()
        print("[MatAgent] Hot reload done")
    except Exception as e:
        print(f"[MatAgent] Start failed: {e}")


def _start_watcher():
    global _watcher_thread, _watcher_stop, _module_mtimes
    _module_mtimes = _collect_mtimes()

    def loop():
        # skip first check to avoid startup noise
        _watcher_stop.wait(3.0)
        while not _watcher_stop.is_set():
            cur = _collect_mtimes()
            for p, t in cur.items():
                if t > _module_mtimes.get(p, 0):
                    print(f"[MatAgent] changed: {os.path.basename(p)}")
                    QtCore.QTimer.singleShot(500, reload_plugin)
                    break
            _module_mtimes.update(cur)
            _watcher_stop.wait(2.0)

    _watcher_thread = threading.Thread(target=loop, daemon=True)
    _watcher_thread.start()


def start_plugin():
    global _started, _dock_widget

    if _started:
        return

    from matagent.ui.main_panel import MainPanel

    parent = substance_painter.ui.get_main_window()
    _dock_widget = MainPanel(parent=parent, config=_load_config())
    dock = substance_painter.ui.add_dock_widget(_dock_widget)
    dock.show()

    action = QtWidgets.QAction("MatAgent", triggered=lambda: dock.show())
    substance_painter.ui.add_action(
        substance_painter.ui.ApplicationMenu.Window, action
    )
    _ui_elements.append(action)
    _ui_elements.append(dock)

    _start_watcher()
    _started = True

    print("[MatAgent] started")


def stop_plugin():
    global _started

    _watcher_stop.set()

    for e in _ui_elements:
        try:
            substance_painter.ui.delete_ui_element(e)
        except Exception:
            pass
    _ui_elements.clear()

    _started = False