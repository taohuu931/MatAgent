# MatAgent — conftest（pytest 配置）
#

import pytest


@pytest.fixture
def sample_config():
    """提供测试用配置"""
    return {
        "llm": {
            "base_url": "https://api.openai.com/v1",
            "api_key": "test-key",
            "model": "gpt-4o",
        },
        "comfyui": {
            "base_url": "http://localhost:8188",
        },
        "naming_rules": {
            "base_color": "base_color.{ext}",
            "normal": "normal.{ext}",
            "roughness": "roughness.{ext}",
            "metallic": "metallic.{ext}",
            "ambient_occlusion": "ambient_occlusion.{ext}",
        },
    }
