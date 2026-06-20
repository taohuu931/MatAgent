# MatAgent — 主面板 Dock Widget
#
# 参考图选择 / 风格参数 / 生成按钮 / 进度条 / 状态显示
#

import os

from PySide2 import QtWidgets, QtCore, QtGui


class MainPanel(QtWidgets.QWidget):
    """MatAgent main dock panel"""

    def __init__(self, parent=None, config=None):
        super().__init__(parent)
        self.config = config or {}
        self.setWindowTitle("MatAgent")
        self.setMinimumWidth(340)

        self._reference_path = ""
        self._orchestrator = None
        self._generated_textures = {}  # channel → path

        self._build()
        self._connect_signals()

    # ---- UI construction ----

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # Header
        header = QtWidgets.QLabel("<h2>MatAgent</h2><p style='color:#888;'>智能材质生成</p>")
        header.setWordWrap(True)
        layout.addWidget(header)

        # Reference image
        layout.addWidget(self._build_reference_section())

        # Separator
        layout.addWidget(self._build_separator())

        # Style parameters
        layout.addWidget(self._build_style_section())

        # Separator
        layout.addWidget(self._build_separator())

        # Description
        layout.addWidget(QtWidgets.QLabel("补充描述 (可选):"))
        self._desc_edit = QtWidgets.QTextEdit()
        self._desc_edit.setMaximumHeight(60)
        self._desc_edit.setPlaceholderText("描述材质特征、年代、使用场景等...")
        layout.addWidget(self._desc_edit)

        # Buttons
        btn_layout = QtWidgets.QHBoxLayout()
        self._gen_btn = QtWidgets.QPushButton("生成材质")
        self._gen_btn.setMinimumHeight(36)
        self._gen_btn.setStyleSheet("QPushButton { font-weight: bold; }")
        self._cancel_btn = QtWidgets.QPushButton("取消")
        self._cancel_btn.setEnabled(False)
        btn_layout.addWidget(self._gen_btn, 2)
        btn_layout.addWidget(self._cancel_btn, 1)
        layout.addLayout(btn_layout)

        # Progress bar
        self._progress = QtWidgets.QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setTextVisible(True)
        layout.addWidget(self._progress)

        # Status label
        self._status = QtWidgets.QLabel("就绪")
        self._status.setAlignment(QtCore.Qt.AlignCenter)
        self._status.setStyleSheet("color: #888;")
        layout.addWidget(self._status)

        # Results area
        self._results_label = QtWidgets.QLabel("")
        self._results_label.setWordWrap(True)
        self._results_label.setVisible(False)
        layout.addWidget(self._results_label)

        layout.addStretch()

    def _build_reference_section(self) -> QtWidgets.QWidget:
        group = QtWidgets.QGroupBox("参考图")
        gl = QtWidgets.QVBoxLayout(group)

        # Thumbnail
        self._thumb = QtWidgets.QLabel()
        self._thumb.setFixedSize(160, 120)
        self._thumb.setAlignment(QtCore.Qt.AlignCenter)
        self._thumb.setStyleSheet("QLabel { background: #2a2a2a; border: 1px solid #555; border-radius: 4px; }")
        self._thumb.setText("📷\n未选择")
        th_layout = QtWidgets.QHBoxLayout()
        th_layout.addStretch()
        th_layout.addWidget(self._thumb)
        th_layout.addStretch()
        gl.addLayout(th_layout)

        # Path label
        self._ref_path_label = QtWidgets.QLabel("未选择参考图")
        self._ref_path_label.setAlignment(QtCore.Qt.AlignCenter)
        self._ref_path_label.setStyleSheet("color: #888; font-size: 11px;")
        self._ref_path_label.setWordWrap(True)
        gl.addWidget(self._ref_path_label)

        # Pick button
        pick_btn = QtWidgets.QPushButton("选择参考图...")
        pick_btn.clicked.connect(self._on_pick_reference)
        gl.addWidget(pick_btn)

        return group

    def _build_style_section(self) -> QtWidgets.QWidget:
        group = QtWidgets.QGroupBox("风格参数")
        gl = QtWidgets.QVBoxLayout(group)
        gl.setSpacing(6)

        # Style strength
        gl.addWidget(QtWidgets.QLabel("风格强度"))
        self._style_strength = self._make_slider(0, 100, 50, "%")
        gl.addWidget(self._style_strength)

        # Color bias
        gl.addWidget(QtWidgets.QLabel("颜色倾向"))
        self._color_bias = QtWidgets.QComboBox()
        self._color_bias.addItems(["中性 (Neutral)", "暖色调 (Warm)", "冷色调 (Cool)"])
        gl.addWidget(self._color_bias)

        # Detail density
        gl.addWidget(QtWidgets.QLabel("细节密度"))
        self._detail_density = self._make_slider(0, 100, 60, "%")
        gl.addWidget(self._detail_density)

        # Roughness bias
        gl.addWidget(QtWidgets.QLabel("粗糙度偏差"))
        self._roughness_bias = self._make_slider(0, 100, 50, "%")
        gl.addWidget(self._roughness_bias)

        return group

    @staticmethod
    def _make_slider(min_val: int, max_val: int, default: int, suffix: str) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)

        slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        slider.setRange(min_val, max_val)
        slider.setValue(default)
        label = QtWidgets.QLabel("{}{}".format(default, suffix))
        label.setFixedWidth(40)
        label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)

        slider.valueChanged.connect(lambda v: label.setText("{}{}".format(v, suffix)))

        layout.addWidget(slider, 1)
        layout.addWidget(label, 0)
        return w

    @staticmethod
    def _build_separator() -> QtWidgets.QFrame:
        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.HLine)
        line.setFrameShadow(QtWidgets.QFrame.Sunken)
        return line

    # ---- Signal wiring ----

    def _connect_signals(self):
        self._gen_btn.clicked.connect(self._on_generate)
        self._cancel_btn.clicked.connect(self._on_cancel)

    # ---- Slot handlers ----

    def _on_pick_reference(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "选择参考图", "",
            "Images (*.png *.jpg *.jpeg *.bmp *.tiff *.tif *.webp);;All Files (*)"
        )
        if not path:
            return
        self._reference_path = path
        self._ref_path_label.setText(os.path.basename(path))
        self._ref_path_label.setToolTip(path)

        # Show thumbnail
        pix = QtGui.QPixmap(path)
        if not pix.isNull():
            scaled = pix.scaled(
                self._thumb.width() - 8, self._thumb.height() - 8,
                QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation
            )
            self._thumb.setPixmap(scaled)
        else:
            self._thumb.setText("❌\n无法加载")

    def _on_generate(self):
        if not self._reference_path:
            QtWidgets.QMessageBox.warning(self, "提示", "请先选择参考图")
            return

        # Build style params
        style_params = self._collect_style_params()

        # Create orchestrator
        from matagent.agents.orchestrator import Orchestrator

        self._orchestrator = Orchestrator(self.config)
        self._orchestrator.on_progress = self._on_progress
        self._orchestrator.on_complete = self._on_complete
        self._orchestrator.on_error = self._on_error

        # UI state
        self._gen_btn.setEnabled(False)
        self._cancel_btn.setEnabled(True)
        self._progress.setValue(0)
        self._status.setText("启动中...")
        self._status.setStyleSheet("color: #ccc;")
        self._results_label.setVisible(False)
        self._generated_textures = {}

        description = self._desc_edit.toPlainText().strip()
        self._orchestrator.run(self._reference_path, description, style_params)

    def _on_cancel(self):
        if self._orchestrator:
            self._orchestrator.cancel()
        self._status.setText("已取消")
        self._status.setStyleSheet("color: #f80;")
        self._reset_ui_state()

    def _on_progress(self, state, message, percent):
        """回调：从后台线程调用，通过 QTimer 回到主线程"""
        QtCore.QTimer.singleShot(0, lambda: self._update_progress(message, percent))

    def _update_progress(self, message: str, percent: int):
        self._progress.setValue(percent)
        self._status.setText(message)

    def _on_complete(self, result):
        """回调：流水线完成 — 从后台线程调用，通过 QTimer 回到主线程"""
        QtCore.QTimer.singleShot(0, lambda: self._handle_complete(result))

    def _handle_complete(self, result):
        self._progress.setValue(100)
        self._status.setText("✅ 材质生成完成")
        self._status.setStyleSheet("color: #4caf50;")
        self._reset_ui_state()

        textures = result.get("textures", {})
        self._generated_textures = textures

        # 回填到 SP Texture Set（在主线程执行）
        self._backfill_result(textures)

        # Show results
        if textures:
            lines = ["<b>生成的贴图通道:</b>"]
            for channel, path in textures.items():
                filename = os.path.basename(path) if path else "—"
                lines.append("  • {}: {}".format(channel, filename))
            self._results_label.setText("<br>".join(lines))
            self._results_label.setVisible(True)

    def _on_error(self, error_message):
        """回调：流水线错误 — 从后台线程调用，通过 QTimer 回到主线程"""
        QtCore.QTimer.singleShot(0, lambda: self._handle_error(error_message))

    def _handle_error(self, error_message):
        self._status.setText("❌ 错误: {}".format(error_message))
        self._status.setStyleSheet("color: #f44336;")
        self._reset_ui_state()

    # ---- Helpers ----

    def _collect_style_params(self) -> dict:
        """从 UI 控件收集风格参数"""
        return {
            "style_strength": self._get_slider_value(self._style_strength),
            "color_bias": self._get_color_bias(),
            "detail_density": self._get_slider_value(self._detail_density),
            "roughness_bias": self._get_slider_value(self._roughness_bias),
        }

    @staticmethod
    def _get_slider_value(widget: QtWidgets.QWidget) -> float:
        """从 slider 容器中提取 normalized 值 (0.0~1.0)"""
        slider = widget.findChild(QtWidgets.QSlider)
        if slider:
            return slider.value() / 100.0
        return 0.5

    def _get_color_bias(self) -> str:
        idx = self._color_bias.currentIndex()
        return ["neutral", "warm", "cool"][idx]

    @staticmethod
    def _get_sp_texture_set():
        """获取当前 SP Texture Set（安全调用）"""
        try:
            import substance_painter.textureset
            ts = substance_painter.textureset.get_current_texture_set()
            if ts:
                return ts
        except Exception:
            pass
        return None

    def _backfill_result(self, textures: dict):
        """在主线程将生成贴图回填到 SP Texture Set"""
        if not textures:
            return

        ts = self._get_sp_texture_set()
        if ts is None:
            self._status.setText("⚠️ 贴图已生成，但未找到 SP Texture Set（请打开项目后重试）")
            self._status.setStyleSheet("color: #ff9800;")
            return

        try:
            from matagent.agents.generator import Generator
            Generator.backfill_to_texture_set(ts, textures)
        except Exception as e:
            self._status.setText("⚠️ 贴图生成成功，但 SP 图层创建失败: {}".format(e))
            self._status.setStyleSheet("color: #ff9800;")

    def _reset_ui_state(self):
        self._gen_btn.setEnabled(True)
        self._cancel_btn.setEnabled(False)
