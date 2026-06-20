# MatAgent — 主控调度器（状态机、错误处理、版本快照触发）
# 
# 状态枚举: IDLE → ANALYZING → GENERATING → DONE | ERROR | CANCELLED
# 支持两步独立执行：分析 → 查看/编辑提示词 → 生成
#

import threading
import enum
import traceback


class PipelineState(enum.Enum):
    IDLE = "idle"
    ANALYZING = "analyzing"
    GENERATING = "generating"
    DONE = "done"
    ERROR = "error"
    CANCELLED = "cancelled"


class Orchestrator:
    """主控器：驱动 Agent 流水线（支持分步执行）"""

    def __init__(self, config: dict):
        self.config = config
        self.state = PipelineState.IDLE
        self._cancel_flag = threading.Event()
        self._thread = None
        self._result = None

        # 回调（由 UI 注册）
        self.on_progress = None   # callable(state, message, percent)
        self.on_complete = None   # callable(result)
        self.on_error = None      # callable(error_message)

    # ---- 两步独立执行 ----

    def run_analysis(self, reference_image: str, description: str = "", style_params: dict = None):
        """
        仅执行风格分析（不触发生成）。
        
        完成后通过 on_complete 回调返回 analysis dict，
        其中 generated_prompt 已融合用户风格参数。
        """
        if self.state != PipelineState.IDLE:
            raise RuntimeError("流水线正在运行中，当前状态: {}".format(self.state.value))
        self._cancel_flag.clear()
        self._result = None
        self._thread = threading.Thread(
            target=self._run_analysis_only,
            args=(reference_image, description, style_params or {}),
            daemon=True,
        )
        self._thread.start()

    def run_generation(self, prompt_text: str, reference_image_path: str):
        """
        仅执行材质生成（不重新分析）。
        
        Args:
            prompt_text: 用户确认后的提示词（可能经过手动编辑）
            reference_image_path: 参考图路径
        """
        if self.state != PipelineState.IDLE:
            raise RuntimeError("流水线正在运行中，当前状态: {}".format(self.state.value))
        self._cancel_flag.clear()
        self._result = None
        self._thread = threading.Thread(
            target=self._run_generation_only,
            args=(prompt_text, reference_image_path),
            daemon=True,
        )
        self._thread.start()

    def run(self, reference_image: str, description: str = "", style_params: dict = None):
        """一键流水线（兼容旧接口）：分析 + 生成连续执行"""
        if self.state != PipelineState.IDLE:
            raise RuntimeError("流水线正在运行中，当前状态: {}".format(self.state.value))
        self._cancel_flag.clear()
        self._result = None
        self._thread = threading.Thread(
            target=self._run_pipeline,
            args=(reference_image, description, style_params or {}),
            daemon=True,
        )
        self._thread.start()

    def cancel(self):
        """取消当前操作"""
        self._cancel_flag.set()
        self.state = PipelineState.CANCELLED

    @property
    def result(self):
        """获取最终结果（DONE 后可用）"""
        return self._result

    # ---- 后台执行逻辑 ----

    def _run_analysis_only(self, reference_image, description, style_params):
        try:
            self._set_state(PipelineState.ANALYZING, "正在分析参考图风格...", 10)
            analysis = self._do_analyze(reference_image, description, style_params)
            if self._cancel_flag.is_set():
                return
            self._result = {"analysis": analysis}
            self._set_state(PipelineState.DONE, "分析完成，请查看并确认提示词", 100)
            sigs = getattr(self, "_signals", None)
            if sigs is not None:
                sigs.complete.emit(self._result)
            elif self.on_complete:
                self.on_complete(self._result)
        except Exception as e:
            traceback.print_exc()
            self._set_state(PipelineState.ERROR, str(e), 0)
            sigs = getattr(self, "_signals", None)
            if sigs is not None:
                sigs.error.emit(str(e))
            elif self.on_error:
                self.on_error(str(e))

    def _run_generation_only(self, prompt_text, reference_image_path):
        try:
            self._set_state(PipelineState.GENERATING, "正在生成 PBR 贴图...", 25)
            textures = self._do_generate(prompt_text, reference_image_path)
            if self._cancel_flag.is_set():
                return
            self._result = {"textures": textures}
            self._set_state(PipelineState.DONE, "材质生成完成", 100)
            sigs = getattr(self, "_signals", None)
            if sigs is not None:
                sigs.complete.emit(self._result)
            elif self.on_complete:
                self.on_complete(self._result)
        except Exception as e:
            traceback.print_exc()
            self._set_state(PipelineState.ERROR, str(e), 0)
            sigs = getattr(self, "_signals", None)
            if sigs is not None:
                sigs.error.emit(str(e))
            elif self.on_error:
                self.on_error(str(e))

    def _run_pipeline(self, reference_image, description, style_params):
        """一键流水线（兼容旧接口）"""
        try:
            self._set_state(PipelineState.ANALYZING, "正在分析参考图风格...", 5)
            analysis = self._do_analyze(reference_image, description, style_params)
            if self._cancel_flag.is_set():
                return

            self._set_state(PipelineState.GENERATING, "正在生成 PBR 贴图...", 25)
            textures = self._do_generate(
                analysis.get("generated_prompt", ""),
                reference_image,
            )
            if self._cancel_flag.is_set():
                return

            self._result = {"analysis": analysis, "textures": textures}
            self._set_state(PipelineState.DONE, "材质生成完成", 100)
            sigs = getattr(self, "_signals", None)
            if sigs is not None:
                sigs.complete.emit(self._result)
            elif self.on_complete:
                self.on_complete(self._result)
        except Exception as e:
            traceback.print_exc()
            self._set_state(PipelineState.ERROR, str(e), 0)
            sigs = getattr(self, "_signals", None)
            if sigs is not None:
                sigs.error.emit(str(e))
            elif self.on_error:
                self.on_error(str(e))

    def _do_analyze(self, reference_image: str, description: str, style_params: dict) -> dict:
        """创建 LLM 客户端 → 调用 Analyzer"""
        from matagent.services.llm_client import LLMClient
        from matagent.agents.analyzer import Analyzer

        llm_config = self.config.get("llm", {})
        client = LLMClient(
            base_url=llm_config.get("base_url", ""),
            api_key=llm_config.get("api_key", ""),
            model=llm_config.get("model", "gpt-4o"),
        )
        analyzer = Analyzer(client)
        if self._cancel_flag.is_set():
            return {}
        return analyzer.run(reference_image, description, style_params)

    def _do_generate(self, prompt_text: str, reference_image_path: str) -> dict:
        """创建 ComfyUI 客户端 → 调用 Generator"""
        from matagent.services.comfyui_client import ComfyUIClient
        from matagent.agents.generator import Generator

        comfy_config = self.config.get("comfyui", {})
        client = ComfyUIClient(base_url=comfy_config.get("base_url", "http://localhost:8188"))
        client.on_progress = lambda pct: self._set_state(
            PipelineState.GENERATING,
            "ComfyUI 生成中... {:.0f}%".format(pct * 100),
            25 + int(pct * 65),
        )
        generator = Generator(client)
        if self._cancel_flag.is_set():
            return {}
        return generator.run(prompt_text, reference_image_path)

    def _set_state(self, state: PipelineState, message: str = "", percent: int = 0):
        self.state = state
        # Prefer Qt Signals (cross-thread safe), fall back to callback
        sigs = getattr(self, "_signals", None)
        if sigs is not None:
            sigs.progress.emit(state, message or state.value, percent)
        elif self.on_progress:
            self.on_progress(state, message or state.value, percent)
