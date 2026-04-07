#!/usr/bin/env python3
"""
工具名称：rename_file
功能说明：在当前项目目录中重命名文件，或将文件移动到项目内的其他位置。
使用方法：
    python rename_file.py src/old.txt src/new.txt
注意事项：
    源路径和目标路径都必须位于当前项目目录内。
"""
import os
import shutil
import sys

CURRENT_DIR = os.path.dirname(__file__)
TOOLS1_DIR = os.path.join(os.path.dirname(CURRENT_DIR), "tools1")
if TOOLS1_DIR not in sys.path:
    sys.path.insert(0, TOOLS1_DIR)

try:
    from .path_safety import PathSafetyError, safe_join, validate_path  # type: ignore
except Exception:
    from path_safety import PathSafetyError, safe_join, validate_path  # type: ignore


PROJECT_ROOT = os.getcwd()


def _resolve_path(path: str, app_path: str) -> str:
    validate_path(path)
    return safe_join(app_path, path)


def rename_file(from_path: str, to_path: str, app_path: str = PROJECT_ROOT) -> bool:
    """Rename or move a file within the provided project root."""
    try:
        from_full_path = _resolve_path(from_path, app_path)
        to_full_path = _resolve_path(to_path, app_path)
    except (PathSafetyError, ValueError) as error:
        print(f"Rename failed: {error}")
        return False

    if os.path.normcase(from_full_path) == os.path.normcase(to_full_path):
        print("Rename failed: source and destination paths are identical")
        return False

    try:
        if not os.path.exists(from_full_path):
            print(f"Source file not found: {from_path}")
            return False

        to_dir = os.path.dirname(to_full_path)
        if to_dir:
            os.makedirs(to_dir, exist_ok=True)

        shutil.move(from_full_path, to_full_path)
        print(f"Renamed: {from_path} -> {to_path}")
        return True
    except Exception as error:
        print(f"Rename failed: {error}")
        return False


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python rename_file.py <from_path> <to_path>")
        print("Example: python rename_file.py src/old.txt src/new.txt")
        sys.exit(1)

    from_path = sys.argv[1]
    to_path = sys.argv[2]
    success = rename_file(from_path, to_path)
    sys.exit(0 if success else 1)

