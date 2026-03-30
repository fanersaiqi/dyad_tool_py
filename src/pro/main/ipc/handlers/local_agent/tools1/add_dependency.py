from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Protocol, TypedDict


# 与 TypeScript 版本保持一致的错误类型枚举。
# 这些字符串值会被上层用于分类处理（例如 NotFound、Validation）。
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


# 自定义异常：除了错误消息，还携带 kind，便于调用方精确判断错误类别。
class DyadError(Exception):
    def __init__(self, message: str, kind: DyadErrorKind) -> None:
        super().__init__(message)
        self.kind = kind


# XML 属性值转义函数。
# 对齐 TS 中的 escapeXmlAttr：处理 &, ", <, >，避免拼接 XML 时破坏结构。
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


# 工具入参结构：必须包含 packages（字符串数组）。
class AddDependencyArgs(TypedDict):
    packages: List[str]


# 这里仅保留当前工具真正需要访问的 message 字段。
class Message(TypedDict):
    id: int
    content: str


# 执行工具时需要的上下文（与 TS 字段名保持一致）。
class AgentContext(Protocol):
    messageId: Optional[int]
    appPath: str


# 消息仓库抽象接口：屏蔽具体 ORM/数据库实现差异。
class MessageRepository(Protocol):
    def find_first_by_id(self, message_id: int) -> Optional[Message]:
        ...

    def update_content_by_id(self, message_id: int, content: str) -> None:
        ...


# 工具定义结构，字段名与 TS 的 ToolDefinition 对齐，便于一致性迁移。
class ToolDefinition(TypedDict):
    name: str
    description: str
    inputSchema: Dict[str, Any]
    defaultConsent: str
    modifiesState: bool
    getConsentPreview: Callable[[AddDependencyArgs], str]
    buildXml: Callable[[Dict[str, Any], bool], Optional[str]]
    execute: Callable[[AddDependencyArgs, AgentContext], str]


# 输入 schema（等价表达 TS 的 zod schema）：
# packages 必填，且每个元素都必须是字符串。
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


# 运行时参数校验函数（等价于 zod 的约束效果）。
# 校验失败时抛出 Validation 类型错误，保持错误语义一致。
def validate_add_dependency_args(args: Dict[str, Any]) -> AddDependencyArgs:
    packages = args.get("packages")
    if not isinstance(packages, list) or not all(
        isinstance(package, str) for package in packages
    ):
        raise DyadError(
            "`packages` must be an array of strings",
            DyadErrorKind.Validation,
        )
    return {"packages": packages}


# 生成权限确认提示文案：例如 "Install react, axios"。
def _get_consent_preview(args: AddDependencyArgs) -> str:
    return f"Install {', '.join(args['packages'])}"


# 构建 dyad XML 标签。
# 参数不足时返回 None，表示当前还不能生成有效标签。
# _is_complete 仅用于兼容 TS 签名，本函数里不依赖它。
def _build_xml(args: Dict[str, Any], _is_complete: bool) -> Optional[str]:
    packages = args.get("packages")
    if not isinstance(packages, list) or len(packages) == 0:
        return None

    package_str = " ".join(str(package) for package in packages)
    return (
        f'<dyad-add-dependency packages="{escape_xml_attr(package_str)}">'
        "</dyad-add-dependency>"
    )


def execute_add_dependency(
    *,
    packages: List[str],
    message: Message,
    appPath: str,
    message_repository: MessageRepository,
) -> None:
    # 将包名数组拼成命令参数字符串，格式与 TS 完全一致。
    package_str = " ".join(packages)

    # 安装策略与 TS 保持一致：
    # 先尝试 pnpm add，失败后回退到 npm install --legacy-peer-deps。
    command = (
        f"(pnpm add {package_str}) || "
        f"(npm install --legacy-peer-deps {package_str})"
    )

    # 在目标项目目录执行命令，并捕获 stdout/stderr。
    process = subprocess.run(
        command,
        cwd=appPath,
        shell=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    # 容错解码，避免非 UTF-8 输出导致异常。
    stdout = process.stdout
    stderr = process.stderr

    # 任一安装链路最终失败时抛出异常（与 TS exec Promise reject 语义一致）。
    if process.returncode != 0:
        raise RuntimeError(stderr or stdout or "Dependency installation failed")

    # 按 TS 逻辑拼接安装日志：stdout + 可选 stderr。
    install_results = stdout + (f"\n{stderr}" if stderr else "")

    # 用正则定位对应 packages 的 dyad 标签，把标签体替换为安装输出。
    package_attr = " ".join(packages)
    pattern = re.compile(
        r'<dyad-add-dependency packages="'
        + re.escape(package_attr)
        + r'">[^<]*</dyad-add-dependency>'
    )
    updated_content = pattern.sub(
        f'<dyad-add-dependency packages="{package_attr}">'
        f"{install_results}</dyad-add-dependency>",
        message["content"],
    )

    # 将替换后的消息内容写回数据库。
    message_repository.update_content_by_id(message["id"], updated_content)


# 运行时依赖容器：
# - message_repository：消息读写实现
# - execute_add_dependency_fn：依赖安装实现（默认使用本文件函数，可注入 mock）
@dataclass
class AddDependencyRuntime:
    message_repository: MessageRepository
    execute_add_dependency_fn: Callable[..., None] = execute_add_dependency


# 全局运行时对象，执行前需要先配置。
_runtime: Optional[AddDependencyRuntime] = None


# 注入运行时依赖（通常由宿主系统在启动阶段调用）。
def configure_add_dependency_runtime(runtime: AddDependencyRuntime) -> None:
    global _runtime
    _runtime = runtime


# 工具真正的执行入口：
# 1) 检查 runtime 是否已配置
# 2) 根据 ctx.messageId 查找消息
# 3) 未找到则抛 NotFound
# 4) 调用安装流程
# 5) 返回成功文案
def _execute(args: AddDependencyArgs, ctx: AgentContext) -> str:
    if _runtime is None:
        raise RuntimeError(
            "Add dependency runtime is not configured. "
            "Call configure_add_dependency_runtime(...) first."
        )

    # 与 TS 逻辑对齐：messageId 存在才查库，否则 message 视为 None。
    message = (
        _runtime.message_repository.find_first_by_id(ctx.messageId)
        if getattr(ctx, "messageId", None) is not None
        else None
    )
    if not message:
        raise DyadError(
            "Message not found for adding dependencies",
            DyadErrorKind.NotFound,
        )

    _runtime.execute_add_dependency_fn(
        packages=args["packages"],
        message=message,
        appPath=ctx.appPath,
        message_repository=_runtime.message_repository,
    )

    # 成功返回格式与 TS 完全一致。
    return f"Successfully installed {', '.join(args['packages'])}"


# 工具定义对象：字段名、默认行为与 TS 的 addDependencyTool 对齐。
add_dependency_tool: ToolDefinition = {
    "name": "add_dependency",
    "description": "Install npm packages",
    "inputSchema": add_dependency_schema,
    "defaultConsent": "ask",
    "modifiesState": True,
    "getConsentPreview": _get_consent_preview,
    "buildXml": _build_xml,
    "execute": _execute,
}

# 与 TS 导出名兼容的别名，便于外部按原名称引用。
addDependencySchema = add_dependency_schema
executeAddDependency = execute_add_dependency
addDependencyTool = add_dependency_tool
