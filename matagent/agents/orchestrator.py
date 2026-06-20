# MatAgent — 主控调度器（状态机、错误处理、版本快照触发）
# 
# 状态枚举: IDLE → ANALYZING → GENERATING → DONE | ERROR | CANCELLED
# 后台线程执行，不阻塞 SP UI
#

import threading
import enum


class PipelineState(enum.Enum):
    IDLE = "idle"
    ANALYZING = "analyzing"
    GENERATING = "generating"
    DONE = "done"
    ERROR = "error"
    CANCELLED = "cancelled"


class Orchestrator:
    """主控器：驱动 Agent 流水线顺序执行"""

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

    def run(self, reference_image: str, description: str = "", style_params: dict = None):
        """启动流水线（后台线程）"""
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
        """取消当前流水线"""
        self._cancel_flag.set()
        self.state = PipelineState.CANCELLED

    @property
    def result(self):
        """获取流水线最终结果（DONE 后可用）"""
        return self._result

    def _run_pipeline(self, reference_image, description, style_params):
        """流水线主逻辑（后台线程执行）"""
        try:
            # Phase 1: 风格分析
            self._set_state(PipelineState.ANALYZING, "正在分析参考图风格...", 5)
            analysis = self._run_analyzer(reference_image, description, style_params)
            if self._cancel_flag.is_set():
                return

            # Phase 2: 材质生成
            self._set_state(PipelineState.GENERATING, "正在生成 PBR 贴图...", 25)
            textures = self._run_generator(
                analysis.get("generated_prompt", ""),
                reference_image,
            )
            if self._cancel_flag.is_set():
                return

            self._result = {
                "analysis": analysis,
                "textures": textures,
            }
            self._set_state(PipelineState.DONE, "材质生成完成", 100)
            if self.on_complete:
                self.on_complete(self._result)
        except Exception as e:
            self._set_state(PipelineState.ERROR, str(e), 0)
            if self.on_error:
                self.on_error(str(e))

    def _run_analyzer(self, reference_image: str, description: str, style_params: dict) -> dict:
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

    def _run_generator(self, prompt_text: str, reference_image_path: str) -> dict:
        """创建 ComfyUI 客户端 → 调用 Generator"""
        from matagent.services.comfyui_client import ComfyUIClient
        from matagent.agents.generator import Generator

        comfy_config = self.config.get("comfyui", {})
        client = ComfyUIClient(base_url=comfy_config.get("base_url", "http://localhost:8188"))
        # 传递进度回调
        client.on_progress = lambda pct: self._set_state(
            PipelineState.GENERATING,
            "ComfyUI 生成中... {:.0f}%".format(pct * 100),
            25 + int(pct * 65),
        )
        generator = Generator(client)
        if self._cancel_flag.is_set():
            return {}
        # 不传 texture_set：回填由 UI 在主线程执行
        return generator.run(prompt_text, reference_image_path)

    def _set_state(self, state: PipelineState, message: str = "", percent: int = 0):
        self.state = state
        if self.on_progress:
            self.on_progress(state, message or state.value, percent)
