# 重命名清单

> 移动/重命名前后必须 grep 一遍 import；改名遵循"先建后删"原则——新建文件 + re-export 旧路径作为过渡，测试通过后再删旧文件。

## 1. 文件 / 模块重命名

| 旧路径 | 新路径 | 理由 |
|---|---|---|
| `src/models.py` | `src/domain/openai.py` | 明确是 OpenAI 协议，避免与 `schemas.py` 混淆 |
| `src/schemas.py` | `src/domain/credentials.py` | 命名"schemas"是 Pydantic 时代的过度泛用，文件内容是凭据/认证结构 |
| `src/logger.py` | `src/core/logging.py` | 与 stdlib `logging` 风格一致；`logger` 也常是实例名，做模块名易混 |
| `src/http_client.py` | `src/core/http_client.py` | 同上 |
| `src/anthropic_adapter.py` | `src/services/protocol_converters.py` + `src/domain/anthropic.py`（拆分） | 见 [03-key-splits.md §3.1](03-key-splits.md) |
| `src/codebuddy_api_client.py` | `src/providers/codebuddy/api_client.py` | 去掉冗余前缀（在 codebuddy/ 子包下 `codebuddy` 是冗余的） |
| `src/codebuddy_router.py` | `src/api/routers/codebuddy_openai.py` | 去掉 `codebuddy_` 前缀后**会与 `domain/openai.py` 撞名**；`codebuddy_openai.py` 揭示"上游是 CodeBuddy，API 形态是 OpenAI"——见 [§3 决策记录](#3-rationale项目特异的命名约定) |
| `src/codebuddy_auth_router.py` | `src/services/auth_flow.py` + `src/api/routers/oauth.py` | 拆出业务逻辑（详见 [03-key-splits.md §3.2](03-key-splits.md)） |
| `src/codebuddy_token_manager.py` | `src/providers/codebuddy/token_manager.py` | 同上 |
| `src/stream_handler.py` | `src/services/sse_stream.py`（部分并入 `chat_service.py`） | 名字更准确；合并后只剩纯流处理 |
| `src/request_processor.py` | `src/services/request_prep.py`（部分并入 `chat_service.py`） | 简短；`prep` 比 `processor` 含义更明确 |
| `src/usage_stats_manager.py` | `src/services/stats.py` | 去掉 `manager` 后缀 |
| `src/settings_router.py` | `src/api/routers/settings.py` | 入 `api/` |
| `src/frontend_router.py` | `src/api/routers/frontend.py` | 同上 |
| `src/anthropic_router.py` | `src/api/routers/anthropic.py` | 同上 |
| `src/auth.py` | `src/api/deps.py`（与 `dependencies.py` 合并） | 详见 [03-key-splits.md §3.3](03-key-splits.md) |
| `src/dependencies.py` | `src/api/deps.py`（并入） | 仅 17 行，合并 |
| `src/sse_utils.py` | **`src/services/sse_stream.py`**（**不拆分**） | 见 [03-key-splits.md §1](03-key-splits.md) 决策记录；该文件混合的不是"两个独立职责"，而是"通用 SSE 工具 + CodeBuddy 专有 OpenAI 输出转换"——后者与 `stream_handler.py` 紧耦合，强行拆分会制造层违规 |
| `src/keyword_replacer.py` | 并入 `src/services/protocol_converters.py`（主功能）+ `src/services/chat_service.py`（系统消息相关） | 66 行太短不值得独立成文件；归属见 [01-target-layout.md §4.4 决策](01-target-layout.md) |
| `config.py`（根） | `config.py`（根，保持不变）或 `src/core/config.py` | 详见 [05-out-of-scope.md §2](05-out-of-scope.md) |
| `web.py`（根） | `web.py`（5 行启动脚本）+ `src/main.py`（`create_app()`） | 详见 [05-out-of-scope.md §1](05-out-of-scope.md) |

## 2. 类 / 函数重命名

### 2.1 项目特异的命名整理（不是"反模式"）

> **重要前提**：本节列出的 `*_manager` / `*_processor` / `*_handler` 后缀重命名**不是**因为这些后缀在所有 Python 项目中都是反模式——Martin Fowler 的 *Refactoring* 一书使用 `Manager` 和 `Handler`；DDD 用 `*Service`；Java/Spring 生态广泛用 `*Processor`。这些都是可接受的选择。
>
> 本节的重命名**仅基于项目特异的理由**：
>
> 1. 现状下 `*_manager` / `*_handler` / `*_processor` / `*_adapter` 后缀的类**各自只做一件事**（计数器、连接器、请求预处理器、协议转换器）——后缀在**这个项目里**不增加信息
> 2. 同一类行为有 4 种不同后缀（`TokenManager` / `SSEConnectionManager` / `RequestProcessor` / `CodeBuddyStreamService`），缺乏一致性
> 3. 重命名目标是**统一**为"行为描述"，不是"消除某种公认坏味道"
>
> 如果你不同意这个项目特异判断，可以保留原名——这只是命名风格，不是结构正确性问题。

### 2.2 去除 `*_manager` 后缀

| 旧类名 | 新类名 | 理由 |
|---|---|---|
| `UsageStatsManager` | `UsageStats` | "manager" 是万金油后缀；类本身只是计数器 |
| `SSEConnectionManager` | `SseStream` 或 `StreamClient` | 同上；改为动词性命名 |
| `CodeBuddyTokenManager` | `TokenRotator` 或 `TokenPool` | 强调"轮换"行为，而不是抽象的"管理" |

### 2.3 去除 `*_processor` / `*_handler` 后缀

| 旧类名 | 新类名 / 命运 | 理由 |
|---|---|---|
| `RequestProcessor` | 并入 `ChatService`（作为方法） | 静态方法类本就不该存在；并入用例类后调用更自然 |
| `CodeBuddyStreamService` | 并入 `ChatService`（作为方法） | 与 `RequestProcessor` 总是成对调用，合并 |
| `StreamResponseAggregator` | `ResponseAccumulator` | 强调"累积"行为 |

### 2.4 去除 `*_adapter` 后缀

| 旧模块 | 新模块 | 理由 |
|---|---|---|
| `anthropic_adapter.py`（整文件） | `protocol_converters.py` | 改名为"协议转换器"——它做的是 OpenAI↔Anthropic 的双向纯函数转换，不是"适配某个 SDK" |

### 2.5 内部函数 / 工具重命名

| 旧名 | 新名 | 文件 |
|---|---|---|
| `_error_response` | `openai_error_response` | `api/responses.py`（公开，避免下划线前缀） |
| `format_sse_error` | `format_sse_error_chunk` | `services/sse_stream.py`（保持原文件整体搬迁） |
| `parse_sse_line` | `parse_sse_data_line` | 同上 |
| `OpenAICompatibilityConverter` | `OpenAIStreamEncoder` | 同上 |
| `validate_and_fix_tool_call_args` | `sanitize_tool_call_args` | 同上（"validate" 含义模糊） |
| `get_codebuddy_api_url` | `chat_completions_url` 或保持不变 | `services/sse_stream.py`（如果保留） |
| `_build_client_config` | `build_client_config` | `core/http_client.py`（去掉下划线，对外可用） |

## 3. Rationale（项目特异的命名约定）

为什么要做这一系列重命名？两个项目特异的事实：

### 3.1 后缀缺乏信息量

本项目现有的后缀分布：

| 后缀 | 出现次数 | 类 |
|---|---|---|
| `*Manager` | 3 | `UsageStatsManager`、`SSEConnectionManager`、`CodeBuddyTokenManager` |
| `*Service` | 1 | `CodeBuddyStreamService` |
| `*Processor` | 1 | `RequestProcessor` |
| `*Adapter` | 1 | `anthropic_adapter`（模块） |
| `*Handler` | 0 | — |

5 种不同后缀，但实际只做了"管理" / "处理" / "转换" 3 件事——后缀在**这个项目里**不传递额外信息，只传递作者的命名偏好。

### 3.2 行为可观察、可命名

`UsageStatsManager` 的实际行为 = "增加 / 减少 / 读计数器" → `UsageStats`（去后缀）即可。
`CodeBuddyTokenManager` 的实际行为 = "选下一个 token + 持久化" → `TokenRotator` / `TokenPool` 更精确。
`RequestProcessor` 的实际行为 = "parse_and_validate + prepare_payload" → 并入 `ChatService` 让"谁负责"一目了然。

## 4. 不重命名的（避免破坏外部约定）

| 名称 | 不改的理由 |
|---|---|
| `app`（FastAPI 实例名） | `web.py` 和 `Dockerfile` 都用 `web:app` 引用 |
| `router`（APIRouter 实例名） | 模块级统一命名惯例 |
| `security`（HTTPBearer 实例） | FastAPI 官方示例用名 |
| `lifecycle_manager`（AppLifecycleManager 实例） | `web.py` 的 lifespan 中直接 import |
| `logger`（loguru logger 实例） | `from .logger import logger` 是项目惯例 |
| `lifespan`（async context manager） | `web.py` 直接引用 |
| `app.state.*`（token_manager / api_client / usage_stats） | `dependencies.py` 直接读 `request.app.state.X` |

## 5. 命名风格统一建议

- **模块名**：全小写 + 下划线（`http_client.py`，不是 `httpClient.py`）
- **类名**：PascalCase（`TokenRotator`，不是 `token_rotator`）
- **实例名**：全小写 + 下划线（`http_client`，不是 `httpClient`）
- **常量**：UPPER_SNAKE（`MAX_RETRIES`，不是 `max_retries`）
- **私有**：模块级以下划线开头（`_http_client_pool`）
- **类型别名**：`PascalCase`（`MessageDict`），不要 `T` / `MessageT`
- **避免**：单字母变量（除 `i`/`j`/`e`/`x` 局部）、`data` / `info` / `item` 泛词、缩写（`cfg` → `config`，`mgr` → `manager` 直接去掉）

## 5. 命名迁移步骤

1. **新文件**用新名创建，复制代码
2. **新文件**保留对旧模块的兼容 import：`from src.legacy_module import *`（仅过渡期）
3. **更新所有 import** 为新路径
4. **运行** `ruff check . && mypy src/ && pytest`
5. **删除**旧文件
6. **再次运行**全套验证

每一步之间 git commit 一次，便于回滚。
