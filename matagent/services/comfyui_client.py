# MatAgent — ComfyUI API 客户端
#
# 功能：提交 Chord PBR 工作流、轮询进度、获取生成结果
# 工作流 JSON 支持两种格式：
#   - 工作流保存格式（nodes 数组 + links 数组）：自动转换到 API 格式
#   - API prompt 格式（node_id → {class_type, inputs}）：直接使用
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


# 常用节点类型的 widget_values → inputs 名称映射
# ComfyUI API 格式中，widget 值以 input 名称作为 key，
# 但工作流保存格式的 widgets_values 是位置数组。
# 这里列出需要显式设置 widget 值的节点类型映射。
_WIDGET_INPUT_NAMES = {
    "ChordLoadModel":         ["ckpt_name"],
    "LoadImage":              ["image"],
    "SaveImage":              ["filename_prefix"],
    "CLIPTextEncode":         ["text"],
    "CheckpointLoaderSimple": ["ckpt_name"],
    "EmptyLatentImage":       ["width", "height", "batch_size"],
    "VAEDecode":              [],
    "VAEEncode":              [],
    "KSampler":               ["seed", "steps", "cfg", "sampler_name", "scheduler", "denoise"],
    "VAELoader":              ["vae_name"],
    "CLIPSetLastLayer":       ["stop_at_clip_layer"],
}

# SaveImage 类型节点（含 SaveImage 子类）的默认 widget→input 映射
_SAVEIMAGE_WIDGET_INPUTS = ["filename_prefix"]


def _widget_position_to_input_name(class_type: str, pos: int) -> Optional[str]:
    """根据节点类型和 widget 位置返回对应的 inputs 名称，未知类型返回 None。"""
    mapping = _WIDGET_INPUT_NAMES.get(class_type)
    if mapping is not None and pos < len(mapping):
        return mapping[pos]
    # 回退：SaveImage 子类继承父类映射
    if pos < len(_SAVEIMAGE_WIDGET_INPUTS):
        return _SAVEIMAGE_WIDGET_INPUTS[pos]
    return None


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
            "chord_image_to_material.json",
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
        """提交工作流到 ComfyUI。

        Args:
            prompt_text: 正向提示词（仅当工作流含 CLIPTextEncode 节点时注入）
            reference_image_path: 参考图路径（注入到 LoadImage 节点）

        Returns:
            str: prompt_id
        """
        workflow = json.loads(json.dumps(self._workflow))  # deep copy

        # 判断工作流格式：API prompt 格式（顶层是 node_id → node 的 dict）or 保存格式
        if self._is_save_format(workflow):
            api_prompt = self._convert_save_to_api(workflow)
        elif self._is_api_prompt_format(workflow):
            api_prompt = workflow
        else:
            raise RuntimeError("无法识别的工作流格式：缺少 nodes 字段和有效的 API prompt 字段")

        # 注入 prompt 文本到 CLIPTextEncode 节点
        self._inject_prompt(api_prompt, prompt_text)

        # 注入参考图路径到 LoadImage 节点
        self._inject_image(api_prompt, reference_image_path)

        client_id = str(uuid.uuid4())
        payload = {"prompt": api_prompt, "client_id": client_id}
        resp = requests.post(f"{self.base_url}/prompt", json=payload, timeout=30)
        if not resp.ok:
            try:
                detail = resp.json()
            except Exception:
                detail = resp.text[:500]
            raise RuntimeError(
                f"ComfyUI 拒绝工作流 (HTTP {resp.status_code}): {detail}"
            )
        data = resp.json()
        prompt_id = data.get("prompt_id", "")
        if not prompt_id:
            raise RuntimeError(f"ComfyUI 未返回 prompt_id: {data}")
        return prompt_id

    # ---- 工作流格式检测与转换 ----

    @staticmethod
    def _is_save_format(workflow: dict) -> bool:
        """判断是否为 ComfyUI 工作流保存格式（含 nodes 列表 + links 列表）。"""
        return isinstance(workflow.get("nodes"), list) and isinstance(workflow.get("links"), list)

    @staticmethod
    def _is_api_prompt_format(workflow: dict) -> bool:
        """判断是否为 API prompt 格式（所有 value 含 class_type 的 string→dict 映射）。"""
        if not isinstance(workflow, dict):
            return False
        count = 0
        for _key, val in workflow.items():
            if not isinstance(val, dict) or "class_type" not in val:
                return False
            count += 1
            if count >= 3:
                break
        return count > 0

    def _convert_save_to_api(self, workflow: dict) -> dict:
        """将 ComfyUI 工作流保存格式转换为 API prompt 格式。

        保存格式结构：
            { "nodes": [{id, type, inputs: [{name, link}], widgets_values: [...]}, ...],
              "links": [[link_id, from_id, from_slot, to_id, to_slot, link_type], ...] }

        API prompt 格式：
            { "node_id": { "class_type": "...", "inputs": { "input_name": value or [from_id, slot] } } }
        """
        nodes = workflow.get("nodes", [])
        links = workflow.get("links", [])

        # 构建 link 映射：link_id → (source_node_id_str, source_slot)
        link_map = {}
        for link in links:
            link_id, from_id, from_slot, _to_id, _to_slot, _link_type = link
            link_map[link_id] = (str(from_id), from_slot)

        api_prompt = {}

        for node in nodes:
            node_id = str(node["id"])
            class_type = (
                node.get("type")
                or node.get("properties", {}).get("Node name for S&R")
                or ""
            )

            inputs = {}

            # 1) 处理 graph 连接：inputs 中带 link 的条目 → [source_id, slot]
            for inp in node.get("inputs", []):
                name = inp.get("name")
                if not name:
                    continue
                link = inp.get("link")
                if link is not None and link in link_map:
                    source_id, source_slot = link_map[link]
                    inputs[name] = [source_id, source_slot]

            # 2) 处理 widget values：按位置映射到 input 名称
            widgets = node.get("widgets_values", [])
            for pos, value in enumerate(widgets):
                input_name = _widget_position_to_input_name(class_type, pos)
                if input_name is None:
                    continue
                # 仅当该 input 未被 graph 连接覆盖时写入
                if input_name not in inputs:
                    inputs[input_name] = value

            api_prompt[node_id] = {
                "class_type": class_type,
                "inputs": inputs,
            }

        return api_prompt

    # ---- 运行时注入 ----

    def _inject_prompt(self, api_prompt: dict, prompt_text: str):
        """在 API prompt 中查找 CLIPTextEncode 节点并设置文本。

        如果工作流中没有 CLIPTextEncode（例如纯图生模型 Chord），则静默跳过。
        """
        for _node_id, node in api_prompt.items():
            if isinstance(node, dict) and node.get("class_type") in ("CLIPTextEncode",):
                if "inputs" in node and "text" in node["inputs"]:
                    node["inputs"]["text"] = prompt_text
                    return

    def _inject_image(self, workflow: dict, image_path: str):
        """在 workflow JSON 中查找 LoadImage 节点并设置路径"""
        filename = os.path.basename(image_path)
        for _node_id, node in api_prompt.items():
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