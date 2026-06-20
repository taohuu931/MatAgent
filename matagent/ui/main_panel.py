from PySide2 import QtWidgets, QtCore


class MainPanel(QtWidgets.QWidget):
    """MatAgent main dock panel"""

    def __init__(self, parent=None, config=None):
        super().__init__(parent)
        self.config = config or {}
        self.setWindowTitle("MatAgent")
        self.setMinimumWidth(320)
        self._build()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        title = QtWidgets.QLabel("<h2>MatAgent</h2><p>Reference -> Analysis -> Generation</p>")
        title.setWordWrap(True)
        layout.addWidget(title)
        info = QtWidgets.QLabel("UI under development (Phase 1.4)")
        info.setAlignment(QtCore.Qt.AlignCenter)
        layout.addWidget(info)
        layout.addStretch()