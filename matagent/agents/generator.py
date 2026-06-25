# MatAgent — 生成 Agent（调 ComfyUI / Chord PBR 工作流）
# 
# 输入: generated_prompt + 参考图
# 输出: 5 张 PBR 通道贴图 → 保存到临时目录，返回路径
#
# 注意: 贴图回填到 SP Texture Set 的操作必须在主线程执行，
#       由 UI 层在 on_complete 回调中调用 _backfill_to_texture_set
#

import os
import tempfile
import time
from typing import Optional

# PIL 懒加载（SP 内嵌 Python 通常自带 Pillow）
try:
    from PIL import Image
    _HAS_PIL = True
except ImportError:
    Image = None
    _HAS_PIL = False


# 贴图通道名列表
CHANNEL_NAMES = ["base_color", "normal", "roughness", "metallic", "ambient_occlusion"]


class Generator:
    """材质生成 Agent：调用 ComfyUI Chord 工作流生成 PBR 贴图"""

    def __init__(self, comfyui_client):
        self.comfyui = comfyui_client
        self._temp_dir = None
        self._prompt_id = None

    def run(self, prompt_text: str, reference_image_path: str) -> dict:
        """
        提交 Chord 工作流生成 PBR 贴图并保存到临时目录。

        Args:
            prompt_text: 分析 Agent 产出的 generated_prompt
            reference_image_path: 原始参考图路径

        Returns:
            dict[str, str]: 通道名 → 临时贴图文件路径
        """
        # Step 1: 检查 ComfyUI 可达性
        if not self.comfyui.ping():
            raise ConnectionError("ComfyUI 服务不可达，请确认 ComfyUI 已启动并运行 Chord 工作流模型")

        # Step 2: 提交工作流
        self._prompt_id = self.comfyui.submit_workflow(prompt_text, reference_image_path)

        # Step 3: 轮询进度
        self._poll_until_done(self._prompt_id, timeout=600)

        # Step 4: 获取结果（5 张 PIL Image）
        textures = self.comfyui.get_result(self._prompt_id)

        if not textures:
            raise RuntimeError("ComfyUI 生成完成但未返回任何贴图")

        # Step 5: 保存到临时目录并返回路径
        saved_paths = self._save_textures(textures)

        return saved_paths

    def cancel(self):
        """取消当前生成任务"""
        if self._prompt_id:
            self.comfyui.cancel(self._prompt_id)
        self._cleanup_temp()

    def _poll_until_done(self, prompt_id: str, timeout: int = 600, interval: float = 2.0):
        """轮询 ComfyUI 直到工作流完成或超时"""
        start = time.time()
        while True:
            elapsed = time.time() - start
            if elapsed > timeout:
                self.comfyui.cancel(prompt_id)
                raise TimeoutError("ComfyUI 生成超时（{:.0f}s）".format(timeout))

            progress = self.comfyui.get_progress(prompt_id)
            if self.comfyui.on_progress:
                self.comfyui.on_progress(progress)

            if progress >= 1.0:
                return

            time.sleep(interval)

    def _save_textures(self, textures: dict) -> dict:
        """将 PIL Image 保存到临时目录，返回通道名→路径映射。
        已经是文件路径的值直接通过。
        """
        first_val = next(iter(textures.values())) if textures else None
        if isinstance(first_val, str):
            saved = {}
            for channel, p in textures.items():
                safe_channel = channel.replace(" ", "_").lower()
                saved[safe_channel] = p
            return saved

        self._temp_dir = tempfile.mkdtemp(prefix="matagent_")
        saved = {}
        for channel, img in textures.items():
            if not _HAS_PIL or not isinstance(img, Image.Image):
                continue
            safe_channel = channel.replace(" ", "_").lower()
            path = os.path.join(self._temp_dir, "{}.png".format(safe_channel))
            img.save(path, "PNG")
            saved[safe_channel] = path
        return saved
    # ---- SP 回填（必须在主线程调用） ----

    @staticmethod
    def backfill_to_texture_set(texture_set, saved_paths: dict):
        """将生成的贴图回填到 SP Texture Set。
        
        **重要**: 此方法必须在 SP 主线程中调用。
        """
        try:
            import substance_painter.textureset

            stack = texture_set.get_stack()
            channel_map = {
                "base_color": substance_painter.textureset.ChannelName.BaseColor,
                "normal": substance_painter.textureset.ChannelName.Normal,
                "roughness": substance_painter.textureset.ChannelName.Roughness,
                "metallic": substance_painter.textureset.ChannelName.Metallic,
                "ambient_occlusion": substance_painter.textureset.ChannelName.AmbientOcclusion,
            }

            for channel, filepath in saved_paths.items():
                ch_key = channel.lower().replace("-", "_").replace(" ", "_")
                if ch_key in channel_map:
                    resource_id = substance_painter.textureset.import_resource(
                        filepath, substance_painter.textureset.TextureType.FILE
                    )
                    layer = stack.add_fill_layer()
                    layer.set_name("MatAgent_{}".format(channel))
                    layer.add_channel(channel_map[ch_key], resource_id)

        except ImportError:
            pass  # 不在 SP 环境中运行
        except Exception as e:
            raise RuntimeError("SP Texture Set 回填失败: {}".format(e))

    def _cleanup_temp(self):
        """清理临时文件"""
        if self._temp_dir and os.path.isdir(self._temp_dir):
            import shutil
            try:
                shutil.rmtree(self._temp_dir)
            except OSError:
                pass
        self._temp_dir = None

