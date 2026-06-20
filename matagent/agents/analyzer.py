# MatAgent — 风格分析 Agent（调 LLM 视觉多模态）
# 
# 输入: 参考图 + 可选文字描述 + 风格参数
# 输出: 结构化 JSON（material_type, surface_features, color_palette,
#        wear_level, texture_pattern, generated_prompt）
#

class Analyzer:
    """风格分析 Agent：调用 LLM 解析参考图材质特征"""

    def __init__(self, llm_client):
        self.llm = llm_client

    def run(self, image_path: str, description: str = "", style_params: dict = None) -> dict:
        """
        分析参考图并返回结构化材质描述。

        Args:
            image_path: 参考图路径
            description: 用户手动输入的补充描述
            style_params: 前置风格参数 {风格强度, 颜色倾向, 细节密度, 粗糙度偏差}

        Returns:
            dict: {material_type, surface_features, color_palette, wear_level,
                   texture_pattern, generated_prompt}
        """
        style_params = style_params or {}

        # Step 1: 缩放图片（如超出 4096px）
        # image_path = image_utils.resize_if_needed(image_path)

        # Step 2: 构建 System Prompt + 调用 LLM
        system_prompt = self._build_system_prompt(description)
        raw_result = self.llm.analyze_image(image_path, system_prompt)

        # Step 3: 融合用户前置参数到 generated_prompt
        raw_result["generated_prompt"] = self._merge_style_params(
            raw_result.get("generated_prompt", ""),
            style_params,
        )
        return raw_result

    def _build_system_prompt(self, description: str) -> str:
        # TODO: Phase 1.2 实现完整 System Prompt
        return "你是一位专业的材质分析师..."

    def _merge_style_params(self, prompt: str, params: dict) -> str:
        # TODO: 将风格强度/颜色倾向/细节密度/粗糙度偏差转为自然语言附加
        return prompt
