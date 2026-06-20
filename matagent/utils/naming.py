# MatAgent — 命名规则检测
#
# 根据 config.json 中的 naming_rules 检查贴图文件名是否符合规范
#

import os
import re


def check_naming(file_path: str, rules: dict) -> bool:
    """
    检查贴图文件名是否符合命名规则。

    Args:
        file_path: 贴图文件路径
        rules: 命名规则 dict（来自 config.json naming_rules）

    Returns:
        bool: 是否通过检查
    """
    filename = os.path.basename(file_path)
    # 提取通道名（不含扩展名）
    name_without_ext = os.path.splitext(filename)[0]

    # 尝试匹配所有规则
    for channel, pattern in rules.items():
        # 将 {ext} 替换为通配符
        regex_pattern = pattern.replace("{ext}", r"\w+")
        if re.fullmatch(regex_pattern, filename):
            return True

    return False


def get_channel_from_name(file_path: str, rules: dict) -> str:
    """
    根据文件名推断通道类型。

    Returns:
        str: 通道名 (base_color / normal / roughness / metallic / ambient_occlusion)
    """
    filename = os.path.basename(file_path).lower()
    for channel, pattern in rules.items():
        base = pattern.replace("{ext}", "").rstrip(".").lower()
        if base in filename:
            return channel
    return "unknown"
