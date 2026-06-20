# MatAgent — ComfyUI 连通性测试
# 用法: python tests/test_comfyui_live.py
#

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from matagent.services.comfyui_client import ComfyUIClient


def load_config():
    config_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "matagent", "config.json")
    with open(config_path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def main():
    config = load_config()
    comfy_config = config.get("comfyui", {})
    base_url = comfy_config.get("base_url", "http://localhost:8188")

    print("ComfyUI: {}".format(base_url))

    client = ComfyUIClient(base_url=base_url)

    # Test 1: Ping
    print("Test 1: Ping...")
    try:
        ok = client.ping()
        if ok:
            print("  [OK] ComfyUI is reachable")
        else:
            print("  [FAIL] ComfyUI returned non-200 status")
            sys.exit(1)
    except Exception as e:
        print("  [FAIL] Cannot reach ComfyUI: {}".format(e))
        sys.exit(1)

    # Test 2: Check workflow loaded
    print("Test 2: Workflow...")
    wf = client._workflow
    if wf:
        nodes = wf.get("nodes", [])
        if isinstance(nodes, list) and len(nodes) > 0:
            print("  [OK] Workflow loaded: {} nodes".format(len(nodes)))
        elif isinstance(nodes, dict) and len(nodes) > 0:
            print("  [OK] Workflow loaded: {} nodes (dict format)".format(len(nodes)))
        else:
            print("  [WARN] Workflow is empty (placeholder). Replace chord_pbr.json with a real workflow.")
    else:
        print("  [FAIL] Workflow failed to load")

    print("\n[OK] ComfyUI basic connectivity test passed")


if __name__ == "__main__":
    main()
