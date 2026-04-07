#!/usr/bin/env python3
"""
工具名称：list_files
功能说明：列出当前项目目录中的文件，可按需递归遍历子目录。
使用方法：
    python list_files.py
    python list_files.py src --recursive
    python list_files.py src --recursive --hidden
注意事项：
    目录参数必须位于当前项目目录内。
"""
import argparse
import os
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


PROJECT_ROOT = os.getcwd()
IGNORED_DIRS = {".git", "node_modules", "dist", "build", ".next", ".venv", "venv"}


def _iter_files(base_dir: str, recursive: bool, include_hidden: bool) -> list[str]:
    results: list[str] = []

    if recursive:
        for root, dirs, files in os.walk(base_dir):
            dirs[:] = [
                directory
                for directory in dirs
                if directory not in IGNORED_DIRS
                and (include_hidden or not directory.startswith("."))
            ]
            for file_name in files:
                if include_hidden or not file_name.startswith("."):
                    results.append(os.path.join(root, file_name))
    else:
        for entry in os.scandir(base_dir):
            if not include_hidden and entry.name.startswith("."):
                continue
            results.append(entry.path)

    return sorted(results)


def list_files(
    directory: str | None = None,
    recursive: bool = False,
    include_hidden: bool = False,
    app_path: str = PROJECT_ROOT,
) -> list[str]:
    try:
        relative_directory = None
        if directory:
            relative_directory = resolve_directory_within_app_path(app_path, directory)

        base_dir = os.path.join(app_path, relative_directory) if relative_directory else app_path
        if not os.path.isdir(base_dir):
            print(f"Directory does not exist: {directory or '.'}")
            return []

        file_paths = _iter_files(base_dir, recursive, include_hidden)
        relative_paths = [os.path.relpath(path, app_path).replace("\\", "/") for path in file_paths]
        return relative_paths
    except (PathSafetyError, ValueError) as error:
        print(f"List failed: {error}")
        return []
    except Exception as error:
        print(f"List failed: {error}")
        return []


def main() -> None:
    parser = argparse.ArgumentParser(description="List files in the current project")
    parser.add_argument("directory", nargs="?", help="Optional project-relative subdirectory")
    parser.add_argument("--recursive", action="store_true", help="List files recursively")
    parser.add_argument("--hidden", action="store_true", help="Include hidden files")
    args = parser.parse_args()

    files = list_files(args.directory, args.recursive, args.hidden)
    if files:
        print(f"{len(files)} item(s)")
        for file_path in files:
            print(f"  {file_path}")
    else:
        print("No files found")


if __name__ == "__main__":
    main()

