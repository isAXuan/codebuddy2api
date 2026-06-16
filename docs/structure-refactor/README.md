# 项目结构重构路线图

本文档针对 **项目目录结构与模块分层** 维度的重构。它**不**覆盖 bug 修复、安全加固、配置统一、日志语言统一、硬编码消除等议题——这些已经在 [`../refactoring-roadmap.md`](../refactoring-roadmap.md) 的 P0–P3 阶段中列出。

两份路线图的关系：

| 路线图 | 关注维度 | 建议时机 |
|---|---|---|
| `../refactoring-roadmap.md` | 正确性、安全性、可维护性 | 优先做 P0 → P1 |
| `本文档` | 模块分层、命名、文件归位 | 与 P0–P1 **并行**，路径调整先于业务拆分 |

---

## 文档结构

| 文件 | 内容 |
|---|---|
| [00-current-state.md](00-current-state.md) | 现状盘点：平铺目录、命名含混、入口位置 |
| [01-target-layout.md](01-target-layout.md) | 目标目录结构（按 4 层切分） |
| [02-renames.md](02-renames.md) | 文件 / 类重命名清单 |
| [03-key-splits.md](03-key-splits.md) | 关键拆分与合并决策（`sse_utils` / `codebuddy_auth_router` / `stream_handler`+`request_processor` 等） |
| [04-migration-plan.md](04-migration-plan.md) | 分 6 步迁移策略，每步可独立验证 |
| [05-out-of-scope.md](05-out-of-scope.md) | 明确**不**改的事项（避免过度重构） |

---

## 一句话总结

把 `src/` 从"按文件名后缀平铺"改成"按职责分层"（`core / domain / providers / services / api`），把入口/配置留在根目录，把 `codebuddy_` 前缀下沉到 `providers/codebuddy/` 子包，把 `auth.py` + `dependencies.py` 合并到 `api/deps.py`，把 `stream_handler` + `request_processor` 合并为 `chat_service`。

详见各子文档。
