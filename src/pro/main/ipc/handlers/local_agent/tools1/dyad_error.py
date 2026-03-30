from __future__ import annotations

from enum import Enum
from typing import Final, FrozenSet


# TS 对应: `export enum DyadErrorKind { ... }`
# Python 中使用 `str + Enum` 组合来保持与 TS 字符串枚举一致的值语义。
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


# TS 对应: `const TELEMETRY_FILTERED_KINDS: ReadonlySet<DyadErrorKind> = new Set([...])`
# Python 中使用 `frozenset` 表达只读集合。
TELEMETRY_FILTERED_KINDS: Final[FrozenSet[DyadErrorKind]] = frozenset(
    {
        DyadErrorKind.Validation,
        DyadErrorKind.NotFound,
        DyadErrorKind.Auth,
        DyadErrorKind.Precondition,
        DyadErrorKind.Conflict,
        DyadErrorKind.UserCancelled,
        DyadErrorKind.RateLimited,
    }
)


# TS 对应: `export function isDyadErrorKindFilteredFromTelemetry(kind): boolean`
def is_dyad_error_kind_filtered_from_telemetry(kind: DyadErrorKind) -> bool:
    return kind in TELEMETRY_FILTERED_KINDS


# TS 对应: `export class DyadError extends Error { ... }`
# 保留 `name = "DyadError"` 和 `kind` 字段，确保行为与 TS 一致。
class DyadError(Exception):
    kind: DyadErrorKind
    name: str

    def __init__(self, message: str, kind: DyadErrorKind) -> None:
        super().__init__(message)
        self.name = "DyadError"
        self.kind = kind


# TS 对应: `export function isDyadError(error: unknown): error is DyadError`
def is_dyad_error(error: object) -> bool:
    return isinstance(error, DyadError)


# TS 命名风格兼容导出（便于按原函数名调用）。
isDyadErrorKindFilteredFromTelemetry = is_dyad_error_kind_filtered_from_telemetry
isDyadError = is_dyad_error

