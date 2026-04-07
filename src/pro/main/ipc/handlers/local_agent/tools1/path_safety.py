#!/usr/bin/env python3
# 工具名称：path_safety
# 用途：提供项目目录边界校验、防止路径遍历和目录逃逸的公共函数。
# 用法：
#   该文件通常不直接运行，供 delete_file、write_file、rename_file 等工具导入使用。
# 说明：这是当前 Python 迁移工具的核心安全模块。
"""
路径安全工具

移植自 tools/path_safety.ts
核心功能：验证目录路径是否在项目目录内，防止路径遍历攻击
"""

import os
import re
import sys
from typing import Tuple


class PathSafetyError(Exception):
    """路径安全错误"""
    pass


def resolve_directory_within_app_path(app_path: str, directory: str) -> str:
    """
    解析并验证 directory 保持在 app_path 内
    
    为什么不用 startswith？
    - 在 Windows 上，path.resolve 会规范化为反斜杠，而存储的 app_path
      值可能包含正斜杠。字符串 startswith 检查可能会错误地拒绝有效的子目录。
    
    此函数使用 path.relative 代替，并将 Windows 路径视为不区分大小写。
    
    Args:
        app_path: 项目根目录路径
        directory: 要验证的目录路径
    
    Returns:
        相对于 app_path 的路径
    
    Raises:
        PathSafetyError: 如果路径包含 ".." 或逃逸项目目录
    """
    # 禁止任何 ".." 路径段（即使解析后的路径仍在根目录内）
    # 这使得路径遍历尝试变得明确，避免 "a/../b" 风格的输入
    if re.search(r'(^|[\\/])\.\.([\\/]|$)', directory):
        raise PathSafetyError(
            f'Invalid directory path: "{directory}" contains ".." path traversal segment'
        )
    
    # 有时我们会持久化带有正斜杠的 Windows 路径（例如 "C:/..."）
    # 所以检测 win32 风格的根路径并使用 win32 语义进行安全检查
    looks_like_win32_path = (
        re.match(r'^[a-zA-Z]:[\\/]', app_path) or
        app_path.startswith("\\\\") or
        "\\" in app_path
    )
    
    # 确定是否不区分大小写
    case_insensitive = looks_like_win32_path
    
    # 解析路径
    resolved_app_path = os.path.normpath(os.path.abspath(app_path))
    resolved_path = os.path.normpath(os.path.abspath(os.path.join(resolved_app_path, directory)))
    
    # 用于比较的路径
    app_for_check = resolved_app_path.lower() if case_insensitive else resolved_app_path
    target_for_check = resolved_path.lower() if case_insensitive else resolved_path
    
    # 计算相对路径
    try:
        rel_for_check = os.path.relpath(target_for_check, app_for_check)
    except ValueError:
        # 在不同驱动器上（Windows）
        raise PathSafetyError(
            f'Invalid directory path: "{directory}" escapes the project directory'
        )
    
    # 检查是否在根目录内
    is_within_root = (
        rel_for_check == "" or
        (not rel_for_check.startswith("..") and
         rel_for_check != ".." and
         not os.path.isabs(rel_for_check))
    )
    
    if not is_within_root:
        raise PathSafetyError(
            f'Invalid directory path: "{directory}" escapes the project directory'
        )
    
    return os.path.relpath(resolved_path, resolved_app_path)


def safe_join(base_path: str, *paths: str) -> str:
    """
    安全地连接路径并验证结果在 base_path 内
    
    Args:
        base_path: 基础路径（项目根目录）
        *paths: 要连接的路径段
    
    Returns:
        连接后的绝对路径
    
    Raises:
        PathSafetyError: 如果结果路径逃逸 base_path
    """
    # 连接所有路径段
    joined = os.path.join(base_path, *paths)
    
    # 解析为绝对路径
    resolved = os.path.normpath(os.path.abspath(joined))
    resolved_base = os.path.normpath(os.path.abspath(base_path))
    
    # 检查是否在 base_path 内
    # 使用 os.path.commonpath 检查
    try:
        common = os.path.commonpath([resolved_base, resolved])
        if common != resolved_base:
            raise PathSafetyError(
                f'Path "{joined}" escapes the base directory "{base_path}"'
            )
    except ValueError:
        # 在不同驱动器上（Windows）
        raise PathSafetyError(
            f'Path "{joined}" escapes the base directory "{base_path}"'
        )
    
    return resolved


def is_path_within_directory(path: str, directory: str) -> bool:
    """
    检查路径是否在目录内
    
    Args:
        path: 要检查的路径
        directory: 目录路径
    
    Returns:
        如果路径在目录内则返回 True
    """
    try:
        resolved_path = os.path.normpath(os.path.abspath(path))
        resolved_dir = os.path.normpath(os.path.abspath(directory))
        
        common = os.path.commonpath([resolved_dir, resolved_path])
        return common == resolved_dir
    except (ValueError, TypeError):
        return False


def validate_path(path: str, allow_traversal: bool = False) -> str:
    """
    验证路径是否安全
    
    Args:
        path: 要验证的路径
        allow_traversal: 是否允许 ".." 路径遍历
    
    Returns:
        规范化后的路径
    
    Raises:
        PathSafetyError: 如果路径不安全
    """
    if not path or not path.strip():
        raise PathSafetyError("Path cannot be empty")
    
    # 检查路径遍历
    if not allow_traversal and ".." in path:
        raise PathSafetyError(
            f'Path "{path}" contains ".." path traversal segment'
        )
    
    # 规范化路径
    normalized = os.path.normpath(path)
    
    return normalized


# 命令行测试
if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="路径安全工具")
    parser.add_argument("--test", action="store_true", help="运行测试")
    parser.add_argument("--base", help="基础路径")
    parser.add_argument("--path", help="要验证的路径")
    
    args = parser.parse_args()
    
    if args.test:
        print("运行路径安全测试...\n")
        
        # 测试 1: 正常路径
        print("测试 1: 正常路径")
        try:
            result = resolve_directory_within_app_path("/home/user/project", "src/components")
            print(f"  结果: {result}")
        except PathSafetyError as e:
            print(f"  错误: {e}")
        
        # 测试 2: 路径遍历攻击
        print("\n测试 2: 路径遍历攻击")
        try:
            result = resolve_directory_within_app_path("/home/user/project", "../etc/passwd")
            print(f"  结果: {result}")
        except PathSafetyError as e:
            print(f"  错误: {e}")
        
        # 测试 3: Windows 路径
        print("\n测试 3: Windows 路径")
        try:
            result = resolve_directory_within_app_path("C:\\Users\\user\\project", "src\\components")
            print(f"  结果: {result}")
        except PathSafetyError as e:
            print(f"  错误: {e}")
        
        # 测试 4: safe_join
        print("\n测试 4: safe_join")
        try:
            result = safe_join("/home/user/project", "src", "components", "Button.tsx")
            print(f"  结果: {result}")
        except PathSafetyError as e:
            print(f"  错误: {e}")
        
        # 测试 5: safe_join 阻止遍历
        print("\n测试 5: safe_join 阻止遍历")
        try:
            result = safe_join("/home/user/project", "..", "etc", "passwd")
            print(f"  结果: {result}")
        except PathSafetyError as e:
            print(f"  错误: {e}")
        
        print("\n所有测试完成!")
        
    elif args.base and args.path:
        try:
            result = resolve_directory_within_app_path(args.base, args.path)
            print(f"验证通过，相对路径: {result}")
        except PathSafetyError as e:
            print(f"验证失败: {e}")
            sys.exit(1)
    else:
        parser.print_help()
