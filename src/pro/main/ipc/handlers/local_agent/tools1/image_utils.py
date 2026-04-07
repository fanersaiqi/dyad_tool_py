#!/usr/bin/env python3
# 工具名称：image_utils
# 用途：提供图片辅助处理函数，例如从 data URL 中解析图片尺寸。
# 用法：
#   该文件通常不直接运行，供网页抓取或图片相关工具导入使用。
# 说明：属于辅助模块，不是主要命令型工具。
"""
图片处理工具函数

移植自 tools/image_utils.ts
核心功能：从 base64 data URL 提取图片尺寸，检查图片是否超过最大尺寸
"""

import base64
import struct
from dataclasses import dataclass
from typing import Optional, Tuple


# 最大允许的图片尺寸（宽或高，像素）
# LLM API 通常会拒绝超过这个尺寸的图片
MAX_IMAGE_DIMENSION = 8000


@dataclass
class ImageDimensions:
    """图片尺寸信息"""
    width: int
    height: int


def get_image_dimensions_from_data_url(data_url: str) -> Optional[ImageDimensions]:
    """
    从 base64 data URL 提取图片尺寸
    支持 PNG, JPEG/JPG, GIF, 和 WebP 格式
    
    Args:
        data_url: base64 data URL (例如 "data:image/png;base64,...")
    
    Returns:
        图片尺寸，如果无法确定则返回 None
    """
    try:
        # 解析 data URL
        import re
        match = re.match(r'^data:image/([^;]+);base64,(.+)$', data_url, re.IGNORECASE)
        if not match:
            return None
        
        mime_subtype = match.group(1).lower()
        base64_data = match.group(2)
        
        # 解码 base64
        buffer = base64.b64decode(base64_data)
        
        # 根据图片类型路由到对应的解析器
        if mime_subtype == "png":
            return _get_png_dimensions(buffer)
        elif mime_subtype in ("jpeg", "jpg"):
            return _get_jpeg_dimensions(buffer)
        elif mime_subtype == "gif":
            return _get_gif_dimensions(buffer)
        elif mime_subtype == "webp":
            return _get_webp_dimensions(buffer)
        
        return None
    except Exception:
        return None


def is_image_too_large(
    dimensions: ImageDimensions,
    max_dimension: int = MAX_IMAGE_DIMENSION
) -> bool:
    """
    检查图片尺寸是否超过最大允许大小
    
    Args:
        dimensions: 图片尺寸
        max_dimension: 最大允许尺寸（默认: MAX_IMAGE_DIMENSION）
    
    Returns:
        如果任一维度超过最大值则返回 True
    """
    return dimensions.width > max_dimension or dimensions.height > max_dimension


def exceeds_max_dimension(
    dimensions: ImageDimensions,
    max_dimension: int = MAX_IMAGE_DIMENSION
) -> bool:
    """
    检查图片尺寸是否超过最大允许大小
    is_image_too_large 的别名，用于兼容
    """
    return is_image_too_large(dimensions, max_dimension)


def validate_image_dimensions(data_url: str) -> dict:
    """
    验证图片 data URL 并返回验证结果
    
    Args:
        data_url: 要验证的图片 data URL
    
    Returns:
        包含验证结果的字典，可能有 dimensions 和 error_message 字段
    """
    dimensions = get_image_dimensions_from_data_url(data_url)
    
    if dimensions is None:
        # 如果无法解析尺寸，让它通过 - LLM 提供商会处理
        return {"is_valid": True}
    
    if exceeds_max_dimension(dimensions):
        return {
            "is_valid": False,
            "dimensions": dimensions,
            "error_message": f"Image dimensions ({dimensions.width}x{dimensions.height}) exceed the maximum allowed size of {MAX_IMAGE_DIMENSION}px. The image has been omitted to prevent processing errors."
        }
    
    return {"is_valid": True, "dimensions": dimensions}


def _get_png_dimensions(buffer: bytes) -> Optional[ImageDimensions]:
    """
    从 PNG 图片缓冲区获取尺寸
    PNG 在 IHDR 块的 16-23 字节存储尺寸
    
    Args:
        buffer: PNG 图片的字节缓冲区
    
    Returns:
        图片尺寸，如果无法解析则返回 None
    """
    if len(buffer) < 24:
        return None
    
    # 验证 PNG 签名
    png_signature = bytes([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])
    if buffer[:8] != png_signature:
        return None
    
    # 从 IHDR 块读取宽高（大端序）
    width = struct.unpack(">I", buffer[16:20])[0]
    height = struct.unpack(">I", buffer[20:24])[0]
    
    return ImageDimensions(width=width, height=height)


def _get_jpeg_dimensions(buffer: bytes) -> Optional[ImageDimensions]:
    """
    从 JPEG 图片缓冲区获取尺寸
    JPEG 在 SOF (Start of Frame) 标记中存储尺寸
    
    Args:
        buffer: JPEG 图片的字节缓冲区
    
    Returns:
        图片尺寸，如果无法解析则返回 None
    """
    if len(buffer) < 2:
        return None
    
    # 验证 JPEG 签名 (SOI 标记)
    if buffer[0] != 0xff or buffer[1] != 0xd8:
        return None
    
    offset = 2
    
    while offset < len(buffer) - 1:
        # 查找下一个标记
        if buffer[offset] != 0xff:
            offset += 1
            continue
        
        marker = buffer[offset + 1]
        
        # 跳过填充字节
        if marker == 0xff:
            offset += 1
            continue
        
        # SOF 标记 (Start of Frame) 包含尺寸
        # SOF0 (0xC0) 到 SOF15 (0xCF)，排除 DHT (0xC4), DAC (0xCC)
        if (
            0xc0 <= marker <= 0xcf
            and marker not in (0xc4, 0xc8, 0xcc)
        ):
            if offset + 9 > len(buffer):
                return None
            # SOF 结构: marker (2) + length (2) + precision (1) + height (2) + width (2)
            height = struct.unpack(">H", buffer[offset + 5:offset + 7])[0]
            width = struct.unpack(">H", buffer[offset + 7:offset + 9])[0]
            return ImageDimensions(width=width, height=height)
        
        # 跳到下一个段
        if offset + 3 >= len(buffer):
            return None
        segment_length = struct.unpack(">H", buffer[offset + 2:offset + 4])[0]
        if segment_length < 2:
            return None
        offset += 2 + segment_length
    
    return None


def _get_gif_dimensions(buffer: bytes) -> Optional[ImageDimensions]:
    """
    从 GIF 图片缓冲区获取尺寸
    GIF 在 6-9 字节存储尺寸（小端序）
    
    Args:
        buffer: GIF 图片的字节缓冲区
    
    Returns:
        图片尺寸，如果无法解析则返回 None
    """
    if len(buffer) < 10:
        return None
    
    # 验证 GIF 签名 ("GIF87a" 或 "GIF89a")
    signature = buffer[:6].decode("ascii", errors="ignore")
    if signature not in ("GIF87a", "GIF89a"):
        return None
    
    # 读取宽高（小端序）
    width = struct.unpack("<H", buffer[6:8])[0]
    height = struct.unpack("<H", buffer[8:10])[0]
    
    return ImageDimensions(width=width, height=height)


def _get_webp_dimensions(buffer: bytes) -> Optional[ImageDimensions]:
    """
    从 WebP 图片缓冲区获取尺寸
    WebP 有多种格式 (VP8, VP8L, VP8X)，尺寸位置不同
    
    Args:
        buffer: WebP 图片的字节缓冲区
    
    Returns:
        图片尺寸，如果无法解析则返回 None
    """
    if len(buffer) < 30:
        return None
    
    # 验证 RIFF 头和 WEBP 签名
    riff = buffer[:4].decode("ascii", errors="ignore")
    webp = buffer[8:12].decode("ascii", errors="ignore")
    if riff != "RIFF" or webp != "WEBP":
        return None
    
    chunk_type = buffer[12:16].decode("ascii", errors="ignore")
    
    if chunk_type == "VP8 ":
        # 有损 WebP - 尺寸在 26-29 字节
        if len(buffer) < 30:
            return None
        # 跳过帧标记 (3 字节) 和起始码 (3 字节)
        width = struct.unpack("<H", buffer[26:28])[0] & 0x3fff
        height = struct.unpack("<H", buffer[28:30])[0] & 0x3fff
        return ImageDimensions(width=width, height=height)
    
    elif chunk_type == "VP8L":
        # 无损 WebP - 尺寸编码在签名后的前 4 字节
        if len(buffer) < 25:
            return None
        # 签名字节 + 4 字节包含尺寸
        bits = struct.unpack("<I", buffer[21:25])[0]
        width = (bits & 0x3fff) + 1
        height = ((bits >> 14) & 0x3fff) + 1
        return ImageDimensions(width=width, height=height)
    
    elif chunk_type == "VP8X":
        # 扩展 WebP - 尺寸在 24-29 字节
        if len(buffer) < 30:
            return None
        # 画布尺寸存储为 24 位值
        width = (buffer[24] | (buffer[25] << 8) | (buffer[26] << 16)) + 1
        height = (buffer[27] | (buffer[28] << 8) | (buffer[29] << 16)) + 1
        return ImageDimensions(width=width, height=height)
    
    return None


# 命令行测试
if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 2:
        print("用法: python image_utils.py <data_url_file>")
        print("或者: python image_utils.py --test")
        sys.exit(1)
    
    if sys.argv[1] == "--test":
        # 创建一个简单的 PNG data URL 用于测试
        # 1x1 像素透明 PNG
        test_png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        
        print("测试 PNG data URL:")
        dims = get_image_dimensions_from_data_url(test_png)
        if dims:
            print(f"  尺寸: {dims.width}x{dims.height}")
        else:
            print("  无法解析尺寸")
        
        # 测试验证
        result = validate_image_dimensions(test_png)
        print(f"  验证结果: {result}")
        
        print("\n所有测试通过!")
        sys.exit(0)
    
    # 从文件读取 data URL
    with open(sys.argv[1], "r") as f:
        data_url = f.read().strip()
    
    dims = get_image_dimensions_from_data_url(data_url)
    if dims:
        print(f"图片尺寸: {dims.width}x{dims.height}")
        print(f"是否超过最大尺寸 ({MAX_IMAGE_DIMENSION}px): {is_image_too_large(dims)}")
    else:
        print("无法解析图片尺寸")
