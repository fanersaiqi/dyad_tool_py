#!/usr/bin/env python3
# 工具名称：code_search_glm
# 用途：使用 GLM 对项目代码进行语义搜索和相关性分析。
# 用法：
#   python code_search_glm.py --query "auth flow" --dir ./src
# 说明：这是基于 GLM 的附加搜索工具，不是原版 TS 的直接一比一替身。
"""
Code Search Tool (GLM 版本) - 使用 GLM API 进行语义搜索

这个版本使用 LLM 来分析代码文件的相关性，而不是依赖 Dyad Pro 的向量搜索。
适用于小到中型项目的代码搜索。

依赖：glm_config.py
"""

import argparse
import json
import sys
import os
import urllib.request
import urllib.error
from typing import List, Dict, Any, Optional
from dataclasses import dataclass

# 添加同级目录到路径
sys.path.insert(0, os.path.dirname(__file__))

from glm_config import GLM_CONFIG


# 支持的代码文件扩展名
ALLOWED_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".html", ".css", ".scss", ".sass", ".less",
    ".json", ".yml", ".yaml", ".xml",
    ".md", ".txt", ".sh", ".bat",
    ".java", ".kt", ".swift", ".go", ".rs", ".c", ".cpp", ".h", ".hpp",
    ".php", ".rb", ".vue", ".svelte", ".astro",
}

# 排除的目录
EXCLUDED_DIRS = {
    "node_modules", ".git", "dist", "build", ".next",
    "__pycache__", ".venv", "venv", "env", ".env",
    "target", "bin", "obj", ".idea", ".vscode",
}

# 最大文件大小（字节）
MAX_FILE_SIZE = 100 * 1024  # 100KB

# 单次请求最大文件数
MAX_FILES_PER_REQUEST = 50

# 最大 token 数
MAX_TOKENS = 2000


@dataclass
class FileInfo:
    path: str
    content: str
    relative_path: str


def collect_files(root_dir: str) -> List[FileInfo]:
    """
    收集目录下的所有代码文件
    
    Args:
        root_dir: 项目根目录
    
    Returns:
        文件信息列表
    """
    files: List[FileInfo] = []
    root_dir = os.path.abspath(root_dir)
    
    for dirpath, dirnames, filenames in os.walk(root_dir):
        # 过滤排除的目录
        dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
        
        for filename in filenames:
            # 检查扩展名
            _, ext = os.path.splitext(filename)
            if ext.lower() not in ALLOWED_EXTENSIONS:
                continue
            
            file_path = os.path.join(dirpath, filename)
            
            # 检查文件大小
            try:
                if os.path.getsize(file_path) > MAX_FILE_SIZE:
                    continue
            except OSError:
                continue
            
            # 读取文件内容
            try:
                with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
            except Exception:
                continue
            
            relative_path = os.path.relpath(file_path, root_dir)
            files.append(FileInfo(
                path=file_path,
                content=content,
                relative_path=relative_path.replace("\\", "/")
            ))
    
    return files


def call_glm_api(prompt: str, max_tokens: int = MAX_TOKENS) -> str:
    """调用 GLM API"""
    url = f"{GLM_CONFIG['base_url']}/chat/completions"
    
    data = {
        "model": GLM_CONFIG["model"],
        "messages": [
            {
                "role": "user",
                "content": prompt
            }
        ],
        "max_tokens": max_tokens,
        "temperature": 0.3,  # 降低温度，提高一致性
    }
    
    req = urllib.request.Request(
        url=url,
        data=json.dumps(data).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {GLM_CONFIG['api_key']}"
        }
    )
    
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))
            
            choices = result.get("choices", [])
            if choices:
                message = choices[0].get("message", {})
                content = message.get("content")
                if not content:
                    reasoning = message.get("reasoning", "")
                    if reasoning:
                        return reasoning
                return content or ""
            
            return ""
            
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"API 错误 ({e.code}): {error_body}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"网络错误: {e}")


def search_files_with_glm(query: str, files: List[FileInfo]) -> List[str]:
    """
    使用 GLM 分析文件相关性
    
    Args:
        query: 搜索查询
        files: 文件列表
    
    Returns:
        相关文件路径列表
    """
    # 限制文件数量
    files_to_analyze = files[:MAX_FILES_PER_REQUEST]
    
    # 构建文件摘要
    file_summaries = []
    for f in files_to_analyze:
        # 截断内容，避免过长
        content_preview = f.content[:500] if len(f.content) > 500 else f.content
        content_preview = content_preview.replace("\n", " ")[:200]
        file_summaries.append(f"- {f.relative_path}: {content_preview}...")
    
    files_text = "\n".join(file_summaries)
    
    prompt = f"""你是一个代码搜索助手。用户想要搜索与以下内容相关的代码文件：

查询: {query}

以下是项目中的文件列表（路径: 内容预览）：

{files_text}

请分析哪些文件与查询最相关。返回最相关的 5-10 个文件路径，每行一个路径。
只返回文件路径，不要有其他说明。如果没有相关文件，返回 "无相关文件"。

文件路径："""

    response = call_glm_api(prompt, max_tokens=500)
    
    # 解析响应
    relevant_files = []
    for line in response.strip().split("\n"):
        line = line.strip()
        # 移除可能的序号前缀
        if line and (line[0].isdigit() or line[0] in "-•"):
            line = line.lstrip("0123456789-•. ")
        
        if line and line != "无相关文件":
            # 检查是否是有效路径
            for f in files_to_analyze:
                if f.relative_path == line or line in f.relative_path:
                    relevant_files.append(f.relative_path)
                    break
    
    return relevant_files


def code_search(query: str, project_dir: str) -> List[str]:
    """
    执行代码搜索
    
    Args:
        query: 搜索查询
        project_dir: 项目目录
    
    Returns:
        相关文件路径列表
    """
    print(f"正在收集项目文件: {project_dir}")
    files = collect_files(project_dir)
    print(f"找到 {len(files)} 个代码文件")
    
    print(f"正在搜索: {query}")
    relevant_files = search_files_with_glm(query, files)
    
    return relevant_files


def main():
    parser = argparse.ArgumentParser(
        description="代码搜索工具 (GLM 版本) - 使用 LLM 进行语义搜索",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python code_search_glm.py --query "用户认证" --dir ./myproject
  python code_search_glm.py -q "async function" -d ./src
  python code_search_glm.py -q "database connection" -d . -o results.txt

说明:
  此工具使用 GLM API 进行语义代码搜索，适合中小型项目。
  对于大型项目，建议使用专门的向量搜索工具。
        """
    )
    parser.add_argument(
        "--query", "-q",
        required=True,
        help="搜索查询字符串"
    )
    parser.add_argument(
        "--dir", "-d",
        default=".",
        help="项目目录（默认当前目录）"
    )
    parser.add_argument(
        "--output", "-o",
        help="输出文件路径（可选）"
    )
    
    args = parser.parse_args()
    
    # 解析目录路径
    project_dir = os.path.abspath(args.dir)
    if not os.path.isdir(project_dir):
        print(f"错误: 目录不存在: {project_dir}", file=sys.stderr)
        sys.exit(1)
    
    try:
        relevant_files = code_search(args.query, project_dir)
        
        if not relevant_files:
            result_text = "未找到相关文件。"
        else:
            result_text = f"找到 {len(relevant_files)} 个相关文件:\n"
            result_text += "\n".join(f" - {path}" for path in relevant_files)
        
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(result_text)
            print(f"\n结果已保存到: {args.output}")
        else:
            print("\n" + "=" * 50)
            print(result_text)
            
    except Exception as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
