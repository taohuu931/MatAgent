# MatAgent — 主控调度器（状态机、错误处理、版本快照触发）
# 
# 状态枚举: IDLE → ANALYZING → GENERATING → DONE | ERROR | CANCELLED
# 支持两步独立执行：分析 → 查看/编辑提示词 → 生成
#

import threading
import enum
import traceback
from dataclasses import dataclass, field
from typing import Optional


class PipelineState(enum.Enum):
    IDLE = "idle"
    ANALYZING = "analyzing"
    GENERATING = "generating"
    INSPECTING = "inspect"
    RETRYING = "retrying"
    EVALUATING = "evaluating"
    DONE = "done"
    ERROR = "error"
    CANCELLED = "cancelled"

@dataclass
class AgentContext:
    """ReAct 循环上下文：在迭代间传递状态"""
    reference_image: str = ""
    description: str = ""
    style_params: dict = field(default_factory=dict)
    analysis: dict = field(default_factory=dict)
    textures: dict = field(default_factory=dict)
    qc_report: object = None  # QCReport
    retry_count: int = 0
    history: list = field(default_factory=list)  # [{action, status, summary}]
    error_info: str = ""

    def summarize_for_llm(self) -> dict:
        """生成精简上下文，避免全量序列化溢出 context window"""
        return {
            "material_type": self.analysis.get("material_type") if self.analysis else None,
            "has_textures": bool(self.textures),
            "qc_passed": getattr(self.qc_report, "failed_count", None) == 0 if self.qc_report else None,
            "retry_count": self.retry_count,
            "last_action": self.history[-1] if self.history else None,
            "step_count": len(self.history),
        }

@dataclass
class Tool:
    """工具注册项"""
    name: str
    description: str
    execute: callable  # (AgentContext) -> dict


# ReAct 决策系统提示词
REACT_SYSTEM_PROMPT = """You are the decision core of a PBR material generation pipeline.
Your job is to choose the next action based on the current context.

Available tools:
- analyze: Analyze or re-analyze the reference image for material attributes
- generate: Submit prompt to ComfyUI to generate PBR textures
- inspect: Run quality checks on generated textures
- done: All done, material is ready
- abort: Cannot produce acceptable output

Rules:
- Must call "done" or "abort" when no further actions are meaningful
- retry_count >= 3 means you MUST stop with "done" or "abort"
- Do not call "analyze" or "generate" twice in a row
- Do not call "inspect" if no textures exist yet

Output ONLY a JSON with one field "action" set to the chosen tool name.
"""

REACT_USER_TEMPLATE = """Current context:
- Material type: {material_type}
- Textures generated: {has_textures}
- QC passed: {qc_passed}
- Retry count: {retry_count}
- Last action: {last_action}
- Steps taken: {step_count}

Choose next action.
"""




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
        # 懒加载的客户端（ReAct 循环复用）
        self._llm_client = None
        self._comfy_client = None


    def _execute_tool(self, tool_name: str, ctx: AgentContext) -> dict:
        """执行工具并更新上下文"""
        from matagent.services.llm_client import LLMClient
        from matagent.services.comfyui_client import ComfyUIClient
        from matagent.agents.analyzer import Analyzer
        from matagent.agents.generator import Generator
        from matagent.agents.inspector import Inspector

        try:
            if tool_name == "analyze":
                self._set_state(PipelineState.ANALYZING, "正在分析参考图风格...", 10)
                if self._llm_client is None:
                    llm_config = self.config.get("llm", {})
                    self._llm_client = LLMClient(
                        base_url=llm_config.get("base_url", ""),
                        api_key=llm_config.get("api_key", ""),
                        model=llm_config.get("model", "gpt-4o"),
                    )
                analyzer = Analyzer(self._llm_client)
                result = analyzer.run(ctx.reference_image, ctx.description, ctx.style_params)
                ctx.analysis = result
                ctx.history.append({"action": "analyze", "status": "ok"})
                return result

            elif tool_name == "generate":
                self._set_state(PipelineState.GENERATING, "正在生成 PBR 贴图...", 25)
                if self._comfy_client is None:
                    comfy_config = self.config.get("comfyui", {})
                    from matagent.services.comfyui_client import ComfyUIClient
                    self._comfy_client = ComfyUIClient(base_url=comfy_config.get("base_url", "http://localhost:8188"))
                client = self._comfy_client
                client.on_progress = lambda pct: self._set_state(
                    PipelineState.GENERATING,
                    "ComfyUI 生成中... {:.0f}%".format(pct * 100),
                    25 + int(pct * 65),
                )
                generator = Generator(client)
                prompt = ctx.analysis.get("generated_prompt", "") if ctx.analysis else ""
                result = generator.run(prompt, ctx.reference_image)
                ctx.textures = result
                ctx.history.append({"action": "generate", "status": "ok"})
                return result

            elif tool_name == "inspect":
                self._set_state(PipelineState.INSPECTING, "正在质检贴图...", 90)
                inspector = Inspector()
                naming_rules = self.config.get("naming_rules", {})
                result = inspector.run(ctx.textures, naming_rules or {})
                ctx.qc_report = result
                ctx.history.append({"action": "inspect", "status": "ok", "passed": result.passed_count, "failed": result.failed_count})
                return {"report": result}

            else:
                ctx.history.append({"action": tool_name, "status": "skipped"})
                return {}

        except Exception as e:
            ctx.history.append({"action": tool_name, "status": "error", "error": str(e)})
            ctx.error_info = str(e)
            raise


        # 懒加载的客户端（ReAct 循环复用）
        self._llm_client = None
        self._comfy_client = None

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
        """基于 ReAct 循环的流水线：分析 → 循环决策(分析/生成/质检/重试) → 完成"""
        ctx = AgentContext(
            reference_image=reference_image,
            description=description,
            style_params=style_params or {},
        )
        try:
            # Step 1: 初始分析
            self._set_state(PipelineState.ANALYZING, "正在分析参考图风格...", 5)
            analysis = self._do_analyze(reference_image, description, style_params)
            ctx.analysis = analysis
            ctx.history.append({"action": "analyze", "status": "ok"})

            if self._cancel_flag.is_set():
                return

            # Step 2: ReAct 决策循环
            self._react_loop(ctx)

            # Step 3: 构建结果
            self._result = {"analysis": ctx.analysis, "textures": ctx.textures}
            if ctx.qc_report:
                self._result["qc_report"] = ctx.qc_report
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

    def _react_loop(self, ctx: AgentContext):
        """ReAct 决策循环：LLM 决定下一步动作，执行后继续"""
        MAX_STEPS = 10

        for step in range(MAX_STEPS):
            if self._cancel_flag.is_set():
                return

            if ctx.retry_count >= 3:
                ctx.history.append({"action": "abort", "reason": "retry_limit"})
                return

            # 构建决策 prompt
            summary = ctx.summarize_for_llm()
            user_msg = REACT_USER_TEMPLATE.format(
                material_type=summary.get("material_type", "unknown"),
                has_textures=summary.get("has_textures", False),
                qc_passed=summary.get("qc_passed", None),
                retry_count=summary.get("retry_count", 0),
                last_action=summary.get("last_action", {}).get("action", "none") if summary.get("last_action") else "none",
                step_count=summary.get("step_count", 0),
            )

            try:
                # 调 LLM 决策
                if self._llm_client is None:
                    from matagent.services.llm_client import LLMClient
                    llm_config = self.config.get("llm", {})
                    self._llm_client = LLMClient(
                        base_url=llm_config.get("base_url", ""),
                        api_key=llm_config.get("api_key", ""),
                        model=llm_config.get("model", "gpt-4o"),
                    )
                decision = self._llm_client.decide_next_action(REACT_SYSTEM_PROMPT, user_msg)

                action = decision.get("action", "done")
            except Exception as e:
                # LLM 调用失败时安全回退
                if ctx.textures:
                    action = "done"
                else:
                    action = "abort"
                ctx.error_info = str(e)

            # 校验：analyze 和 generate 不可连续
            if action in ("analyze", "generate"):
                last_action = ctx.history[-1]["action"] if ctx.history else None
                if last_action == action:
                    ctx.history.append({"action": action, "status": "blocked_duplicate"})
                    action = "done" if ctx.textures else "abort"

            # 校验：inspect 前必须有 textures
            if action == "inspect" and not ctx.textures:
                ctx.history.append({"action": "inspect", "status": "blocked_no_textures"})
                action = "generate"

            # 执行动作
            if action == "done":
                ctx.history.append({"action": "done", "reason": "llm_decided"})
                break
            elif action == "abort":
                ctx.history.append({"action": "abort", "reason": "llm_decided"})
                break
            elif action == "retry":
                ctx.retry_count += 1
                action = "generate"  # retry → 重新生成

            try:
                self._execute_tool(action, ctx)
            except Exception:
                ctx.retry_count += 1
                # 工具执行失败，继续循环让 LLM 决定下一步

        # end for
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
