from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Protocol, TypedDict


# 与 TS 版本保持一致的日志域名，便于对照排查。
logger = logging.getLogger("code_search")


# 与 TS `DyadErrorKind` 对齐的错误分类。
# 这里保留完整枚举值，确保上层可按同样语义处理异常。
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


# 自定义异常对象：message + kind，和 TS 结构一致。
class DyadError(Exception):
    def __init__(self, message: str, kind: DyadErrorKind) -> None:
        super().__init__(message)
        self.kind = kind


# XML 属性值转义（与 shared/xmlEscape.ts 的 escapeXmlAttr 行为一致）。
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


# XML 文本内容转义（与 shared/xmlEscape.ts 的 escapeXmlContent 行为一致）。
def escape_xml_content(value: Optional[str]) -> str:
    if value is None:
        return ""
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# 工具输入结构：用户给出语义搜索 query。
class CodeSearchArgs(TypedDict):
    query: str


# 发送给后端搜索接口的文件上下文结构。
class FileContext(TypedDict):
    path: str
    content: str


# 搜索接口响应结构：relevantFiles 为相关文件路径列表。
class CodeSearchResponse(TypedDict):
    relevantFiles: List[str]


# code_search 工具执行时会用到的上下文字段。
class AgentContext(Protocol):
    appPath: str
    isDyadPro: bool
    onXmlStream: Callable[[str], None]
    onXmlComplete: Callable[[str], None]


# engine_fetch 的响应协议，按 TS 使用方式抽象出必要字段/方法。
class EngineResponse(Protocol):
    ok: bool
    status: int
    statusText: str

    def text(self) -> str:
        ...

    def json(self) -> Any:
        ...


# 抽象 extract_codebase 函数签名，便于由宿主注入真实实现。
class ExtractCodebaseFn:
    # 对应 TS 常量：ALLOWED_EXTENSIONS
    ALLOWED_EXTENSIONS = {
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".mts",
        ".cts",
        ".css",
        ".html",
        ".md",
        ".astro",
        ".vue",
        ".svelte",
        ".scss",
        ".sass",
        ".less",
        ".json",
        ".yml",
        ".yaml",
        ".xml",
        ".plist",
        ".entitlements",
        ".kt",
        ".java",
        ".gradle",
        ".swift",
        ".py",
        ".php",
    }
    # 对应 TS 常量：EXCLUDED_DIRS
    EXCLUDED_DIRS = {
        "node_modules",
        ".git",
        "dist",
        "build",
        ".next",
        ".venv",
        "venv",
    }
    # 对应 TS 常量：EXCLUDED_FILES
    EXCLUDED_FILES = {"pnpm-lock.yaml", "package-lock.json"}
    # 对应 TS 常量：ALWAYS_INCLUDE_FILES
    ALWAYS_INCLUDE_FILES = {".gitignore"}
    # 对应 TS 常量：ALWAYS_OMITTED_FILES
    ALWAYS_OMITTED_FILES = {".env", ".env.local"}
    # 对应 TS 常量：OMITTED_FILES
    OMITTED_FILES = {
        ".env",
        ".env.local",
        "src/components/ui",
        "eslint.config",
        "tsconfig.json",
        "tsconfig.app.json",
        "tsconfig.node.json",
        "tsconfig.base.json",
        "components.json",
    }
    # 对应 TS 常量：MAX_FILE_SIZE / MAX_FILE_CACHE_SIZE / OMITTED_FILE_CONTENT
    MAX_FILE_SIZE = 1000 * 1024
    MAX_FILE_CACHE_SIZE = 500
    OMITTED_FILE_CONTENT = "// File contents excluded from context"

    def __init__(self, read_settings_fn: Optional[Callable[[], Dict[str, Any]]] = None) -> None:
        # 对应 TS 引用：readSettings（来自 @/main/settings）
        if read_settings_fn is not None:
            self._read_settings_fn = read_settings_fn
        else:
            self._read_settings_fn = self._default_read_settings

        # 对应 TS 变量：fileContentCache / gitIgnoreCache / gitIgnoreMtimes
        self._file_content_cache: Dict[str, Dict[str, Any]] = {}
        self._git_ignore_cache: Dict[str, bool] = {}
        self._gitignore_mtimes: Dict[str, float] = {}

    # 对应 TS 引用：readSettings（在 utils/codebase.ts 顶部 import）
    def _default_read_settings(self) -> Dict[str, Any]:
        try:
            from .engine_fetch import read_settings  # type: ignore

            value = read_settings()
            return value if isinstance(value, dict) else {}
        except Exception:
            return {}

    # 对应 TS 辅助函数：createFullGlobPath
    def _create_full_glob_path(self, app_path: str, glob_path: str) -> str:
        normalized_app_path = str(app_path).replace("\\", "/")
        return f"{normalized_app_path}/{glob_path}"

    # 对应 TS 函数：shouldReadFileContents
    def _should_read_file_contents(self, file_path: str, normalized_relative_path: str) -> bool:
        import os

        ext = os.path.splitext(file_path)[1].lower()
        file_name = os.path.basename(file_path)

        if any(pattern in normalized_relative_path for pattern in self.OMITTED_FILES):
            return False

        return ext in self.ALLOWED_EXTENSIONS or file_name in self.ALWAYS_INCLUDE_FILES

    # 对应 TS 函数：shouldReadFileContentsForSmartContext
    def _should_read_file_contents_for_smart_context(
        self,
        file_path: str,
        normalized_relative_path: str,
    ) -> bool:
        import os

        ext = os.path.splitext(file_path)[1].lower()
        file_name = os.path.basename(file_path)

        if any(pattern in normalized_relative_path for pattern in self.ALWAYS_OMITTED_FILES):
            return False

        return ext in self.ALLOWED_EXTENSIONS or file_name in self.ALWAYS_INCLUDE_FILES

    # 对应 TS 函数：readFileWithCache
    def _read_file_with_cache(self, file_path: str, virtual_file_system: Any = None) -> Optional[str]:
        import os

        try:
            # 对应 TS：优先从 virtualFileSystem 读取
            if virtual_file_system is not None:
                if hasattr(virtual_file_system, "readFile"):
                    virtual_content = virtual_file_system.readFile(file_path)
                    if virtual_content is not None:
                        return str(virtual_content)
                if hasattr(virtual_file_system, "read_file"):
                    virtual_content = virtual_file_system.read_file(file_path)
                    if virtual_content is not None:
                        return str(virtual_content)

            current_mtime = os.path.getmtime(file_path)
            cached = self._file_content_cache.get(file_path)
            if cached is not None and cached.get("mtime") == current_mtime:
                return str(cached.get("content", ""))

            with open(file_path, "r", encoding="utf-8") as file_handle:
                content = file_handle.read()

            self._file_content_cache[file_path] = {
                "content": content,
                "mtime": current_mtime,
            }

            # 对应 TS：缓存超限时清理最老 25%
            if len(self._file_content_cache) > self.MAX_FILE_CACHE_SIZE:
                entries_to_delete = int(self.MAX_FILE_CACHE_SIZE * 0.25 + 0.999999)
                keys = list(self._file_content_cache.keys())
                for key in keys[:entries_to_delete]:
                    self._file_content_cache.pop(key, None)

            return content
        except Exception as error:
            logger.error("Error reading file: %s %s", file_path, error)
            return None

    # 对应 TS 函数：isGitIgnored（内部调用 gitIsIgnored）
    def _is_git_ignored(self, file_path: str, base_dir: str) -> bool:
        import os
        import subprocess

        try:
            should_clear_cache = False

            root_gitignore = os.path.join(base_dir, ".gitignore")
            if os.path.exists(root_gitignore):
                mtime = os.path.getmtime(root_gitignore)
                last_mtime = self._gitignore_mtimes.get(root_gitignore, 0.0)
                if mtime > last_mtime:
                    self._gitignore_mtimes[root_gitignore] = mtime
                    should_clear_cache = True

            relative_path = os.path.relpath(file_path, base_dir)
            path_parts = relative_path.split(os.sep)
            current_dir = base_dir

            for part in path_parts[:-1]:
                current_dir = os.path.join(current_dir, part)
                gitignore_path = os.path.join(current_dir, ".gitignore")
                if not os.path.exists(gitignore_path):
                    continue
                mtime = os.path.getmtime(gitignore_path)
                last_mtime = self._gitignore_mtimes.get(gitignore_path, 0.0)
                if mtime > last_mtime:
                    self._gitignore_mtimes[gitignore_path] = mtime
                    should_clear_cache = True

            if should_clear_cache:
                self._git_ignore_cache.clear()

            cache_key = f"{base_dir}:{file_path}"
            if cache_key in self._git_ignore_cache:
                return self._git_ignore_cache[cache_key]

            completed = subprocess.run(
                ["git", "-C", base_dir, "check-ignore", relative_path],
                capture_output=True,
                text=True,
                check=False,
            )
            is_ignored = completed.returncode == 0
            self._git_ignore_cache[cache_key] = is_ignored
            return is_ignored
        except Exception as error:
            logger.error("Error checking if path is git ignored: %s %s", file_path, error)
            return False

    # 对应 TS 函数：collectFiles
    def _collect_files(self, dir_path: str, base_dir: str) -> List[str]:
        import os

        files: List[str] = []

        if not os.path.isdir(dir_path):
            return files

        try:
            with os.scandir(dir_path) as entries:
                for entry in entries:
                    full_path = os.path.join(dir_path, entry.name)

                    if entry.is_dir(follow_symlinks=False) and entry.name in self.EXCLUDED_DIRS:
                        continue

                    if self._is_git_ignored(full_path, base_dir):
                        continue

                    if entry.is_dir(follow_symlinks=False):
                        files.extend(self._collect_files(full_path, base_dir))
                        continue

                    if not entry.is_file(follow_symlinks=False):
                        continue

                    if entry.name in self.EXCLUDED_FILES:
                        continue

                    try:
                        if os.path.getsize(full_path) > self.MAX_FILE_SIZE:
                            continue
                    except Exception as error:
                        logger.error("Error checking file size: %s %s", full_path, error)
                        continue

                    files.append(full_path)
        except Exception as error:
            logger.error("Error reading directory %s: %s", dir_path, error)

        return files

    # 对应 TS 函数：formatFile
    def _format_file(
        self,
        file_path: str,
        normalized_relative_path: str,
        virtual_file_system: Any = None,
    ) -> str:
        try:
            if not self._should_read_file_contents(file_path, normalized_relative_path):
                return (
                    f'<dyad-file path="{normalized_relative_path}">\n'
                    f"{self.OMITTED_FILE_CONTENT}\n"
                    "</dyad-file>\n\n"
                )

            content = self._read_file_with_cache(file_path, virtual_file_system)
            if content is None:
                return (
                    f'<dyad-file path="{normalized_relative_path}">\n'
                    "// Error reading file\n"
                    "</dyad-file>\n\n"
                )

            return (
                f'<dyad-file path="{normalized_relative_path}">\n'
                f"{content}\n"
                "</dyad-file>\n\n"
            )
        except Exception as error:
            logger.error("Error reading file: %s %s", file_path, error)
            return (
                f'<dyad-file path="{normalized_relative_path}">\n'
                f"// Error reading file: {error}\n"
                "</dyad-file>\n\n"
            )

    # 对应 TS 函数：sortFilesByModificationTime
    def _sort_files_by_modification_time(self, files: List[str]) -> List[str]:
        import os
        import time

        file_stats: List[Dict[str, Any]] = []
        for file_path in files:
            try:
                mtime = os.path.getmtime(file_path)
            except Exception as error:
                logger.warning("Error getting file stats for %s: %s", file_path, error)
                mtime = time.time()
            file_stats.append({"file": file_path, "mtime": mtime})

        # 对应 TS IS_TEST_BUILD 分支：测试模式按路径字典序稳定排序
        if str(__import__("os").environ.get("NODE_ENV", "")).lower() == "test":
            return [item["file"] for item in sorted(file_stats, key=lambda item: str(item["file"]))]

        return [item["file"] for item in sorted(file_stats, key=lambda item: float(item["mtime"]))]

    # 对应 TS createFullGlobPath + glob(...) 行为
    def _glob_matches(self, app_path: str, glob_path: str) -> List[str]:
        import glob
        import os

        pattern = self._create_full_glob_path(app_path, glob_path)
        matches = glob.glob(pattern, recursive=True)
        normalized: List[str] = []
        for file_path in matches:
            absolute_path = os.path.abspath(file_path)
            if not os.path.isfile(absolute_path):
                continue
            if "node_modules" in absolute_path.replace("\\", "/").split("/"):
                continue
            normalized.append(os.path.normpath(absolute_path))
        return normalized

    # 对应 TS 主函数：extractCodebase
    def __call__(
        self,
        *,
        appPath: str,
        chatContext: Dict[str, List[Any]],
    ) -> Dict[str, Any]:
        import os
        import time

        try:
            settings = self._read_settings_fn()
            if not isinstance(settings, dict):
                settings = {}
        except Exception:
            settings = {}

        is_smart_context_enabled = bool(settings.get("enableDyadPro")) and bool(
            settings.get("enableProSmartFilesContextMode")
        )

        if not os.path.exists(appPath):
            return {
                "formattedOutput": f"# Error: Directory {appPath} does not exist or is not accessible",
                "files": [],
            }

        start_time = time.time()

        # 对应 TS：先 collectFiles，再做 include/exclude/smart include 筛选
        files = self._collect_files(appPath, appPath)

        context_paths = chatContext.get("contextPaths", []) if isinstance(chatContext, dict) else []
        smart_context_auto_includes = (
            chatContext.get("smartContextAutoIncludes", []) if isinstance(chatContext, dict) else []
        )
        exclude_paths = chatContext.get("excludePaths", []) if isinstance(chatContext, dict) else []

        included_files: set[str] = set()
        auto_included_files: set[str] = set()
        excluded_files: set[str] = set()

        # 对应 TS：处理 contextPaths
        for item in context_paths:
            if not isinstance(item, dict):
                continue
            glob_path = item.get("globPath")
            if not isinstance(glob_path, str) or not glob_path:
                continue
            for file_path in self._glob_matches(appPath, glob_path):
                included_files.add(os.path.normpath(file_path))

        # 对应 TS：处理 smartContextAutoIncludes（仅智能上下文开启时）
        if is_smart_context_enabled:
            for item in smart_context_auto_includes:
                if not isinstance(item, dict):
                    continue
                glob_path = item.get("globPath")
                if not isinstance(glob_path, str) or not glob_path:
                    continue
                for file_path in self._glob_matches(appPath, glob_path):
                    normalized_file = os.path.normpath(file_path)
                    auto_included_files.add(normalized_file)
                    included_files.add(normalized_file)

        # 对应 TS：处理 excludePaths
        for item in exclude_paths:
            if not isinstance(item, dict):
                continue
            glob_path = item.get("globPath")
            if not isinstance(glob_path, str) or not glob_path:
                continue
            for file_path in self._glob_matches(appPath, glob_path):
                excluded_files.add(os.path.normpath(file_path))

        # 对应 TS：若 contextPaths 非空则仅保留 included_files
        if isinstance(context_paths, list) and len(context_paths) > 0:
            files = [file_path for file_path in files if os.path.normpath(file_path) in included_files]

        # 对应 TS：excludePaths 优先级高于 include
        if excluded_files:
            files = [file_path for file_path in files if os.path.normpath(file_path) not in excluded_files]

        # 对应 TS：先去重，再按修改时间排序
        deduplicated_files = list(dict.fromkeys(files))
        sorted_files = self._sort_files_by_modification_time(deduplicated_files)

        files_array: List[Dict[str, Any]] = []
        formatted_files: List[str] = []

        # 对应 TS：逐文件 formatFile + filesArray（path/content/force）
        for file_path in sorted_files:
            normalized_relative_path = os.path.relpath(file_path, appPath).replace("\\", "/")

            formatted_content = self._format_file(
                file_path=file_path,
                normalized_relative_path=normalized_relative_path,
                virtual_file_system=None,
            )
            formatted_files.append(formatted_content)

            normalized_file = os.path.normpath(file_path)
            is_forced = normalized_file in auto_included_files and normalized_file not in excluded_files

            if not self._should_read_file_contents_for_smart_context(
                file_path=file_path,
                normalized_relative_path=normalized_relative_path,
            ):
                file_content = self.OMITTED_FILE_CONTENT
            else:
                read_content = self._read_file_with_cache(file_path, virtual_file_system=None)
                file_content = read_content if read_content is not None else "// Error reading file"

            files_array.append(
                {
                    "path": normalized_relative_path,
                    "content": file_content,
                    "force": is_forced,
                }
            )

        formatted_output = "".join(formatted_files)

        logger.info("extractCodebase: time taken %s", int((time.time() - start_time) * 1000))

        # 对应 TS IS_TEST_BUILD 分支：测试模式下按路径排序保证稳定性
        if str(os.environ.get("NODE_ENV", "")).lower() == "test":
            files_array.sort(key=lambda item: str(item.get("path", "")))

        return {
            "formattedOutput": formatted_output,
            "files": files_array,
        }


# 对应 TS 的 `import { engineFetch } from "./engine_fetch"`。
# 这里不再定义 EngineFetchFn 注入签名，改为在 call_code_search 内直接从 engine_fetch.py 引入并调用。


# 工具定义结构，字段名和 TS ToolDefinition 对齐。
class ToolDefinition(TypedDict):
    name: str
    description: str
    inputSchema: Dict[str, Any]
    defaultConsent: str
    isEnabled: Callable[[AgentContext], bool]
    getConsentPreview: Callable[[CodeSearchArgs], str]
    buildXml: Callable[[Dict[str, Any], bool], Optional[str]]
    execute: Callable[[CodeSearchArgs, AgentContext], str]


# code_search 输入 schema（等价于 TS 的 zod 定义）。
code_search_schema: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "query": {
            "type": "string",
            "description": "Search query to find relevant files",
        }
    },
    "required": ["query"],
}


# 文件上下文 schema（用于与 TS 类型契约对齐）。
file_context_schema: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string"},
        "content": {"type": "string"},
    },
    "required": ["path", "content"],
}


# 搜索接口响应 schema（用于与 TS 返回结构对齐）。
code_search_response_schema: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "relevantFiles": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Paths of relevant files",
        }
    },
    "required": ["relevantFiles"],
}


# 参数校验：确保 query 为字符串。
def validate_code_search_args(args: Dict[str, Any]) -> CodeSearchArgs:
    query = args.get("query")
    if not isinstance(query, str):
        raise DyadError("`query` must be a string", DyadErrorKind.Validation)
    return {"query": query}


# 响应校验：确保 relevantFiles 为字符串数组。
def validate_code_search_response(data: Any) -> CodeSearchResponse:
    if not isinstance(data, dict):
        raise DyadError("Code search response must be an object", DyadErrorKind.External)

    relevant_files = data.get("relevantFiles")
    if not isinstance(relevant_files, list) or not all(
        isinstance(item, str) for item in relevant_files
    ):
        raise DyadError(
            "Code search response `relevantFiles` must be an array of strings",
            DyadErrorKind.External,
        )

    return {"relevantFiles": relevant_files}


# 与 TS DESCRIPTION 文案保持一致。
DESCRIPTION = """Search the codebase semantically to find files relevant to a query. Use this tool when you need to discover which files contain code related to a specific concept, feature, or functionality. Returns a list of file paths that are most relevant to the search query.

### When to Use This Tool

- Explore unfamiliar codebases
- Ask "how / where / what" questions to understand behavior
- Find code by meaning rather than exact text

### When NOT to Use

Skip this tool for:
1. Exact text matches (use `grep`)
2. Reading known files (use `read_file`)
3. Simple symbol lookups (use `grep`)
"""


# 运行时依赖容器：仅保留 extract_codebase 的注入能力。
@dataclass
class CodeSearchRuntime:
    extract_codebase_fn: ExtractCodebaseFn


# 全局运行时实例，执行前必须先配置。
_runtime: Optional[CodeSearchRuntime] = None


# 注入运行时依赖。
def configure_code_search_runtime(runtime: CodeSearchRuntime) -> None:
    global _runtime
    _runtime = runtime


# 调用后端 code-search 接口。
# 逻辑与 TS 的 callCodeSearch 一致：先流式输出起始标签，再请求接口并校验响应。
def call_code_search(
    params: Dict[str, Any],
    ctx: AgentContext,
) -> List[str]:
    query = str(params.get("query", ""))
    files_context = params.get("filesContext", [])

    # 先推送起始 XML 到 UI，体现“正在搜索”的流式状态。
    ctx.onXmlStream(f'<dyad-code-search query="{escape_xml_attr(query)}">')

    # 对应 TS：直接调用 `engineFetch(ctx, "/tools/code-search", {...})`。
    # 不再通过 `_runtime.engine_fetch_fn` 注入，改为从同目录 engine_fetch.py 引入真实实现。
    try:
        from .engine_fetch import engine_fetch as imported_engine_fetch  # type: ignore
    except Exception:
        # 兼容脚本直跑/非包模式导入。
        from engine_fetch import engine_fetch as imported_engine_fetch  # type: ignore

    response = imported_engine_fetch(
        ctx,
        "/tools/code-search",
        {
            "method": "POST",
            "body": json.dumps(
                {
                    "query": query,
                    "filesContext": files_context,
                },
                ensure_ascii=False,
            ),
        },
    )

    # 非 2xx 响应直接抛 External 错误，并拼接状态与错误文本。
    if not response.ok:
        error_text = response.text()
        raise DyadError(
            f"Code search failed: {response.status} {response.statusText} - {error_text}",
            DyadErrorKind.External,
        )

    data = validate_code_search_response(response.json())
    return data["relevantFiles"]


# 可用性判断：与 TS 一致，仅 Dyad Pro 可用。
def _is_enabled(ctx: AgentContext) -> bool:
    return bool(getattr(ctx, "isDyadPro", False))


# 授权预览文案：与 TS 完全一致。
def _get_consent_preview(args: CodeSearchArgs) -> str:
    return f'Search for "{args["query"]}"'


# 构建流式 XML：未完成时显示 Searching...，完成态返回 None（由 execute 统一写 complete XML）。
def _build_xml(args: Dict[str, Any], is_complete: bool) -> Optional[str]:
    query = args.get("query")
    if not query:
        return None
    if is_complete:
        return None
    return f'<dyad-code-search query="{escape_xml_attr(str(query))}">Searching...'


# 主执行函数：抽取代码库 -> 调用语义搜索 -> 输出最终 XML 与结果文本。
def _execute(args: CodeSearchArgs, ctx: AgentContext) -> str:
    if _runtime is None:
        raise RuntimeError(
            "Code search runtime is not configured. "
            "Call configure_code_search_runtime(...) first."
        )

    logger.info("Executing code search: %s", args["query"])

    # 与 TS 保持一致：拉取整个项目代码上下文（空 contextPaths / smart includes / excludes）。
    extracted = _runtime.extract_codebase_fn(
        appPath=ctx.appPath,
        chatContext={
            "contextPaths": [],
            "smartContextAutoIncludes": [],
            "excludePaths": [],
        },
    )

    # 仅保留 path + content，映射为接口需要的 filesContext 结构。
    raw_files = extracted.get("files", [])
    files_context: List[FileContext] = []
    for file_item in raw_files:
        if isinstance(file_item, dict):
            files_context.append(
                {
                    "path": str(file_item.get("path", "")),
                    "content": str(file_item.get("content", "")),
                }
            )

    logger.info(
        'Searching %s files for query: "%s"',
        len(files_context),
        args["query"],
    )

    # 调用语义搜索接口。
    relevant_files = call_code_search(
        {
            "query": args["query"],
            "filesContext": files_context,
        },
        ctx,
    )

    # 与 TS 一致的结果格式：
    # - 空结果：No relevant files found.
    # - 非空：每行前缀 " - "
    result_text = (
        "No relevant files found."
        if len(relevant_files) == 0
        else "\n".join(f" - {path}" for path in relevant_files)
    )

    # 最终 XML（写入 UI + DB）与 TS 保持一致，内容使用 XML 文本转义。
    ctx.onXmlComplete(
        f'<dyad-code-search query="{escape_xml_attr(args["query"])}">'
        f"{escape_xml_content(result_text)}</dyad-code-search>"
    )

    logger.info("Code search completed for query: %s", args["query"])

    # 返回文本与 TS 保持一致。
    if len(relevant_files) == 0:
        return "No relevant files found for the given query."

    return f"Found {len(relevant_files)} relevant file(s):\n{result_text}"


# 工具定义对象：名称、描述、schema、可用性、XML 构建与执行逻辑都与 TS 对齐。
code_search_tool: ToolDefinition = {
    "name": "code_search",
    "description": DESCRIPTION,
    "inputSchema": code_search_schema,
    "defaultConsent": "always",
    "isEnabled": _is_enabled,
    "getConsentPreview": _get_consent_preview,
    "buildXml": _build_xml,
    "execute": _execute,
}


# TS 命名风格兼容别名，便于按原符号名引用。
codeSearchSchema = code_search_schema
FileContextSchema = file_context_schema
codeSearchResponseSchema = code_search_response_schema
callCodeSearch = call_code_search
codeSearchTool = code_search_tool
