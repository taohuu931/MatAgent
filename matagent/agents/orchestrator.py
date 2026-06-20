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

        # 回调（由 UI 注册）
        self.on_progress = None   # callable(state, message, percent)
        self.on_complete = None   # callable(result)
        self.on_error = None      # callable(error_message)

    def run(self, reference_image: str, description: str = "", style_params: dict = None):
        """启动流水线（后台线程）"""
        if self.state != PipelineState.IDLE:
            raise RuntimeError(f"流水线正在运行中，当前状态: {self.state.value}")
        self._cancel_flag.clear()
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

    def _run_pipeline(self, reference_image, description, style_params):
        """流水线主逻辑（后台线程执行）"""
        try:
            # Phase 1: 风格分析
            self._set_state(PipelineState.ANALYZING)
            # TODO: 调用 analyzer.run()
            if self._cancel_flag.is_set():
                return

            # Phase 2: 材质生成
            self._set_state(PipelineState.GENERATING)
            # TODO: 调用 generator.run()
            if self._cancel_flag.is_set():
                return

            self._set_state(PipelineState.DONE)
        except Exception as e:
            self._set_state(PipelineState.ERROR)
            if self.on_error:
                self.on_error(str(e))

    def _set_state(self, state: PipelineState):
        self.state = state
        if self.on_progress:
            self.on_progress(state, state.value, 0)
