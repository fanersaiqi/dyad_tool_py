from __future__ import annotations

from enum import Enum
from typing import Any, Callable, Dict, Optional, Protocol, TypedDict


# 与 TS 版本保持一致的错误分类枚举。
# 本文件主要用于参数校验时抛出可分类错误（如 Validation）。
class DyadErrorKind(str, Enum):
    Validation = "validation"
    NotFound = "not_found"
    Auth = "auth"
    Precondition = "precondition"
    Conflict = "conflict"
    UserCancelled = "user_cancelled"
    RateLimited = "rate_limited"
    External = "external"
    Internal = "internal"
    Unknown = "unknown"


# 统一错误对象：除了 message，还保留 kind 供上层识别处理。
class DyadError(Exception):
    def __init__(self, message: str, kind: DyadErrorKind) -> None:
        super().__init__(message)
        self.kind = kind


# XML 属性值转义，行为对齐 TS 的 escapeXmlAttr。
# 用于安全拼接 dyad 标签，避免特殊字符破坏 XML 结构。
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


# 当前工具支持的 integration provider 列表。
# 与 add_integration.ts 一致，仅支持 "supabase"。
SUPPORTED_PROVIDERS = ("supabase",)


# 工具入参结构：必须包含 provider 字段。
class AddIntegrationArgs(TypedDict):
    provider: str


# 工具执行上下文中本工具关心的字段。
# isEnabled 逻辑会读取 supabaseProjectId。
class AgentContext(Protocol):
    supabaseProjectId: Optional[str]


# 工具定义结构，字段名与 TS ToolDefinition 对齐。
class ToolDefinition(TypedDict):
    name: str
    description: str
    inputSchema: Dict[str, Any]
    defaultConsent: str
    modifiesState: bool
    isEnabled: Callable[[AgentContext], bool]
    getConsentPreview: Callable[[AddIntegrationArgs], str]
    buildXml: Callable[[Dict[str, Any], bool], Optional[str]]
    execute: Callable[..., str]


# 输入 schema：等价表达 TS 中 zod 的 enum 约束。
add_integration_schema: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "provider": {
            "type": "string",
            "enum": list(SUPPORTED_PROVIDERS),
            "description": "The integration provider to add (e.g., 'supabase')",
        }
    },
    "required": ["provider"],
}


# 运行时参数校验函数：保证 provider 在允许范围内。
def validate_add_integration_args(args: Dict[str, Any]) -> AddIntegrationArgs:
    provider = args.get("provider")
    if not isinstance(provider, str) or provider not in SUPPORTED_PROVIDERS:
        raise DyadError(
            f"`provider` must be one of: {', '.join(SUPPORTED_PROVIDERS)}",
            DyadErrorKind.Validation,
        )
    return {"provider": provider}


# 工具可用性判断：
# TS 逻辑是 `!ctx.supabaseProjectId`，即尚未绑定 Supabase 时才可用。
def _is_enabled(ctx: AgentContext) -> bool:
    return not bool(getattr(ctx, "supabaseProjectId", None))


# 用户授权前展示的操作预览文案。
def _get_consent_preview(args: AddIntegrationArgs) -> str:
    return f"Add {args['provider']} integration"


# 生成 dyad XML 标签。
# provider 缺失时返回 None，表示当前无法生成有效标签。
def _build_xml(args: Dict[str, Any], _is_complete: bool) -> Optional[str]:
    provider = args.get("provider")
    if not provider:
        return None
    return (
        f'<dyad-add-integration provider="{escape_xml_attr(str(provider))}">'
        "</dyad-add-integration>"
    )


# 工具执行函数：
# 与 TS 保持一致，不直接完成集成安装，只返回“已展示引导提示”的文本。
def _execute(
    args: AddIntegrationArgs,
    _ctx: Optional[AgentContext] = None,
) -> str:
    return (
        f"Integration prompt for {args['provider']} displayed. "
        "User can click to set up the integration."
    )


# 工具定义对象，字段值与 add_integration.ts 对齐。
add_integration_tool: ToolDefinition = {
    "name": "add_integration",
    "description": (
        "Add an integration provider to the app (e.g., Supabase for auth, "
        "database, or server-side functions). Once you have called this tool, "
        "stop and do not call any more tools because you need to wait for the "
        "user to set up the integration."
    ),
    "inputSchema": add_integration_schema,
    "defaultConsent": "always",
    "modifiesState": True,
    "isEnabled": _is_enabled,
    "getConsentPreview": _get_consent_preview,
    "buildXml": _build_xml,
    "execute": _execute,
}


# 与 TS 命名风格兼容的别名导出，方便按原名字引用。
addIntegrationSchema = add_integration_schema
addIntegrationTool = add_integration_tool
