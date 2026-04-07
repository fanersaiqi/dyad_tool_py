#!/usr/bin/env python3
"""
工具名称：write_file
功能说明：在当前项目目录中创建文件，或完整覆盖已有文件内容。
使用方法：
    python write_file.py src/foo.txt "hello world"
    echo "content" | python write_file.py src/foo.txt --stdin
注意事项：
    仅允许写入当前项目目录内的相对路径。
"""
import os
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


def _resolve_write_path(path: str, app_path: str) -> str:
    validate_path(path)
    return safe_join(app_path, path)


def write_file(path: str, content: str, app_path: str = PROJECT_ROOT) -> bool:
    """Write file content within the provided project root."""
    try:
        full_path = _resolve_write_path(path, app_path)
        dir_path = os.path.dirname(full_path)
        if dir_path:
            os.makedirs(dir_path, exist_ok=True)

        with open(full_path, "w", encoding="utf-8") as file_handle:
            file_handle.write(content)

        print(f"Wrote file: {path} ({len(content)} chars)")
        return True
    except (PathSafetyError, ValueError) as error:
        print(f"Write failed: {error}")
        return False
    except Exception as error:
        print(f"Write failed: {error}")
        return False


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python write_file.py <path> [content]")
        print("      python write_file.py <path> --stdin")
        print("Example: python write_file.py src/test.txt 'Hello World'")
        print("      echo 'content' | python write_file.py src/test.txt --stdin")
        sys.exit(1)

    path = sys.argv[1]

    if len(sys.argv) > 2 and sys.argv[2] == "--stdin":
        content = sys.stdin.read()
    elif len(sys.argv) > 2:
        content = sys.argv[2]
    else:
        print("Error: provide content or use --stdin")
        sys.exit(1)

    success = write_file(path, content)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

