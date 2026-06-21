# MatAgent — Orchestrator 状态机测试
#

import pytest
from unittest import mock
from PIL import Image

from matagent.agents.orchestrator import Orchestrator, PipelineState


class TestPipelineState:
    def test_all_states_defined(self):
        states = {s.value for s in PipelineState}
        assert states == {"idle", "analyzing", "generating", "inspect", "retrying", "evaluating", "done", "error", "cancelled"}


class TestOrchestratorInit:
    def test_initial_state_is_idle(self, sample_config):
        orch = Orchestrator(sample_config)
        assert orch.state == PipelineState.IDLE
        assert orch.result is None

    def test_callbacks_are_none_by_default(self, sample_config):
        orch = Orchestrator(sample_config)
        assert orch.on_progress is None
        assert orch.on_complete is None
        assert orch.on_error is None


class TestRunAnalysis:
    def test_rejects_double_run(self, sample_config):
        orch = Orchestrator(sample_config)
        orch.state = PipelineState.ANALYZING
        with pytest.raises(RuntimeError, match="流水线正在运行中"):
            orch.run_analysis("img.png")

    @mock.patch("matagent.services.llm_client.LLMClient")
    def test_normal_flow_reaches_done(self, mock_llm_cls, sample_config):
        mock_llm = mock_llm_cls.return_value
        mock_llm.analyze_image.return_value = {
            "material_type": "metal",
            "surface_features": ["scratches"],
            "color_palette": [{"hex": "#8B4513", "name": "Rust", "role": "base"}],
            "wear_level": "moderate_wear",
            "texture_pattern": "directional",
            "generated_prompt": "Rusty metal with scratches",
        }

        progress_states = []
        complete_called = []

        orch = Orchestrator(sample_config)
        orch.on_progress = lambda s, m, p: progress_states.append((s, p))
        orch.on_complete = lambda r: complete_called.append(r)

        orch.run_analysis("ref.png", "rusty", {"style_strength": 0.1})
        orch._thread.join(timeout=10)

        assert orch.state == PipelineState.DONE
        assert orch.result is not None
        assert "analysis" in orch.result
        assert orch.result["analysis"]["material_type"] == "metal"
        # style_strength=0.1 → photorealistic
        assert "photorealistic" in orch.result["analysis"]["generated_prompt"]

        state_order = [s for s, _ in progress_states]
        assert PipelineState.ANALYZING in state_order
        assert PipelineState.DONE in state_order
        assert state_order[-1] == PipelineState.DONE
        assert len(complete_called) == 1

    @mock.patch("matagent.services.llm_client.LLMClient")
    def test_llm_error_triggers_on_error(self, mock_llm_cls, sample_config):
        mock_llm = mock_llm_cls.return_value
        mock_llm.analyze_image.side_effect = RuntimeError("LLM timeout")

        errors = []
        orch = Orchestrator(sample_config)
        orch.on_error = lambda msg: errors.append(msg)

        orch.run_analysis("ref.png")
        orch._thread.join(timeout=10)

        assert orch.state == PipelineState.ERROR
        assert len(errors) == 1


class TestRunGeneration:
    def test_rejects_double_run(self, sample_config):
        orch = Orchestrator(sample_config)
        orch.state = PipelineState.GENERATING
        with pytest.raises(RuntimeError, match="流水线正在运行中"):
            orch.run_generation("prompt", "img.png")

    @mock.patch("matagent.services.comfyui_client.ComfyUIClient")
    def test_normal_flow_reaches_done(self, mock_comfy_cls, sample_config):
        # Create an actual tiny PIL Image
        img = Image.new("RGB", (4, 4), color=(128, 128, 128))

        mock_comfy = mock_comfy_cls.return_value
        mock_comfy.ping.return_value = True
        mock_comfy.submit_workflow.return_value = "p-1"
        mock_comfy.get_progress.return_value = 1.0
        mock_comfy.get_result.return_value = {"base_color": img}
        mock_comfy.on_progress = None

        progress_states = []
        complete_called = []

        orch = Orchestrator(sample_config)
        orch.on_progress = lambda s, m, p: progress_states.append((s, p))
        orch.on_complete = lambda r: complete_called.append(r)

        orch.run_generation("A metal surface", "ref.png")
        orch._thread.join(timeout=10)

        assert orch.state == PipelineState.DONE
        assert orch.result is not None
        assert "textures" in orch.result
        assert "base_color" in orch.result["textures"]

        state_order = [s for s, _ in progress_states]
        assert PipelineState.GENERATING in state_order
        assert PipelineState.DONE in state_order
        assert state_order[-1] == PipelineState.DONE
        assert len(complete_called) == 1

    @mock.patch("matagent.services.comfyui_client.ComfyUIClient")
    def test_comfyui_unreachable_triggers_error(self, mock_comfy_cls, sample_config):
        mock_comfy = mock_comfy_cls.return_value
        mock_comfy.ping.return_value = False

        errors = []
        orch = Orchestrator(sample_config)
        orch.on_error = lambda msg: errors.append(msg)

        orch.run_generation("prompt", "ref.png")
        orch._thread.join(timeout=10)

        assert orch.state == PipelineState.ERROR
        assert len(errors) == 1
        assert "不可达" in errors[0]


class TestRunPipeline:
    """兼容旧一键接口"""

    @mock.patch("matagent.services.llm_client.LLMClient")
    @mock.patch("matagent.services.comfyui_client.ComfyUIClient")
    def test_normal_flow_reaches_done(self, mock_comfy_cls, mock_llm_cls, sample_config):
        mock_llm = mock_llm_cls.return_value
        mock_llm.analyze_image.return_value = {
            "material_type": "metal",
            "surface_features": ["scratches"],
            "color_palette": [{"hex": "#8B4513", "name": "Rust", "role": "base"}],
            "wear_level": "moderate_wear",
            "texture_pattern": "directional",
            "generated_prompt": "Rusty metal",
        }

        img = Image.new("RGB", (4, 4))
        mock_comfy = mock_comfy_cls.return_value
        mock_comfy.ping.return_value = True
        mock_comfy.submit_workflow.return_value = "p-1"
        mock_comfy.get_progress.return_value = 1.0
        mock_comfy.get_result.return_value = {"base_color": img}
        mock_comfy.on_progress = None

        complete_called = []
        orch = Orchestrator(sample_config)
        orch.on_complete = lambda r: complete_called.append(r)
        orch.run("ref.png")
        orch._thread.join(timeout=10)

        assert orch.state == PipelineState.DONE
        assert "analysis" in orch.result
        assert "textures" in orch.result
        assert len(complete_called) == 1


class TestCancel:
    def test_cancel_sets_cancelled_state(self, sample_config):
        orch = Orchestrator(sample_config)
        orch.cancel()
        assert orch.state == PipelineState.CANCELLED


class TestProgressMonotonic:
    @mock.patch("matagent.services.llm_client.LLMClient")
    def test_analysis_progress_is_monotonic(self, mock_llm_cls, sample_config):
        mock_llm = mock_llm_cls.return_value
        mock_llm.analyze_image.return_value = {
            "material_type": "wood",
            "surface_features": ["grain"],
            "color_palette": [{"hex": "#DEB887", "name": "Brown", "role": "base"}],
            "wear_level": "pristine",
            "texture_pattern": "directional",
            "generated_prompt": "Smooth wood",
        }

        percents = []
        orch = Orchestrator(sample_config)
        orch.on_progress = lambda s, m, p: percents.append(p)
        orch.run_analysis("ref.png")
        orch._thread.join(timeout=10)

        for i in range(1, len(percents)):
            assert percents[i] >= percents[i - 1]
        assert percents[-1] == 100

    @mock.patch("matagent.services.comfyui_client.ComfyUIClient")
    def test_generation_progress_is_monotonic(self, mock_comfy_cls, sample_config):
        img = Image.new("RGB", (4, 4))

        mock_comfy = mock_comfy_cls.return_value
        mock_comfy.ping.return_value = True
        mock_comfy.submit_workflow.return_value = "p-1"
        mock_comfy.get_progress.return_value = 1.0
        mock_comfy.get_result.return_value = {"base_color": img}
        mock_comfy.on_progress = None

        percents = []
        orch = Orchestrator(sample_config)
        orch.on_progress = lambda s, m, p: percents.append(p)
        orch.run_generation("prompt", "ref.png")
        orch._thread.join(timeout=10)

        for i in range(1, len(percents)):
            assert percents[i] >= percents[i - 1]
        assert percents[-1] == 100
