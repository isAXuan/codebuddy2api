# 明确**不**改的事项

为避免"重构蔓延"，本节列出本次结构重构**不做**的事。

## 1. 不改入口位置

`web.py` 保持在仓库根目录，**不**移到 `src/main.py` 作为唯一入口。

**理由**：

- `AGENTS.md` / `README.md` / `Dockerfile` / `docker-compose.yml` 全部以 `python web.py` 为入口写死
- 移动入口要联动改 4 处文件 + 文档同步 + Docker 镜像测试
- Python 项目**允许**入口在根目录，这是约定不是混乱

**可选折中**（[04-migration-plan.md 步 8](04-migration-plan.md)）：在 `src/main.py` 暴露 `create_app()` 工厂，`web.py` 退化为 5 行启动脚本，**但**保留 `python web.py` 作为唯一对外入口命令。Docker 不变。

## 2. 不改 `config.py` 的位置

`config.py` 保持在仓库根目录，**不**迁入 `src/core/config.py`。

**理由**：

- `config.py` 在 import 时自动执行 `load_config()`（带副作用），放根目录反而让"import config 就触发副作用"这件事比放在 `src/` 下更显眼
- `from config import get_xxx` 的 import 方向永远单向（永远从 `src/` 内部 import `config.py`），不会引发循环
- 改为 `from src.core.config import` 意味着 `config.py` 要在 `src/` 初始化之前加载，与现状相反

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
| 重复 `authenticate` 函数消除 | P1.2 | ✓（合并到 `api/deps.py` 顺带处理） |
| HTTP 客户端归位 | P1.3 | ✓（步 2 已搬迁） |
| 端点 URL 统一 | P1.4 | ✗ |
| 结构化 Pydantic 模型 | P2.1 | ✗（`domain/credentials.py` 命名跟进，但类型化是另一个 PR） |
| 配置循环导入解决 | P2.2 | ✗ |
| 消除全局单例 | P2.3 | ✗ |
| ruff/mypy 配置完善 | P2.4 | ✗ |
| 日志语言统一 | P2.5 | ✗ |
| 硬编码默认值消除 | P2.6 | ✗ |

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
