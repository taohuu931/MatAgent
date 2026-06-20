# MatAgent — 生成 Agent（调 ComfyUI / Chord PBR 工作流）
# 
# 输入: generated_prompt + 参考图 + 当前 Texture Set
# 输出: 5 张 PBR 通道贴图 → 自动在 SP 创建填充图层并挂载
#

class Generator:
    """材质生成 Agent：调用 ComfyUI Chord 工作流生成 PBR 贴图"""

    def __init__(self, comfyui_client):
        self.comfyui = comfyui_client

    def run(self, prompt_text: str, reference_image_path: str, texture_set) -> dict:
        """
        提交 Chord 工作流生成 PBR 贴图并回填到 SP Texture Set。

        Args:
            prompt_text: 分析 Agent 产出的 generated_prompt
            reference_image_path: 原始参考图路径
            texture_set: SP Texture Set 对象

        Returns:
            dict[str, str]: 通道名 → 临时贴图路径
        """
        # Step 1: 检查 ComfyUI 可达性
        if not self.comfyui.ping():
            raise ConnectionError("ComfyUI 服务不可达")

        # Step 2: 提交工作流
        prompt_id = self.comfyui.submit_workflow(prompt_text, reference_image_path)

        # Step 3: 轮询进度 → 通知 Orchestrator
        # while not complete:
        #     progress = self.comfyui.get_progress(prompt_id)
        #     ...

        # Step 4: 获取结果（5 张贴图）
        textures = self.comfyui.get_result(prompt_id)

        # Step 5: 调用 SP Python API 在 Texture Set 创建填充图层
        # self._backfill_to_texture_set(texture_set, textures)

        return textures
