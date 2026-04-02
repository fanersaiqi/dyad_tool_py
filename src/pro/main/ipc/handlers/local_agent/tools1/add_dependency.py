from __future__ import annotations

import csv
import importlib.util
from pathlib import Path
from typing import Any, Dict, List, Optional, TypedDict, cast


# ============================================================================
# 对应 TS 文件：
# src/pro/main/ipc/handlers/local_agent/tools/add_dependency.ts
# 作用：
# - 定义 add_dependency 工具
# - 查询 message（本改写由 DB 改为 CSV）
# - 调用 executeAddDependency 执行依赖安装
# ============================================================================


# 对应 TS 第3行：
# import { ToolDefinition, AgentContext, escapeXmlAttr } from "./types";
# 说明：严格按你的要求从同目录 types.py 导入。
try:
    from .types import ToolDefinition, AgentContext, escapeXmlAttr  # type: ignore
except Exception:
    _types_path = Path(__file__).with_name("types.py")
    _types_spec = importlib.util.spec_from_file_location(
        "local_agent_tools1_types_for_add_dependency",
        str(_types_path),
    )
    if _types_spec is None or _types_spec.loader is None:
        raise ImportError(f"Failed to load types.py from: {_types_path}")
    _types_module = importlib.util.module_from_spec(_types_spec)
    _types_spec.loader.exec_module(_types_module)
    ToolDefinition = _types_module.ToolDefinition  # type: ignore
    AgentContext = _types_module.AgentContext  # type: ignore
    escapeXmlAttr = _types_module.escapeXmlAttr  # type: ignore


# 对应 TS 第6行：
# import { executeAddDependency } from "@/ipc/processors/executeAddDependency";
# 说明：按你的要求从 tools1/executeAddDependency.py 导入。
try:
    from .executeAddDependency import executeAddDependency  # type: ignore
except Exception:
    _execute_path = Path(__file__).with_name("executeAddDependency.py")
    _execute_spec = importlib.util.spec_from_file_location(
        "local_agent_tools1_execute_add_dependency",
        str(_execute_path),
    )
    if _execute_spec is None or _execute_spec.loader is None:
        raise ImportError(f"Failed to load executeAddDependency.py from: {_execute_path}")
    _execute_module = importlib.util.module_from_spec(_execute_spec)
    _execute_spec.loader.exec_module(_execute_module)
    executeAddDependency = _execute_module.executeAddDependency  # type: ignore


# 对应 TS 第7行：
# import { DyadError, DyadErrorKind } from "@/errors/dyad_error";
# 说明：按你的要求从 tools1/dyad_error.py 导入。
try:
    from .dyad_error import DyadError, DyadErrorKind  # type: ignore
except Exception:
    _error_path = Path(__file__).with_name("dyad_error.py")
    _error_spec = importlib.util.spec_from_file_location(
        "local_agent_tools1_dyad_error_for_add_dependency",
        str(_error_path),
    )
    if _error_spec is None or _error_spec.loader is None:
        raise ImportError(f"Failed to load dyad_error.py from: {_error_path}")
    _error_module = importlib.util.module_from_spec(_error_spec)
    _error_spec.loader.exec_module(_error_module)
    DyadError = _error_module.DyadError  # type: ignore
    DyadErrorKind = _error_module.DyadErrorKind  # type: ignore


# 对应 TS 第9-11行：
# const addDependencySchema = z.object({ packages: z.array(z.string()) ... })
# 作用：用 JSON Schema 形式表达同等输入约束（packages 为字符串数组）。
add_dependency_schema: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "packages": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Array of package names to install",
        }
    },
    "required": ["packages"],
}


# 对应 TS 的 z.infer<typeof addDependencySchema> 形状。
class AddDependencyArgs(TypedDict):
    packages: List[str]


# 对应 TS 的 Message（这里保留本文件实际使用字段）。
class Message(TypedDict):
    id: int
    content: str


# 对应“数据库 messages 表查询”逻辑的 CSV 位置。
# 说明：与 executeAddDependency.py 默认路径保持一致，统一使用同目录 messages.csv。
def _messages_csv_path() -> Path:
    return Path(__file__).with_name("messages.csv")


# 对应 TS 第30-34行中 findFirst(where: eq(messages.id, ctx.messageId)) 的功能。
# 改写为：从 CSV 第1列按唯一编号查找记录，并将第3列作为 content 返回。
def _find_message_by_id_in_csv(message_id: int, csv_path: Path) -> Optional[Message]:
    if not csv_path.exists():
        return None

    with csv_path.open("r", newline="", encoding="utf-8") as csv_file:
        reader = csv.reader(csv_file)
        for row in reader:
            if not row:
                continue
            if row[0] != str(message_id):
                continue
            content = row[2] if len(row) >= 3 else ""
            return {"id": message_id, "content": content}

    return None


# 对应 TS 第22行：
# getConsentPreview: (args) => `Install ${args.packages.join(", ")}`
def _get_consent_preview(args: AddDependencyArgs) -> str:
    return f"Install {', '.join(args['packages'])}"


# 对应 TS 第24-27行 buildXml 逻辑。
# 作用：把工具参数序列化为 dyad-add-dependency 标签，供消息流记录和回放使用。
def _build_xml(args: Dict[str, Any], _is_complete: bool) -> Optional[str]:
    packages = args.get("packages")
    if not packages or len(packages) == 0:
        return None
    package_str = " ".join(str(package_name) for package_name in packages)
    return (
        f'<dyad-add-dependency packages="{escapeXmlAttr(package_str)}">'
        f"</dyad-add-dependency>"
    )


# 对应 TS 第29-50行 execute 主流程（保持 async 语义）：
# 1) 根据 ctx.messageId 查询 message（这里改成 CSV）
# 2) 查询不到则抛 DyadError(NotFound)
# 3) 调用 executeAddDependency 执行安装并写回内容
# 4) 返回成功文案
async def _execute(args: AddDependencyArgs, ctx: AgentContext) -> str:
    csv_path = _messages_csv_path()

    # 对齐 TS：ctx.messageId 存在时才查询，否则 message = undefined（此处用 None）。
    message = (
        _find_message_by_id_in_csv(cast(int, ctx.messageId), csv_path)
        if getattr(ctx, "messageId", None)
        else None
    )

    # 对应 TS 第36-41行 NotFound 分支。
    if not message:
        raise DyadError(
            "Message not found for adding dependencies",
            DyadErrorKind.NotFound,
        )

    # 对应 TS 第43-47行：
    # await executeAddDependency({ packages, message, appPath: ctx.appPath })
    # 说明：executeAddDependency.py 是同步实现，这里直接调用以保持功能一致。
    executeAddDependency(
        packages=args["packages"],
        message=message,
        appPath=ctx.appPath,
        csv_path=str(csv_path),
    )

    # 对应 TS 第49行返回值。
    return f"Successfully installed {', '.join(args['packages'])}"


# 对应 TS 第13-51行：export const addDependencyTool = { ... }
# 字段名称、默认值和行为保持一致。
add_dependency_tool: ToolDefinition[AddDependencyArgs] = cast(
    Any,
    {
        "name": "add_dependency",
        "description": "Install npm packages",
        "inputSchema": add_dependency_schema,
        "defaultConsent": "ask",
        "modifiesState": True,
        "getConsentPreview": _get_consent_preview,
        "buildXml": _build_xml,
        "execute": _execute,
    },
)


# TS 命名风格兼容导出，便于按原名称引用。
addDependencySchema = add_dependency_schema
addDependencyTool = add_dependency_tool

