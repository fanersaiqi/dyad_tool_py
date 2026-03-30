from __future__ import annotations

import os


# 对应 TS 文件：src/ipc/utils/media_path_utils.ts
# 对应 TS 常量：export const DYAD_MEDIA_DIR_NAME = ".dyad/media";
# 功能：约定每个应用内媒体文件的固定目录。
DYAD_MEDIA_DIR_NAME = ".dyad/media"


# 对应 TS 文件：src/ipc/utils/media_path_utils.ts
# 对应 TS 方法：isWithinDyadMediaDir(absPath: string, appPath: string): boolean
# 功能：判断给定绝对路径是否位于指定 appPath 下的 .dyad/media 目录内。
def is_within_dyad_media_dir(abs_path: str, app_path: str) -> bool:
    # 对应 TS：const resolved = path.resolve(absPath);
    resolved = os.path.abspath(abs_path)

    # 对应 TS：const resolvedMediaDir = path.resolve(path.join(appPath, DYAD_MEDIA_DIR_NAME));
    resolved_media_dir = os.path.abspath(os.path.join(app_path, DYAD_MEDIA_DIR_NAME))

    # 对应 TS：const relativePath = path.relative(resolvedMediaDir, resolved);
    # 说明：Windows 跨盘符时 Python relpath 会抛异常；Node 的 path.relative 在此场景等价于“不可安全相对”。
    # 这里回退为绝对路径字符串，使下方 os.path.isabs(relative_path) 判定为 True，从而返回 False。
    try:
        relative_path = os.path.relpath(resolved, resolved_media_dir)
    except Exception:
        relative_path = resolved

    # 对应 TS：return !relativePath.startsWith("..") && !path.isAbsolute(relativePath);
    return (not relative_path.startswith("..")) and (not os.path.isabs(relative_path))


# 对应 TS 文件：src/ipc/utils/media_path_utils.ts
# 对应 TS 方法：isFileWithinAnyDyadMediaDir(absPath: string): boolean
# 功能：在未知 appPath 的情况下，判断路径是否为任意 ".dyad/media" 目录下的“文件路径”。
def is_file_within_any_dyad_media_dir(abs_path: str) -> bool:
    # 对应 TS：const resolved = path.resolve(absPath);
    resolved = os.path.abspath(abs_path)

    # 对应 TS：const segments = resolved.split(path.sep);
    segments = resolved.split(os.path.sep)

    # 对应 TS：查找连续的 ".dyad" + "media"，且 media 后至少还有一个路径段（通常是文件名）。
    media_idx = -1
    for i in range(0, max(len(segments) - 2, 0)):
        if segments[i] == ".dyad" and segments[i + 1] == "media":
            media_idx = i + 1
            break

    if media_idx == -1:
        return False

    # 对应 TS：const mediaDirPath = segments.slice(0, mediaIdx + 1).join(path.sep);
    media_dir_path = os.path.sep.join(segments[: media_idx + 1])

    # 对应 TS：const relativePath = path.relative(mediaDirPath, resolved);
    # 同样处理 Windows 跨盘符场景，保持“无法安全相对时判定为目录外”的语义。
    try:
        relative_path = os.path.relpath(resolved, media_dir_path)
    except Exception:
        relative_path = resolved

    # 对应 TS：return !relativePath.startsWith("..") && !path.isAbsolute(relativePath);
    return (not relative_path.startswith("..")) and (not os.path.isabs(relative_path))


# TS 命名风格兼容导出：便于按原函数名直接调用。
isWithinDyadMediaDir = is_within_dyad_media_dir
isFileWithinAnyDyadMediaDir = is_file_within_any_dyad_media_dir

