# MatAgent — 主面板 Dock Widget
#
# 两步工作流：分析 → 查看/编辑提示词 → 生成
#

import os

from PySide2 import QtWidgets, QtCore, QtGui


class MainPanel(QtWidgets.QWidget):
    """MatAgent main dock panel"""

    def __init__(self, parent=None, config=None):
        super().__init__(parent)
        self.config = config or {}
        self.setWindowTitle("MatAgent")
        self.setMinimumWidth(360)

        self._reference_path = ""
        self._orchestrator = None
        self._analysis_result = None   # 分析阶段结果
        self._generated_textures = {}   # channel → path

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
        layout.addWidget(self._build_separator())

        # Style parameters
        layout.addWidget(self._build_style_section())
        layout.addWidget(self._build_separator())

        # Description
        layout.addWidget(QtWidgets.QLabel("补充描述 (可选):"))
        self._desc_edit = QtWidgets.QTextEdit()
        self._desc_edit.setMaximumHeight(50)
        self._desc_edit.setPlaceholderText("描述材质特征、年代、使用场景等...")
        layout.addWidget(self._desc_edit)

        # Step 1 button
        self._analyze_btn = QtWidgets.QPushButton("🔍 分析并生成提示词")
        self._analyze_btn.setMinimumHeight(34)
        self._analyze_btn.setStyleSheet("QPushButton { font-weight: bold; }")
        layout.addWidget(self._analyze_btn)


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

        # ---- 分析结果区域（初始隐藏） ----
        self._analysis_group = self._build_analysis_result_section()
        layout.addWidget(self._analysis_group)

        # Step 2 button
        self._generate_btn = QtWidgets.QPushButton("🚀 生成材质")
        self._generate_btn.setMinimumHeight(34)
        self._generate_btn.setStyleSheet("QPushButton { font-weight: bold; }")
        self._generate_btn.setEnabled(False)
        layout.addWidget(self._generate_btn)

        # Cancel button (works for both analyze and generate)
        self._cancel_btn = QtWidgets.QPushButton("取消")
        self._cancel_btn.setEnabled(False)
        layout.addWidget(self._cancel_btn)

        # ---- 生成结果区域（初始隐藏） ----
        self._results_label = QtWidgets.QLabel("")
        self._results_label.setWordWrap(True)
        self._results_label.setVisible(False)
        layout.addWidget(self._results_label)

        layout.addStretch()

    def _build_reference_section(self) -> QtWidgets.QWidget:
        group = QtWidgets.QGroupBox("参考图")
        gl = QtWidgets.QVBoxLayout(group)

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

        self._ref_path_label = QtWidgets.QLabel("未选择参考图")
        self._ref_path_label.setAlignment(QtCore.Qt.AlignCenter)
        self._ref_path_label.setStyleSheet("color: #888; font-size: 11px;")
        self._ref_path_label.setWordWrap(True)
        gl.addWidget(self._ref_path_label)

        pick_btn = QtWidgets.QPushButton("选择参考图...")
        pick_btn.clicked.connect(self._on_pick_reference)
        gl.addWidget(pick_btn)

        return group

    def _build_style_section(self) -> QtWidgets.QWidget:
        group = QtWidgets.QGroupBox("风格参数")
        gl = QtWidgets.QVBoxLayout(group)
        gl.setSpacing(6)

        gl.addWidget(QtWidgets.QLabel("风格强度"))
        self._style_strength = self._make_slider(0, 100, 50, "%")
        gl.addWidget(self._style_strength)

        gl.addWidget(QtWidgets.QLabel("颜色倾向"))
        self._color_bias = QtWidgets.QComboBox()
        self._color_bias.addItems(["中性 (Neutral)", "暖色调 (Warm)", "冷色调 (Cool)"])
        gl.addWidget(self._color_bias)

        gl.addWidget(QtWidgets.QLabel("细节密度"))
        self._detail_density = self._make_slider(0, 100, 60, "%")
        gl.addWidget(self._detail_density)

        gl.addWidget(QtWidgets.QLabel("粗糙度偏差"))
        self._roughness_bias = self._make_slider(0, 100, 50, "%")
        gl.addWidget(self._roughness_bias)

        return group

    def _build_analysis_result_section(self) -> QtWidgets.QWidget:
        """构建分析结果展示区：结构化字段 + 可编辑提示词"""
        group = QtWidgets.QGroupBox("分析结果")
        gl = QtWidgets.QVBoxLayout(group)
        gl.setSpacing(6)

        # Summary line
        self._analysis_summary = QtWidgets.QLabel("")
        self._analysis_summary.setWordWrap(True)
        self._analysis_summary.setStyleSheet("color: #4caf50; font-weight: bold;")
        gl.addWidget(self._analysis_summary)

        # Palette display
        self._palette_label = QtWidgets.QLabel("")
        self._palette_label.setWordWrap(True)
        gl.addWidget(self._palette_label)

        # Surface features
        self._features_label = QtWidgets.QLabel("")
        self._features_label.setWordWrap(True)
        gl.addWidget(self._features_label)

        # Prompt (editable)
        gl.addWidget(QtWidgets.QLabel("<b>生成提示词 (可编辑):</b>"))
        self._prompt_edit = QtWidgets.QTextEdit()
        self._prompt_edit.setMinimumHeight(100)
        self._prompt_edit.setPlaceholderText("请先点击上方「分析并生成提示词」按钮，LLM 生成的提示词将显示在这里，你可以编辑后再生成...")
        self._prompt_edit.setStyleSheet("QTextEdit { font-family: 'Consolas', 'Courier New', monospace; font-size: 12px; }")
        gl.addWidget(self._prompt_edit)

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
        self._analyze_btn.clicked.connect(self._on_analyze)
        self._generate_btn.clicked.connect(self._on_generate)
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

        pix = QtGui.QPixmap(path)
        if not pix.isNull():
            scaled = pix.scaled(
                self._thumb.width() - 8, self._thumb.height() - 8,
                QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation
            )
            self._thumb.setPixmap(scaled)
        else:
            self._thumb.setText("❌\n无法加载")

    def _on_analyze(self):
        """Step 1: 仅执行 LLM 分析"""
        if not self._reference_path:
            QtWidgets.QMessageBox.warning(self, "提示", "请先选择参考图")
            return

        from matagent.agents.orchestrator import Orchestrator

        self._orchestrator = Orchestrator(self.config)
        self._orchestrator.on_progress = self._on_progress
        self._orchestrator.on_complete = self._on_analysis_complete
        self._orchestrator.on_error = self._on_error

        # analysis result section (always visible, populated after analysis)
        self._results_label.setVisible(False)
        self._analyze_btn.setEnabled(False)
        self._generate_btn.setEnabled(False)
        self._cancel_btn.setEnabled(True)
        self._progress.setValue(0)
        self._status.setText("分析中...")
        self._status.setStyleSheet("color: #ccc;")
        self._analysis_result = None

        style_params = self._collect_style_params()
        description = self._desc_edit.toPlainText().strip()
        self._orchestrator.run_analysis(self._reference_path, description, style_params)

    def _on_analysis_complete(self, result):
        """Step 1 完成：展示结构化分析结果 + 可编辑提示词"""
        QtCore.QTimer.singleShot(0, lambda: self._show_analysis_result(result))

    def _show_analysis_result(self, result):
        analysis = result.get("analysis", {})
        self._analysis_result = analysis

        material_type = analysis.get("material_type", "unknown")
        wear_level = analysis.get("wear_level", "unknown")
        texture_pattern = analysis.get("texture_pattern", "unknown")
        self._analysis_summary.setText(
            "材质类型: {}  |  磨损: {}  |  纹理: {}".format(
                material_type, wear_level, texture_pattern
            )
        )

        # Color palette
        palette = analysis.get("color_palette", [])
        if palette:
            swatches = []
            for c in palette:
                hex_color = c.get("hex", "#888")
                name = c.get("name", "")
                role = c.get("role", "")
                swatches.append(
                    '<span style="display:inline-block;width:14px;height:14px;'
                    'background:{};border:1px solid #666;border-radius:2px;'
                    'margin-right:4px;vertical-align:middle;"></span>'
                    '{} <span style="color:#888;">({})</span>'.format(hex_color, name, role)
                )
            self._palette_label.setText("调色板: " + "  ".join(swatches))
        else:
            self._palette_label.setText("")

        # Surface features
        features = analysis.get("surface_features", [])
        if features:
            self._features_label.setText("表面特征: " + ", ".join(features))
        else:
            self._features_label.setText("")

        # Editable prompt
        prompt = analysis.get("generated_prompt", "")
        self._prompt_edit.setPlainText(prompt)

        self._analysis_group.setVisible(True)
        self._progress.setValue(100)
        self._status.setText("✅ 分析完成 — 请检查并编辑提示词，然后点击\"生成材质\"")
        self._status.setStyleSheet("color: #4caf50;")
        self._analyze_btn.setEnabled(True)
        self._generate_btn.setEnabled(True)
        self._cancel_btn.setEnabled(False)

    def _on_generate(self):
        """Step 2: 用当前提示词触发生成"""
        if not self._reference_path:
            QtWidgets.QMessageBox.warning(self, "提示", "请先选择参考图")
            return

        prompt_text = self._prompt_edit.toPlainText().strip()
        if not prompt_text:
            QtWidgets.QMessageBox.warning(self, "提示", "提示词为空，请先执行分析或手动输入提示词")
            return

        from matagent.agents.orchestrator import Orchestrator

        self._orchestrator = Orchestrator(self.config)
        self._orchestrator.on_progress = self._on_progress
        self._orchestrator.on_complete = self._on_generation_complete
        self._orchestrator.on_error = self._on_error

        self._generate_btn.setEnabled(False)
        self._analyze_btn.setEnabled(False)
        self._cancel_btn.setEnabled(True)
        self._progress.setValue(0)
        self._status.setText("生成中...")
        self._status.setStyleSheet("color: #ccc;")
        self._results_label.setVisible(False)
        self._generated_textures = {}

        self._orchestrator.run_generation(prompt_text, self._reference_path)

    def _on_generation_complete(self, result):
        """Step 2 完成：展示生成结果 + 回填 SP"""
        QtCore.QTimer.singleShot(0, lambda: self._show_generation_result(result))

    def _show_generation_result(self, result):
        textures = result.get("textures", {})
        self._generated_textures = textures
        self._backfill_result(textures)

        self._progress.setValue(100)
        self._status.setText("✅ 材质生成完成")
        self._status.setStyleSheet("color: #4caf50;")
        self._analyze_btn.setEnabled(True)
        self._generate_btn.setEnabled(True)
        self._cancel_btn.setEnabled(False)

        if textures:
            lines = ["<b>生成的贴图通道:</b>"]
            for channel, path in textures.items():
                filename = os.path.basename(path) if path else "—"
                lines.append("  • {}: {}".format(channel, filename))
            self._results_label.setText("<br>".join(lines))
            self._results_label.setVisible(True)

    def _on_cancel(self):
        if self._orchestrator:
            self._orchestrator.cancel()
        self._status.setText("已取消")
        self._status.setStyleSheet("color: #f80;")
        self._analyze_btn.setEnabled(True)
        self._generate_btn.setEnabled(self._analysis_result is not None)
        self._cancel_btn.setEnabled(False)

    def _on_progress(self, state, message, percent):
        QtCore.QTimer.singleShot(0, lambda: self._update_progress(message, percent))

    def _update_progress(self, message: str, percent: int):
        self._progress.setValue(percent)
        self._status.setText(message)

    def _on_error(self, error_message):
        QtCore.QTimer.singleShot(0, lambda: self._handle_error(error_message))

    def _handle_error(self, error_message):
        self._status.setText("❌ 错误: {}".format(error_message))
        self._status.setStyleSheet("color: #f44336;")
        self._analyze_btn.setEnabled(True)
        self._generate_btn.setEnabled(self._analysis_result is not None)
        self._cancel_btn.setEnabled(False)

    # ---- Helpers ----

    def _collect_style_params(self) -> dict:
        return {
            "style_strength": self._get_slider_value(self._style_strength),
            "color_bias": self._get_color_bias(),
            "detail_density": self._get_slider_value(self._detail_density),
            "roughness_bias": self._get_slider_value(self._roughness_bias),
        }

    @staticmethod
    def _get_slider_value(widget: QtWidgets.QWidget) -> float:
        slider = widget.findChild(QtWidgets.QSlider)
        if slider:
            return slider.value() / 100.0
        return 0.5

    def _get_color_bias(self) -> str:
        idx = self._color_bias.currentIndex()
        return ["neutral", "warm", "cool"][idx]

    @staticmethod
    def _get_sp_texture_set():
        try:
            import substance_painter.textureset
            ts = substance_painter.textureset.get_current_texture_set()
            if ts:
                return ts
        except Exception:
            pass
        return None

    def _backfill_result(self, textures: dict):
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
