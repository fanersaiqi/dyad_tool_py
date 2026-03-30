from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional, Protocol, TypedDict, NotRequired


# 与 TS 对齐的错误分类定义。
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


# 与 TS DyadError 对齐：异常对象包含 message + kind。
class DyadError(Exception):
    def __init__(self, message: str, kind: DyadErrorKind) -> None:
        super().__init__(message)
        self.kind = kind


# 对齐 TS 常量：
# process.env.DYAD_ENGINE_URL ?? "https://engine.dyad.sh/v1"
DYAD_ENGINE_URL = os.environ.get("DYAD_ENGINE_URL", "https://engine.dyad.sh/v1")


# 对齐 TS 的设置文件名常量。
SETTINGS_FILE = "user-settings.json"


# 对齐 TS DEFAULT_SETTINGS（仅保留与主配置一致的顶层键）。
DEFAULT_SETTINGS: Dict[str, Any] = {
    "selectedModel": {"name": "auto", "provider": "auto"},
    "providerSettings": {},
    "telemetryConsent": "unset",
    "hasRunBefore": False,
    "experiments": {},
    "enableProLazyEditsMode": True,
    "enableProSmartFilesContextMode": True,
    "selectedChatMode": "build",
    "enableAutoFixProblems": False,
    "enableAutoUpdate": True,
    "releaseChannel": "stable",
    "isRunning": False,
    "lastKnownPerformance": None,
    "enableNativeGit": True,
    "autoExpandPreviewPanel": True,
    "enableContextCompaction": True,
}


# engine_fetch 仅依赖 dyadRequestId。
class AgentContext(Protocol):
    dyadRequestId: str


# 对齐 TS EngineFetchOptions；headers 可额外覆盖默认头。
class EngineFetchOptions(TypedDict):
    method: NotRequired[str]
    body: NotRequired[Any]
    headers: NotRequired[Dict[str, str]]
    timeout: NotRequired[float]


# fetch 响应对象：提供与 TS 常见使用方式一致的字段/方法。
@dataclass
class EngineHttpResponse:
    status: int
    statusText: str
    headers: Dict[str, str]
    _body: bytes

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def text(self) -> str:
        return self._body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text())


# 对齐 TS getUserDataPath 的思路：
# - 在非开发态且存在 Electron userData 路径时优先使用
# - 否则回退到 ./userData（绝对路径）
def get_user_data_path() -> str:
    electron_user_data = os.environ.get("ELECTRON_USER_DATA_PATH")
    if os.environ.get("NODE_ENV") != "development" and electron_user_data:
        return electron_user_data
    return os.path.abspath("./userData")


# 对齐 TS getSettingsFilePath。
def get_settings_file_path() -> str:
    return os.path.join(get_user_data_path(), SETTINGS_FILE)


# 解密 Secret 的 Python 兼容实现：
# - plaintext：直接返回
# - electron-safe-storage：无法在纯 Python 复现 Electron 解密，做 best-effort
def _decrypt_secret(secret: Dict[str, Any]) -> str:
    encryption_type = secret.get("encryptionType")
    value = str(secret.get("value", "")).strip()

    if not encryption_type or encryption_type == "plaintext":
        return value

    if encryption_type == "electron-safe-storage":
        try:
            return base64.b64decode(value).decode("utf-8", errors="replace").strip()
        except Exception:
            return value

    return value


# 仅处理 engine_fetch 关心的 providerSettings.*.apiKey 解密逻辑。
def _decrypt_provider_settings_inplace(settings: Dict[str, Any]) -> None:
    provider_settings = settings.get("providerSettings")
    if not isinstance(provider_settings, dict):
        return

    for provider_name, provider_config in provider_settings.items():
        if not isinstance(provider_config, dict):
            continue
        api_key_secret = provider_config.get("apiKey")
        if isinstance(api_key_secret, dict):
            provider_config["apiKey"] = {
                "value": _decrypt_secret(api_key_secret),
                "encryptionType": api_key_secret.get("encryptionType"),
            }
        provider_settings[provider_name] = provider_config


# 对齐 TS readSettings 的核心行为：
# 1) 文件不存在时写入默认值并返回默认配置
# 2) 文件存在时读取并与默认值做浅合并
# 3) 处理 providerSettings 中 apiKey 的解密
# 4) 任意异常回退默认配置
def read_settings() -> Dict[str, Any]:
    try:
        file_path = get_settings_file_path()
        os.makedirs(os.path.dirname(file_path), exist_ok=True)

        if not os.path.exists(file_path):
            with open(file_path, "w", encoding="utf-8") as file_handle:
                json.dump(DEFAULT_SETTINGS, file_handle, ensure_ascii=False, indent=2)
            return dict(DEFAULT_SETTINGS)

        with open(file_path, "r", encoding="utf-8") as file_handle:
            raw_settings = json.load(file_handle)
        if not isinstance(raw_settings, dict):
            raw_settings = {}

        combined_settings: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        combined_settings.update(raw_settings)
        _decrypt_provider_settings_inplace(combined_settings)
        return combined_settings
    except Exception:
        return dict(DEFAULT_SETTINGS)


# 安全读取多层嵌套配置值（settings.providerSettings?.auto?.apiKey?.value）。
def _deep_get(data: Any, keys: list[str]) -> Any:
    current = data
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
        if current is None:
            return None
    return current


# 将 body 统一为 urllib 可发送的 bytes。
def _to_body_bytes(body: Any) -> Optional[bytes]:
    if body is None:
        return None
    if isinstance(body, bytes):
        return body
    if isinstance(body, bytearray):
        return bytes(body)
    return str(body).encode("utf-8")


# 发起同步 HTTP 请求：
# - 2xx 直接返回响应对象
# - 4xx/5xx 转成响应对象（对齐 fetch 的“不抛异常”语义）
# - 连接级错误抛 RuntimeError
def _request_http(
    url: str,
    method: str,
    headers: Dict[str, str],
    body: Optional[bytes],
    timeout: float,
) -> EngineHttpResponse:
    request = urllib.request.Request(url=url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200))
            status_text = str(getattr(response, "reason", "OK"))
            response_headers = {k: v for k, v in response.headers.items()}
            response_body = response.read()
            return EngineHttpResponse(
                status=status,
                statusText=status_text,
                headers=response_headers,
                _body=response_body,
            )
    except urllib.error.HTTPError as error:
        response_headers = (
            {k: v for k, v in error.headers.items()} if error.headers is not None else {}
        )
        response_body = error.read()
        return EngineHttpResponse(
            status=int(error.code),
            statusText=str(error.reason),
            headers=response_headers,
            _body=response_body,
        )
    except urllib.error.URLError as error:
        raise RuntimeError(f"Engine fetch failed: {error}") from error


# 对齐 TS engineFetch 的同步实现：
# 1) 读取本地设置并获取 auto provider API key
# 2) 缺失时抛 DyadError(Auth)
# 3) 拼装默认头（Content-Type/Authorization/X-Dyad-Request-Id）
# 4) 合并额外头并发起请求
def engine_fetch(
    ctx: AgentContext,
    endpoint: str,
    options: Optional[EngineFetchOptions] = None,
) -> EngineHttpResponse:
    settings = read_settings()
    api_key = _deep_get(settings, ["providerSettings", "auto", "apiKey", "value"])

    if not api_key:
        raise DyadError("Dyad Pro API key is required", DyadErrorKind.Auth)

    resolved_options: EngineFetchOptions = options or {}
    extra_headers = resolved_options.get("headers", {})

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "X-Dyad-Request-Id": ctx.dyadRequestId,
        **extra_headers,
    }

    method = str(resolved_options.get("method", "GET")).upper()
    body = _to_body_bytes(resolved_options.get("body"))
    timeout = float(resolved_options.get("timeout", 30.0))
    url = f"{DYAD_ENGINE_URL}{endpoint}"

    return _request_http(
        url=url,
        method=method,
        headers=headers,
        body=body,
        timeout=timeout,
    )


# TS 命名风格兼容导出。
DYAD_ENGINE_URL_CONST = DYAD_ENGINE_URL
readSettings = read_settings
engineFetch = engine_fetch
