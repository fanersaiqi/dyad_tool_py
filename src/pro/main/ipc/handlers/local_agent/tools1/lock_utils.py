from __future__ import annotations

import asyncio
import inspect
from typing import Any, Awaitable, Callable, Dict, TypeVar, Union


T = TypeVar("T")
LockId = Union[int, str]


# 对应 TS 文件：src/ipc/utils/lock_utils.ts
# 对应 TS 变量：const locks = new Map<number | string, Promise<void>>();
# 功能：为每个 lockId 维护一个“上一条操作完成信号”（Future），用于串行化同 ID 操作。
locks: Dict[LockId, "asyncio.Future[None]"] = {}


# 对应 TS 语义：Promise.resolve()
# 功能：创建一个已完成的 Future，表示“当前没有排队中的上一条操作”。
def _resolved_future() -> "asyncio.Future[None]":
    future: "asyncio.Future[None]" = asyncio.get_running_loop().create_future()
    future.set_result(None)
    return future


# 对应 TS 语义：`await fn()` 可等待 Promise，也可直接接收非 Promise 值。
# 功能：统一兼容 awaitable 与普通返回值，保持与 JS `await` 的运行时语义一致。
async def _await_maybe(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


# 对应 TS 文件：src/ipc/utils/lock_utils.ts
# 对应 TS 方法：withLock<T>(lockId, fn): Promise<T>
# 功能：同一 lockId 下串行执行；通过“链式等待上一条 + finally 释放当前锁”避免并发抢占。
async def with_lock(lock_id: LockId, fn: Callable[[], Awaitable[T] | T]) -> T:
    # 对应 TS：const lastOperation = locks.get(lockId) ?? Promise.resolve();
    last_operation = locks.get(lock_id) or _resolved_future()

    # 对应 TS：
    # let resolve: () => void;
    # const newLock = new Promise<void>((r) => { resolve = r; });
    # locks.set(lockId, newLock);
    new_lock: "asyncio.Future[None]" = asyncio.get_running_loop().create_future()
    locks[lock_id] = new_lock

    # 对应 TS：const result = lastOperation.then(async () => { ... });
    await last_operation
    try:
        # 对应 TS：return await fn();
        return await _await_maybe(fn())
    finally:
        # 对应 TS：resolve();
        if not new_lock.done():
            new_lock.set_result(None)

        # 对应 TS：
        # if (locks.get(lockId) === newLock) {
        #   locks.delete(lockId);
        # }
        if locks.get(lock_id) is new_lock:
            locks.pop(lock_id, None)


# TS 命名风格兼容导出：便于按原函数名调用。
withLock = with_lock

