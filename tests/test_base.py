# MatAgent — 基础测试
#

def test_import():
    """验证 matagent 包可导入"""
    import matagent
    assert matagent.PLUGIN_NAME == "MatAgent"


def test_plugin_json():
    """验证 plugin.json 存在且格式正确"""
    import json
    import os
    plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    json_path = os.path.join(plugin_dir, "matagent", "plugin.json")
    assert os.path.exists(json_path)
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert data["name"] == "MatAgent"
    assert data["version"] == "0.1.0"
