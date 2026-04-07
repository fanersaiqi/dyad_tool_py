# 工具名称：tool_types
# 用途：定义迁移后 Python 工具使用的类型、协议和工具描述结构。
# 用法：
#   该文件通常不直接运行，供工具定义文件导入使用。
# 说明：属于类型支持模块，不是直接面向用户的命令工具。
from __future__ import annotations

import json
from typing import (
    Any,
    Awaitable,
    Callable,
    Dict,
    Generic,
    List,
    Literal,
    NotRequired,
    Optional,
    Protocol,
    Tuple,
    TypeVar,
    TypedDict,
    Union,
    cast,
)


# ============================================================================
# XML Escape Helpers
# 对应 TS 文件：
# - src/pro/main/ipc/handlers/local_agent/tools/types.ts（re-export）
# - shared/xmlEscape.ts（具体实现）
# ============================================================================


def escape_xml_attr(value: Optional[str]) -> str:
    if value is None:
        return ""
    return (
        str(value)
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def unescape_xml_attr(value: str) -> str:
    return (
        str(value)
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&amp;", "&")
    )


def escape_xml_content(value: Optional[str]) -> str:
    if value is None:
        return ""
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def unescape_xml_content(value: str) -> str:
    return str(value).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


# TS 命名风格兼容导出（与 types.ts 的 re-export 名称保持一致）。
escapeXmlAttr = escape_xml_attr
unescapeXmlAttr = unescape_xml_attr
escapeXmlContent = escape_xml_content
unescapeXmlContent = unescape_xml_content


# ============================================================================
# AgentToolConsent / AgentTodo
# 对应 TS 调用链：
# - AgentToolConsent: src/lib/schemas.ts -> AgentToolConsentSchema
# - AgentTodo: src/ipc/types/agent.ts -> AgentTodoSchema
# ============================================================================


AGENT_TOOL_CONSENT_VALUES: Tuple[str, ...] = ("ask", "always", "never")
AgentToolConsent = Literal["ask", "always", "never"]


def parse_agent_tool_consent(value: Any) -> AgentToolConsent:
    if value not in AGENT_TOOL_CONSENT_VALUES:
        raise ValueError(
            f"Invalid AgentToolConsent: {value!r}. "
            f"Expected one of {AGENT_TOOL_CONSENT_VALUES}."
        )
    return cast(AgentToolConsent, value)


AGENT_TODO_STATUS_VALUES: Tuple[str, ...] = ("pending", "in_progress", "completed")
AgentTodoStatus = Literal["pending", "in_progress", "completed"]


class AgentTodo(TypedDict):
    id: str
    content: str
    status: AgentTodoStatus


def parse_agent_todo(value: Any) -> AgentTodo:
    if not isinstance(value, dict):
        raise ValueError("AgentTodo must be an object.")

    todo_id = value.get("id")
    content = value.get("content")
    status = value.get("status")

    if not isinstance(todo_id, str):
        raise ValueError("AgentTodo.id must be a string.")
    if not isinstance(content, str):
        raise ValueError("AgentTodo.content must be a string.")
    if status not in AGENT_TODO_STATUS_VALUES:
        raise ValueError(
            f"AgentTodo.status must be one of {AGENT_TODO_STATUS_VALUES}, got {status!r}."
        )

    return {
        "id": todo_id,
        "content": content,
        "status": cast(AgentTodoStatus, status),
    }


# 对应 TS：export type Todo = AgentTodo;
Todo = AgentTodo


# ============================================================================
# Todo Types
# 对应 TS 文件：src/pro/main/ipc/handlers/local_agent/tools/types.ts
# ============================================================================


FILE_EDIT_TOOL_NAMES: Tuple[str, str, str] = (
    "write_file",
    "edit_file",
    "search_replace",
)

FileEditToolName = Literal["write_file", "edit_file", "search_replace"]


class FileEditCounts(TypedDict):
    write_file: int
    edit_file: int
    search_replace: int


FileEditTracker = Dict[str, FileEditCounts]


# ============================================================================
# Tool Result Types
# 对应 TS 文件：src/pro/main/ipc/handlers/local_agent/tools/types.ts
# ============================================================================


class UserMessageTextPart(TypedDict):
    type: Literal["text"]
    text: str


class UserMessageImageUrlPart(TypedDict):
    type: Literal["image-url"]
    url: str


UserMessageContentPart = Union[UserMessageTextPart, UserMessageImageUrlPart]
ToolResult = str


# ============================================================================
# Agent Context Types
# 对应 TS 文件：src/pro/main/ipc/handlers/local_agent/tools/types.ts
# ============================================================================


class RequireConsentParams(TypedDict):
    toolName: str
    toolDescription: NotRequired[Optional[str]]
    inputPreview: NotRequired[Optional[str]]


class AgentContext(Protocol):
    event: Any
    appId: int
    appPath: str
    chatId: int
    supabaseProjectId: Optional[str]
    supabaseOrganizationSlug: Optional[str]
    messageId: int
    isSharedModulesChanged: bool
    chatSummary: Optional[str]
    todos: List[Todo]
    dyadRequestId: str
    fileEditTracker: FileEditTracker
    isDyadPro: bool

    onXmlStream: Callable[[str], None]
    onXmlComplete: Callable[[str], None]
    requireConsent: Callable[[RequireConsentParams], Awaitable[bool]]
    appendUserMessage: Callable[[List[UserMessageContentPart]], None]
    onUpdateTodos: Callable[[List[Todo]], None]


# ============================================================================
# Partial JSON Parser
# 对应 TS 文件：src/pro/main/ipc/handlers/local_agent/tools/types.ts
# 对应 TS 依赖：jsonrepair
# ============================================================================


def _repair_json_text(json_text: str) -> str:
    # 首选 Python 社区常见的 json_repair 包（如环境存在则使用）
    try:
        from json_repair import repair_json  # type: ignore

        repaired = repair_json(json_text)
        if isinstance(repaired, str):
            return repaired
        return json.dumps(repaired, ensure_ascii=False)
    except Exception:
        pass

    # 兼容可能存在的 jsonrepair 同名包接口
    try:
        import jsonrepair as jsonrepair_module  # type: ignore

        if hasattr(jsonrepair_module, "jsonrepair"):
            repaired = jsonrepair_module.jsonrepair(json_text)
            return str(repaired)
    except Exception:
        pass

    # 若无可用修复器，则返回原文本，交给后续 JSON 解析尝试。
    return json_text


T = TypeVar("T", bound=Dict[str, Any])


def parse_partial_json(json_text: str) -> Dict[str, Any]:
    if not json_text.strip():
        return {}

    try:
        repaired = _repair_json_text(json_text)
        return cast(Dict[str, Any], json.loads(repaired))
    except Exception:
        # 与 TS 一致：jsonrepair/JSON.parse 任一失败时返回空对象
        return {}


# TS 命名风格兼容导出
parsePartialJson = parse_partial_json


# ============================================================================
# Tool Definition Interface
# 对应 TS 文件：src/pro/main/ipc/handlers/local_agent/tools/types.ts
# ============================================================================


ToolArgsT = TypeVar("ToolArgsT")


class ToolDefinition(Protocol, Generic[ToolArgsT]):
    name: str
    description: str
    inputSchema: Any
    defaultConsent: AgentToolConsent
    modifiesState: Optional[bool]

    execute: Callable[[ToolArgsT, AgentContext], Awaitable[ToolResult]]
    isEnabled: Optional[Callable[[AgentContext], bool]]
    getConsentPreview: Optional[Callable[[ToolArgsT], str]]
    buildXml: Optional[Callable[[Dict[str, Any], bool], Optional[str]]]
