# MatAgent — 风格分析 Agent（调 LLM 视觉多模态）
# 
# 输入: 参考图 + 可选文字描述 + 风格参数
# 输出: 结构化 JSON（material_type, surface_features, color_palette,
#        wear_level, texture_pattern, generated_prompt）
#

from typing import Optional


# JSON Schema for structured output (OpenAI response_format)
ANALYSIS_SCHEMA = {
    "name": "material_analysis",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "material_type": {
                "type": "string",
                "description": "Primary material type: metal, wood, stone, fabric, leather, plastic, glass, ceramic, organic, or composite"
            },
            "surface_features": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Key surface characteristics: scratches, dents, grain, pores, cracks, peeling, rust, patina, gloss, etc."
            },
            "color_palette": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "hex": {"type": "string", "description": "Hex color code e.g. #8B4513"},
                        "name": {"type": "string", "description": "Color name in English"},
                        "role": {"type": "string", "description": "base / accent / highlight / shadow"}
                    },
                    "required": ["hex", "name", "role"],
                    "additionalProperties": False
                },
                "description": "Dominant colors extracted from the reference image (4-6 colors)"
            },
            "wear_level": {
                "type": "string",
                "enum": ["pristine", "light_wear", "moderate_wear", "heavy_wear", "destroyed"],
                "description": "Overall wear-and-tear level"
            },
            "texture_pattern": {
                "type": "string",
                "enum": ["uniform", "directional", "random", "organic", "geometric", "layered", "none"],
                "description": "Dominant texture pattern type"
            },
            "generated_prompt": {
                "type": "string",
                "description": "Detailed PBR material generation prompt in English, describing albedo/base color, normal/bump detail, roughness variation, metallic properties, and ambient occlusion characteristics. Suitable as input for an AI texture generator."
            }
        },
        "required": [
            "material_type", "surface_features", "color_palette",
            "wear_level", "texture_pattern", "generated_prompt"
        ],
        "additionalProperties": False
    }
}

SYSTEM_PROMPT = """You are a professional PBR material analyst specializing in real-time 3D texturing. 
Analyze the reference image and output a structured material description following the required JSON schema.

Guidelines:
1. **material_type**: Identify the primary material. Be specific but use the allowed categories.
2. **surface_features**: List 3-8 key surface characteristics. Include micro-details (pores, grain) and macro-features (scratches, cracks).
3. **color_palette**: Extract 4-6 dominant colors. Each color needs hex code, descriptive name, and role (base/accent/highlight/shadow). Order by visual prominence.
4. **wear_level**: Assess overall damage/wear realistically — consider edge wear, surface abrasion, dirt accumulation, and corrosion.
5. **texture_pattern**: Identify the dominant pattern structure. Use "none" only if truly featureless.
6. **generated_prompt**: Write a detailed English prompt for an AI PBR texture generator. Describe:
   - Albedo/Base Color: color distribution, stains, color variation
   - Normal Map: surface height details, bumps, grooves, grain direction
   - Roughness Map: gloss variation, where it is smooth vs rough
   - Metallic Map: which areas are metallic vs dielectric
   - Ambient Occlusion: crevices, cavities, contact shadows
   Be specific and technical. Use terms like "micro-scratches", "edge wear", "cavity dirt", "anisotropic grain".
   Do NOT include resolution or format instructions in the prompt."""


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
            style_params: 前置风格参数 {style_strength, color_bias, detail_density, roughness_bias}

        Returns:
            dict: {material_type, surface_features, color_palette, wear_level,
                   texture_pattern, generated_prompt}
        """
        style_params = style_params or {}

        # Step 1: 缩放图片（如超出 4096px）
        from matagent.utils.image_utils import resize_if_needed
        image_path = resize_if_needed(image_path)

        # Step 2: 构建 System Prompt + 调用 LLM
        system_prompt = self._build_system_prompt(description)
        raw_result = self.llm.analyze_image(image_path, system_prompt, ANALYSIS_SCHEMA)

        # Step 3: 融合用户前置参数到 generated_prompt
        raw_result["generated_prompt"] = self._merge_style_params(
            raw_result.get("generated_prompt", ""),
            style_params,
        )
        return raw_result

    def _build_system_prompt(self, description: str) -> str:
        """构建完整的 System Prompt，可选附加用户描述"""
        prompt = SYSTEM_PROMPT
        if description:
            prompt += "\n\nAdditional user context: " + description
        return prompt

    @staticmethod
    def _merge_style_params(prompt: str, params: dict) -> str:
        """
        将用户前置风格参数转化为自然语言，追加到 generated_prompt。
        
        params keys:
            style_strength  (0.0-1.0): 风格强度 — 越高越偏离真实感，向风格化倾斜
            color_bias       (str):     颜色倾向 — "warm" / "cool" / "neutral"
            detail_density   (0.0-1.0): 细节密度 — 越高纹理细节越多越密
            roughness_bias   (0.0-1.0): 粗糙度偏差 — 越高整体越粗糙
        """
        if not params:
            return prompt

        style_tags = []

        style_strength = params.get("style_strength")
        if style_strength is not None:
            try:
                ss = float(style_strength)
                if ss > 0.7:
                    style_tags.append("heavily stylized, non-photorealistic, artistic interpretation")
                elif ss > 0.4:
                    style_tags.append("semi-stylized with realistic foundation")
                else:
                    style_tags.append("photorealistic, physically accurate")
            except (TypeError, ValueError):
                pass

        color_bias = params.get("color_bias", "")
        if color_bias == "warm":
            style_tags.append("warm color temperature, reds/oranges/yellows dominant")
        elif color_bias == "cool":
            style_tags.append("cool color temperature, blues/cyans/purples dominant")

        detail_density = params.get("detail_density")
        if detail_density is not None:
            try:
                dd = float(detail_density)
                if dd > 0.7:
                    style_tags.append("extremely high detail density, micro-surface variations everywhere")
                elif dd > 0.4:
                    style_tags.append("moderate detail density with focal wear areas")
                else:
                    style_tags.append("minimal surface detail, clean and simple")
            except (TypeError, ValueError):
                pass

        roughness_bias = params.get("roughness_bias")
        if roughness_bias is not None:
            try:
                rb = float(roughness_bias)
                if rb > 0.7:
                    style_tags.append("very rough surface, matte finish, high micro-variation")
                elif rb > 0.4:
                    style_tags.append("moderate roughness, semi-gloss in flat areas")
                else:
                    style_tags.append("smooth polished surface, high gloss, specular highlights")
            except (TypeError, ValueError):
                pass

        if style_tags:
            return prompt + " " + ", ".join(style_tags) + "."
        return prompt
