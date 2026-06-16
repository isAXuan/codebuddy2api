# 目标目录结构

按**职责分层**，而不是按文件类型切分。每一层有明确的"它能依赖谁"。

## 1. 目标树

```
codebuddy2api/
├── pyproject.toml
├── web.py                       # 应用入口（保持现状，但内部 create_app() 抽到 src/main.py）
├── config.py                    # 配置（保持根目录）
│
├── src/
│   ├── __init__.py
│   │
│   ├── core/                    # 框架无关的基础设施
│   │   ├── __init__.py
│   │   ├── config.py            # 备选：从根 config.py 迁入（不强制，见 05-out-of-scope.md）
│   │   ├── logging.py           # 现 src/logger.py
│   │   ├── http_client.py       # 现 src/http_client.py
│   │   └── errors.py            # 新增：统一异常类型（替代散落的 HTTPException 字符串）
│   │
│   ├── domain/                  # 业务数据结构（无 IO、无第三方）
│   │   ├── __init__.py
│   │   ├── openai.py            # 现 src/models.py（OpenAI 协议）
│   │   ├── anthropic.py         # 新增：从 anthropic_adapter 提取的请求/响应模型
│   │   ├── credentials.py       # 现 src/schemas.py 中凭据/认证部分
│   │   └── settings.py          # 新增：配置项 Pydantic 模型（替代 Dict[str, Any]）
│   │
│   ├── providers/               # 第三方 API 适配（一个目录一个上游）
│   │   ├── __init__.py
│   │   ├── codebuddy/
│   │   │   ├── __init__.py
│   │   │   ├── api_client.py    # 现 src/codebuddy_api_client.py
│   │   │   ├── auth.py          # 现 src/codebuddy_auth_router.py 中的 OAuth2 业务逻辑
│   │   │   ├── token_manager.py # 现 src/codebuddy_token_manager.py
│   │   │   └── sse.py           # 现 src/sse_utils.py 中 CodeBuddy SSE 解析部分
│   │   └── anthropic.py         # 新增：Anthropic 协议（纯模型，不调用 API）
│   │
│   ├── services/                # 业务用例（组合 domain + providers）
│   │   ├── __init__.py
│   │   ├── chat_service.py      # 新增：合并 stream_handler + request_processor
│   │   ├── sse_stream.py        # 现 src/stream_handler.py（合并后只剩纯流处理）
│   │   ├── request_prep.py      # 现 src/request_processor.py（合并后只剩纯请求预处理）
│   │   ├── protocol_converters.py  # 现 src/anthropic_adapter.py（纯函数，跨 provider 协议转换）
│   │   ├── auth_flow.py         # 新增：codebuddy_auth_router 的业务逻辑
│   │   └── stats.py             # 现 src/usage_stats_manager.py
│   │
│   ├── api/                     # HTTP 边界（FastAPI 路由 + 依赖）
│   │   ├── __init__.py
│   │   ├── deps.py              # 现 src/auth.py + src/dependencies.py 合并
│   │   ├── responses.py         # 新增：_error_response 等统一响应工厂
│   │   └── routers/
│   │       ├── __init__.py
│   │       ├── openai.py        # 现 src/codebuddy_router.py
│   │       ├── anthropic.py     # 现 src/anthropic_router.py
│   │       ├── oauth.py         # 现 src/codebuddy_auth_router.py（仅保留 @router 端点）
│   │       ├── settings.py      # 现 src/settings_router.py
│   │       └── frontend.py      # 现 src/frontend_router.py
│   │
│   └── main.py                  # 新增：create_app() 工厂（从 web.py 抽出）
│
├── tests/
│   ├── core/                    # test_config.py / test_logging.py / test_http_client.py
│   ├── domain/                  # test_openai_models.py / test_credentials.py
│   ├── providers/codebuddy/     # test_api_client.py / test_token_manager.py / test_sse.py
│   ├── services/                # test_chat_service.py / test_protocol_converters.py
│   └── api/                     # test_openai_router.py / test_oauth_router.py（集成测试）
│
└── docs/
    ├── refactoring-roadmap.md   # 已有：bug / 安全 / 配置 / 日志 / 硬编码
    └── structure-refactor/      # 本目录：结构 / 命名 / 分层
```

## 2. 4 层的依赖方向（强制约束）

```
api  →  services  →  providers
  │        │             │
  │        │             │
  └────────┴──→  domain ←┘
  │
  └─────→  core  ←───────  （core 可被任何层依赖，反向不允许）
```

- **api** 只能依赖 services / domain / core
- **services** 只能依赖 providers / domain / core
- **providers** 只能依赖 domain / core（不允许依赖 services / api）
- **domain** 只依赖 core（不依赖任何 IO 库、不依赖 FastAPI）
- **core** 不依赖任何上层（不依赖 FastAPI、不依赖 SDK）

> 检查方法：迁移完成后，对每个 `providers/` 下的文件 `grep` import，应该**看不到** `from src.api` 或 `from src.services`。

## 3. 各层内容与边界

### 3.1 `core/` — 框架无关的基础设施

- `logging.py`：loguru 配置，定义 `logger` 名字、格式、handler
- `http_client.py`：httpx 池、生命周期、超时配置
- `errors.py`（新增）：定义 `APIError`、`UpstreamError`、`AuthError` 等统一异常 + `to_http_exception()` 转换器
- `config.py`（可选迁移）：配置加载 / 持久化

边界：这一层是 Python 工具箱，理论上可以单独抽出来给别的项目用。

### 3.2 `domain/` — 业务数据结构

- `openai.py`：`ChatCompletionRequest`、`ChatCompletionResponse`、各类 `*Choice` / `*Chunk` / `ModelInfo`
- `anthropic.py`（从 `anthropic_adapter.py` 抽）：`MessagesRequest`、`TextBlock`、`ToolUseBlock`、`MessagesResponse` 等 Pydantic 模型
- `credentials.py`：`CredentialData`、`CredentialListItem`、`AuthStartResult`、`AuthPollResult`
- `settings.py`（新增）：`_DEFAULT_CONFIG` 的 Pydantic 化（`ServerSettings`、`UpstreamSettings`），让 `config.py` 不再返回 `Dict[str, Any]`

边界：这一层**不**做 IO、**不**调任何 HTTP、**不**引入 `httpx` / `fastapi` / `requests`。所有依赖通过 `__init__.py` 显式列出。

### 3.3 `providers/` — 第三方 API 适配

一个子目录对应一个上游。**目前只有 codebuddy/**，未来可能扩展（其他厂商/官方 API）：

- `codebuddy/api_client.py`：CodeBuddy 协议消息转换（OpenAI → CodeBuddy）、header 生成、实际 HTTP 请求
- `codebuddy/auth.py`：OAuth2 PKCE 业务逻辑（HTTP 调用设备授权端点）
- `codebuddy/token_manager.py`：凭据文件读写、轮换、状态持久化
- `codebuddy/sse.py`：CodeBuddy 私有 SSE 协议的解析

边界：这一层**不**做业务编排，**不**知道路由存在，**不**抛出 HTTPException（抛 `core/errors.py` 里的领域异常）。

### 3.4 `services/` — 业务用例

每个文件对应一个用例（use case）：

- `chat_service.py`：聊天请求的完整编排——验证 → 拿凭证 → 生成 header → 调 upstream → 聚合流 → 统计
- `sse_stream.py`：SSE 连接管理（重试）+ 流式响应聚合
- `request_prep.py`：请求体解析 / 验证 / 转换为 provider payload
- `protocol_converters.py`：跨 provider 的纯函数协议转换（OpenAI ↔ Anthropic）
- `auth_flow.py`：OAuth2 流程的端到端业务（start / poll / callback）
- `stats.py`：使用统计

边界：这一层**不**知道 FastAPI 存在（不直接返回 Response，由 api 层包装），**不**做协议转换之外的 HTTP。

### 3.5 `api/` — HTTP 边界

唯一可以 `import fastapi` 的层：

- `deps.py`：FastAPI `Depends` 工厂（`authenticate`、`get_token_manager`、`get_api_client`、`get_stats`）
- `responses.py`：统一响应工厂（`_error_response` 等）
- `routers/openai.py`：`/v1/chat/completions`、`/v1/models`、`/v1/credentials`
- `routers/anthropic.py`：`/v1/messages`
- `routers/oauth.py`：`/auth/start`、`/auth/poll`
- `routers/settings.py`：`/api/settings`、`/api/stats`
- `routers/frontend.py`：挂载 `admin.html`

边界：路由只做三件事——**解析参数、调 service、返回响应**。所有超过 10 行的逻辑都属于 service。

## 4. `main.py` 与 `web.py` 的关系

- `src/main.py`：定义 `create_app() -> FastAPI`，做 lifespan、CORS、router 挂载
- `web.py`：5 行启动脚本——`from src.main import create_app; from src.core.config import get_server_host, get_server_port; ...`

这样：
- 测试可以用 `create_app()` 拿到隔离的实例
- `Dockerfile` 改为 `CMD ["uv", "run", "hypercorn", "src.main:app", ...]`，但与 `uv run hypercorn web:app` 等价（通过 `web.py` 末尾转发）

> 注：本次重构**不强制**改 `Dockerfile` / `web.py`——`web.py` 在根目录启动的模式保留，`create_app()` 作为内部 API 暴露在 `src/main.py` 中（详见 [05-out-of-scope.md](05-out-of-scope.md)）。

## 5. 与现状的对照

| 现状 | 目标 | 行数大致不变 |
|---|---|---|
| `src/logger.py` | `src/core/logging.py` | 是（仅 import 改名） |
| `src/http_client.py` | `src/core/http_client.py` | 是 |
| `src/models.py` | `src/domain/openai.py` | 是 |
| `src/schemas.py` | `src/domain/credentials.py` | 是 |
| `src/codebuddy_api_client.py` | `src/providers/codebuddy/api_client.py` | 是 |
| `src/codebuddy_token_manager.py` | `src/providers/codebuddy/token_manager.py` | 是 |
| `src/codebuddy_auth_router.py` | `src/services/auth_flow.py` + `src/api/routers/oauth.py` | 是（拆分） |
| `src/codebuddy_router.py` | `src/api/routers/openai.py` | 是 |
| `src/anthropic_adapter.py` | `src/services/protocol_converters.py` + `src/domain/anthropic.py` | 是（拆分） |
| `src/anthropic_router.py` | `src/api/routers/anthropic.py` | 是 |
| `src/stream_handler.py` | `src/services/sse_stream.py`（部分并入 chat_service） | 减少（合并） |
| `src/request_processor.py` | `src/services/request_prep.py`（部分并入 chat_service） | 减少（合并） |
| `src/settings_router.py` | `src/api/routers/settings.py` | 是 |
| `src/frontend_router.py` | `src/api/routers/frontend.py` | 是 |
| `src/usage_stats_manager.py` | `src/services/stats.py` | 是 |
| `src/auth.py` + `src/dependencies.py` | `src/api/deps.py` | 是（合并） |
| `src/sse_utils.py` | `src/providers/codebuddy/sse.py` + `src/services/openai_compat.py` | 是（拆分） |
| `src/keyword_replacer.py` | `src/services/keyword_replacer.py`（或并入 `protocol_converters.py`） | 待定 |
| `src/__init__.py`（空） | `src/core/`, `src/domain/`, `src/providers/`, `src/services/`, `src/api/` 各放空 `__init__.py` | 净增 |
| — | `src/main.py`（新增 `create_app`） | 新增 ~30 行 |
| — | `src/core/errors.py`（新增领域异常） | 新增 ~50 行 |
| — | `src/domain/anthropic.py`（从 adapter 抽 Pydantic 模型） | 新增 ~80 行 |
| — | `src/domain/settings.py`（Pydantic 化配置） | 新增 ~60 行 |
| `web.py`（118 行） | `web.py`（5 行）+ `src/main.py`（~30 行） | 净减 |
| `config.py`（184 行） | `config.py`（不变）或 `src/core/config.py` | 不变 |

行数总量基本守恒（净增 100–200 行用于新结构的样板和新增的领域异常 / 协议模型），可读性显著提升。
