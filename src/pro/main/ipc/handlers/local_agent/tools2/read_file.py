#!/usr/bin/env python3
"""
工具名称：read_file
功能说明：读取当前项目中的文件内容，并支持按行范围读取。
使用方法：
    python read_file.py src/foo.txt
    python read_file.py src/foo.txt 10 40
注意事项：
    仅允许读取当前项目目录内的相对路径。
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


def _resolve_read_path(path: str, app_path: str) -> str:
    validate_path(path)
    return safe_join(app_path, path)


def read_file(
    path: str,
    start_line_one_indexed: int | None = None,
    end_line_one_indexed_inclusive: int | None = None,
    app_path: str = PROJECT_ROOT,
) -> str:
    if (
        start_line_one_indexed is not None
        and end_line_one_indexed_inclusive is not None
        and start_line_one_indexed > end_line_one_indexed_inclusive
    ):
        return "Error reading file: start_line_one_indexed must be <= end_line_one_indexed_inclusive"

    if start_line_one_indexed is not None and start_line_one_indexed < 1:
        return "Error reading file: start_line_one_indexed must be >= 1"

    if end_line_one_indexed_inclusive is not None and end_line_one_indexed_inclusive < 1:
        return "Error reading file: end_line_one_indexed_inclusive must be >= 1"

    try:
        full_path = _resolve_read_path(path, app_path)
        if not os.path.exists(full_path):
            return f"File does not exist: {path}"

        with open(full_path, "r", encoding="utf-8") as file_handle:
            content = file_handle.read()

        if start_line_one_indexed is None and end_line_one_indexed_inclusive is None:
            return content

        has_trailing_newline = content.endswith("\n")
        lines = (content[:-1] if has_trailing_newline else content).split("\n")
        start_idx = max(0, (start_line_one_indexed or 1) - 1)
        end_idx = min(len(lines), end_line_one_indexed_inclusive or len(lines))
        result = "\n".join(lines[start_idx:end_idx])
        if end_idx >= len(lines) and has_trailing_newline:
            return result + "\n"
        return result
    except (PathSafetyError, ValueError) as error:
        return f"Error reading file: {error}"
    except Exception as error:
        return f"Error reading file: {error}"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python read_file.py <path> [start_line] [end_line]")
        print("Example: python read_file.py src/test.txt")
        print("         python read_file.py src/test.txt 100 200")
        sys.exit(1)

    path = sys.argv[1]
    start = int(sys.argv[2]) if len(sys.argv) > 2 else None
    end = int(sys.argv[3]) if len(sys.argv) > 3 else None

    print(read_file(path, start, end))

