# MatAgent — ComfyUI API 客户端
#
# 功能：提交 Chord PBR 工作流、轮询进度、获取生成结果
# 工作流 JSON 内嵌于 comfyui_workflows/chord_pbr.json
#

import json
import os
import time
import uuid
from typing import Optional

import requests
from PIL import Image
from io import BytesIO


class ComfyUIClient:
    """ComfyUI API 客户端"""

    def __init__(self, base_url: str, node_mapping: dict = None):
        self.base_url = base_url.rstrip("/")
        self.node_mapping = node_mapping or {}
        self._workflow = self._load_workflow()

    def _load_workflow(self) -> dict:
        """加载内嵌 Chord 工作流 JSON"""
        workflow_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "comfyui_workflows",
            "chord_pbr.json",
        )
        if os.path.exists(workflow_path):
            with open(workflow_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {}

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
            prompt_text: 正向提示词
            reference_image_path: 参考图路径

        Returns:
            str: prompt_id
        """
        # TODO: Phase 0.4 — 加载 chord_pbr.json，替换 prompt 和 reference_image 节点
        client_id = str(uuid.uuid4())
        payload = {"prompt": self._workflow, "client_id": client_id}
        resp = requests.post(f"{self.base_url}/prompt", json=payload, timeout=30)
        resp.raise_for_status()
        return resp.json().get("prompt_id", "")

    def get_progress(self, prompt_id: str) -> float:
        """查询工作流执行进度"""
        # TODO: Phase 0.4 — 通过 /history/{prompt_id} 解析进度
        return 0.0

    def get_result(self, prompt_id: str) -> dict:
        """
        获取生成结果。

        Returns:
            dict[str, Image.Image]: 通道名 → PIL Image
        """
        # TODO: Phase 0.4 — 解析输出节点图片
        return {}

    def cancel(self, prompt_id: str):
        """取消正在执行的工作流"""
        requests.post(f"{self.base_url}/interrupt", timeout=10)
