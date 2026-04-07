#!/usr/bin/env python3
"""
工具名称：search_replace
功能说明：在指定文件中执行一次唯一命中的精确搜索替换。
使用方法：
    python search_replace.py -f src/foo.txt -o old_text -n new_text
注意事项：
    要求 old_string 在文件中必须且只能命中一次。
"""
import argparse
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

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def search_replace(file_path: str, old_string: str, new_string: str, app_path: str = ".") -> dict:
    try:
        validate_path(file_path)
        target = safe_join(app_path, file_path)
    except (PathSafetyError, ValueError) as error:
        return {"success": False, "message": f"Invalid file path: {error}"}

    if old_string == new_string:
        return {"success": False, "message": "old_string and new_string must be different"}

    if not old_string:
        return {"success": False, "message": "old_string cannot be empty"}

    try:
        with open(target, "r", encoding="utf-8") as file_handle:
            content = file_handle.read()
    except FileNotFoundError:
        return {"success": False, "message": f"File does not exist: {file_path}"}
    except Exception as error:
        return {"success": False, "message": f"Failed to read file: {error}"}

    if old_string not in content:
        return {"success": False, "message": "Failed to apply search-replace: target text not found"}

    count = content.count(old_string)
    if count != 1:
        return {
            "success": False,
            "message": f"Failed to apply search-replace: expected exactly 1 match, found {count}",
        }

    new_content = content.replace(old_string, new_string, 1)

    try:
        with open(target, "w", encoding="utf-8") as file_handle:
            file_handle.write(new_content)
    except Exception as error:
        return {"success": False, "message": f"Failed to write file: {error}"}

    return {"success": True, "message": f"Successfully applied edits to {file_path}"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply a single search-replace edit")
    parser.add_argument("-f", "--file", required=True, help="Project-relative file path")
    parser.add_argument("-o", "--old", required=True, help="Text to replace")
    parser.add_argument("-n", "--new", required=True, help="Replacement text")
    args = parser.parse_args()

    result = search_replace(args.file, args.old, args.new)
    print(result["message"])
    if not result["success"]:
        sys.exit(1)


if __name__ == "__main__":
    main()

