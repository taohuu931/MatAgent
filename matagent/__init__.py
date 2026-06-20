# MatAgent — Substance Painter 智能材质生成插件
#
# 安装方式：pip install -r requirements.txt 到 SP 可访问的 Python 环境
# 安装路径：%USERPROFILE%\Documents\Adobe\Adobe Substance 3D Painter\python\

import os
import json
import substance_painter.ui
from PySide6 import QtWidgets, QtCore, QtGui

PLUGIN_NAME = "MatAgent"
VERSION = "0.1.0"

# 全局 UI 元素引用，用于 stop_plugin 清理
_substance_ui_elements = []
_main_dock_widget = None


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


def stop_plugin():
    """SP 插件退出：清理所有 UI 元素"""
    for elem in _substance_ui_elements:
        try:
            substance_painter.ui.delete_ui_element(elem)
        except Exception:
            pass
    _substance_ui_elements.clear()
