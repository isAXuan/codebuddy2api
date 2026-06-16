# CodeBuddy2API

## 启动服务

一切准备就绪后，再次运行启动脚本即可启动服务：

**Windows:**
```bash
start.bat
```

**直接运行:**
```bash
# 确保你已在虚拟环境中 (source venv/bin/activate)
python web.py
```

服务启动后，你就可以开始使用了！

## ⚙️ API 使用

### 认证

所有对本服务的 API 请求，都需要在 HTTP 请求头中包含你在 `.env` 文件里设置的 `CODEBUDDY_PASSWORD` 作为 Bearer Token。

`Authorization: Bearer your_secret_password_for_this_service`

### 客户端集成示例

你可以将任何支持 OpenAI API 的客户端指向本服务。

**Python 客户端:**
```python
import openai

client = openai.OpenAI(
    api_key="your_secret_password_for_this_service",
    base_url="http://127.0.0.1:8111/codebuddy/v1"
)

# 非流式请求
response = client.chat.completions.create(
    model="deepseek-v4-pro",
    messages=[
        {"role": "user", "content": "你好，2+2等于几？"}
    ]
)
print(response.choices[0].message.content)

# 流式请求
stream = client.chat.completions.create(
    model="deepseek-v4-pro",
    messages=[
        {"role": "user", "content": "写一个Python的Hello World脚本"}
    ],
    stream=True
)
for chunk in stream:
    print(chunk.choices[0].delta.content or "", end="")

```

**curl 命令行示例 (OpenAI 格式):**
```bash
# 非流式请求
curl -X POST "http://127.0.0.1:8111/codebuddy/v1/chat/completions" \
  -H "Authorization: Bearer your_secret_password_for_this_service" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-v4-pro",
    "messages": [
      {"role": "user", "content": "Hello, what is 2+2?"}
    ]
  }'

# 流式请求
curl -X POST "http://127.0.0.1:8111/codebuddy/v1/chat/completions" \
  -H "Authorization: Bearer your_secret_password_for_this_service" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-v4-pro",
    "messages": [
      {"role": "user", "content": "Write a Python hello world script"}
    ],
    "stream": true
  }'
```

**curl 命令行示例 (Anthropic 格式):**
```bash
# 非流式请求
curl -X POST "http://127.0.0.1:8111/codebuddy/v1/messages" \
  -H "x-api-key: your_secret_password_for_this_service" \
  -H "anthropic-version: 2023-06-01" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-v4-pro",
    "max_tokens": 4096,
    "messages": [
      {"role": "user", "content": "Hello, what is 2+2?"}
    ]
  }'

# 非流式请求（带系统提示）
curl -X POST "http://127.0.0.1:8111/codebuddy/v1/messages" \
  -H "x-api-key: your_secret_password_for_this_service" \
  -H "anthropic-version: 2023-06-01" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-v4-pro",
    "max_tokens": 4096,
    "system": "You are a helpful assistant that speaks concisely.",
    "messages": [
      {"role": "user", "content": "Explain quantum computing in one sentence."}
    ]
  }'

# 流式请求
curl -X POST "http://127.0.0.1:8111/codebuddy/v1/messages" \
  -H "x-api-key: your_secret_password_for_this_service" \
  -H "anthropic-version: 2023-06-01" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-v4-pro",
    "max_tokens": 4096,
    "stream": true,
    "messages": [
      {"role": "user", "content": "Write a Python hello world script"}
    ]
  }'

# 带工具调用的请求
curl -X POST "http://127.0.0.1:8111/codebuddy/v1/messages" \
  -H "x-api-key: your_secret_password_for_this_service" \
  -H "anthropic-version: 2023-06-01" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-v4-pro",
    "max_tokens": 4096,
    "tools": [
      {
        "name": "get_weather",
        "description": "Get the current weather in a given location",
        "input_schema": {
          "type": "object",
          "properties": {
            "location": {"type": "string", "description": "City name"}
          },
          "required": ["location"]
        }
      }
    ],
    "messages": [
      {"role": "user", "content": "What is the weather in Tokyo?"}
    ]
  }'
```

## 📝 API 端点

### OpenAI 格式

- `POST /codebuddy/v1/chat/completions`: 核心接口，用于发送聊天请求（OpenAI 格式）。
- `GET /codebuddy/v1/models`: 获取配置的模型列表。

### Anthropic 格式

- `POST /codebuddy/v1/messages`: 核心接口，用于发送聊天请求（Anthropic 格式），支持流式和非流式。

### 凭证管理（需要认证）

- `GET /codebuddy/v1/credentials`: 列出所有凭证。
- `POST /codebuddy/v1/credentials`: 添加新凭证。
- `GET /health`: 服务的健康检查端点。

### 认证路由

- `GET /codebuddy/auth/start`: 开始 OAuth2 认证流程。
- `GET /codebuddy/auth/poll`: 轮询认证状态。

## 🔧 项目结构

```
codebuddy2api/
├── src/                           # 源代码目录
│   ├── anthropic_adapter.py       # Anthropic ↔ OpenAI 格式转换适配器
│   ├── anthropic_router.py        # Anthropic Messages API 路由
│   ├── auth.py                    # 服务访问认证模块
│   ├── codebuddy_api_client.py    # 封装了与CodeBuddy官方API的通信
│   ├── codebuddy_auth_router.py   # CodeBuddy OAuth2 认证路由
│   ├── codebuddy_token_manager.py # CodeBuddy凭证加载与轮换管理器
│   ├── codebuddy_router.py        # OpenAI 兼容 API 路由
│   ├── dependencies.py            # FastAPI 依赖注入
│   ├── frontend_router.py         # Web管理界面的路由
│   ├── http_client.py             # HTTP 客户端池与生命周期管理
│   ├── models.py                  # Pydantic 请求/响应模型
│   ├── request_processor.py       # 请求验证与预处理
│   ├── settings_router.py         # 设置管理路由
│   ├── sse_utils.py               # SSE 解析、格式化、OpenAI 兼容转换
│   ├── stream_handler.py          # 流式/非流式响应处理
│   ├── schemas.py                 # 内部数据结构模型
│   ├── usage_stats_manager.py     # 使用统计管理器
│   └── keyword_replacer.py        # 关键词替换模块
├── frontend/
│   └── admin.html                 # Web管理界面的前端页面
├── tests/                         # 测试目录
├── .codebuddy_creds/              # 存放CodeBuddy凭证的目录 (Git会忽略其中的文件)
├── web.py                         # FastAPI服务主入口
├── config.py                      # 环境变量配置管理
├── pyproject.toml                  # Python依赖与项目配置
├── .env.example                   # 环境变量示例文件
├── docker-compose.yml             # Docker Compose 配置
├── Dockerfile                     # Docker 镜像构建文件
├── entrypoint.sh                  # Docker 容器入口脚本
└── README.md                      # 本文档
```

## ⚙️ 配置选项

所有配置均通过 `.env` 文件或环境变量进行管理。

| 环境变量 | 默认值 | 说明 |
| ---------------------- | --------------------- | ---------------------------------------------------------- |
| `CODEBUDDY_PASSWORD` | - | **(必需)** 访问此API服务的密码。 |
| `CODEBUDDY_HOST` | `127.0.0.1` | 服务监听的主机地址。 |
| `CODEBUDDY_PORT` | `8111` | 服务监听的端口。 |
| `CODEBUDDY_API_ENDPOINT` | `https://www.codebuddy.ai`| CodeBuddy 官方 API 端点，一般无需修改。 |
| `CODEBUDDY_CREDS_DIR` | `.codebuddy_creds` | 存放 CodeBuddy 认证凭证的目录。 |
| `CODEBUDDY_LOG_LEVEL` | `INFO` | 日志级别，可选 `DEBUG`, `INFO`, `WARNING`, `ERROR`。 |
| `CODEBUDDY_MODELS` | (列表) | 向客户端报告的可用模型列表，用逗号分隔。 |
| `CODEBUDDY_SSL_VERIFY` | `false` | SSL验证开关，设置为 `true` 启用SSL验证。 |
| `CODEBUDDY_ROTATION_COUNT` | `10` | 凭证轮换计数，每N次请求后切换凭证。 |
| `CODEBUDDY_REQUEST_TIMEOUT` | `300` | 请求超时时间（秒）。 |
| `CODEBUDDY_CONNECT_TIMEOUT` | `30` | 连接超时时间（秒）。 |
| `CODEBUDDY_CLI_VERSION` | `1.0.8` | CLI 版本号（User-Agent 等请求头使用）。 |
| `CODEBUDDY_DEFAULT_USER_ID` | `b5be3a67-...` | 默认 X-User-Id（请求头中使用）。 |

## 🐛 故障排除

- **"No valid CodeBuddy credentials found"**:
  - 确保你已经在 `.codebuddy_creds` 目录下添加了至少一个有效的凭证 JSON 文件。
  - 推荐使用 Web UI 添加，以确保格式正确。

- **"API error: 401" / "API error: 403" (来自 CodeBuddy)**:
  - 这通常意味着你的 CodeBuddy `Bearer Token` 无效或已过期。请通过官网重新获取一个新的 Token，并在 Web UI 中更新。

- **"Invalid password"**:
  - 这意味着你访问本服务时，请求头中提供的 Bearer Token 与你在 `.env` 文件中设置的 `CODEBUDDY_PASSWORD` 不匹配。

- **需要查看详细日志**:
  - 在 `.env` 文件中设置 `CODEBUDDY_LOG_LEVEL=DEBUG`，然后重启服务。