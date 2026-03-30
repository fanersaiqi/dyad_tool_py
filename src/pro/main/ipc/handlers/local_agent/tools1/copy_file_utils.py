from __future__ import annotations

import logging
import os
import shutil
from typing import Any, Dict, NotRequired, Optional, TypedDict


# 对应 TS 文件：src/ipc/utils/copy_file_utils.ts
# 对应 TS 依赖：import { safeJoin } from "./path_utils";
# 按要求从 tools1/path_utils.py 导入（兼容包导入与脚本直跑导入）。
try:
    from .path_utils import safeJoin  # type: ignore
except Exception:
    from path_utils import safeJoin  # type: ignore


# 对应 TS 文件：src/ipc/utils/copy_file_utils.ts
# 对应 TS 依赖：import { isWithinDyadMediaDir } from "./media_path_utils";
# 按要求从 tools1/media_path_utils.py 导入。
try:
    from .media_path_utils import isWithinDyadMediaDir  # type: ignore
except Exception:
    from media_path_utils import isWithinDyadMediaDir  # type: ignore


# 对应 TS 文件：src/ipc/utils/copy_file_utils.ts
# 对应 TS 依赖：import { DyadError, DyadErrorKind } from "@/errors/dyad_error";
try:
    from .dyad_error import DyadError, DyadErrorKind  # type: ignore
except Exception:
    from dyad_error import DyadError, DyadErrorKind  # type: ignore


# 对应 TS：const logger = log.scope("copy_file_utils");
logger = logging.getLogger("copy_file_utils")


# 对应 TS 接口：CopyFileResult
class CopyFileResult(TypedDict):
    # 对应 TS 字段：sharedModuleChanged: boolean
    sharedModuleChanged: bool
    # 对应 TS 字段：deployError?: unknown
    deployError: NotRequired[Any]


# 对应 TS executeCopyFile 的入参对象结构（使用 TypedDict 函数式写法以支持 "from" 键名）。
ExecuteCopyFileParams = TypedDict(
    "ExecuteCopyFileParams",
    {
        "from": str,
        "to": str,
        "appId": int,
        "appPath": str,
        # "supabaseProjectId": NotRequired[Optional[str]],
        # "supabaseOrganizationSlug": NotRequired[Optional[str]],
        # "isSharedModulesChanged": NotRequired[bool],
    },
)


# 对应 TS 文件：src/ipc/utils/copy_file_utils.ts
# 对应 TS 方法：executeCopyFile({...}): Promise<CopyFileResult>
# 说明：
# 1) 按要求去掉 withLock 相关逻辑，仅保留内部核心行为与输入输出格式；
# 2) 其余路径安全校验、符号链接检查、复制流程与返回结构保持一致。
def execute_copy_file(params: ExecuteCopyFileParams) -> CopyFileResult:
    # 对应 TS 解构参数：from, to, appId, appPath, supabaseProjectId, supabaseOrganizationSlug, isSharedModulesChanged
    from_path = params["from"]
    to_path = params["to"]
    app_id = params["appId"]  # 与 TS 入参保持一致；去掉 withLock 后该值不再参与锁控制
    app_path = params["appPath"]
    # supabase_project_id = params.get("supabaseProjectId")
    # supabase_organization_slug = params.get("supabaseOrganizationSlug")
    # is_shared_modules_changed = params.get("isSharedModulesChanged")

    # 防止静态检查误报未使用变量：这些字段在 TS 当前版本中也暂未进入有效分支。
    # _ = (app_id, supabase_project_id, supabase_organization_slug, is_shared_modules_changed)

    # 对应 TS：
    # Resolve the source path: allow both .dyad/media paths and app-relative paths
    if os.path.isabs(from_path):
        # 对应 TS 绝对路径安全限制：仅允许 .dyad/media 下的绝对路径来源。
        if not isWithinDyadMediaDir(from_path, app_path):
            raise Exception(
                "Absolute source paths are only allowed within the .dyad/media directory"
            )
        from_full_path = os.path.abspath(from_path)
    else:
        # 对应 TS：fromFullPath = safeJoin(appPath, from);
        from_full_path = safeJoin(app_path, from_path)

    # 对应 TS：const toFullPath = safeJoin(appPath, to);
    to_full_path = safeJoin(app_path, to_path)

    # 对应 TS：if (!fs.existsSync(fromFullPath)) throw new DyadError(..., DyadErrorKind.NotFound)
    if not os.path.exists(from_full_path):
        raise DyadError(f"Source file does not exist: {from_path}", DyadErrorKind.NotFound)

    # 对应 TS：
    # Security: resolve symlinks and re-validate that paths remain within bounds.
    real_from_path = os.path.realpath(from_full_path)
    resolved_app_path = os.path.realpath(app_path)

    if os.path.isabs(from_path) and not isWithinDyadMediaDir(real_from_path, resolved_app_path):
        raise Exception(
            "Source path resolves to a location outside the .dyad/media directory (possible symlink traversal)"
        )

    if (
        (not os.path.isabs(from_path))
        and (not real_from_path.startswith(resolved_app_path + os.path.sep))
        and (real_from_path != resolved_app_path)
    ):
        raise Exception(
            "Source path resolves to a location outside the app directory (possible symlink traversal)"
        )

    # 对应 TS：Ensure destination directory exists
    dir_path = os.path.dirname(to_full_path)
    os.makedirs(dir_path, exist_ok=True)

    # 对应 TS：fs.copyFileSync(fromFullPath, toFullPath);
    shutil.copyfile(from_full_path, to_full_path)
    logger.info("Successfully copied file: %s -> %s", from_full_path, to_full_path)

    # 对应 TS：
    # let deployError: unknown;
    deploy_error: Any = None

    # 对应 TS 当前代码中注释掉的 shared module 检测分支：
    # // const sharedModuleChanged = isSharedServerModule(to);
    # 由于该分支被注释，按当前可执行语义返回 False。
    shared_module_changed = False

    # 对应 TS 返回结构：{ sharedModuleChanged, deployError }
    return {
        "sharedModuleChanged": shared_module_changed,
        "deployError": deploy_error,
    }


# TS 命名风格兼容导出：便于按原函数名调用。
executeCopyFile = execute_copy_file

