# MatAgent — LLM API 抽象层（OpenAI 兼容协议）
#
# 支持 OpenAI 官方 API、Azure OpenAI、vLLM、Ollama 等兼容服务
# 协议: /v1/chat/completions（多模态 vision）
#

import base64
import json
from typing import Optional

import requests


class LLMClient:
    """OpenAI 兼容协议的 LLM 客户端"""

    def __init__(self, base_url: str, api_key: str, model: str, timeout: int = 120):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def analyze_image(
        self,
        image_path: str,
        system_prompt: str,
        response_schema: Optional[dict] = None,
    ) -> dict:
        """
        发送多模态请求分析图片。

        Args:
            image_path: 图片文件路径
            system_prompt: 系统提示词
            response_schema: 可选的 JSON Schema 约束输出

        Returns:
            dict: LLM 返回的结构化分析结果
        """
        # 图片转 base64
        image_b64 = self._encode_image(image_path)

        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{image_b64}",
                            "detail": "high",
                        },
                    },
                ],
            },
        ]

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 2048,
        }

        if response_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": response_schema,
            }

        resp = requests.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return json.loads(content)

    @staticmethod
    def _encode_image(image_path: str) -> str:
        with open(image_path, "rb") as f:
            return base64.b64encode(f.read()).decode("utf-8")
