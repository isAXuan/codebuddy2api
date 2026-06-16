# 明确**不**改的事项

为避免"重构蔓延"，本节列出本次结构重构**不做**的事。

## 1. 不改入口位置

`web.py` 保持在仓库根目录，**不**移到 `src/main.py` 作为唯一入口。

**理由**：

- `AGENTS.md` / `README.md` / `Dockerfile` / `docker-compose.yml` 全部以 `python web.py` 为入口写死
- 移动入口要联动改 4 处文件 + 文档同步 + Docker 镜像测试
- Python 项目**允许**入口在根目录，这是约定不是混乱

**可选折中**（[04-migration-plan.md 步 8](04-migration-plan.md)）：在 `src/main.py` 暴露 `create_app()` 工厂，`web.py` 退化为 5 行启动脚本，**但**保留 `python web.py` 作为唯一对外入口命令。Docker 不变。

## 2. `config.py` 必迁（**原"可选"判断错误**）

> **修订**：原路线图说"config.py 留在根目录是允许的 Python 约定"——这条**对纯标准库项目成立**，对本项目**不成立**。

**必迁理由**：

- `config.py:15` 写的是 `from src.logger import logger`
- `config.py:182` 写的是 `from src.logger import apply_log_level`
- 当前 import 方向：`config.py → src.logger`（`config.py` 在 `sys.path` 顶层）
- **步 2 把 `src/logger.py` 改成 `src/core/logging.py` 必然断 `config.py`**
- 评审确认：现状下"config.py 在根目录"不是一个独立决定，是被 `src/` 现状强制的

**修正后的决策**：

- `config.py` **必须**随步 1.5 迁入 `src/core/config.py`（详见 [04-migration-plan.md 步 1.5](04-migration-plan.md)）
- 在根目录保留**临时 shim**（`config.py` 内容只是 `from src.core.config import *`）1-2 周
- 2 周后无 issue 再彻底删根目录 `config.py`

**为什么不在原方案里说"必迁"**：评审指出"保持 Python 约定"是 surface-level 论证——忽略了实际的 import 依赖。修订后明确：**这是被现有 import 链强制要求的迁移，不是风格选择**。

**唯一允许的内部改动**：将 `_DEFAULT_CONFIG` 拆出到独立常量 / 模块（属于 `refactoring-roadmap.md` 中 P2.1 的范围，不在本次结构重构内）。

## 3. 不引入新依赖

**不**在本次重构中新增任何 `pyproject.toml` 依赖。

保持现状：

- `fastapi`、`hypercorn`、`httpx`、`pydantic`、`loguru` 等核心依赖**不变**
- 不引入 `dependency-injector` / `inject` 等 DI 框架（FastAPI 自带 `Depends` 已够用）
- 不引入 `pathlib` 替代（如果现状用 `os.path` 就保持用 `os.path`）
- 不引入 `dataclasses` 替代 Pydantic（已经是 Pydantic 项目，保持一致）

## 4. 不拆 `frontend/admin.html`

`frontend/admin.html` 是 3078 行的单文件（HTML + CSS + JS），**结构上明显需要工程化**——但这属于前端工程化议题，**不**在本次 Python 后端结构重构范围内。

详见 `refactoring-roadmap.md` 中 P3.1"前端工程化"。**建议**作为独立 PR 处理，不与本次后端重构混在一起。

## 5. 不做 P0–P2 的其他工作

以下议题在 `refactoring-roadmap.md` 中已有明确方案，**不**在本次结构重构中处理：

| 议题 | 路线图位置 | 本次处理 |
|---|---|---|
| `.gitignore` 创建 | P0.1 | ✗ |
| 清理 `.env` 中的真实密码 | P0.2 | ✗ |
| 修复 Dockerfile（`requirements.txt` → `uv`） | P0.3 | ✗ |
| 统一 SSL 验证入口 | P0.4 | ✗ |
| 凭据端点 `token_preview` 泄露 | P0.5 | ✗ |
| 重复 `authenticate` 函数消除 | P1.2 | ✓（合并到 `api/deps.py` 顺带处理——见 [04-migration-plan.md 同步矩阵](04-migration-plan.md)） |
| HTTP 客户端归位 | P1.3 | ✓（步 2 已搬迁） |
| 端点 URL 统一 | P1.4 | ✗ |
| 结构化 Pydantic 模型 | P2.1 | ✗（`domain/credentials.py` 命名跟进，但类型化是另一个 PR） |
| 配置循环导入解决 | P2.2 | ✗ |
| **消除全局单例** | P2.3 | ✗（但**必须先做**——见 [04-migration-plan.md 同步矩阵](04-migration-plan.md)） |
| ruff/mypy 配置完善 | P2.4 | ✗ |
| 日志语言统一 | P2.5 | ✗ |
| 硬编码默认值消除 | P2.6 | ✗ |

**特别说明**：

- **P1.2 与步 5a 重叠**——本路线图 5a 合并 `auth.py + dependencies.py → api/deps.py` 时**不复制** `codebuddy_auth_router` 里的重复 `authenticate`；旧 `codebuddy_auth_router.py` 删掉后 P1.2 自动满足。两个 PR 可以并行，但**评审**只算一次。
- **P2.3 必须先做**——步 5b 引入 `AuthFlowService` 单例（`app.state.auth_flow`），如果 P2.3 还没落地把全局单例改成 `Depends`，本路线图 5b 写完后 P2.3 落地时又要重写一次。**完整顺序**：P0 → P2.3 → 本路线图 0-8 → P1.x → P2.x 剩余项。

**两件事的边界**：本次结构重构**只**做"挪文件 + 改路径 + 命名调整 + 同层合并"。**不**触及行为变更、**不**做类型化、**不**消除硬编码——这些留给后续 PR。

## 6. 不改测试逻辑

`tests/` 下的 8 个测试文件**只**跟随源码路径调整（import 改名）。**不**做：

- 新增测试（留给覆盖率专项 PR）
- 改测试断言
- 改测试夹具
- 改 mock 行为

仅做 import 替换：

```python
# 旧
from src.models import ChatCompletionRequest
# 新
from src.domain.openai import ChatCompletionRequest
```

## 7. 不修改 Docker 入口

`Dockerfile` 仍以 `uv run hypercorn web:app` 启动（即便步 8 抽出 `create_app`，Dockerfile 不变）。原因：

- 现状 `web.py` 末尾 `asyncio.run(serve(app, config))` 已经把 `app` 暴露为模块级变量
- `web:app` 引用的是 `web.py` 的 `app` 实例，不需要改 Dockerfile
- 改 Dockerfile 属于 P0.3 范围，不在本次结构重构内

## 8. 不改 pyproject.toml 的依赖版本

任何 `dependencies` / `optional-dependencies` 的版本号**不**调整。

## 9. 不引入新工具

- **不**引入 `pyright` 到 CI（已经在 dev extras 中，但本次不强制启用）
- **不**引入 `pre-commit`
- **不**引入 `tox` / `nox`
- **不**改 `pytest` 配置

## 10. 不破坏 `app.state.*` 的命名

`app.state.token_manager` / `app.state.api_client` / `app.state.usage_stats` 的 key 名是**现有依赖**（`dependencies.py` 第 9/13/17 行）的引用契约。**不**改名（除非同步改 `dependencies.py` 和 `web.py` 的 lifespan——本次也不做）。

## 总结：本次重构的范围

| 维度 | 范围 |
|---|---|
| 文件路径 | 改（从平铺到分层） |
| 文件名 | 改（去 `codebuddy_` 前缀、去 `*_manager` / `*_processor` 后缀） |
| 类名 / 函数名 | 部分改（详见 [02-renames.md](02-renames.md)） |
| 函数签名 | 不改 |
| 函数行为 | 不改 |
| 业务逻辑 | 不改（仅 `codebuddy_auth_router` 和 `stream_handler` + `request_processor` 因合并而重组） |
| 依赖（pyproject.toml） | 不改 |
| 入口命令 | 不改（`python web.py`） |
| Docker 镜像 | 不改 |
| 配置文件位置 | 不改（`config.py` 留根目录） |
| 测试逻辑 | 不改（仅 import 改路径） |
| 文档（除本路线图外） | 不改 |

**核心原则**：本次重构 = 改结构，**不**改行为。所有行为变更留给 `refactoring-roadmap.md` 的 P0–P3 处理。
