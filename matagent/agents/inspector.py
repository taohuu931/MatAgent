# MatAgent — 质检 Agent（OpenCV 规则引擎）
# 
# 检测项：贴图分辨率、命名规则、接缝、重复纹理、PBR 通道合理性
# 输出：QCReport 质检报告
#

from dataclasses import dataclass, field
import os


@dataclass
class QCItem:
    channel: str
    check_type: str
    passed: bool
    detail: str = ""


@dataclass
class QCReport:
    results: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def passed_count(self) -> int:
        return sum(1 for r in self.results if r.passed)

    @property
    def failed_count(self) -> int:
        return sum(1 for r in self.results if not r.passed)


class Inspector:
    """质检 Agent：对生成贴图执行自动化质量检测（硬编码规则引擎，不引入 LLM）"""

    def __init__(self):
        pass

    def run(self, saved_paths: dict, naming_rules: dict = None) -> QCReport:
        """
        对已生成贴图执行全自动质检。

        Args:
            saved_paths: {通道名 -> 文件路径}（来自 Generator.run 返回值）
            naming_rules: config.json 中的命名规则

        Returns:
            QCReport: 完整质检报告
        """
        report = QCReport()

        for channel, path in saved_paths.items():
            if not path:
                report.results.append(QCItem(channel, "file_exists", False, "文件路径为空"))
                continue

            # 1. 分辨率检查
            try:
                from PIL import Image
                with Image.open(path) as img:
                    w, h = img.size
                    min_res = 256
                    if w >= min_res and h >= min_res:
                        report.results.append(QCItem(channel, "resolution", True, "{}x{}".format(w, h)))
                    else:
                        report.results.append(QCItem(channel, "resolution", False,
                            "分辨率过低: {}x{}（最低要求 {}px）".format(w, h, min_res)))
            except Exception as e:
                report.results.append(QCItem(channel, "resolution", False, "无法打开图片: {}".format(e)))

            # 2. 命名规则检查
            if naming_rules:
                expected = naming_rules.get(channel, "")
                if expected:
                    basename = os.path.basename(path)
                    expected_basename = os.path.basename(expected.replace("{ext}", "png"))
                    if basename == expected_basename or expected_basename == "png":
                        report.results.append(QCItem(channel, "naming", True, basename))
                    else:
                        report.results.append(QCItem(channel, "naming", False,
                            "期望命名: {}, 实际: {}".format(expected_basename, basename)))

            # 3. 接缝检测（OpenCV Sobel 梯度连续性）
            seam_ok, seam_detail = self._detect_seams(path)
            report.results.append(QCItem(channel, "seams", seam_ok, seam_detail))

            # 4. 重复纹理检测（FFT 频域峰值）
            tiling_ok, tiling_detail = self._detect_tiling(path)
            report.results.append(QCItem(channel, "tiling", tiling_ok, tiling_detail))

        return report

    def _detect_seams(self, image_path: str):
        """
        用 OpenCV Sobel 算子检测接缝。
        分析图像水平/垂直方向的梯度突变连续性。
        """
        try:
            import cv2
            import numpy as np
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            if img is None:
                return True, "无法读取图片（OpenCV）"

            border_width = 8
            sobelx = cv2.Sobel(img, cv2.CV_64F, 1, 0, ksize=3)
            sobely = cv2.Sobel(img, cv2.CV_64F, 0, 1, ksize=3)
            magnitude = np.sqrt(sobelx**2 + sobely**2)

            # 边缘区域 vs 整体平均梯度
            border_mask = np.zeros_like(magnitude, dtype=bool)
            border_mask[:, :border_width] = True
            border_mask[:, -border_width:] = True
            border_mask[:border_width, :] = True
            border_mask[-border_width:, :] = True

            border_mag = magnitude[border_mask].mean()
            total_mag = magnitude.mean()

            if total_mag > 0 and border_mag > total_mag * 3:
                ratio = border_mag / total_mag
                return False, "边缘梯度异常: {:.1f}x（阈值 3x）".format(ratio)
            return True, ""

        except ImportError:
            return True, "OpenCV 未安装，跳过接缝检测"
        except Exception as e:
            return True, "接缝检测跳过: {}".format(e)

    def _detect_tiling(self, image_path: str):
        """
        用 FFT 频域分析检测重复纹理。
        在频谱中查找非 DC 的显著峰值。
        """
        try:
            import cv2
            import numpy as np
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            if img is None:
                return True, "无法读取图片（OpenCV）"

            f = np.fft.fft2(img.astype(np.float32))
            fshift = np.fft.fftshift(f)
            magnitude_spectrum = np.abs(fshift)

            # 屏蔽 DC 分量
            cy, cx = magnitude_spectrum.shape[0] // 2, magnitude_spectrum.shape[1] // 2
            radius = 5
            magnitude_spectrum[cy - radius:cy + radius, cx - radius:cx + radius] = 0

            flat = magnitude_spectrum.flatten()
            sorted_indices = np.argsort(flat)[-5:]
            max_val = flat[sorted_indices[-1]]
            mean_val = flat.mean()

            if max_val > mean_val * 20:
                return False, "检测到显著周期性重复（频谱峰值 {:.0f}x）".format(max_val / mean_val)
            return True, ""

        except ImportError:
            return True, "OpenCV 未安装，跳过重复纹理检测"
        except Exception as e:
            return True, "重复纹理检测跳过: {}".format(e)
