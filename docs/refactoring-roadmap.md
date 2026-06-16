# CodeBuddy2API 重构路线图

基于对项目所有源文件的全面审查，按紧急程度分为 P0–P3 四个阶段。每个阶段完成后项目都应处于可运行、可验证的状态。

---

## P0 — 安全与基础设施（立即修复）

这些问题会导致凭证泄露、构建失败或安全漏洞，必须最先处理。

### 0.1 添加 `.gitignore`

当前仓库没有任何 `.gitignore`，以下内容会被意外提交：

- `.env` — 包含真实密码
- `.codebuddy_creds/` — 包含 Bearer Token
- `config/config.json` — 包含运行时配置（可能含密码）
- `__pycache__/`、`.venv/`、`*.pyc`

**操作**：创建根目录 `.gitignore`，至少包含：

```gitignore
.env
.codebuddy_creds/
config/
.venv/
__pycache__/
*.pyc
.DS_Store
uv.lock
```

**验证**：`git status` 不再显示上述文件

### 0.2 清理已提交的敏感文件

`.env` 当前包含真实密码 `CODEBUDDY_PASSWORD=123123`。即使后续加 `.gitignore`，git 历史中仍会保留。

**操作**：
1. 将 `.env` 中的密码替换为占位符，或删除 `.env` 只保留 `.env.example`
2. 如果 `.env` 已被提交到 git 历史，执行 `git rm --cached .env` 并提交
3. 确保 `.env.example` 不包含真实密码

**验证**：`git log --all --full-history -- .env` 确认已清理

### 0.3 修复 Dockerfile 构建

`Dockerfile` 第 9 行 `COPY requirements.txt .` 和第 12 行 `pip install -r requirements.txt`，但项目使用 `uv` + `pyproject.toml`，**不存在 `requirements.txt`**。Docker 构建必然失败。

**操作**：将 Dockerfile 改为基于 `uv` 的构建：

```dockerfile
FROM python:3.11-slim
WORKDIR /app

# 安装 uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# 先复制依赖声明以利用 Docker 缓存
COPY pyproject.toml .
RUN uv sync --no-dev --no-install-project

# 再复制源码
COPY . .

RUN apt-get update && \
    apt-get install -y gosu && \
    rm -rf /var/lib/apt/lists/*

COPY entrypoint.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/entrypoint.sh
ENTRYPOINT ["entrypoint.sh"]

RUN useradd -m -u 1001 appuser
EXPOSE 8111
CMD ["uv", "run", "hypercorn", "web:app", "--bind", "0.0.0.0:8111"]
```

**验证**：`docker compose build` 成功

### 0.4 统一 SSL 验证入口

`SecurityConfig.get_ssl_verify()` (`src/codebuddy_router.py:50`) 直接 `os.getenv("CODEBUDDY_SSL_VERIFY")`，绕过了 `config.py` 的多层配置系统。这意味着：
- `config/config.json` 中设置 SSL 不会生效
- Web UI 修改 SSL 设置不会生效
- 与其他配置项的读取方式不一致

**操作**：
1. 将 `CODEBUDDY_SSL_VERIFY` 加入 `config.py` 的 `_DEFAULT_CONFIG`
2. 在 `config.py` 中添加 `get_ssl_verify() -> bool` 函数
3. 删除 `SecurityConfig` 类，改用 `from config import get_ssl_verify`
4. `HTTP_CLIENT_CONFIG` 不能在模块导入时求值（此时 config 可能未加载完毕），应改为延迟构建

**验证**：通过 Web UI 修改 SSL 设置后，`GET /api/settings` 返回更新后的值，且后续请求使用新值

### 0.5 凭据端点信息泄露

`GET /codebuddy/v1/credentials` (`src/codebuddy_router.py:728`) 返回 `token_preview`：

```python
"token_preview": f"{bearer_token[:10]}...{bearer_token[-4:]}"
```

Token 的首 10 位 + 末 4 位足以被用于暴力破解或信息侦察。

**操作**：移除 `token_preview` 字段，只保留 `has_token: bool`

**验证**：`GET /v1/credentials` 响应中不包含任何 token 片段

---

## P1 — 拆分巨石文件（最高技术风险）

`src/codebuddy_router.py` 有 845 行，承载了 6 种不同职责。这是整个项目最大的风险文件——任何改动都可能引发连锁 bug。

### 1.1 拆分 `codebuddy_router.py`

当前该文件包含：

| 职责 | 行号 | 应拆分到 |
|---|---|---|
| HTTP 客户端池 + 生命周期 | 69–111 | `src/http_client.py` |
| SSE 解析/格式化工具 | 122–202 | `src/sse_utils.py` |
| 工具调用参数修复 | 204–257 | `src/sse_utils.py` |
| OpenAI 兼容性转换器 | 137–188 | `src/openai_compat.py` |
| SSE 连接管理 + 重试 | 259–288 | `src/stream_handler.py` |
| 流式响应聚合器 | 290–426 | `src/stream_handler.py` |
| 流式/非流式服务 | 428–566 | `src/stream_handler.py` |
| 请求预处理 + 验证 | 568–608 | `src/request_processor.py` |
| 凭据获取辅助 | 610–628 | 已有 `auth.py` |
| API 路由端点 | 630–845 | 保留在 `codebuddy_router.py` |

**拆分后的 `codebuddy_router.py` 应只剩路由定义和端点处理**，预计 200 行以内。

**操作**：
1. 创建 `src/http_client.py` — 将 `get_http_client()`, `close_http_client()`, `lifecycle_manager`, `HTTP_CLIENT_CONFIG`, `_http_client_pool`, `_client_lock` 全部移入
2. 创建 `src/sse_utils.py` — 将 `parse_sse_line()`, `format_sse_error()`, `validate_and_fix_tool_call_args()` 移入
3. 创建 `src/openai_compat.py` — 将 `OpenAICompatibilityConverter` 移入
4. 创建 `src/stream_handler.py` — 将 `SSEConnectionManager`, `StreamResponseAggregator`, `CodeBuddyStreamService` 移入
5. 创建 `src/request_processor.py` — 将 `RequestProcessor` 移入
6. `codebuddy_router.py` 只保留路由 + `CredentialManager`（或将其移入 `auth.py`）
7. 更新 `web.py` 中的 import：`from src.http_client import lifecycle_manager`

**验证**：每个新模块可独立 import 无循环依赖；`python web.py` 启动正常；流式和非流式请求行为不变

### 1.2 消除重复的 `authenticate` 函数

`src/auth.py:11` 和 `src/codebuddy_auth_router.py:45` 各有一个 `authenticate` 函数，逻辑完全相同。`codebuddy_router.py` 导入的是 `auth.py` 版本，`codebuddy_auth_router.py` 定义了自己的版本。

**操作**：删除 `codebuddy_auth_router.py` 中的 `authenticate` 和 `security` 定义，统一使用 `from src.auth import authenticate`

**验证**：`grep -r "def authenticate" src/` 只返回一个结果

### 1.3 将 HTTP 客户端池移入 `codebuddy_api_client.py`

当前 `codebuddy_api_client.py` 定义了 API 客户端类，但 HTTP 客户端池和生命周期管理却放在了 `codebuddy_router.py` 中。这在逻辑上应该属于 API 客户端层。

**操作**：
1. 将 `get_http_client()`, `close_http_client()`, `lifecycle_manager` 等移入 `src/http_client.py`（或 `codebuddy_api_client.py`）
2. `codebuddy_api_client.py` 中的 `CodeBuddyAPIClient` 应复用同一个 HTTP 客户端池，而不是每次 `generate_codebuddy_headers` 时只生成 headers
3. 将实际的 HTTP 请求方法（POST /v2/chat/completions）封装到 `CodeBuddyAPIClient` 中，而不是让 router 直接调用 `client.stream()`

**验证**：`codebuddy_router.py` 不再直接使用 `httpx.AsyncClient`

### 1.4 消除硬编码的端点 URL

当前 CodeBuddy 的 base URL 在三个地方独立硬编码：

| 位置 | 值 |
|---|---|
| `config.py:26` | `https://www.codebuddy.cn` |
| `src/codebuddy_auth_router.py:23` | `https://www.codebuddy.cn` |
| `src/codebuddy_api_client.py:183` | `'Host': 'www.codebuddy.cn'`（header 中） |

如果用户修改 `CODEBUDDY_API_ENDPOINT`，认证路由和 header 中的 Host 不会跟着变。

**操作**：
1. `codebuddy_auth_router.py` 中的 `CODEBUDDY_BASE_URL` 改为从 config 读取
2. `generate_codebuddy_headers()` 中的 `Host` 和 `X-Domain` 改为从 config 的 endpoint 动态提取
3. 可添加辅助函数 `get_host_from_endpoint(endpoint: str) -> str`

**验证**：修改 `CODEBUDDY_API_ENDPOINT` 后，认证流程和请求 header 中的 Host 均使用新值

---

## P2 — 代码质量与类型安全

### 2.1 为内部数据引入结构化 Pydantic 模型

当前大量代码使用 `Dict[str, Any]` 传递凭据数据、token 数据、认证结果等。字段名靠约定，没有类型检查。例如：

- `credential['data']['bearer_token']` — 凭据数据结构无类型定义
- `token_data.get('access_token')` — token 数据结构无类型定义
- `poll_result.get('status')` — 认证结果无类型定义

**操作**：创建 `src/schemas.py`（不与 `models.py` 混淆，后者是 OpenAI API 模型），定义：

```python
class CredentialData(BaseModel):
    bearer_token: str
    user_id: Optional[str] = None
    created_at: Optional[int] = None
    expires_in: Optional[int] = None
    refresh_token: Optional[str] = None
    token_type: str = "Bearer"
    # ...

class AuthResult(BaseModel):
    success: bool
    status: str
    auth_state: Optional[str] = None
    # ...

class PollResult(BaseModel):
    status: Literal["pending", "success", "error", "unknown"]
    message: str
    token_data: Optional[TokenData] = None
    # ...
```

然后逐步替换 `Dict[str, Any]` 用法。`models.py` 中的 `CredentialInfo` 可以合并进来。

**验证**：`mypy src/` 无 `Dict[str, Any]` 相关的类型错误

### 2.2 解决配置的循环导入问题

当前 router 模块使用 lazy import（在函数内部 `from config import ...`）来规避循环导入。根本原因是 `config.py` 在模块级别执行 `load_config()`（第 153 行），这会在 import 链中触发副作用。

**操作**：
1. 将 `config.py` 中的 `load_config()` 改为显式调用（如 `init_config()`），不在模块级别自动执行
2. 在 `web.py` 的 lifespan 中调用 `init_config()`
3. 全局单例（`codebuddy_token_manager`、`codebuddy_api_client`）的创建推迟到 lifespan 中
4. Router 模块可以直接 `from config import get_xxx`，不再需要 lazy import

**验证**：`grep -r "from config import" src/` 显示所有 import 都在模块级别，无函数内 import

### 2.3 消除全局单例，改用 FastAPI 依赖注入

当前 3 个全局单例在模块级别创建：

```python
# codebuddy_token_manager.py:453
codebuddy_token_manager = CodeBuddyTokenManager()

# codebuddy_api_client.py:212
codebuddy_api_client = CodeBuddyAPIClient()

# usage_stats_manager.py:40
usage_stats_manager = UsageStatsManager()
```

问题：
- 无法为测试替换为 mock
- 创建时机不可控（import 时就执行）
- `CodeBuddyTokenManager.__init__` 会读文件系统，影响 import 速度

**操作**：使用 FastAPI 的 `Depends` + `app.state`：

```python
# 在 lifespan 中初始化
async def lifespan(app: FastAPI):
    app.state.token_manager = CodeBuddyTokenManager()
    app.state.api_client = CodeBuddyAPIClient()
    # ...

# 依赖注入
def get_token_manager(request: Request) -> CodeBuddyTokenManager:
    return request.app.state.token_manager
```

**验证**：所有 router 中的全局单例引用改为 `Depends(get_xxx)` 形式

### 2.4 添加 ruff 和 mypy 配置

当前 `pyproject.toml` 没有任何 `[tool.ruff]` 或 `[tool.mypy]` 配置。

**操作**：在 `pyproject.toml` 中添加：

```toml
[tool.ruff]
target-version = "py311"
line-length = 120

[tool.ruff.lint]
select = ["E", "F", "I", "W"]

[tool.mypy]
python_version = "3.11"
warn_return_any = true
warn_unused_configs = true
disallow_untyped_defs = true
```

然后逐步修复 `ruff check .` 和 `mypy src/` 报告的问题。

**验证**：`ruff check .` 和 `mypy src/` 零错误

### 2.5 统一日志和错误消息语言

当前代码中中英文混杂：
- `logger.info("CodeBuddy Router 启动中...")` — 中文
- `logger.error(f"CodeBuddy API错误: {status_code}")` — 中文
- `raise HTTPException(status_code=400, detail="Messages field is required")` — 英文
- `raise HTTPException(status_code=401, detail="没有可用的CodeBuddy凭证")` — 中文

**操作**：选择一种语言（建议英文用于日志和 API 错误，中文仅用于 Web UI 面向用户的文本），全局替换。

**验证**：`grep -rn "没有\|失败\|成功\|错误\|启动\|关闭" src/` 只返回 Web UI 相关的中文

### 2.6 消除硬编码的默认值

| 位置 | 硬编码值 | 问题 |
|---|---|---|
| `codebuddy_api_client.py:206` | `X-User-Id: b5be3a67-...` | 固定 user_id |
| `codebuddy_api_client.py:189` | `x-stainless-package-version: 5.10.1` | 版本号硬编码 |
| `codebuddy_api_client.py:199` | `X-IDE-Version: 1.0.7` | IDE 版本硬编码 |
| `codebuddy_auth_router.py:79` | `User-Agent: CLI/1.0.8` | 版本号与上面不一致 |
| `codebuddy_router.py:66` | `httpx.Timeout(300.0, connect=30.0)` | 超时不可配置 |

**操作**：将这些值提取为配置项或常量集中管理，版本号统一为项目版本或可配置值。

**验证**：修改配置后，请求 header 中的对应值跟着变化

---

## P3 — 进阶优化

### 3.1 前端工程化

`frontend/admin.html` 是 3078 行的单文件，包含 HTML + CSS + JS。难以维护和测试。

**操作**：
- 短期：添加注释标记，划分 HTML/CSS/JS 区域
- 长期：引入轻量前端构建（如 Vite + vanilla TS），或将 JS 逻辑拆分为独立模块
- 可考虑使用 Jinja2 模板替代纯静态 HTML（FastAPI 已内置支持）

### 3.2 请求限流与大小限制

当前无任何限流机制，单个客户端可以无限速调用。

**操作**：
- 添加 `slowapi` 或自定义中间件实现 IP/Token 维度的限流
- 在 FastAPI 中配置 `max_request_size` 防止超大请求体
- 可配置的限流参数（每分钟请求数等）

### 3.3 配置热重载完善

当前配置热重载存在以下限制：
- `HTTP_CLIENT_CONFIG` 在模块导入时求值一次，之后不会随配置更新
- `CodeBuddyAPIClient.__init__` 在创建时读取 endpoint，之后不会更新
- `_codebuddy_api_url` 和 `_available_models` 被 lazy cache，热更新后仍使用旧值

**操作**：
- HTTP 客户端池在配置变更时重建
- API 客户端每次请求时读取最新配置
- 清除 lazy cache 机制，改为直接读取 config（性能开销可忽略）

### 3.4 结构化日志与请求追踪

当前日志无法关联同一请求的多条日志记录。

**操作**：
- 添加请求 ID 中间件，将 request_id 注入 `contextvars`
- 日志格式中加入 request_id
- 可选：输出 JSON 格式日志便于日志聚合

### 3.5 凭据轮换线程安全

`CodeBuddyTokenManager` 使用同步代码 + 实例变量（`current_index`, `usage_count`），在多请求并发时存在竞态条件。

**操作**：
- 使用 `asyncio.Lock` 保护 `get_next_credential()` 的状态更新
- 或使用原子操作（`self.usage_count` 用 `threading.Atomic` 思路）

### 3.6 健康检查深化

当前 `/health` 只返回 `{"status": "healthy"}`，不检查上游连接性或凭据可用性。

**操作**：
- 添加 `/health/detail` 端点，检查：
  - 上游 CodeBuddy API 是否可达
  - 可用凭据数量
  - 最后一次成功请求时间

### 3.7 测试覆盖

当前零测试。每个 P1/P2 拆分步骤都应同步添加测试。

**操作**：
1. 创建 `tests/` 目录
2. 优先为以下模块添加单元测试：
   - `config.py` — 配置加载/保存/热重载
   - `codebuddy_token_manager.py` — 凭据轮换逻辑
   - `sse_utils.py` — SSE 解析
   - `openai_compat.py` — 格式转换
   - `stream_handler.py` — 流式聚合
3. 添加集成测试（使用 `httpx.AsyncClient` + `ASGITransport`）：
   - `/v1/chat/completions` 流式/非流式
   - 认证流程
   - 凭据 CRUD

---

## 执行顺序建议

```
P0.1 .gitignore        ─┐
P0.2 清理敏感文件        │── 可并行
P0.3 Dockerfile 修复     ─┘
       │
P0.4 SSL 统一入口 ──→ P0.5 凭据信息泄露
       │
P1.1 拆分 router       ──→ P1.2 消除重复 authenticate
       │                      │
P1.3 HTTP 客户端归位     ──→ P1.4 端点 URL 统一
       │
P2.1 结构化模型
P2.2 配置循环导入       ──→ P2.3 消除全局单例
P2.4 ruff/mypy 配置
P2.5 日志语言统一
P2.6 硬编码消除
       │
P3.x 进阶优化（按需选择）
```

每个阶段完成后应运行：
```bash
ruff check .
mypy .
pyright
pytest
python web.py  # 手动验证启动和基本功能
```
