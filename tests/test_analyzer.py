# MatAgent — Analyzer Agent 测试
#

import pytest
from unittest import mock

from matagent.agents.analyzer import (
    Analyzer,
    ANALYSIS_SCHEMA,
    SYSTEM_PROMPT,
)


class TestAnalysisSchema:
    def test_has_required_six_fields(self):
        props = ANALYSIS_SCHEMA["schema"]["properties"]
        required = ANALYSIS_SCHEMA["schema"]["required"]
        assert set(required) == {
            "material_type", "surface_features", "color_palette",
            "wear_level", "texture_pattern", "generated_prompt",
        }
        assert len(required) == 6

    def test_material_type_is_string(self):
        mt = ANALYSIS_SCHEMA["schema"]["properties"]["material_type"]
        assert mt["type"] == "string"

    def test_wear_level_has_valid_enum(self):
        wl = ANALYSIS_SCHEMA["schema"]["properties"]["wear_level"]
        assert "pristine" in wl["enum"]
        assert "heavy_wear" in wl["enum"]

    def test_color_palette_items_have_required_fields(self):
        cp = ANALYSIS_SCHEMA["schema"]["properties"]["color_palette"]
        item_req = cp["items"]["required"]
        assert set(item_req) == {"hex", "name", "role"}


class TestSystemPrompt:
    def test_contains_key_sections(self):
        assert "PBR material analyst" in SYSTEM_PROMPT
        assert "material_type" in SYSTEM_PROMPT
        assert "surface_features" in SYSTEM_PROMPT
        assert "color_palette" in SYSTEM_PROMPT
        assert "wear_level" in SYSTEM_PROMPT
        assert "texture_pattern" in SYSTEM_PROMPT
        assert "generated_prompt" in SYSTEM_PROMPT

    def test_includes_guidance_for_each_field(self):
        assert "1." in SYSTEM_PROMPT
        assert "2." in SYSTEM_PROMPT
        assert "3." in SYSTEM_PROMPT
        assert "4." in SYSTEM_PROMPT
        assert "5." in SYSTEM_PROMPT
        assert "6." in SYSTEM_PROMPT


class TestBuildSystemPrompt:
    def test_returns_base_prompt_without_description(self):
        analyzer = Analyzer(mock.Mock())
        result = analyzer._build_system_prompt("")
        assert result == SYSTEM_PROMPT

    def test_appends_description_when_provided(self):
        analyzer = Analyzer(mock.Mock())
        result = analyzer._build_system_prompt("old rusty iron")
        assert SYSTEM_PROMPT in result
        assert "old rusty iron" in result
        assert result.endswith("old rusty iron")


class TestMergeStyleParams:
    def test_empty_params_returns_unchanged(self):
        result = Analyzer._merge_style_params("base prompt", {})
        assert result == "base prompt"

    def test_none_params_returns_unchanged(self):
        result = Analyzer._merge_style_params("base prompt", None)
        assert result == "base prompt"

    def test_high_style_strength_adds_stylized_tag(self):
        result = Analyzer._merge_style_params("A metal surface", {"style_strength": 0.9})
        assert "stylized" in result
        assert "non-photorealistic" in result

    def test_low_style_strength_adds_photoreal_tag(self):
        result = Analyzer._merge_style_params("A metal surface", {"style_strength": 0.1})
        assert "photorealistic" in result

    def test_warm_color_bias(self):
        result = Analyzer._merge_style_params("base", {"color_bias": "warm"})
        assert "warm" in result
        assert "reds" in result

    def test_cool_color_bias(self):
        result = Analyzer._merge_style_params("base", {"color_bias": "cool"})
        assert "cool" in result
        assert "blues" in result

    def test_neutral_color_bias_no_effect(self):
        result = Analyzer._merge_style_params("base", {"color_bias": "neutral"})
        assert result == "base"

    def test_high_detail_density(self):
        result = Analyzer._merge_style_params("base", {"detail_density": 0.9})
        assert "high detail density" in result

    def test_low_detail_density(self):
        result = Analyzer._merge_style_params("base", {"detail_density": 0.1})
        assert "minimal surface detail" in result

    def test_high_roughness_bias(self):
        result = Analyzer._merge_style_params("base", {"roughness_bias": 0.9})
        assert "rough" in result
        assert "matte" in result

    def test_low_roughness_bias(self):
        result = Analyzer._merge_style_params("base", {"roughness_bias": 0.1})
        assert "smooth" in result
        assert "gloss" in result

    def test_all_params_combined(self):
        result = Analyzer._merge_style_params("A sword blade", {
            "style_strength": 0.8,
            "color_bias": "cool",
            "detail_density": 0.9,
            "roughness_bias": 0.2,
        })
        assert "stylized" in result
        assert "cool" in result
        assert "high detail density" in result
        assert "smooth" in result
        assert result.startswith("A sword blade")

    def test_prompt_ends_with_period(self):
        result = Analyzer._merge_style_params("test", {"style_strength": 0.5})
        assert result.endswith(".")


class TestAnalyzerRun:
    @mock.patch("matagent.utils.image_utils.resize_if_needed")
    def test_calls_llm_with_correct_args(self, mock_resize):
        mock_resize.return_value = "/fake/path.png"

        mock_llm = mock.Mock()
        mock_llm.analyze_image.return_value = {
            "material_type": "leather",
            "surface_features": ["pores", "cracks"],
            "color_palette": [{"hex": "#654321", "name": "Dark Brown", "role": "base"}],
            "wear_level": "moderate_wear",
            "texture_pattern": "organic",
            "generated_prompt": "Worn leather surface",
        }

        analyzer = Analyzer(mock_llm)
        result = analyzer.run("/fake/path.png", "old leather", {"style_strength": 0.3})

        assert mock_llm.analyze_image.call_count == 1
        assert "photorealistic" in result["generated_prompt"]
        assert result["material_type"] == "leather"
