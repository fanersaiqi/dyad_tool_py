from __future__ import annotations

import os
import re
from typing import List


# 对应 TS 文件：src/ipc/utils/path_utils.ts
# 这里按你的要求从 tools1/dyad_error.py 引入 DyadError, DyadErrorKind。
try:
    from .dyad_error import DyadError, DyadErrorKind  # type: ignore
except Exception:
    # 兼容脚本直跑场景（非包导入）。
    from dyad_error import DyadError, DyadErrorKind  # type: ignore


# 对应 TS 文件：shared/normalizePath.ts
# 对应 TS 方法：normalizePath(path: string): string
# 功能：把反斜杠统一替换为正斜杠，避免跨平台路径分隔符差异导致的问题。
def normalize_path(path: str) -> str:
    return path.replace("\\", "/")


# 对应 TS 文件：src/ipc/utils/path_utils.ts
# 对应 TS 方法：safeJoin(basePath: string, ...paths: string[]): string
# 功能：安全拼接路径，并保证拼接结果不会逃逸出 basePath（防目录穿越）。
def safe_join(base_path: str, *paths: str) -> str:
    # 与 TS 一致：先对每个路径片段做 normalizePath。
    normalized_paths: List[str] = [normalize_path(p) for p in paths]

    # 与 TS 一致：统一复用同一条不安全路径错误文案。
    unsafe_message = (
        f'Unsafe path: joining "{", ".join(paths)}" with base "{base_path}" '
        "would escape the base directory"
    )

    # 与 TS 一致：逐段检查绝对路径/家目录缩写/Windows 盘符路径/UNC 路径。
    for path_segment in normalized_paths:
        # 对应 TS：path.isAbsolute(pathSegment)
        if os.path.isabs(path_segment):
            raise DyadError(unsafe_message, DyadErrorKind.Validation)

        # 对应 TS：pathSegment.startsWith("~/")
        if path_segment.startswith("~/"):
            raise DyadError(unsafe_message, DyadErrorKind.Validation)

        # 对应 TS：/^[A-Za-z]:[/\\]/.test(pathSegment)
        if re.match(r"^[A-Za-z]:[/\\]", path_segment):
            raise DyadError(unsafe_message, DyadErrorKind.Validation)

        # 对应 TS：pathSegment.startsWith("\\\\")
        if path_segment.startswith("\\\\"):
            raise DyadError(unsafe_message, DyadErrorKind.Validation)

    # 对应 TS：const joinedPath = path.join(basePath, ...normalizedPaths)
    # 说明：使用 normpath 让分隔符与当前平台一致，更贴近 Node path.join 的结果形态。
    joined_path = os.path.normpath(os.path.join(base_path, *normalized_paths))

    # 对应 TS：const resolvedBasePath = path.resolve(basePath)
    # 对应 TS：const resolvedJoinedPath = path.resolve(joinedPath)
    resolved_base_path = os.path.abspath(base_path)
    resolved_joined_path = os.path.abspath(joined_path)

    # 对应 TS：const relativePath = path.relative(resolvedBasePath, resolvedJoinedPath)
    # 说明：Windows 不同盘符时 Python 的 relpath 会抛异常，这里退化为绝对路径字符串，
    # 进而在下方 `os.path.isabs(relative_path)` 分支判定为不安全，与 TS 语义保持一致。
    try:
        relative_path = os.path.relpath(resolved_joined_path, resolved_base_path)
    except Exception:
        relative_path = resolved_joined_path

    # 对应 TS：
    # if (relativePath.startsWith("..") || path.isAbsolute(relativePath)) { throw ... }
    if relative_path.startswith("..") or os.path.isabs(relative_path):
        raise DyadError(unsafe_message, DyadErrorKind.Validation)

    # 与 TS 一致：返回 joinedPath（而不是 resolvedJoinedPath）。
    return joined_path


# TS 命名风格兼容导出：便于按原符号名调用。
normalizePath = normalize_path
safeJoin = safe_join
