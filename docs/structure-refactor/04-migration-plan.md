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

---

## 步 1：建立空包骨架（风险：零）

**目标**：创建 5 个空子包，让 import 路径在物理上可寻址。

**操作**：

```bash
mkdir -p src/core src/domain src/providers/codebuddy src/services src/api/routers
# 在每个新目录创建空 __init__.py
touch src/core/__init__.py src/domain/__init__.py \
      src/providers/__init__.py src/providers/codebuddy/__init__.py \
      src/services/__init__.py src/api/__init__.py src/api/routers/__init__.py
```

**验证**：

```bash
python -c "from src.core import logging; print('ok')"  # 应 ModuleNotFoundError（还没搬）
python -c "import src.core; import src.domain; print('ok')"  # 应 ok（空包）
```

**commit**：`refactor(structure): step 1 - create empty subpackage skeleton`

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

1. `git mv src/codebuddy_router.py src/api/routers/openai.py`
2. 更新所有 `from src.codebuddy_router` → `from src.api.routers.openai` 的 import
3. `web.py` 改为 `from src.api.routers.openai import router as openai_router`
4. 跑全套验证

**涉及 import 的文件**：基本是 `src/` 下所有用到 CodeBuddy 模块的文件，外加 `web.py` 和 `tests/`。

**验证**：

```bash
grep -rn "from src\.codebuddy" src/ tests/ web.py  # 应只剩 src/api/routers/openai.py 内部自引用（已搬走）
# 更准确：
grep -rn "from src\.codebuddy" src/ tests/ web.py | grep -v "src/providers/codebuddy\|src/api/routers"  # 应 0
ruff check . && mypy src/ && pytest
python web.py
# 手动冒烟
curl -X POST http://localhost:8111/codebuddy/v1/chat/completions \
  -H "Authorization: Bearer $CODEBUDDY_PASSWORD" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-pro","messages":[{"role":"user","content":"hi"}],"stream":false}'
```

**commit**：

- `refactor(structure): step 4a - move codebuddy providers to src/providers/codebuddy`
- `refactor(structure): step 4b - move openai router to src/api/routers`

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

**目标**：把 `src/stream_handler.py` + `src/request_processor.py` 合并为 `src/services/chat_service.py`。

> 这是**最复杂**的合并，涉及业务编排重构。建议在 5b 验证稳定后再做。

**操作**：

1. 创建 `src/services/chat_service.py`
2. 从 `request_processor.py` 提取：
   - `RequestProcessor.parse_and_validate_request` → `ChatService._parse_request`
   - `RequestProcessor.prepare_payload` → `ChatService._prepare_payload`
   - `CredentialManager.get_valid_credential` → `ChatService._select_credential`
3. 从 `stream_handler.py` 提取：
   - `CodeBuddyStreamService.handle_stream_response` → `ChatService.handle_streaming_chat`
   - `CodeBuddyStreamService.handle_non_stream_response` → `ChatService.handle_blocking_chat`
   - 内部依赖（`SSEConnectionManager`、`StreamResponseAggregator`）保留为 `ChatService` 的私有方法或子模块
4. 在 `api/deps.py` 加 `get_chat_service(...)` 复合依赖
5. 更新 `api/routers/openai.py`：
   ```python
   @router.post("/v1/chat/completions")
   async def chat_completions(
       request: Request,
       chat: ChatService = Depends(get_chat_service),
       _token: str = Depends(authenticate),
   ):
       return await chat.handle_chat(await request.json(), ConversationIds.from_request(request))
   ```
6. 删除 `src/stream_handler.py` 和 `src/request_processor.py`
7. 跑全套验证 + **流式 + 非流式双重冒烟**（最容易出 bug 的地方）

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

| 步 | 预计工时 | 阻塞条件 |
|---|---|---|
| 0 | 10 min | 无 |
| 1 | 5 min | 无 |
| 2 | 30 min | grep 替换 import + 验证 |
| 3 | 20 min | 同上 |
| 4a | 30 min | 同上 |
| 4b | 20 min | 同上 |
| 5a | 20 min | 同上 |
| 5b | 1.5 h | 业务逻辑重组 + OAuth2 冒烟 |
| 6 | 2 h | 业务合并 + 流式/非流式双冒烟 |
| 7 | 1 h | 路径调整 |
| 8 | 30 min | 启动验证 |

总计 **~7.5 h**（不含 `refactoring-roadmap.md` 中 P0/P1 的其他工作）。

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

通过 = 这步完成；失败 = 回滚这步 commit，按报错定位。
