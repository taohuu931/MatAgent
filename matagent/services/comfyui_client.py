# MatAgent — ComfyUI API 客户端
#
# 功能：提交 Chord PBR 工作流、轮询进度、获取生成结果
# 工作流 JSON 内嵌于 comfyui_workflows/chord_pbr.json
#

import json
import os
import re
import time
import uuid
from typing import Optional, Callable

import requests
from io import BytesIO

# PIL 懒加载（SP 内嵌 Python 通常自带 Pillow）
try:
    from PIL import Image
    _HAS_PIL = True
except ImportError:
    Image = None
    _HAS_PIL = False


# ComfyUI 输出节点 ID 到 PBR 通道的映射（用户在 chord_pbr.json 中配置）
DEFAULT_CHANNEL_MAP = {
    "base_color": "base_color",
    "normal": "normal",
    "roughness": "roughness",
    "metallic": "metallic",
    "ambient_occlusion": "ambient_occlusion",
}

# Chord / SD 工作流常见输出文件名 → 标准通道名
_CHANNEL_ALIASES = {
    "basecolor": "base_color",
    "albedo": "base_color",
    "diffuse": "base_color",
    "metalness": "metallic",
    "metallic": "metallic",
    "normal": "normal",
    "roughness": "roughness",
    "height": "ambient_occlusion",
    "ao": "ambient_occlusion",
    "ambient_occlusion": "ambient_occlusion",
}


class ComfyUIClient:
    """ComfyUI API 客户端"""

    def __init__(self, base_url: str, channel_map: dict = None):
        self.base_url = base_url.rstrip("/")
        self.channel_map = channel_map or DEFAULT_CHANNEL_MAP
        self._workflow = self._load_workflow()
        self.on_progress = None  # callable(0.0~1.0)

    def _load_workflow(self) -> dict:
        """加载内嵌 Chord 工作流 JSON"""
        workflow_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "comfyui_workflows",
            "chord_pbr.json",
        )
        if not os.path.exists(workflow_path):
            return {}

        with open(workflow_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _find_node_by_class(self, class_type: str) -> Optional[dict]:
        """在工作流中查找指定 class_type 的节点"""
        for node_id, node in self._workflow.get("nodes", {}).items():
            if isinstance(node, dict) and node.get("class_type") == class_type:
                return node_id, node
        nodes = self._workflow.get("nodes", [])
        if isinstance(nodes, list):
            for node in nodes:
                if isinstance(node, dict) and node.get("type") == class_type:
                    return str(node["id"]), node
        return None, None

    def ping(self) -> bool:
        """检查 ComfyUI 服务是否可达"""
        try:
            resp = requests.get(f"{self.base_url}/system_stats", timeout=5)
            return resp.status_code == 200
        except requests.RequestException:
            return False

    def submit_workflow(self, prompt_text: str, reference_image_path: str) -> str:
        """
        提交工作流到 ComfyUI。

        Args:
            prompt_text: 正向提示词（仅当工作流含 CLIPTextEncode 节点时注入）
            reference_image_path: 参考图路径（注入到 LoadImage 节点）

        Returns:
            str: prompt_id
        """
        workflow = json.loads(json.dumps(self._workflow))  # deep copy

        # 注入 prompt 文本到 CLIPTextEncode 节点（纯图生模型可能没有此节点）
        self._inject_prompt(workflow, prompt_text)

        # 注入参考图路径到 LoadImage 节点
        self._inject_image(workflow, reference_image_path)

        client_id = str(uuid.uuid4())
        payload = {"prompt": workflow, "client_id": client_id}
        resp = requests.post(f"{self.base_url}/prompt", json=payload, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        prompt_id = data.get("prompt_id", "")
        if not prompt_id:
            raise RuntimeError(f"ComfyUI 未返回 prompt_id: {data}")
        return prompt_id

    def _inject_prompt(self, workflow: dict, prompt_text: str):
        """在 workflow JSON 中查找 CLIPTextEncode 节点并设置文本。

        如果工作流中没有 CLIPTextEncode（例如纯图生模型 Chord），则静默跳过。
        """
        nodes = workflow.get("nodes", [])
        if isinstance(nodes, list):
            for node in nodes:
                if isinstance(node, dict) and node.get("type") in ("CLIPTextEncode",):
                    widgets = node.get("widgets_values", [])
                    if widgets:
                        widgets[0] = prompt_text
                    return
        nodes_dict = workflow.get("nodes", {})
        if isinstance(nodes_dict, dict):
            for node_id, node in nodes_dict.items():
                if isinstance(node, dict) and node.get("class_type") in ("CLIPTextEncode",):
                    if "inputs" in node and "text" in node["inputs"]:
                        node["inputs"]["text"] = prompt_text
                        return

    def _inject_image(self, workflow: dict, image_path: str):
        """在 workflow JSON 中查找 LoadImage 节点并设置路径"""
        filename = os.path.basename(image_path)
        nodes = workflow.get("nodes", [])
        if isinstance(nodes, list):
            for node in nodes:
                if isinstance(node, dict) and node.get("type") in ("LoadImage",):
                    widgets = node.get("widgets_values", [])
                    if widgets:
                        widgets[0] = filename
                    return
        nodes_dict = workflow.get("nodes", {})
        if isinstance(nodes_dict, dict):
            for node_id, node in nodes_dict.items():
                if isinstance(node, dict) and node.get("class_type") in ("LoadImage",):
                    if "inputs" in node and "image" in node["inputs"]:
                        node["inputs"]["image"] = filename
                        return

    def get_progress(self, prompt_id: str) -> float:
        """
        查询工作流执行进度。

        Returns:
            float: 0.0 ~ 1.0
        """
        try:
            resp = requests.get(f"{self.base_url}/history/{prompt_id}", timeout=10)
            resp.raise_for_status()
            data = resp.json()
            history = data.get(prompt_id, {})
            if not history:
                return 0.0

            status = history.get("status", {})
            if status.get("completed", False):
                return 1.0

            outputs = history.get("outputs", {})
            total_nodes = len(self._get_all_node_ids())
            done_nodes = len(outputs)
            if total_nodes > 0:
                return min(done_nodes / total_nodes, 0.99)
            return 0.5
        except requests.RequestException:
            return 0.0

    def _get_all_node_ids(self) -> list:
        """获取工作流中所有节点 ID"""
        nodes = self._workflow.get("nodes", [])
        if isinstance(nodes, list):
            return [n.get("id", i) for i, n in enumerate(nodes)]
        if isinstance(nodes, dict):
            return list(nodes.keys())
        return []

    def get_result(self, prompt_id: str) -> dict:
        """
        获取生成结果。

        Returns:
            dict[str, Image.Image]: 通道名 → PIL Image
        """
        resp = requests.get(f"{self.base_url}/history/{prompt_id}", timeout=30)
        resp.raise_for_status()
        data = resp.json()
        history = data.get(prompt_id, {})
        outputs = history.get("outputs", {})

        textures = {}
        for node_id, node_output in outputs.items():
            images = node_output.get("images", [])
            for img_info in images:
                filename = img_info.get("filename", "")
                subfolder = img_info.get("subfolder", "")
                img_type = img_info.get("type", "")

                params = {"filename": filename, "subfolder": subfolder, "type": img_type}
                img_resp = requests.get(
                    f"{self.base_url}/view",
                    params=params,
                    timeout=60,
                )
                img_resp.raise_for_status()
                if not _HAS_PIL:
                    raise RuntimeError("PIL/Pillow 未安装，无法解码 ComfyUI 返回的贴图")
                img = Image.open(BytesIO(img_resp.content))

                channel = self._guess_channel(filename, node_id)
                textures[channel] = img

        return textures

    def _guess_channel(self, filename: str, node_id: str) -> str:
        """根据文件名猜测 PBR 通道名称，支持 Chord / SD 常见别名。

        优先级：精确别名匹配 → 子串匹配 → channel_map 回退
        """
        lower = filename.lower()

        # 1) 精确别名匹配（去除扩展名和序号后比对）
        stem = os.path.splitext(lower)[0]
        # 去掉 ComfyUI 自动追加的序号后缀，例如 basecolor_00001 → basecolor
        stem_clean = re.sub(r"_\d{5}$", "", stem)

        for alias, canonical in _CHANNEL_ALIASES.items():
            if stem_clean == alias or stem_clean.startswith(alias + "_"):
                return canonical

        # 2) 子串匹配（兼容带前缀/后缀的文件名）
        for channel in ["base_color", "normal", "roughness", "metallic", "ambient_occlusion"]:
            if channel.replace("_", "") in lower.replace("_", "").replace("-", ""):
                return channel

        # 3) 用 channel_map 反向查找
        for ch, mapped in self.channel_map.items():
            if mapped == node_id:
                return ch

        return f"output_{node_id}"

    def cancel(self, prompt_id: str = ""):
        """取消正在执行的工作流"""
        requests.post(f"{self.base_url}/interrupt", timeout=10)
