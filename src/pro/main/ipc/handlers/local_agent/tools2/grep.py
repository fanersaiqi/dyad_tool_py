#!/usr/bin/env python3
"""
工具名称：grep
功能说明：在当前项目目录中按文本或正则表达式搜索文件内容。
使用方法：
    python grep.py "pattern"
    python grep.py "pattern" src --include-pattern "*.ts" --limit 50
注意事项：
    支持 include/exclude 模式、大小写选项和结果数量限制。
"""
import argparse
import fnmatch
import os
import re
import sys

CURRENT_DIR = os.path.dirname(__file__)
TOOLS1_DIR = os.path.join(os.path.dirname(CURRENT_DIR), "tools1")
if TOOLS1_DIR not in sys.path:
    sys.path.insert(0, TOOLS1_DIR)

try:
    from .path_safety import PathSafetyError, resolve_directory_within_app_path  # type: ignore
except Exception:
    from path_safety import PathSafetyError, resolve_directory_within_app_path  # type: ignore

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


DEFAULT_LIMIT = 100
MAX_LIMIT = 250
MAX_LINE_LENGTH = 500
IGNORED_DIRS = {".git", "node_modules", "dist", "build", ".next", ".venv", "venv"}


def _truncate_line_text(text: str) -> str:
    return text if len(text) <= MAX_LINE_LENGTH else text[:MAX_LINE_LENGTH] + "..."


def _matches_glob(path: str, pattern: str | None) -> bool:
    if not pattern or pattern == "*":
        return True
    return fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(os.path.basename(path), pattern)


def grep_directory(
    pattern: str,
    directory: str | None = None,
    *,
    case_sensitive: bool = False,
    include_pattern: str | None = None,
    exclude_pattern: str | None = None,
    limit: int = DEFAULT_LIMIT,
    app_path: str = ".",
) -> list[tuple[str, int, str]]:
    try:
        relative_directory = None
        if directory:
            relative_directory = resolve_directory_within_app_path(app_path, directory)
        search_root = os.path.join(app_path, relative_directory) if relative_directory else app_path
    except (PathSafetyError, ValueError) as error:
        raise RuntimeError(f"Invalid directory path: {error}") from error

    flags = 0 if case_sensitive else re.IGNORECASE
    regex = re.compile(pattern, flags)
    capped_limit = max(1, min(limit, MAX_LIMIT))
    results: list[tuple[str, int, str]] = []

    for root, dirs, files in os.walk(search_root):
        dirs[:] = [directory_name for directory_name in dirs if directory_name not in IGNORED_DIRS]
        for filename in files:
            relative_path = os.path.relpath(os.path.join(root, filename), app_path).replace("\\", "/")
            if not _matches_glob(relative_path, include_pattern):
                continue
            if exclude_pattern and _matches_glob(relative_path, exclude_pattern):
                continue

            file_path = os.path.join(root, filename)
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as file_handle:
                    for line_number, line in enumerate(file_handle, 1):
                        if regex.search(line):
                            results.append((relative_path, line_number, _truncate_line_text(line.rstrip("\r\n"))))
                            if len(results) >= capped_limit:
                                return results
            except Exception:
                continue

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Search for a regex pattern in the current project")
    parser.add_argument("query", help="Regex pattern to search for")
    parser.add_argument("directory", nargs="?", help="Optional project-relative directory to search")
    parser.add_argument("--include-pattern", help="Glob for files to include")
    parser.add_argument("--exclude-pattern", help="Glob for files to exclude")
    parser.add_argument("--case-sensitive", action="store_true", help="Use case-sensitive matching")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help=f"Max matches to return (max {MAX_LIMIT})")
    args = parser.parse_args()

    try:
        matches = grep_directory(
            args.query,
            args.directory,
            case_sensitive=args.case_sensitive,
            include_pattern=args.include_pattern,
            exclude_pattern=args.exclude_pattern,
            limit=args.limit,
            app_path=os.getcwd(),
        )
    except Exception as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)

    if not matches:
        print("No matches found.")
        return

    for file_path, line_number, line in matches:
        print(f"{file_path}:{line_number}: {line}")


if __name__ == "__main__":
    main()

