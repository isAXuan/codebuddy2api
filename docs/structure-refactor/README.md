# 项目结构重构路线图

本文档针对 **项目目录结构与模块分层** 维度的重构。它**不**覆盖 bug 修复、安全加固、配置统一、日志语言统一、硬编码消除等议题——这些已经在 [`../refactoring-roadmap.md`](../refactoring-roadmap.md) 的 P0–P3 阶段中列出。

两份路线图的关系：

| 路线图 | 关注维度 | 建议时机 |
|---|---|---|
| `../refactoring-roadmap.md` | 正确性、安全性、可维护性 | 优先做 P0 → P2.3 |
| `本文档` | 模块分层、命名、文件归位 | 在 P2.3 之后做（详见 [同步矩阵](04-migration-plan.md)） |

> **修订历史**：本路线图经过 3 个独立 subagent 评审后修订。关键修订：
>
> 1. `sse_utils.py` **不拆分**（原方案会制造层违规）
> 2. `config.py` 必迁入 `src/core/config.py`（原"可选"判断错误——`config.py:15` 依赖 `src.logger`）
> 3. `ChatService` 必须是 per-request 实例（`StreamResponseAggregator` 有 6 个 mutable 字段）
> 4. `AuthFlowService` 必须是单例（`_last_auth_state` 模块全局变量必须保留跨请求状态）
> 5. `codebuddy_router.py` → `codebuddy_openai.py`（避免与 `domain/openai.py` 撞名）
> 6. `keyword_replacer.py` 并入 `protocol_converters.py`（不是独立文件）
> 7. `prompts/` 子目录随 chat_service 迁移到 `src/services/prompts/`
> 8. 时间估算 7.5h → **11-12h**（预算 2 天）

---

## 文档结构

| 文件 | 内容 |
|---|---|
| [00-current-state.md](00-current-state.md) | 现状盘点：平铺目录、命名含混、入口位置 |
| [01-target-layout.md](01-target-layout.md) | 目标目录结构（按 4 层切分）+ 4 层论证 + IO 边界 + 常见任务 + 工程化注意 |
| [02-renames.md](02-renames.md) | 文件 / 类重命名清单 + 项目特异的命名 rationale |
| [03-key-splits.md](03-key-splits.md) | 关键拆分与合并决策（sse_utils 不拆 / auth_router 拆分 / chat_service 合并等） |
| [04-migration-plan.md](04-migration-plan.md) | 分 6+1.5 步迁移策略 + 测试前置 + Definition of Done + 回滚预案 + shim 兼容 + P-roadmap 同步矩阵 |
| [05-out-of-scope.md](05-out-of-scope.md) | 明确**不**改的事项（避免过度重构） |

---

## 一句话总结

把 `src/` 从"按文件名后缀平铺"改成"按职责分层"（`core / domain / providers / services / api`），把入口/配置按需迁移（`web.py` 留根目录、`config.py` 必迁入 `src/core/`），把 `codebuddy_` 前缀下沉到 `providers/codebuddy/` 子包，把 `auth.py` + `dependencies.py` 合并到 `api/deps.py`，把 `stream_handler` + `request_processor` 合并为 `chat_service`。

详见各子文档。

