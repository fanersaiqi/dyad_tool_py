from __future__ import annotations

import inspect
from typing import Any, Dict, NotRequired, TypedDict, cast


# 对应 TS 文件：src/pro/main/ipc/handlers/local_agent/tools/copy_file.ts
# 对应 TS 导入：import { ToolDefinition, AgentContext, escapeXmlAttr } from "./types";
# 按要求从 tools1/types.py 导入。
try:
    from .types import ToolDefinition, AgentContext, escapeXmlAttr  # type: ignore
except Exception:
    import importlib.util
    import pathlib

    _types_path = pathlib.Path(__file__).with_name("types.py")
    _types_spec = importlib.util.spec_from_file_location(
        "local_agent_tools1_types",
        str(_types_path),
    )
    if _types_spec is None or _types_spec.loader is None:
        raise ImportError(f"Failed to load types.py from: {_types_path}")
    _types_module = importlib.util.module_from_spec(_types_spec)
    _types_spec.loader.exec_module(_types_module)

    ToolDefinition = _types_module.ToolDefinition  # type: ignore
    AgentContext = _types_module.AgentContext  # type: ignore
    escapeXmlAttr = _types_module.escapeXmlAttr  # type: ignore


# 对应 TS 文件：src/pro/main/ipc/handlers/local_agent/tools/copy_file.ts
# 对应 TS 导入：import { executeCopyFile } from "@/ipc/utils/copy_file_utils";
# 按要求从 tools1/copy_file_utils.py 导入。
try:
    from .copy_file_utils import executeCopyFile  # type: ignore
except Exception:
    from copy_file_utils import executeCopyFile  # type: ignore


# 对应 TS：const copyFileSchema = z.object({...});
copy_file_schema: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "from": {
            "type": "string",
            "description": (
                "The source file path (can be a .dyad/media path or a path "
                "relative to the app root)"
            ),
        },
        "to": {
            "type": "string",
            "description": "The destination file path relative to the app root",
        },
        "description": {
            "type": "string",
            "description": "Brief description of why the file is being copied",
        },
    },
    "required": ["from", "to"],
}


# 对应 TS 的入参类型：z.infer<typeof copyFileSchema>
CopyFileArgs = TypedDict(
    "CopyFileArgs",
    {
        "from": str,
        "to": str,
        "description": NotRequired[str],
    },
)


# 对应 TS：description 字段文本
DESCRIPTION = (
    "Copy a file from one location to another. Can copy uploaded attachment files "
    "(from .dyad/media) into the codebase, or copy files within the codebase."
)


# 对应 TS：getConsentPreview: (args) => `Copy ${args.from} to ${args.to}`
def _get_consent_preview(args: CopyFileArgs) -> str:
    return f"Copy {args['from']} to {args['to']}"


# 对应 TS：buildXml
def _build_xml(args: Dict[str, Any], _is_complete: bool) -> str | None:
    from_value = args.get("from")
    to_value = args.get("to")
    if not from_value or not to_value:
        return None

    description_value = args.get("description")
    description_text = "" if description_value is None else str(description_value)

    return (
        f'<dyad-copy from="{escapeXmlAttr(str(from_value))}" '
        f'to="{escapeXmlAttr(str(to_value))}" '
        f'description="{escapeXmlAttr(description_text)}"></dyad-copy>'
    )


# 对应 TS：execute: async (args, ctx) => { ... }
# 这里保持 async 形态，确保与 TS 的调用方式一致。
async def _execute(args: CopyFileArgs, ctx: AgentContext) -> str:
    result = executeCopyFile(
        {
            "from": args["from"],
            "to": args["to"],
            "appId": ctx.appId,
            "appPath": ctx.appPath,
            # "supabaseProjectId": ctx.supabaseProjectId,
            # "supabaseOrganizationSlug": ctx.supabaseOrganizationSlug,
            # "isSharedModulesChanged": ctx.isSharedModulesChanged,
        }
    )

    # 对齐 TS 的 await 语义：若底层返回 awaitable，则等待；否则直接使用返回值。
    if inspect.isawaitable(result):
        result = await result

    result_dict = cast(Dict[str, Any], result)

    if result_dict.get("sharedModuleChanged"):
        ctx.isSharedModulesChanged = True

    if result_dict.get("deployError"):
        return f"File copied, but failed to deploy Supabase function: {result_dict.get('deployError')}"

    return f"Successfully copied {args['from']} to {args['to']}"


# 对应 TS：export const copyFileTool: ToolDefinition<...> = { ... }
copy_file_tool: ToolDefinition[CopyFileArgs] = cast(
    Any,
    {
        "name": "copy_file",
        "description": DESCRIPTION,
        "inputSchema": copy_file_schema,
        "defaultConsent": "always",
        "modifiesState": True,
        "getConsentPreview": _get_consent_preview,
        "buildXml": _build_xml,
        "execute": _execute,
    },
)


# TS 命名风格兼容导出。
copyFileSchema = copy_file_schema
copyFileTool = copy_file_tool
