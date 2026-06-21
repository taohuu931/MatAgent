# MatAgent — ReAct 循环 & Tool Calling 测试
#

import pytest
from unittest import mock
from PIL import Image

from matagent.agents.orchestrator import Orchestrator, PipelineState, AgentContext
from matagent.agents.inspector import QCReport, QCItem


class TestAgentContext:
    def test_initial_context_is_empty(self):
        ctx = AgentContext()
        assert ctx.analysis == {}
        assert ctx.textures == {}
        assert ctx.retry_count == 0
        assert ctx.history == []

    def test_summarize_for_llm_empty(self):
        ctx = AgentContext()
        summary = ctx.summarize_for_llm()
        assert summary["material_type"] is None
        assert summary["has_textures"] is False
        assert summary["qc_passed"] is None
        assert summary["retry_count"] == 0

    def test_summarize_with_analysis(self):
        ctx = AgentContext()
        ctx.analysis = {"material_type": "metal"}
        summary = ctx.summarize_for_llm()
        assert summary["material_type"] == "metal"

    def test_summarize_with_textures(self):
        ctx = AgentContext()
        ctx.textures = {"base_color": "/tmp/a.png"}
        assert ctx.summarize_for_llm()["has_textures"] is True

    def test_summarize_with_qc_passed(self):
        ctx = AgentContext()
        report = QCReport()
        report.results.append(QCItem("base_color", "resolution", True, "ok"))
        ctx.qc_report = report
        assert ctx.summarize_for_llm()["qc_passed"] is True

    def test_summarize_with_qc_failed(self):
        ctx = AgentContext()
        report = QCReport()
        report.results.append(QCItem("base_color", "resolution", False, "bad"))
        ctx.qc_report = report
        assert ctx.summarize_for_llm()["qc_passed"] is False

    def test_history_tracks_actions(self):
        ctx = AgentContext()
        ctx.history.append({"action": "analyze", "status": "ok"})
        assert len(ctx.history) == 1
        assert ctx.summarize_for_llm()["step_count"] == 1
        assert ctx.summarize_for_llm()["last_action"]["action"] == "analyze"


class TestReActLoop:
    @mock.patch("matagent.services.llm_client.LLMClient")
    @mock.patch("matagent.services.comfyui_client.ComfyUIClient")
    def test_react_loop_completes_normally(self, mock_comfy_cls, mock_llm_cls, sample_config):
        mock_llm = mock_llm_cls.return_value
        mock_llm.analyze_image.return_value = {
            "material_type": "stone",
            "surface_features": ["grain"],
            "color_palette": [{"hex": "#888", "name": "Gray", "role": "base"}],
            "wear_level": "pristine",
            "texture_pattern": "uniform",
            "generated_prompt": "Smooth stone surface",
        }

        mock_comfy = mock_comfy_cls.return_value
        mock_comfy.ping.return_value = True
        mock_comfy.submit_workflow.return_value = "p-1"
        mock_comfy.get_progress.return_value = 1.0
        mock_comfy.get_result.return_value = {"base_color": Image.new("RGB", (4, 4))}
        mock_comfy.on_progress = None

        orch = Orchestrator(sample_config)
        orch.on_progress = lambda s, m, p: None
        results = []
        orch.on_complete = lambda r: results.append(r)

        orch.run("ref.png")
        orch._thread.join(timeout=10)

        assert orch.state == PipelineState.DONE
        assert "textures" in orch.result
        assert len(results) == 1

    @mock.patch("matagent.services.llm_client.LLMClient")
    def test_react_loop_aborts_on_retry_limit(self, mock_llm_cls, sample_config):
        mock_llm = mock_llm_cls.return_value
        mock_llm.analyze_image.return_value = {
            "material_type": "stone",
            "surface_features": ["grain"],
            "color_palette": [{"hex": "#888", "name": "Gray", "role": "base"}],
            "wear_level": "pristine",
            "texture_pattern": "uniform",
            "generated_prompt": "Smooth stone surface",
        }

        orch = Orchestrator(sample_config)
        ctx = AgentContext(retry_count=3)
        orch._react_loop(ctx)

        assert len(ctx.history) >= 1
        assert ctx.history[-1]["action"] == "abort"
        assert ctx.history[-1]["reason"] == "retry_limit"

    def test_execute_tool_unknown_action_returns_empty(self, sample_config):
        orch = Orchestrator(sample_config)
        ctx = AgentContext()
        result = orch._execute_tool("nonexistent", ctx)
        assert result == {}
        assert ctx.history[-1]["status"] == "skipped"

    @mock.patch("matagent.services.llm_client.LLMClient")
    def test_react_loop_consecutive_analyze_blocked(self, mock_llm_cls, sample_config):
        mock_comfy = mock_llm_cls.return_value  # not used, just to prevent real connections
        mock_llm = mock_llm_cls.return_value
        mock_llm.decide_next_action.return_value = {"action": "analyze"}
        mock_llm.analyze_image.return_value = {
            "material_type": "metal",
            "surface_features": ["scratches"],
            "color_palette": [{"hex": "#888", "name": "Gray", "role": "base"}],
            "wear_level": "moderate_wear",
            "texture_pattern": "directional",
            "generated_prompt": "Worn metal surface",
        }

        orch = Orchestrator(sample_config)
        orch._llm_client = mock_llm_cls.return_value
        ctx = AgentContext()
        ctx.history.append({"action": "analyze", "status": "ok"})
        ctx.analysis = {"material_type": "metal", "generated_prompt": "test"}

        orch._react_loop(ctx)
        assert ctx.history[-1]["action"] in ("abort", "done")

    @mock.patch("matagent.services.comfyui_client.ComfyUIClient")
    @mock.patch("matagent.services.comfyui_client.ComfyUIClient")
    @mock.patch("matagent.services.llm_client.LLMClient")
    def test_react_loop_inspect_before_textures_blocked(self, mock_comfy_cls, mock_llm_cls, sample_config):
        mock_llm = mock_llm_cls.return_value
        mock_llm.decide_next_action.return_value = {"action": "inspect"}
        mock_llm.analyze_image.return_value = {
            "material_type": "metal",
            "surface_features": ["scratches"],
            "color_palette": [{"hex": "#888", "name": "Gray", "role": "base"}],
            "wear_level": "moderate_wear",
            "texture_pattern": "directional",
            "generated_prompt": "Worn metal surface",
        }

        mock_comfy = mock_comfy_cls.return_value
        mock_comfy.ping.return_value = True

        orch = Orchestrator(sample_config)
        orch._llm_client = mock_llm
        orch._comfy_client = mock_comfy
        ctx = AgentContext()
        ctx.history.append({"action": "analyze", "status": "ok"})
        ctx.analysis = {"material_type": "metal", "generated_prompt": "test"}

        orch._react_loop(ctx)
        assert ctx.history[-1]["action"] in ("abort", "done")

class TestToolRegistry:
    def test_tool_dataclass_fields(self):
        from matagent.agents.orchestrator import Tool
        t = Tool(name="test", description="A test tool", execute=lambda ctx: {"ok": True})
        assert t.name == "test"
        assert t.description == "A test tool"
        result = t.execute(None)
        assert result["ok"] is True
