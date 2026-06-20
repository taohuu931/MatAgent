# MatAgent — UI 主面板（Dock Widget）
# 
# 提供：参考图导入、风格参数调节、分析/生成按钮、进度条、
#       历史版本浏览、质检报告查看、导出控制
#

from PySide2 import QtWidgets, QtCore, QtGui


class MainPanel(QtWidgets.QWidget):
    """MatAgent 主面板 — SP Dock Widget"""

    def __init__(self, parent=None, config=None):
        super().__init__(parent)
        self.config = config or {}
        self.setWindowTitle("MatAgent — 智能材质生成")
        self.setMinimumWidth(320)
        self._setup_ui()

    def _setup_ui(self):
        layout = QtWidgets.QVBoxLayout(self)

        # 标题
        title = QtWidgets.QLabel("<h2>MatAgent</h2><p>参考图 → 风格分析 → 材质生成</p>")
        title.setWordWrap(True)
        layout.addWidget(title)

        # 占位：后续 Phase 1.4 实现完整 UI
        placeholder = QtWidgets.QLabel("UI 开发中（Phase 1.4）...")
        placeholder.setAlignment(QtCore.Qt.AlignCenter)
        layout.addWidget(placeholder)

        layout.addStretch()
