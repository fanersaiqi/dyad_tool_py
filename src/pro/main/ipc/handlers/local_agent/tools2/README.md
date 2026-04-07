# tools2 对 `tools1` 的依赖关系说明

当前 `tools2` 目录中的脚本并非完全独立，仍会复用 `tools1` 中的部分辅助模块。

### 依赖 `path_safety.py` 的工具

以下工具依赖 `tools1/path_safety.py` 提供的路径校验与安全解析能力：

- `delete_file.py`
- `edit_file.py`
- `grep.py`
- `list_files.py`
- `read_file.py`
- `rename_file.py`
- `search_replace.py`
- `write_file.py`

### 依赖 `glm_config.py` 的工具

以下工具依赖 `tools1/glm_config.py` 提供的模型配置、候选模型与调用参数：

- `edit_file.py`
- `web_crawl.py`
- `web_fetch.py`
- `web_search.py`

## 发布与迁移注意事项

1. 若仅复制 `tools2` 目录而不同时保留 `tools1/path_safety.py` 与 `tools1/glm_config.py`，部分工具将无法正常运行。
2. `tools2` 中的脚本已内置对同级兄弟目录 `tools1` 的依赖查找逻辑，当前目录结构下可直接运行。
3. 若后续计划将 `tools2` 单独拆分为完全独立目录，建议下一步把 `path_safety.py` 与 `glm_config.py` 一并迁入，或改为本目录内独立实现。
4. `web_search.py`、`web_fetch.py`、`web_crawl.py`、`edit_file.py` 均需要可用的 GLM 服务配置。
