# MatAgent — 贴图缺陷检测工具（OpenCV）
#
# 功能：接缝检测、重复纹理检测、分辨率检查
#

# numpy 懒加载（cv2 依赖项，cv2 不可用时无需 numpy）
try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    np = None
    _HAS_NUMPY = False

# cv2 为可选依赖（仅在 SP 环境或手动安装后可用）
try:
    import cv2
    _HAS_CV2 = True
except ImportError:
    cv2 = None
    _HAS_CV2 = False


def resize_if_needed(image_path: str, max_size: int = 4096) -> str:
    """
    缩放图片以限制最大边长。

    Args:
        image_path: 图片路径
        max_size: 最大边长（像素）

    Returns:
        str: 处理后的图片路径（原图或缩放后）
    """
    if not _HAS_CV2:
        return image_path

    img = cv2.imread(image_path, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise FileNotFoundError("无法读取图片: {}".format(image_path))
    h, w = img.shape[:2]
    if h <= max_size and w <= max_size:
        return image_path
    scale = max_size / max(h, w)
    new_h, new_w = int(h * scale), int(w * scale)
    resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)
    out_path = image_path.rsplit(".", 1)[0] + "_resized.png"
    cv2.imwrite(out_path, resized)
    return out_path


def detect_seams(image_path: str) -> list:
    """
    接缝检测（Sobel 梯度 + 连续性分析）。

    Returns:
        list[dict]: 检测到的接缝区域 [{x, y, w, h, confidence}]
    """
    if not _HAS_CV2:
        return []

    # TODO: Phase 3.1 实现 Sobel 边缘检测 + 连续性
    img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        return []
    return []


def detect_tiling(image_path: str) -> list:
    """
    重复纹理检测（FFT 频域峰值分析）。

    Returns:
        list[dict]: 重复纹理区域
    """
    if not _HAS_CV2:
        return []

    # TODO: Phase 3.1 实现 FFT 频域分析
    return []


def check_resolution(image_path: str, expected: tuple = None) -> bool:
    """
    检查贴图分辨率是否符合预期。

    Args:
        image_path: 贴图路径
        expected: 期望分辨率 (w, h)，None 时仅检查是否为 2 的幂

    Returns:
        bool: 是否通过检查
    """
    if not _HAS_CV2:
        return True

    img = cv2.imread(image_path)
    if img is None:
        return False
    h, w = img.shape[:2]
    if expected:
        return (w, h) == expected
    # 检查是否为 2 的幂
    return (w & (w - 1) == 0) and (h & (h - 1) == 0)
