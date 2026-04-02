from __future__ import annotations

import csv
import re
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple, TypedDict


# 对应 TS 文件：src/ipc/processors/executeAddDependency.ts
# 对应 TS 类型：import { Message } from "@/ipc/types";
# 作用：约束 execute_add_dependency 入参中的 message 结构（只保留本文件实际需要字段）。
class Message(TypedDict):
    id: int
    content: str


# 对应 TS 的执行器导出：export const execPromise = promisify(exec);
# 作用：提供“命令执行 + 成功返回 stdout/stderr + 失败抛异常”的统一能力。
def exec_promise(command: str, cwd: str) -> Tuple[str, str]:
    completed = subprocess.run(
        command,
        cwd=cwd,
        shell=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if completed.returncode != 0:
        # 与 TS 中 execPromise reject 语义对齐：命令失败直接抛错。
        raise subprocess.CalledProcessError(
            completed.returncode,
            command,
            output=completed.stdout,
            stderr=completed.stderr,
        )
    return completed.stdout, completed.stderr or ""


# 对应 TS 中“写回 messages 表”的目标存储位置（本改写按你的要求改为 CSV）。
# 作用：提供默认 CSV 路径，未显式传入时使用本文件同目录下 messages.csv。
def _default_csv_path() -> Path:
    return Path(__file__).with_name("messages.csv")


# 对应 TS 的数据库 where(eq(messages.id, message.id)) 查询语义（本改写为 CSV 查询）。
# 作用：按唯一编号（第1列）查找已有记录，并返回第3列 content；不存在返回 None。
def _query_content_by_id(csv_path: Path, message_id: str) -> Optional[str]:
    if not csv_path.exists():
        return None

    with csv_path.open("r", newline="", encoding="utf-8") as csv_file:
        reader = csv.reader(csv_file)
        for row in reader:
            if not row:
                continue
            if row[0] == message_id:
                return row[2] if len(row) >= 3 else ""
    return None


# 对应 TS 的数据库 update(messages).set({ content: updatedContent }).where(...)
# 作用：把 updatedContent 按“第1列唯一编号、第2列空、第3列内容”写回 CSV（存在则更新，不存在则新增）。
def _upsert_content_by_id(csv_path: Path, message_id: str, updated_content: str) -> None:
    rows: List[List[str]] = []
    found = False

    if csv_path.exists():
        with csv_path.open("r", newline="", encoding="utf-8") as csv_file:
            reader = csv.reader(csv_file)
            for row in reader:
                if not row:
                    continue

                # 保证第1列唯一：命中首条同 id 记录则更新，后续重复 id 丢弃。
                if row[0] == message_id:
                    if not found:
                        rows.append([message_id, "", updated_content])
                        found = True
                    continue

                # 非目标 id 的历史行原样保留。
                rows.append(row)

    if not found:
        rows.append([message_id, "", updated_content])

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerows(rows)


# 对应 TS 主函数：
# export async function executeAddDependency({ packages, message, appPath }: ...)
# 作用：
# 1) 安装依赖（pnpm add 失败则回退 npm install --legacy-peer-deps）
# 2) 将安装日志写入 dyad 标签内容
# 3) 将 updatedContent 写回存储（此处由 DB 改为 CSV）
def execute_add_dependency(
    *,
    packages: List[str],
    message: Message,
    appPath: str,
    csv_path: Optional[str] = None,
) -> None:
    # 对应 TS 第19行：const packageStr = packages.join(" ");
    package_str = " ".join(packages)

    # 对应 TS 第21-26行：执行安装命令，工作目录为 appPath。
    stdout, stderr = exec_promise(
        f"(pnpm add {package_str}) || (npm install --legacy-peer-deps {package_str})",
        cwd=appPath,
    )

    # 对应 TS 第27行：const installResults = stdout + (stderr ? `\n${stderr}` : "");
    install_results = stdout + (f"\n{stderr}" if stderr else "")

    # 对应 TS 第30-36行：
    # 使用与 TS 相同的正则替换策略，把目标 dyad 标签中的文本替换为安装日志。
    package_attr = " ".join(packages)
    pattern = re.compile(
        rf'<dyad-add-dependency packages="{package_attr}">[^<]*</dyad-add-dependency>'
    )

    # 与“CSV 查询”要求对应：
    # 优先用 CSV 中该 message.id 的当前内容作为替换基准；若不存在，则回退到入参 message.content。
    resolved_csv_path = Path(csv_path) if csv_path else _default_csv_path()
    existing_content = _query_content_by_id(resolved_csv_path, str(message["id"]))
    base_content = existing_content if existing_content is not None else message["content"]

    updated_content = pattern.sub(
        f'<dyad-add-dependency packages="{package_attr}">{install_results}</dyad-add-dependency>',
        base_content,
    )

    # 对应 TS 第38-42行“写回数据库”逻辑，本改写为写回 CSV：
    # 第1列：唯一编号（message.id）
    # 第2列：留空
    # 第3列：updatedContent
    _upsert_content_by_id(resolved_csv_path, str(message["id"]), updated_content)


# TS 命名风格兼容导出，便于按原名称引用。
execPromise = exec_promise
executeAddDependency = execute_add_dependency

