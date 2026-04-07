#!/usr/bin/env python3
# 工具名称：glm_config
# 用途：集中保存 GLM OpenAI-compatible 接口的地址、密钥、主模型和回退模型配置。
# 用法：
#   该文件通常不直接运行，供其他 Python 工具导入使用。
# 说明：网页工具和 GLM 版本代码搜索工具都会读取这里的配置。
"""
GLM API 配置文件

使用 OpenAI 兼容格式调用 GLM 模型
"""

# GLM API 配置
GLM_CONFIG = {
    "base_url": "http://8.145.39.17:8080/v1",
    "api_key": "sk-6CZ9jHrXCemWjtBH4d6dB253B86b4d33AdD7D68269127187",
    "model": "glm5-w8a8",
}

FALLBACK_MODELS = ["glm-5"]

# 可用的其他模型列表（从 API 获取）
AVAILABLE_MODELS = [
    "glm5-w8a8",
    "glm-4.7",
    "glm-4.7-w8a8",
    "qwen-plus",
    "qwen-max",
    "qwen3-max",
    "qwen3.5-plus",
    "qwen3-coder-plus",
    "deepseek-v3.2",
    "kimi-k2.5",
    "MiniMax-M2.1",
    "MiniMax-M2.5",
    "minimax-m2.5-910b",
    "minimax-m2.5-w8a8",
    "minimax-m2.1-w8a8",
]


def get_model_candidates() -> list[str]:
    candidates: list[str] = []

    primary = str(GLM_CONFIG.get("model", "")).strip()
    if primary:
        candidates.append(primary)

    for model in FALLBACK_MODELS:
        normalized = str(model).strip()
        if normalized and normalized not in candidates:
            candidates.append(normalized)

    return candidates
