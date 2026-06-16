# 关键拆分与合并决策

本节列出对现状有实质影响的 4 个拆分/合并决策。每个决策都给出"为什么"、"怎么拆"、"验证方法"。

## 1. 拆分 `sse_utils.py`（107 行 → 2 个文件）

### 1.1 现状

`sse_utils.py` 做了两件不相关的事：

- **CodeBuddy SSE 协议解析**：`parse_sse_line`、`format_sse_error`、`SSE_HEADERS`（用于解析 CodeBuddy 上游返回的私有 SSE 格式）
- **OpenAI 兼容性转换**：`OpenAICompatibilityConverter`、`validate_and_fix_tool_call_args`（把 CodeBuddy 输出翻译成 OpenAI 兼容格式）

前者是 provider-specific，后者是 protocol-level——两个不同的关注点混在一个文件里。

### 1.2 拆分方案

```
src/providers/codebuddy/sse.py     # 22 行
  - parse_sse_data_line
  - format_sse_error_chunk
  - SSE_HEADERS

src/services/openai_compat.py      # 85 行
  - OpenAIStreamEncoder            # 原 OpenAICompatibilityConverter
  - sanitize_tool_call_args        # 原 validate_and_fix_tool_call_args
```

### 1.3 为什么这样拆

- `parse_sse_data_line` 解析的是 CodeBuddy 私有格式，**不**会被 Anthropic 路由用到——放 `providers/codebuddy/`
- `OpenAIStreamEncoder` 是"把任意上游输出翻译成 OpenAI 流式格式"的通用转换器，未来如果加其他 provider 输出，理论上可以复用——放 `services/`

### 1.4 验证

```bash
grep -rn "from src.sse_utils" src/ tests/  # 应返回 0 行
grep -rn "parse_sse_line\|format_sse_error" src/providers/codebuddy/sse.py  # 应有命中
grep -rn "OpenAIStreamEncoder\|sanitize_tool_call_args" src/services/openai_compat.py  # 应有命中
```

## 2. 拆分 `codebuddy_auth_router.py`（448 行 → 2 个文件）

### 2.1 现状

`codebuddy_auth_router.py` 把两件事压在一个文件：

- **业务**：`AuthStateManager`、PKCE 计算、HTTP 调 OAuth2 端点、轮询、错误处理
- **路由**：`@router.get("/auth/start")`、`@router.get("/auth/poll")` 等端点定义

后果：业务逻辑没法单测（被路由绑定）、路由文件 448 行维护困难。

### 2.2 拆分方案

```
src/services/auth_flow.py    # 业务，~340 行
  class AuthFlowService:
      def __init__(self, http_client: httpx.AsyncClient, settings: Settings): ...
      async def start(self) -> AuthStartResult: ...
      async def poll(self, device_code: str) -> AuthPollResult: ...
      async def exchange(self, code: str) -> CredentialData: ...

src/api/routers/oauth.py     # 路由，~110 行
  router = APIRouter()

  @router.get("/auth/start")
  async def auth_start(auth_flow: AuthFlowService = Depends(get_auth_flow)):
      return await auth_flow.start()

  @router.get("/auth/poll")
  async def auth_poll(...): ...
```

### 2.3 为什么这样拆

- `AuthFlowService` 业务可以单独 unit test（不需要起 FastAPI app）
- 路由只做"参数 → service → 响应"三件事，单文件 < 120 行
- `get_auth_flow` 进 `api/deps.py`，与现有 `get_token_manager` / `get_api_client` 一致

### 2.4 验证

```bash
grep -c "^async def\|^def" src/services/auth_flow.py    # 应 ≥ 5（业务方法）
grep -c "@router\." src/api/routers/oauth.py            # 应 ≤ 5（端点）
grep -rn "httpx\." src/api/routers/oauth.py             # 应返回 0（路由不直接调 HTTP）
```

## 3. 合并 `stream_handler.py` + `request_processor.py` → `chat_service.py`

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
- `CodeBuddyStreamService` 每次 `chat_completions` 都要 `__init__` 一遍

### 3.2 合并方案

```
src/services/chat_service.py    # 业务用例，~250 行
  class ChatService:
      def __init__(
          self,
          token_manager: CodeBuddyTokenManager,
          api_client: CodeBuddyAPIClient,
          stats: UsageStats,
          sse_stream: SseStream,                # 注入，便于测试
      ): ...

      async def handle_chat(
          self,
          raw_body: dict,
          conversation_ids: ConversationIds,
      ) -> Response:
          chat_request = self._parse(raw_body)             # 原 RequestProcessor
          credential = await self._token_manager.get_valid()
          headers = self._api_client.build_headers(...)
          payload = self._prepare_payload(chat_request)
          self._stats.record_model_usage(payload["model"])
          if chat_request.stream:
              return await self._sse_stream.stream(payload, headers)
          else:
              return await self._sse_stream.collect(payload, headers)
```

### 3.3 为什么这样合并

- 静态方法类 `RequestProcessor` 是反模式——它应该是一个用例类的方法
- `CodeBuddyStreamService` 每次新建实例是浪费
- 合并后，调用方 `routers/openai.py` 变成 5 行：

```python
@router.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    chat: ChatService = Depends(get_chat_service),
    _token: str = Depends(authenticate),
):
    return await chat.handle_chat(await request.json(), ...)
```

### 3.4 验证

```bash
grep -rn "RequestProcessor" src/ tests/  # 应返回 0
grep -rn "CodeBuddyStreamService" src/ tests/  # 应返回 0
grep -c "def " src/services/chat_service.py  # 应 5-10 个方法
pytest tests/services/test_chat_service.py -v  # 集成测试流式 + 非流式两条路径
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
