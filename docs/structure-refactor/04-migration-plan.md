# 迁移计划

按"编译/启动通过"为最小可验证单元，分 **6 步**走。每步结束都能：

```bash
ruff check . && mypy src/ && pytest
python web.py
# 手动冒烟：访问 /health, /v1/models, /v1/chat/completions（非流式 + 流式）
```

每步提交一次 git commit，message 形如 `refactor(structure): step N - <description>`，便于回滚。

---

## 步 0：前置准备（不在 6 步内）

- [ ] 在 `pyproject.toml` 的 `[tool.setuptools.packages.find]` 中把 `packages` 显式列出（uv 项目可选，但建议）
- [ ] 在 `pyproject.toml` 的 `[tool.ruff.lint.per-file-ignores]` 中为新文件加例外（迁移期）
- [ ] 备份：确保 `git status` 干净，所有改动都从 master 拉新分支后开始
- [ ] **添加测试覆盖**（评审发现现有覆盖不足，详见末尾"测试前置"）—— 步 5b / 步 6 之前必须完成
- [ ] **添加 `pytest-cov` 到 dev deps**（DoD #5 需要覆盖率门槛；当前 `pyproject.toml` 没有）：

  ```toml
  [project.optional-dependencies]
  dev = [
      ...,
      "pytest-cov>=6.0.0",
  ]
  ```

  ```bash
  uv sync --extra dev
  ```

### 测试前置清单

评审发现以下高风险路径测试覆盖不足，迁移前必须补上（**注意：实际状态是 `StreamResponseAggregator` 已有 9 个测试，参见 `tests/test_stream_handler.py`，** 不需要补——之前的"0 测试"判断有误**）：

| 模块 | 路径 | 现状 | 应有测试数 | 优先级 |
|---|---|---|---|---|
| `StreamResponseAggregator`（并发 `tool_call_map`） | `tests/test_stream_handler.py`（已有 9 个） | ✅ 9 个已覆盖，**新增**并发场景 ≥ 1 | 步 6 之前 |
| `CodeBuddyStreamService`（流式 / 非流式两条路径） | **缺** | 0 | ≥ 2（流式 + 非流式 mock） | 步 6 之前 |
| `codebuddy_auth_router` 业务（`start_codebuddy_auth` / `poll_codebuddy_auth_status` / JWT 解析） | **缺** | 0 | ≥ 3（start / poll / JWT 边界） | 步 5b 之前 |
| `CredentialManager.get_valid_credential` | `tests/test_token_manager.py`（已有部分） | 部分 | ≥ 1（轮换场景） | 步 4a 之前 |
| 端到端 chat flow 集成 | **缺** | 0 | ≥ 1（`/v1/chat/completions` 流式） | 步 6 之前 |

> 这些测试**不**做行为变更，仅"挂住现状"——给后续迁移步骤提供回归网。
> 注意：步 5b / 步 6 的工时估算**已包含**写测试的时间（详见末尾时间估算）。

---

## 步 1：建立空包骨架（风险：零）

**目标**：创建 5 个空子包，让 import 路径在物理上可寻址。

**操作**：

```bash
mkdir -p src/core src/domain src/providers/codebuddy src/services src/api/routers src/services/prompts
# 在每个新目录创建空 __init__.py
touch src/core/__init__.py src/domain/__init__.py \
      src/providers/__init__.py src/providers/codebuddy/__init__.py \
      src/services/__init__.py src/services/prompts/__init__.py \
      src/api/__init__.py src/api/routers/__init__.py
```

**验证**：

```bash
python -c "import src.core; import src.domain; print('ok')"  # 应 ok（空包）
```

**commit**：`refactor(structure): step 1 - create empty subpackage skeleton`

---

## 步 1.5：迁移 `config.py` → `src/core/config.py`（**必做**——原方案遗漏）

**目标**：把根目录 `config.py`（184 行）迁移到 `src/core/config.py`。**这是步 2 的硬前置**。

**为什么必做**：

- `config.py:15` 写的是 `from src.logger import logger`
- 步 2 把 `src/logger.py` 改成 `src/core/logging.py`——直接断 `config.py`
- 当前"config.py 留在根目录"的判断**不成立**

**操作**：

1. `git mv config.py src/core/config.py`
2. **不要**修改 `load_config()` 内的 import 语句
   - `config.py:15` 有 `from src.logger import logger`
   - `config.py:182` 有 `from src.logger import apply_log_level`（**两处都需要修**）
   - 改为 `from src.core.logging import logger, apply_log_level`
3. 更新所有 import `config` 的地方（grep 范围）：

   ```bash
   grep -rn "from config\|import config" src/ tests/ web.py
   ```

   涉及：**10 个文件**（已通过 `grep -rn "from config\|import config" src/ tests/ web.py 2>/dev/null` 验证）：
   - `src/auth.py:7`
   - `src/codebuddy_api_client.py:9`
   - `src/codebuddy_auth_router.py:17`
   - `src/codebuddy_router.py:10`
   - `src/codebuddy_token_manager.py:11`
   - `src/http_client.py:6`
   - `src/settings_router.py:9`
   - `src/stream_handler.py:11`
   - `web.py:10`
   - `tests/test_config.py:5`

4. 在根目录放一个**兼容 shim**（保留 1-2 周）：

   ```python
   # config.py (root, shim)
   """Backward-compatible shim. Re-exports from src.core.config."""
   from src.core.config import *  # noqa: F401, F403
   ```

   这样如果有外部脚本（如 CI 工具）`import config` 还能继续工作。

**验证**：

```bash
python -c "from src.core.config import load_config; load_config()"
python -c "from config import get_server_port; print(get_server_port())"  # shim 应工作
ruff check . && mypy src/ && pytest
```

**commit**：`refactor(structure): step 1.5 - move config.py to src/core/config`

---

## 步 2：搬迁横切层（`logger` / `http_client`）

**目标**：把 `src/logger.py` → `src/core/logging.py`，`src/http_client.py` → `src/core/http_client.py`，更新所有 import。

**操作**：

1. `git mv src/logger.py src/core/logging.py`（保留 git 历史）
2. `git mv src/http_client.py src/core/http_client.py`
3. 全文搜索 `from src.logger` / `from src.http_client` / `import src.logger` / `import src.http_client`，逐个替换：
   - `from src.logger` → `from src.core.logging`
   - `from src.http_client` → `from src.core.http_client`
4. 同样更新 `from src.logger import X`（具体函数/对象）形式的 import

**涉及文件**（grep 预计）：

- `src/anthropic_router.py`、`src/anthropic_adapter.py`
- `src/codebuddy_api_client.py`、`src/codebuddy_router.py`、`src/codebuddy_auth_router.py`、`src/codebuddy_token_manager.py`
- `src/stream_handler.py`、`src/request_processor.py`、`src/settings_router.py`、`src/frontend_router.py`
- `src/auth.py`、`src/dependencies.py`
- `src/usage_stats_manager.py`、`src/keyword_replacer.py`
- `config.py`
- `web.py`
- `tests/*.py`

**验证**：

```bash
grep -rn "from src\.logger\|from src\.http_client" src/ tests/ web.py config.py  # 应 0
ruff check . && mypy src/ && pytest
python web.py   # 应正常启动
curl http://localhost:8111/health
```

**commit**：`refactor(structure): step 2 - move logger and http_client to src/core`

---

## 步 3：搬迁数据模型层（`models` / `schemas`）

**目标**：把 `src/models.py` → `src/domain/openai.py`，`src/schemas.py` → `src/domain/credentials.py`。

**操作**：

1. `git mv src/models.py src/domain/openai.py`
2. `git mv src/schemas.py src/domain/credentials.py`
3. 替换所有 import：
   - `from src.models` / `from src.schemas` → `from src.domain.openai` / `from src.domain.credentials`
   - `from .models` / `from .schemas` → `from .domain.openai` / `from .domain.credentials`（视具体文件）

**涉及文件**（预计）：

- `src/codebuddy_router.py`（用 `ModelInfo`、`ModelListResponse`、`OpenAIError`、`OpenAIErrorResponse`）
- `src/codebuddy_token_manager.py`（用 `CredentialData`、`CredentialListItem`）
- `src/codebuddy_auth_router.py`（用 `AuthStartResult`、`AuthPollResult`）
- `src/stream_handler.py`（用 `OpenAIError`、`OpenAIErrorResponse`）
- `tests/test_*` 全部

**验证**：

```bash
grep -rn "from src\.models\|from src\.schemas" src/ tests/  # 应 0
ruff check . && mypy src/ && pytest
python web.py
```

**commit**：`refactor(structure): step 3 - move models and schemas to src/domain`

---

## 步 4：搬迁第三方适配层（`codebuddy_*` → `providers/codebuddy/`）

**目标**：把 4 个 `codebuddy_*.py` 文件下沉到 `providers/codebuddy/` 子包；同时把 `codebuddy_router.py` 移入 `api/routers/openai.py`，但先不拆分。

> ⚠️ 这是路径调整影响最大的一步。**先做 4 个 provider 文件，验证通过后再做 router**——分成两个子步（4a / 4b）会更稳。

### 步 4a：搬迁 provider 文件

1. `git mv src/codebuddy_api_client.py src/providers/codebuddy/api_client.py`
2. `git mv src/codebuddy_token_manager.py src/providers/codebuddy/token_manager.py`
3. 替换所有 import：
   - `from src.codebuddy_api_client` → `from src.providers.codebuddy.api_client`
   - `from src.codebuddy_token_manager` → `from src.providers.codebuddy.token_manager`
   - 文件内部 `from .xxx` → `from .xxx`（包内相对 import 不变）
4. **不要**删除 `codebuddy_` 前缀的命名（这步只搬路径，不改命名）
5. 跑全套验证

### 步 4b：搬迁 router 文件

1. `git mv src/codebuddy_router.py src/api/routers/codebuddy_openai.py`（**改名**——见 [02-renames.md §1](02-renames.md)）
2. 更新所有 `from src.codebuddy_router` → `from src.api.routers.codebuddy_openai` 的 import
3. `web.py` 改为 `from src.api.routers.codebuddy_openai import router as openai_router`
4. **frontend 路径调整**（评审发现）：
   - `src/frontend_router.py`（即 `src/api/routers/frontend.py`）当前用 `os.path.dirname(__file__) + "/../frontend/admin.html"`
   - 实际算术：文件在 `src/api/routers/frontend.py`
     - `Path(__file__).parent` = `src/api/routers/`
     - `.parents[0]` = `src/api/`
     - `.parents[1]` = `src/`
     - `.parents[2]` = `src/`（**错**——会指向 `src/frontend/admin.html` 而该路径不存在）
     - `.parents[3]` = `<repo root>` ✓
   - **修正为** `Path(__file__).parents[3] / "frontend" / "admin.html"`
   - 顺带说明：原 `os.path.dirname(__file__) + "/../frontend/admin.html"` 当前实际也是错的（指向 `src/frontend/admin.html` 而非项目根）——本次重构顺带修复
5. 跑全套验证

**涉及 import 的文件**：基本是 `src/` 下所有用到 CodeBuddy 模块的文件，外加 `web.py` 和 `tests/`。

**验证**：

```bash
grep -rn "from src\.codebuddy" src/ tests/ web.py | grep -v "src/providers/codebuddy\|src/api/routers"  # 应 0
# frontend 路径正确
python -c "from pathlib import Path; from src.api.routers.frontend import FRONTEND_HTML_PATH; assert FRONTEND_HTML_PATH.exists()"
ruff check . && mypy src/ && pytest
python web.py
# 手动冒烟
curl -X POST http://localhost:8111/codebuddy/v1/chat/completions \
  -H "Authorization: Bearer $CODEBUDDY_PASSWORD" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-pro","messages":[{"role":"user","content":"hi"}],"stream":false}'
# 静态文件冒烟
curl -I http://localhost:8111/admin
```

**commit**：

- `refactor(structure): step 4a - move codebuddy providers to src/providers/codebuddy`
- `refactor(structure): step 4b - move codebuddy_openai router to src/api/routers + fix frontend path`

---

## 步 5：合并 `auth` + `dependencies` + 拆分 `codebuddy_auth_router`

**目标**：合并 `auth.py` + `dependencies.py` → `src/api/deps.py`；拆分 `codebuddy_auth_router.py` → `src/services/auth_flow.py` + `src/api/routers/oauth.py`。

> 这步是**改动量最大**的，因为涉及业务逻辑重组。建议分 5a / 5b 两个子步。

### 步 5a：合并 `auth` + `dependencies` → `api/deps.py`

1. `git mv src/auth.py src/api/deps.py`
2. 把 `src/dependencies.py` 的内容追加到 `src/api/deps.py` 末尾
3. 删除 `src/dependencies.py`
4. 替换所有 import：
   - `from src.auth import` → `from src.api.deps import`
   - `from src.dependencies import` → `from src.api.deps import`
5. 跑全套验证

### 步 5b：拆分 `codebuddy_auth_router.py`

1. 读 `codebuddy_auth_router.py` 全文（448 行）
2. 识别业务方法（带 `async def` 且**不**带 `@router.` 装饰器的）
3. 创建 `src/services/auth_flow.py`，把这些业务方法提到 `AuthFlowService` 类
4. 创建 `src/api/routers/oauth.py`，**只保留** `@router.get(...)` 端点
5. 在 `api/deps.py` 加 `get_auth_flow(request: Request) -> AuthFlowService`
6. `web.py` 改为 `from src.api.routers.oauth import router as oauth_router`
7. 替换所有对原 `codebuddy_auth_router` 的 import
8. 删除 `src/codebuddy_auth_router.py`
9. 跑全套验证 + 手动冒烟 OAuth2 流程（访问 `/codebuddy/auth/start`）

**commit**：

- `refactor(structure): step 5a - merge auth and dependencies into src/api/deps`
- `refactor(structure): step 5b - split codebuddy_auth_router into auth_flow service and oauth router`

---

## 步 6：合并 `stream_handler` + `request_processor` → `chat_service`

**目标**：把 `src/stream_handler.py` + `src/request_processor.py` 合并为 `src/services/chat_service.py`。同时迁移 `src/prompts/` 子目录。

> 这是**最复杂**的合并，涉及业务编排重构。建议在 5b 验证稳定后再做。

**操作**：

1. **迁移 prompts/ 子目录**（评审发现遗漏）：
   - `git mv src/prompts src/services/prompts`
   - 提示：合并后 prompts 路径仍然正确（`Path(__file__).parent / "prompts"` 在 `src/services/` 下指向 `src/services/prompts`）——前提是 prompts/ 也迁到 `src/services/prompts/`
2. **预检查**（开始合并前必跑）：
   ```bash
   grep -n "^def \|^async def " src/request_processor.py   # 应见 5 个（_load_simplified_claude_system_prompt / _replace_billing_header_system_prompt / RequestProcessor.parse_and_validate_request / RequestProcessor.prepare_payload / CredentialManager.get_valid_credential）
   grep -n "^    def \|^    async def " src/stream_handler.py   # 应见 4 个（__init__ / handle_stream_response / handle_non_stream_response / 内部辅助）
   ```
3. 创建 `src/services/chat_service.py`
4. 从 `request_processor.py` 提取（**完整列表，5 个方法不能漏**）：
   - `_load_simplified_claude_system_prompt` (L22) → 模块级 helper（保留在 chat_service.py 顶部）
   - `_replace_billing_header_system_prompt` (L26) → `_replace_billing_header` 私有方法
   - `RequestProcessor.parse_and_validate_request` (L50) → `ChatService._parse_request`
   - `RequestProcessor.prepare_payload` (L59) → `ChatService._prepare_payload`
   - `CredentialManager.get_valid_credential` (L82) → `ChatService._select_credential`
5. 从 `stream_handler.py` 提取：
   - `CodeBuddyStreamService.__init__` (L178) → 拆为两个：`_connection_manager` 移到 `services/sse_stream.py` 顶层（模块级单例），`StreamResponseAggregator` 移入方法内（per-request）
   - `CodeBuddyStreamService.handle_stream_response` (L194) → `ChatService._handle_streaming`
   - `CodeBuddyStreamService.handle_non_stream_response` → `ChatService._handle_blocking`
   - **`StreamResponseAggregator` 不放 `ChatService.__init__`，在 `_handle_*` 方法内 `__init__`**（per-request 状态——见 [03-key-splits.md §3.0](03-key-splits.md)）
6. 在 `api/deps.py` 加 `get_chat_service(...)` 复合依赖
7. 更新 `api/routers/codebuddy_openai.py`：
   ```python
   @router.post("/v1/chat/completions")
   async def chat_completions(
       request: Request,
       chat: ChatService = Depends(get_chat_service),
       _token: str = Depends(authenticate),
   ):
       return await chat.handle_chat(await request.json(), ConversationIds.from_request(request))
   ```
8. 删除 `src/stream_handler.py` 和 `src/request_processor.py`
9. 跑全套验证 + **流式 + 非流式双重冒烟**（最容易出 bug 的地方）

**commit**：`refactor(structure): step 6 - merge stream_handler and request_processor into chat_service`

---

## 步 7（可选）：细分剩余文件

仅当步 1–6 全部稳定后再做：

- `src/anthropic_adapter.py` → `src/domain/anthropic.py`（Pydantic 模型）+ `src/services/protocol_converters.py`（纯函数）
- `src/anthropic_router.py` → `src/api/routers/anthropic.py`
- `src/settings_router.py` → `src/api/routers/settings.py`
- `src/frontend_router.py` → `src/api/routers/frontend.py`
- `src/usage_stats_manager.py` → `src/services/stats.py`
- `src/keyword_replacer.py` → `src/services/keyword_replacer.py`
- `src/sse_utils.py` → `src/providers/codebuddy/sse.py` + `src/services/openai_compat.py`（按 [03-key-splits.md §1](03-key-splits.md)）

**commit**：`refactor(structure): step 7 - move remaining files to new layer structure`

---

## 步 8（可选）：新建 `src/main.py` + 简化 `web.py`

仅当所有 import 路径稳定后再做：

1. 创建 `src/main.py`，定义 `create_app() -> FastAPI`（把 `web.py` 中 lifespan、middleware、router 挂载全部搬过来）
2. `web.py` 改为：

   ```python
   import asyncio
   from hypercorn.asyncio import serve
   from hypercorn.config import Config
   from src.main import create_app
   from src.core.config import get_server_host, get_server_port, get_log_level

   app = create_app()  # 让 hypercorn 找到 `app`

   if __name__ == "__main__":
       # ... 启动日志 ...
       config = Config()
       config.bind = [f"{get_server_host()}:{get_server_port()}"]
       asyncio.run(serve(app, config))
   ```

3. 验证 `python web.py` 和 `uv run hypercorn src.main:app` 都能启动

**commit**：`refactor(structure): step 8 - extract create_app() to src/main.py`

---

## 时间估算

| 步 | 真实工时 | 阻塞条件 |
|---|---|---|
| 0 | **1 h**（含测试前置 + pytest-cov 装包） | 无 |
| 1 | 5 min | 无 |
| 1.5 | 45 min（含 10 个 import 改写 + shim 验证） | `grep -rn "from config"` 全量 |
| 2 | 30 min | grep 替换 import + 验证 |
| 3 | 20 min | 同上 |
| 4a | 30 min | 同上 |
| 4b | 30 min（含 frontend 路径调整） | 同上 |
| 5a | 20 min | 同上 |
| 5b | **4-5 h**（_last_auth_state 单例化 + JWT 解析 + OAuth2 端到端冒烟 + **写 ≥3 个新 auth 测试**） | 业务逻辑重组 + 测试编写 |
| 6 | **5-6 h**（业务合并 + 流式/非流式 + 2 个并发请求冒烟 + **写 CodeBuddyStreamService + 端到端 chat 测试**） | 业务合并 + 测试编写 |
| 7 | 1.5 h（含 sse_utils 不拆 + 6 个文件路径调整） | 路径调整 |
| 8 | 30 min | 启动验证 |

**总计 ~15-16 h**（二轮评审修订：原 11-12h 仍偏乐观，**漏算了**步 5b / 步 6 的测试编写时间）。**预算 2.5-3 天，不要 2 天**。

**缓冲项**：

- 步 5b 的 _last_auth_state 单例化如果需要新增 `app.state.auth_flow` 初始化逻辑，+1h
- 步 5b 写测试时如果发现 OAuth2 端到端 mock 复杂（device code 流程），+1-2h
- 步 6 的并发冒烟如果发现 `tool_call_map` 真的被覆盖，+1-2h 修 bug（这恰好是评审警告的并发风险）
- 步 6 写 `CodeBuddyStreamService` 测试时如果发现 SSE chunk mock 复杂，+1h

## 验证清单（每步必跑）

```bash
# 静态检查
ruff check .
mypy src/

# 单元 + 集成测试
pytest -v
pytest --cov=src  # 可选，看覆盖率

# 启动 + 冒烟
python web.py &
SERVER_PID=$!
sleep 2

curl -s http://localhost:8111/health
# {"status":"healthy","service":"codebuddy2api"}

curl -s http://localhost:8111/codebuddy/v1/models \
  -H "Authorization: Bearer $CODEBUDDY_PASSWORD"
# 应返回 models 列表

# 流式冒烟（最容易回归）
curl -N -s -X POST http://localhost:8111/codebuddy/v1/chat/completions \
  -H "Authorization: Bearer $CODEBUDDY_PASSWORD" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-pro","messages":[{"role":"user","content":"hi"}],"stream":true}'

# 非流式冒烟
curl -s -X POST http://localhost:8111/codebuddy/v1/chat/completions \
  -H "Authorization: Bearer $CODEBUDDY_PASSWORD" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-pro","messages":[{"role":"user","content":"hi"}],"stream":false}'

kill $SERVER_PID
```

通过 = 这步完成；失败 = 走下面"回滚预案"。

---

## Definition of Done（整个重构完成时必须满足）

| # | 验收项 | 验证命令 |
|---|---|---|
| 1 | **零旧 import 路径**（**仅在 shim 全部删除后验证**） | `grep -rn "from src\.logger\|from src\.http_client\|from src\.models\|from src\.schemas\|from src\.codebuddy_\|from src\.stream_handler\|from src\.request_processor\|from src\.anthropic_adapter\|from src\.usage_stats_manager\|from src\.settings_router\|from src\.frontend_router\|from src\.anthropic_router\|from src\.auth \|from src\.dependencies" src/ tests/ web.py config.py 2>/dev/null \| grep -v shim` 应返回 0 行 —— **前置条件**：`src/codebuddy_router.py`、`src/codebuddy_auth_router.py`、`src/stream_handler.py` 等 shim 全部删除（详见末尾 shim 段）；否则 grep 会命中 shim 中的 re-export 误报。**分两阶段**：阶段 1（迁移刚完成）允许 shim 存在，DoD #1 部分通过；阶段 2（shim 删除后 1-2 周）DoD #1 全部通过 |
| 2 | **零 config.py 根目录 import**（除 shim） | `grep -rn "from config\|import config" src/ tests/ web.py 2>/dev/null \| grep -v "from config import\*  *# shim"` 应返回 0 行 |
| 3 | **层方向正确** | 跑 [01-target-layout.md §7.5](01-target-layout.md) 的 4 个 grep，应全部返回 0 |
| 4 | **lint / type check 干净** | `ruff check . && mypy src/` 零错误 |
| 5 | **测试通过 + 覆盖度** | `pytest` 全部通过；`src/services/chat_service.py` 覆盖 ≥ 70%；`src/services/auth_flow.py` 覆盖 ≥ 60% |
| 6 | **冒烟测试** | `/health` 200；`/codebuddy/v1/models` 200；`/codebuddy/v1/chat/completions` 流式 + 非流式 + **2 个并发流式请求** 全部正常（验证 tool_call_index_map 不互相覆盖） |
| 7 | **静态文件挂载** | `curl -I /admin` 返回 200 |
| 8 | **OAuth2 端到端** | `GET /codebuddy/auth/start` 返回 device code；`GET /codebuddy/auth/poll` 在 `_last_auth_state` 跨请求保持 |
| 9 | **prompts 文件可读** | `python -c "from src.services.prompts import simplified_claude_system_prompt_v2"` 成功 |
| 10 | **shim 兼容** | `python -c "from config import get_server_port"` 仍工作（向后兼容） |

> 任意一项不通过 = 重构未完成。

---

## 回滚预案（每步执行前 + 部分完成时）

### 步执行前

```bash
# 1. 确认 git 干净
git status
# 2. 记录当前 HEAD
git rev-parse HEAD > /tmp/last_good_commit
# 3. 创建临时回滚分支（如果 30 min 内没完成，自动从这里回）
git checkout -b rollback/$(date +%s)
```

### 步执行中（部分完成）

如果中途发现搞砸了**且尚未 commit**：

```bash
git checkout -- .         # 放弃未 commit 的工作区改动
git clean -fd             # 删未跟踪文件（小心！）
```

如果**已 commit 但要回滚**：

```bash
# 单步回滚：仅撤销该步的 commit
git revert HEAD
# 或：直接 reset（如果还没推）
git reset --hard HEAD~1
```

### 步之间的工作树状态

评审指出**步 4a 与步 4b 之间不应暂停推送**——中间状态（provider 文件已迁、router 还在原位）的 import 链可能编译失败。

**硬规则**：

- 步 4a commit 后**立即**做步 4b，中间不要 `git push`
- 步 5a + 步 5b 视为一个原子单元（合并 auth+deps 然后拆 auth_router）
- 步 6 不要拆分为"先合并一半"——要么全部完成要么不开始

### 完全回滚

```bash
# 假设步 5b 完成后发现 6 不能做：回退到步 5a 之前
git reset --hard <步5a之前的commit>
```

---

## Shim 兼容层（合并后保留 1-2 周）

为防止"半完成"状态被推送到远程或被其他协作者拉到，**关键模块保留 shim re-export** 1-2 周：

```python
# src/codebuddy_router.py (shim, 步 4b 后保留 1-2 周)
"""Backward-compatible shim."""
from src.api.routers.codebuddy_openai import router  # noqa: F401

# src/codebuddy_auth_router.py (shim, 步 5b 后保留 1-2 周)
"""Backward-compatible shim."""
from src.api.routers.oauth import router  # noqa: F401

# src/stream_handler.py (shim, 步 6 后保留 1-2 周)
"""Backward-compatible shim."""
from src.services.chat_service import *  # noqa: F401, F403

# 步 7 移动的 router 也需要 shim（如果步 7 在 shim 窗口内执行）：
# src/anthropic_router.py
# src/frontend_router.py
# src/settings_router.py
"""Backward-compatible shim."""
from src.api.routers.anthropic import router  # noqa: F401
# 同上：frontend / settings router 的 shim
```

**注意**：shim 文件名是**旧**路径，**新**模块名是 `src.api.routers.codebuddy_openai` / `src.services.chat_service` 等——评审抓出**原方案误把 shim 写为 `from src.services.sse_stream import *`**，但 `sse_stream.py` 装的是 `sse_utils.py` 的内容（不是 `stream_handler.py` 的），且步 6 把 `stream_handler.py` 内容并入 `chat_service.py`——所以旧 `stream_handler.py` 路径的 shim 应指向 `chat_service`。

删除时机：2 周后无 issue + 所有外部脚本都更新了 import。

---

## 与 refactoring-roadmap.md 的同步矩阵

**问题**：`docs/refactoring-roadmap.md` 的 P1.2 / P2.3 与本路线图的步 5a / 步 5b **会互相重写**。必须明确顺序。

| 冲突项 | refactoring-roadmap.md 位置 | 本路线图位置 | 谁先做 | 备注 |
|---|---|---|---|---|
| 删除 `codebuddy_auth_router` 中的 `authenticate` | P1.2 | 步 5a / 5b | **本路线图 5a 先做** | 5a 合并 `auth.py + dependencies.py → api/deps.py` 时**不**复制 `codebuddy_auth_router` 里的重复 `authenticate`；旧 `codebuddy_auth_router.py` 删掉后 P1.2 自动满足 |
| 消除全局单例 | P2.3 | 步 1.5 / 5b / 6 | **P2.3 先做** | P2.3 删 `app.state.X` → 改为 `Depends(get_X)`；本路线图依赖 `app.state` 注入 `AuthFlowService` / `ChatService`。必须 P2.3 落地后才能跑本路线图 5b/6 |
| `load_config()` 改为显式 init | P2.2 | 步 1.5 | **P2.2 先做** | P2.2 要求 `load_config()` **不在**模块 import 时执行（避免 import 副作用），改为 `web.py` lifespan 中调用。但本路线图步 1.5 **保留**模块级 `load_config()`（最小改动原则）。**冲突**——本路线图步 1.5 完成后 P2.2 落地时要再改一次 `config.py` 的初始化逻辑 |
| `CODEBUDDY_SSL_VERIFY` 统一 | P0.4 | 不涉及 | P0.4 先做 | 互不相关 |
| 端点 URL 统一 | P1.4 | 不涉及 | P1.4 先做 | 互不相关 |
| 重复 `authenticate` 删除 | P1.2 | 步 5a | 本路线图 5a 同时处理 | 5a 不复制重复 `authenticate` 即等于执行 P1.2 |

**推荐顺序**：

```
1. refactoring-roadmap.md P0 全部（P0.1-P0.5 安全 / 构建）
2. refactoring-roadmap.md P2.3（消除全局单例）  ← 在本路线图步 5b 之前完成
3. refactoring-roadmap.md P2.2（load_config 显式化）  ← 在本路线图步 1.5 之前完成更省事
4. 本路线图 步 0（含测试前置 + pytest-cov）
5. 本路线图 步 1-8
6. refactoring-roadmap.md P1.2 / P1.4 等剩余项
7. refactoring-roadmap.md P2.1 / P2.4-2.6
```

> P2.3 强制先做的原因：步 5b 引入 `AuthFlowService` 单例（`app.state.auth_flow`），如果 P2.3 还没落地，步 5b 会再写一次"app.state 注入"模式，P2.3 落地时又要改一次。
> P2.2 强制先做的原因：步 1.5 把 `load_config()` 仍保留在模块级（import 时执行），与 P2.2 的"显式 init"目标相反——必须 P2.2 先做，步 1.5 才能配合。

### 2026/06/16 修订：约束放宽

原 "P2.3 / P2.2 必须先做" 的硬阻塞实际上**只对步 5b / 步 6 / 步 1.5 内部细节生效**，对步 1-4（纯路径平移）**完全无影响**。具体：

- **步 1（建包骨架）/ 步 2（搬 logger、http_client）/ 步 3（搬 models、schemas）/ 步 4（搬 codebuddy_* 文件）**：纯 `git mv` + import 改名，与 `app.state.*` 模式无关，与 `load_config()` 调用时机无关——**可以无视 P2.3 / P2.2 直接做**。
- **步 1.5（搬 config.py）**：保留模块级 `load_config()` 与 P2.2 风格相反，但属于"挪文件不改行为"的过渡，落地后 P2.2 再改一次也很轻。**可做**。
- **步 5b（拆 codebuddy_auth_router → AuthFlowService）**：路线图自己要求 `AuthFlowService` 单例化（因为持有 `_last_auth_state`），通过 `app.state.auth_flow` 注入——这与 P2.3 的精神（普通无状态服务走 `Depends` 工厂，有跨请求状态的服务保留 `app.state` 单例）**并不冲突**。即便 P2.3 未落地，5b 仍可执行，写法与最终目标一致。
- **步 6（合并 chat_service）**：`ChatService` 本来就是无状态的，每次请求 `Depends(get_chat_service)` 新建实例，与 P2.3 完全一致——可独立推进。

**修正后的实际约束**：
- 步 1-4：与 P2.3 / P2.2 **正交**，可并行 / 可任意顺序。
- 步 5b / 步 6：可按本路线图既定方案推进，**不强依赖 P2.3 先落地**。



