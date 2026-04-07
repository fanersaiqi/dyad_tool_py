#!/usr/bin/env python3
"""
工具名称：delete_file
功能说明：删除当前项目目录中的文件或目录，并对路径进行安全校验。
使用方法：
    python delete_file.py src/foo.txt
    python delete_file.py src/temp_dir
注意事项：
    仅允许操作当前项目目录内的相对路径，并拒绝删除项目根目录。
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


def _resolve_delete_path(path: str, app_path: str) -> str:
    normalized_input = path.replace("\\", "/").strip()
    if normalized_input in {"", ".", "./"}:
        raise ValueError(f'Refusing to delete project root for path: "{path}"')

    validate_path(path)
    full_path = safe_join(app_path, path)
    if os.path.normcase(full_path) == os.path.normcase(os.path.abspath(app_path)):
        raise ValueError(f'Refusing to delete project root for path: "{path}"')
    return full_path


def delete_file(path: str, app_path: str = PROJECT_ROOT) -> bool:
    """Delete a file or directory within the provided project root."""
    try:
        full_path = _resolve_delete_path(path, app_path)
    except (PathSafetyError, ValueError) as error:
        print(f"Delete failed: {error}")
        return False

    if not os.path.exists(full_path):
        print(f"Path does not exist: {path}")
        return False

    try:
        if os.path.isdir(full_path):
            shutil.rmtree(full_path)
            print(f"Deleted directory: {path}")
        else:
            os.remove(full_path)
            print(f"Deleted file: {path}")
        return True
    except Exception as error:
        print(f"Delete failed: {error}")
        return False


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python delete_file.py <path>")
        print("Example: python delete_file.py src/test.txt")
        sys.exit(1)

    path = sys.argv[1]
    success = delete_file(path)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

