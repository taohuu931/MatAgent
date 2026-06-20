# MatAgent — LLM 连通性测试
# 用法: python tests/test_llm_live.py [图片路径]
#

import json
import os
import sys
import tempfile
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from matagent.services.llm_client import LLMClient
from matagent.agents.analyzer import Analyzer


def load_config():
    config_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "matagent", "config.json")
    with open(config_path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def create_test_image():
    img = Image.new("RGB", (256, 256), color=(139, 90, 43))
    path = os.path.join(tempfile.gettempdir(), "matagent_test_ref.png")
    img.save(path)
    return path


def main():
    config = load_config()
    llm_config = config.get("llm", {})

    api_key = llm_config.get("api_key", "")
    if not api_key:
        print("[FAIL] config.json llm.api_key is empty — fill in your API key first")
        sys.exit(1)

    base_url = llm_config.get("base_url", "https://api.openai.com/v1")
    model = llm_config.get("model", "gpt-4o")
    print("LLM: {} | model: {}".format(base_url, model))

    client = LLMClient(base_url=base_url, api_key=api_key, model=model)

    image_path = sys.argv[1] if len(sys.argv) > 1 else create_test_image()
    print("Image: {}".format(image_path))

    analyzer = Analyzer(client)
    print("Sending analyze request...")
    try:
        result = analyzer.run(image_path, description="", style_params={})
        print("\n--- Analysis Result ---")
        print("material_type:    {}".format(result.get("material_type")))
        print("surface_features: {}".format(result.get("surface_features")))
        print("wear_level:       {}".format(result.get("wear_level")))
        print("texture_pattern:  {}".format(result.get("texture_pattern")))

        palette = result.get("color_palette", [])
        print("color_palette:    {} colors".format(len(palette)))
        for c in palette:
            print("  {} {} ({})".format(c.get("hex"), c.get("name"), c.get("role")))

        prompt = result.get("generated_prompt", "")
        print("\ngenerated_prompt ({} chars):".format(len(prompt)))
        print(prompt[:500])
        if len(prompt) > 500:
            print("... ({} more chars)".format(len(prompt) - 500))

        print("\n[OK] LLM test passed")
    except Exception as e:
        print("\n[FAIL] LLM test failed: {}".format(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
