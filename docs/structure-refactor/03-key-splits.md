# 关键拆分与合并决策

本节列出对现状有实质影响的 4 个拆分/合并决策。每个决策都给出"为什么"、"怎么拆"、"验证方法"。

## 1. `sse_utils.py` **不**拆分（决策修订）

### 1.1 原方案

原路线图提议把 `src/sse_utils.py`（107 行）拆为：

- `src/providers/codebuddy/sse.py`（CodeBuddy SSE 解析）
- `src/services/openai_compat.py`（OpenAI 兼容性转换）

### 1.2 评审发现：原方案是错的

仔细读 `sse_utils.py` 后发现：

| 函数 / 类 | 实际性质 | 谁在用 |
|---|---|---|
| `parse_sse_line` | **通用 SSE wire format**（任何 SSE 流都适用） | `stream_handler.py`、`anthropic_router.py` |
| `format_sse_error` | **通用 SSE 错误格式** | `stream_handler.py` |
| `SSE_HEADERS` | **通用 SSE 响应 header** | `stream_handler.py`、`anthropic_router.py` |
| `OpenAICompatibilityConverter.convert_sse_chunk_to_openai_format` | **CodeBuddy 专有的输出格式转换** | 仅 `stream_handler.py:224` |
| `validate_and_fix_tool_call_args` | **CodeBuddy 上游数据的修补** | 仅 `stream_handler.py` |

3 个通用函数 + 2 个 CodeBuddy 专有函数混在一个文件。

### 1.3 为什么不拆

如果按原方案拆：

- `parse_sse_line` / `SSE_HEADERS` 必须在 `providers/codebuddy/` 下（因为"sse.py 在 codebuddy/ 下"）
- 但 `anthropic_router.py` 也用 `SSE_HEADERS` ——这意味着 `api/routers/anthropic.py` 依赖 `providers/codebuddy/sse.py`
- **这是层违规**：`api` 不应依赖某个具体 provider

反过来：

- `OpenAICompatibilityConverter` 实际只在 `stream_handler.py`（即将迁到 `services/sse_stream.py`）里用——它是 "CodeBuddy → OpenAI" 的私有转换
- 放在 `services/openai_compat.py` 会暗示这是"通用 OpenAI 转换器"，但其实只针对 CodeBuddy 输出格式

### 1.4 决策修订

**保持 `sse_utils.py` 整体**，迁入 `src/services/sse_stream.py`：

```
src/services/sse_stream.py    # 107 行（保持不变）
  # 通用 SSE 部分
  - SSE_HEADERS
  - parse_sse_data_line         # 原 parse_sse_line（顺便重命名）
  - format_sse_error_chunk      # 原 format_sse_error

  # CodeBuddy → OpenAI 私有转换部分
  - OpenAIStreamEncoder         # 原 OpenAICompatibilityConverter
  - sanitize_tool_call_args     # 原 validate_and_fix_tool_call_args
```

文件内部用清晰的注释分两段，但**不**做文件级拆分。

### 1.5 验证

```bash
# 没有 codebuddy/sse.py
! test -f src/providers/codebuddy/sse.py

# 没有 openai_compat.py
! test -f src/services/openai_compat.py

# sse_utils 内容已迁入 sse_stream.py
grep -c "parse_sse_data_line\|format_sse_error_chunk\|OpenAIStreamEncoder" src/services/sse_stream.py  # ≥ 3
```

## 2. 拆分 `codebuddy_auth_router.py`（448 行 → 2 个文件）

### 2.1 现状

`codebuddy_auth_router.py` 把两件事压在一个文件：

- **业务**：`AuthStateManager`、PKCE 计算、HTTP 调 OAuth2 端点、轮询、错误处理
- **路由**：`@router.get("/auth/start")`、`@router.post("/auth/poll")`、`@router.get("/auth/callback")` 共 **3 个**端点定义

后果：业务逻辑没法单测（被路由绑定）、路由文件 448 行维护困难。

### 2.2 拆分方案

```
src/services/auth_flow.py    # 业务，~340 行
  class AuthFlowService:
      def __init__(self, http_client: httpx.AsyncClient, settings: Settings):
          self._last_auth_state: dict | None = None   # per-instance state
      async def start(self) -> AuthStartResult: ...
      async def poll(self, device_code: str) -> AuthPollResult: ...
      async def exchange(self, code: str) -> CredentialData: ...

src/api/routers/oauth.py     # 路由，~110 行
  router = APIRouter()

  @router.get("/auth/start")
  async def auth_start(auth_flow: AuthFlowService = Depends(get_auth_flow)):
      return await auth_flow.start()

  @router.post("/auth/poll")
  async def auth_poll(...): ...

  @router.get("/auth/callback")
  async def auth_callback(code: str, auth_flow: AuthFlowService = Depends(get_auth_flow)):
      return await auth_flow.exchange(code)
```

#### 关键警告：`_last_auth_state` 状态必须单例

`codebuddy_auth_router.py` 现有**模块级全局变量** `_last_auth_state`（L35 声明、L129 和 L153 mutate）。它用于在 `start()` 和 `poll()` 之间传递状态（避免重复 start 已经 in-flight 的流程）。

**错误做法**：`AuthFlowService` 默认实例化（per-request），导致每次 `poll` 都看到 `None`、逻辑退化为"重新 start"。

**正确做法**：

1. `AuthFlowService` 实例**单例**——通过 `app.state.auth_flow` + `get_auth_flow(request)` 注入
2. `_last_auth_state` 改为 `self._last_auth_state` 实例字段
3. 在 `web.py` 的 lifespan 中：

   ```python
   app.state.auth_flow = AuthFlowService(http_client, settings)
   ```

4. 在 `api/deps.py` 中：

   ```python
   def get_auth_flow(request: Request) -> AuthFlowService:
       return request.app.state.auth_flow
   ```

**对比 `ChatService`**：`ChatService` 是 per-request（无状态），`AuthFlowService` 是单例（有 `_last_auth_state` 状态）——两种模式都正确，看是否持有状态。

### 2.3 为什么这样拆

- `AuthFlowService` 业务可以单独 unit test（不需要起 FastAPI app）
- 路由只做"参数 → service → 响应"三件事，单文件 < 120 行
- `get_auth_flow` 进 `api/deps.py`，与现有 `get_token_manager` / `get_api_client` 一致
- 单例保证 `_last_auth_state` 状态在 `start()` → `poll()` 多次 HTTP 调用间保持

### 2.4 验证

```bash
grep -c "^async def\|^def" src/services/auth_flow.py    # 应 ≥ 5（业务方法）
grep -c "@router\." src/api/routers/oauth.py            # 应 = 3（start / poll / callback）
grep -rn "httpx\." src/api/routers/oauth.py             # 应返回 0（路由不直接调 HTTP）
```

## 3. 合并 `stream_handler.py` + `request_processor.py` → `chat_service.py`

### 3.0 关键警告：per-request 状态 vs 单例

**在合并前必须先明确以下事实**——评审发现原方案未指明这点：

| 对象 | 状态类型 | 后果 |
|---|---|---|
| `SSEConnectionManager` | **无状态**（`max_retries` / `retry_delay` 是不可变配置） | **模块级单例**（`sse_stream.py` 顶层 `_connection_manager = SSEConnectionManager()`）——所有请求共享，但**无状态所以安全** |
| `StreamResponseAggregator` | **4 个 mutable 字段**（`data` 字典含 `id/model/content/tool_calls/finish_reason/usage/system_fingerprint`、`tool_call_map`、`tool_call_order`、`current_tool_id`） | **必须 per-request 实例**——并发请求会互相覆盖 `tool_call_map`（即"哪个 index 映射到哪个 tool call"） |
| `RequestProcessor` | 全部 `@staticmethod` | 无状态，可直接 hoist |
| `CredentialManager` | 全部 `@staticmethod`，但调用 `token_manager` 实例方法 | 仍是静态，但持有外部依赖 |
| `CodeBuddyStreamService` | 持有 `self.connection_manager`（无状态）+ **当前实现是 `__init__` 每次新建**——per-request 模式 | 实质是 per-request |

**核心结论**：`ChatService` **不能**持有 `StreamResponseAggregator`。

错误示例（原方案草图）：

```python
# 错误：ChatService 单例化，aggregator 跨请求共享
class ChatService:
    def __init__(self, sse_stream: SseStream = Depends(get_sse_stream)):
        self.sse_stream = sse_stream  # 单例 → 跨请求状态污染
```

正确做法：

```python
# 正确：ChatService 无状态、per-request 实例化；aggregator 在方法内构造
class ChatService:
    """无状态编排器。每次请求通过 Depends 注入。"""
    def __init__(
        self,
        token_manager: CodeBuddyTokenManager,    # 单例（来自 app.state）
        api_client: CodeBuddyAPIClient,          # 单例
        stats: UsageStats,                        # 单例
    ): ...

    async def handle_chat(self, raw_body, ids) -> Response:
        chat_request = self._parse_request(raw_body)
        credential = await self._select_credential()
        headers = self._api_client.build_headers(credential, ids)
        payload = self._prepare_payload(chat_request)
        self._stats.record_model_usage(payload["model"])
        # ↓ 关键：aggregator 在方法内 new，绝不放 __init__
        aggregator = StreamResponseAggregator()
        # ↓ connection_manager 是模块级单例（在 services/sse_stream.py 顶层）
        # 持重试配置（max_retries / retry_delay）但无 mutable 状态，可安全共享
        if chat_request.stream:
            return StreamingResponse(
                self._stream_with_aggregator(payload, headers, aggregator, _connection_manager),
                ...
            )
        return await self._collect_with_aggregator(payload, headers, aggregator, _connection_manager)
```

在 `api/deps.py` 中：

```python
def get_chat_service(
    token_manager = Depends(get_token_manager),
    api_client = Depends(get_api_client),
    stats = Depends(get_usage_stats),
) -> ChatService:
    """ChatService 是无状态的，但每次请求新建一个实例。"""
    return ChatService(token_manager, api_client, stats)
```

FastAPI 每次请求重新调用 `get_chat_service`，所以"无状态类 + per-request 注入"是自然组合。`StreamResponseAggregator` 在 `ChatService` 方法内 `__init__`，**绝不**放到 `ChatService.__init__` 里。

### 3.1 现状

两个文件 + 三个类，调用链中**总是**一起出现：

```python
# codebuddy_router.py
chat_request = RequestProcessor.parse_and_validate_request(raw_body)  # request_processor
credential = await CredentialManager.get_valid_credential(token_manager)
headers = api_client.generate_codebuddy_headers(...)
payload = RequestProcessor.prepare_payload(chat_request)              # request_processor
service = CodeBuddyStreamService()                                    # stream_handler
if chat_request.stream:
    return await service.handle_stream_response(payload, headers)
else:
    result = await service.handle_non_stream_response(payload, headers)
```

- `RequestProcessor` 是**纯静态方法类**——本不该作为类存在
- `CodeBuddyStreamService` 每次 `chat_completions` 都要 `__init__` 一遍（per-request 模式）

### 3.2 合并方案

```
src/services/chat_service.py    # 业务用例，~250 行
  class ChatService:                                 # 无状态、per-request 实例
      def __init__(self, token_manager, api_client, stats): ...

      async def handle_chat(
          self,
          raw_body: dict,
          conversation_ids: ConversationIds,
      ) -> Response:
          chat_request = self._parse_request(raw_body)        # 原 RequestProcessor
          credential = await self._select_credential()
          headers = self._api_client.build_headers(...)
          payload = self._prepare_payload(chat_request)
          self._stats.record_model_usage(payload["model"])
          if chat_request.stream:
              return await self._handle_streaming(payload, headers)
          else:
              return await self._handle_blocking(payload, headers)

      def _parse_request(self, raw_body): ...                 # 静态等价
      def _prepare_payload(self, chat_request): ...
      async def _select_credential(self): ...
      async def _handle_streaming(self, payload, headers, connection): ...   # 内部 new aggregator
      async def _handle_blocking(self, payload, headers, connection): ...    # 内部 new aggregator
```

### 3.3 为什么这样合并

- 静态方法类 `RequestProcessor` 是反模式——它应该是一个用例类的方法
- `StreamResponseAggregator` 状态必须 per-request（见 §3.0），不能由 `ChatService` 持有
- 合并后，调用方 `routers/codebuddy_openai.py` 变成 5 行：

```python
@router.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    chat: ChatService = Depends(get_chat_service),
    _token: str = Depends(authenticate),
):
    return await chat.handle_chat(await request.json(), ConversationIds.from_request(request))
```

### 3.4 验证

```bash
grep -rn "RequestProcessor\|CodeBuddyStreamService" src/ tests/  # 应返回 0
grep -c "self\._aggregator\|self\._connection_manager" src/services/chat_service.py  # 应为 0（绝不放 __init__）
grep -c "aggregator = StreamResponseAggregator" src/services/chat_service.py  # ≥ 1（per-request 构造）
grep -c "_connection_manager" src/services/sse_stream.py  # ≥ 1（模块级单例）
grep -c "_connection_manager" src/services/chat_service.py  # 0（不在 chat_service 内单例化）
pytest tests/services/test_chat_service.py -v  # 集成测试流式 + 非流式两条路径
# 重点：并发 2 个流式请求，验证 tool_call_map 不互相覆盖（StreamResponseAggregator 字段）
```

## 4. 合并 `auth.py` + `dependencies.py` → `api/deps.py`

### 4.1 现状

- `auth.py`（46 行）：`HTTPBearer security` + `authenticate` + `authenticate_anthropic`
- `dependencies.py`（17 行）：`get_token_manager` / `get_api_client` / `get_usage_stats`

两个文件都是 FastAPI `Depends` 相关，分散在两处。

### 4.2 合并方案

```
src/api/deps.py    # 63 行
  security = HTTPBearer(auto_error=False)

  def authenticate(credentials=Depends(security)) -> str: ...
  def authenticate_anthropic(request: Request) -> str: ...

  def get_token_manager(request: Request) -> CodeBuddyTokenManager: ...
  def get_api_client(request: Request) -> CodeBuddyAPIClient: ...
  def get_usage_stats(request: Request) -> UsageStats: ...

  def get_chat_service(
      token_manager = Depends(get_token_manager),
      api_client = Depends(get_api_client),
      stats = Depends(get_usage_stats),
      sse_stream = Depends(get_sse_stream),
  ) -> ChatService: ...

  def get_auth_flow(request: Request) -> AuthFlowService: ...
```

### 4.3 为什么这样合并

- 都是 FastAPI 依赖注入，凑一起便于一眼看完所有 `Depends` 工厂
- `get_chat_service` 这样的"复合依赖"放在 `deps.py` 也很自然
- `core/` 保持纯净——不再 import `auth.py`，意味着 `core/` **完全不依赖** FastAPI

### 4.4 验证

```bash
grep -rn "from src.auth\|from src.dependencies" src/ tests/  # 应返回 0
grep -rn "from src.api.deps" src/  # 应有命中
```

## 5. 拆分 `anthropic_adapter.py`（303 行 → 2 个文件）

### 5.1 现状

`anthropic_adapter.py` 是一个 303 行的纯函数文件，做了 3 件事：

1. Pydantic 模型定义（如有）— 实际**没有**，全是 `Dict[str, Any]`
2. OpenAI → Anthropic 请求转换（`openai_to_anthropic_request`）
3. Anthropic → OpenAI 响应/流转换（`anthropic_response_to_openai`、`anthropic_stream_to_openai`、工具调用 JSON 修补等）

后果：协议模型没有类型化，转换函数难单测（没有明确的输入输出契约）。

### 5.2 拆分方案

```
src/domain/anthropic.py    # 协议模型，~80 行
  class TextBlock(BaseModel): ...
  class ToolUseBlock(BaseModel): ...
  class ToolResultBlock(BaseModel): ...
  class MessagesRequest(BaseModel): ...
  class MessagesResponse(BaseModel): ...

src/services/protocol_converters.py    # 纯函数转换，~220 行
  def openai_to_anthropic_request(openai_body: dict) -> dict: ...
  def anthropic_response_to_openai(resp: MessagesResponse) -> ChatCompletionResponse: ...
  def anthropic_stream_to_openai(anthropic_chunk: dict) -> ChatCompletionChunk: ...
  def _fix_tool_use_json(content: list) -> list: ...
```

### 5.3 为什么这样拆

- `domain/anthropic.py` 是"协议定义"——属于 Pydantic 模型层
- `protocol_converters.py` 是"纯函数转换"——属于业务用例层
- 类型化后，`protocol_converters` 可以用 mypy 严格检查，工具调用 JSON 修补的 bug 更容易发现

### 5.4 验证

```bash
grep -rn "Dict\[str, Any\]" src/services/protocol_converters.py  # 应大幅减少
pytest tests/services/test_protocol_converters.py -v  # 覆盖每个转换函数
mypy src/services/protocol_converters.py  # 零错误
```

## 6. 不拆 / 不合并的（保持独立）

| 模块 | 不动它的理由 |
|---|---|
| `usage_stats_manager.py`（→ `services/stats.py`） | 仅 42 行，职责单一（计数器）；与 chat_service 无强耦合 |
| `keyword_replacer.py` | 66 行，职责单一（文本替换）；改动面小，作为独立 service 便于单测 |
| `codebuddy_api_client.py` | 206 行，做"消息格式转换 + header 生成"两件事，相关性高，**不**建议拆；如未来加其他厂商可下沉 `providers/codebuddy/` |
| `codebuddy_token_manager.py` | 460 行，**略大但职责单一**（凭据加载/轮换/持久化），拆分风险大于收益；可在重构后视情况再拆 |
| `anthropic_router.py` | 505 行，**看起来大但内聚**（Anthropic 路由）；拆分会破坏请求→流→响应的连贯性 |

## 7. 拆分 / 合并的总体原则

1. **先看调用频率**：如果两个类**总是**一起被调用，倾向合并
2. **再看职责单一性**：如果一个类用 `*Manager` / `*Processor` 命名且只做一件事，倾向去后缀而非拆分
3. **最后看测试便利性**：能拆出来独立单测就拆，拆不开就别硬拆
4. **避免拆了又合**：单步迁移时只做"移动路径"或"合并"或"拆分"中**一件**事，git diff 越清晰越好 review
