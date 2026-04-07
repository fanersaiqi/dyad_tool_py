#!/usr/bin/env python3
"""
工具名称：glob
用途：按文件路径或文件名模式在当前项目中查找文件。
用法：
    python glob.py "*.py"
    python glob.py "src/*.ts" src
说明：这是附加辅助工具，不对应原版 TS 顶层工具。
"""

import argparse
import fnmatch
import os
import sys

try:
    from .path_safety import PathSafetyError, resolve_directory_within_app_path  # type: ignore
except Exception:
    from path_safety import PathSafetyError, resolve_directory_within_app_path  # type: ignore

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


IGNORED_DIRS = {".git", "node_modules", "dist", "build", ".next", ".venv", "venv"}


def glob_search(pattern: str, path: str | None = None, app_path: str = ".") -> list[str]:
    try:
        relative_directory = None
        if path:
            relative_directory = resolve_directory_within_app_path(app_path, path)
        search_root = os.path.join(app_path, relative_directory) if relative_directory else app_path
    except (PathSafetyError, ValueError) as error:
        print(f"Glob failed: {error}")
        return []

    matches: list[str] = []
    for root, dirs, files in os.walk(search_root):
        dirs[:] = [directory_name for directory_name in dirs if directory_name not in IGNORED_DIRS]
        for filename in files:
            absolute_path = os.path.join(root, filename)
            relative_path = os.path.relpath(absolute_path, app_path).replace("\\", "/")
            if fnmatch.fnmatch(filename, pattern) or fnmatch.fnmatch(relative_path, pattern):
                matches.append(relative_path)
    return sorted(matches)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Find files by glob pattern in the current project")
    parser.add_argument("pattern", help="Glob pattern to match")
    parser.add_argument("path", nargs="?", help="Optional project-relative directory")
    args = parser.parse_args()

    results = glob_search(args.pattern, args.path, os.getcwd())
    if results:
        print(f"Found {len(results)} matches for '{args.pattern}':\n")
        for match in results:
            print(f"  {match}")
    else:
        print(f"No matches found for '{args.pattern}'")
