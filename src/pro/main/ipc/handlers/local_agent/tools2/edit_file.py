#!/usr/bin/env python3
"""
工具名称：edit_file
功能说明：基于原文件内容、编辑草稿和编辑指令，调用模型生成新的完整文件内容并写回。
使用方法：
    python edit_file.py src/foo.py --content "def fn():\n    return 2" --instructions "更新返回值逻辑。"
    python edit_file.py src/foo.py --content-file sketch.txt --instructions "按照草稿调整实现。"
    python edit_file.py src/foo.py --stdin --instructions "补充错误处理。"
注意事项：
    本工具适用于局部结构化修改，不适用于整文件重写或简单的单次精确替换。
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

CURRENT_DIR = os.path.dirname(__file__)
TOOLS1_DIR = os.path.join(os.path.dirname(CURRENT_DIR), "tools1")
if TOOLS1_DIR not in sys.path:
    sys.path.insert(0, TOOLS1_DIR)

try:
    from .glm_config import GLM_CONFIG, get_model_candidates  # type: ignore
    from .path_safety import PathSafetyError, safe_join, validate_path  # type: ignore
except Exception:
    from glm_config import GLM_CONFIG, get_model_candidates  # type: ignore
    from path_safety import PathSafetyError, safe_join, validate_path  # type: ignore


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


PROJECT_ROOT = os.getcwd()
DEFAULT_MAX_TOKENS = 8000


def _resolve_edit_path(path: str, app_path: str) -> str:
    validate_path(path)
    return safe_join(app_path, path)


def _build_edit_prompt(
    *,
    path: str,
    original_content: str,
    sketch_content: str,
    instructions: str,
) -> str:
    return f"""You are editing an existing project file.

Return ONLY the final full file content.
Do not add markdown fences.
Do not explain your work.
Do not omit unchanged sections in the final answer.

Task rules:
1. Start from the original file content.
2. Apply the user's sketched edit to the correct location.
3. The sketch may use comments like "// ... existing code ..." or similar placeholders to indicate omitted unchanged code.
4. Preserve code outside the intended edit unless the instructions require changes.
5. If the sketch is ambiguous, use the instructions and original file structure to resolve it conservatively.

File path:
{path}

Instructions:
{instructions or "(none provided)"}

Original file content:
<<<ORIGINAL_FILE
{original_content}
ORIGINAL_FILE

Edit sketch to apply:
<<<EDIT_SKETCH
{sketch_content}
EDIT_SKETCH
"""


def _extract_file_content(response_text: str) -> str:
    stripped = response_text.strip()
    fenced_match = re.fullmatch(r"```[^\n]*\n(.*)\n```", stripped, flags=re.DOTALL)
    if fenced_match:
        return fenced_match.group(1)
    return stripped


def _call_glm_edit(
    *,
    path: str,
    original_content: str,
    sketch_content: str,
    instructions: str,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> str:
    prompt = _build_edit_prompt(
        path=path,
        original_content=original_content,
        sketch_content=sketch_content,
        instructions=instructions,
    )
    errors: list[str] = []

    for model_name in get_model_candidates():
        payload = {
            "model": model_name,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a precise code editing assistant. "
                        "Always return only the final full file contents."
                    ),
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            "max_tokens": max_tokens,
            "temperature": 0.1,
        }

        request = urllib.request.Request(
            url=f"{GLM_CONFIG['base_url'].rstrip('/')}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {GLM_CONFIG['api_key']}",
            },
        )

        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            error_body = error.read().decode("utf-8", errors="replace")
            errors.append(f"{model_name}: GLM API error ({error.code}): {error_body}")
            continue
        except urllib.error.URLError as error:
            errors.append(f"{model_name}: GLM network error: {error}")
            continue

        choices = body.get("choices", [])
        if not choices:
            errors.append(f"{model_name}: Unexpected GLM response: {body}")
            continue

        message = choices[0].get("message", {})
        content = message.get("content")
        reasoning = message.get("reasoning") or message.get("reasoning_content")
        candidate = content or reasoning or ""
        candidate = _extract_file_content(candidate)
        if candidate:
            return candidate

        errors.append(f"{model_name}: GLM returned no usable content: {body}")

    raise RuntimeError(" ; ".join(errors) if errors else "GLM request failed")


def edit_file(
    path: str,
    content: str,
    instructions: str = "",
    *,
    app_path: str = PROJECT_ROOT,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> bool:
    """Edit an existing project file using the original-content + sketch workflow."""
    if not content.strip():
        print("Edit failed: content cannot be empty")
        return False

    try:
        full_path = _resolve_edit_path(path, app_path)
        if not os.path.exists(full_path):
            print(f"File does not exist: {path}")
            return False

        with open(full_path, "r", encoding="utf-8") as file_handle:
            original_content = file_handle.read()

        new_content = _call_glm_edit(
            path=path,
            original_content=original_content,
            sketch_content=content,
            instructions=instructions,
            max_tokens=max_tokens,
        )

        if not new_content:
            print("Edit failed: GLM returned empty content")
            return False

        with open(full_path, "w", encoding="utf-8") as file_handle:
            file_handle.write(new_content)

        print(f"Edited file: {path}")
        return True
    except (PathSafetyError, ValueError) as error:
        print(f"Edit failed: {error}")
        return False
    except Exception as error:
        print(f"Edit failed: {error}")
        return False


def _read_sketch_from_args(args: argparse.Namespace) -> str:
    if args.stdin:
        return sys.stdin.read()
    if args.content is not None:
        return args.content
    if args.content_file:
        with open(args.content_file, "r", encoding="utf-8") as file_handle:
            return file_handle.read()
    raise ValueError("Provide one of --content, --content-file, or --stdin")


def main() -> None:
    parser = argparse.ArgumentParser(description="GLM-driven sketched file editor")
    parser.add_argument("path", help="Project-relative file path to edit")
    parser.add_argument("--content", help="Sketched edit content to apply")
    parser.add_argument("--content-file", help="Path to a file containing the edit sketch")
    parser.add_argument("--stdin", action="store_true", help="Read edit sketch from stdin")
    parser.add_argument(
        "--instructions",
        default="",
        help="Optional single-sentence instruction describing the edit",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=DEFAULT_MAX_TOKENS,
        help="Maximum tokens for the GLM completion",
    )
    args = parser.parse_args()

    try:
        content = _read_sketch_from_args(args)
    except Exception as error:
        print(f"Edit failed: {error}")
        sys.exit(1)

    success = edit_file(
        args.path,
        content,
        args.instructions,
        max_tokens=args.max_tokens,
    )
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

