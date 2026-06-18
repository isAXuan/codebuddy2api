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

### 容器部署 (Docker)

使用 `run_docker_in_server.sh` 脚本直接用 docker 部署(不依赖 docker-compose)。镜像 tag 取自 git commit hash 前缀,便于版本追溯。完整说明见 [docker-deploy.md](docker-deploy.md)。

```bash
# 构建并启动(自动按 git hash 打 tag、生成 config.yaml、等待 /health 就绪、清理旧镜像)
./run_docker_in_server.sh deploy

# 首次启动会自动生成随机密码(启动日志可见),如需自定义:
vim data/config/config.yaml            # 修改 server.password
./run_docker_in_server.sh deploy   # 再次部署使新配置生效

# 仅构建镜像,不启动容器(如 CI 场景)
./run_docker_in_server.sh build

# 用已有镜像启动(不构建)
IMAGE_TAG=<git-hash-prefix> ./run_docker_in_server.sh start

# 查看本地镜像(含 git revision)
./run_docker_in_server.sh images

# 删除某个镜像
IMAGE_TAG=<git-hash-prefix> ./run_docker_in_server.sh rm-image

./run_docker_in_server.sh help     # 完整用法(支持 help <command> 看详情)
```

常用环境变量覆盖:

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `HOST_PORT` | `8111` | 宿主机暴露端口 |
| `CONTAINER_NAME` | `codebuddy2api` | 容器名 |
| `DATA_ROOT` | `$REPO_ROOT/data` | 持久化根目录(下设 config/ creds/ logs/) |
| `IMAGE_REPOSITORY` | `codebuddy2api` | 镜像仓库名 |
| `IMAGE_TAG_LENGTH` | `8` | git hash 截取长度 |
| `IMAGE_RETENTION_COUNT` | `5` | 本地保留镜像数,0 不清理 |
| `ALLOW_DIRTY_BUILD` | - | 工作区有未提交修改时仍允许构建 |
| `FORCE_REBUILD` | - | 同 tag 同 revision 时强制重建 |
| `SKIP_CONFIG_ADAPT` | - | 跳过自动把 host 改为 0.0.0.0 |

> 部署前请确保已安装 docker 和 curl。脚本会 bind mount `DATA_ROOT` 下的 config/creds/logs 三个目录,数据持久化在宿主机。

## ⚙️ API 使用

### 认证

所有对本服务的 API 请求，都需要在 HTTP 请求头中包含你在 `config/config.yaml` 里设置的 `server.password` 作为 Bearer Token。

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
├── config.py                      # 配置管理(向后兼容 shim,转发到 src/core/config.py)
├── config.example.yaml            # 配置文件模板(入库)
├── pyproject.toml                  # Python依赖与项目配置
├── Dockerfile                     # Docker 镜像构建文件
├── run_docker_in_server.sh        # Docker 部署脚本(deploy/start/images/rm-image)
└── README.md                      # 本文档
```

## ⚙️ 配置选项

所有配置集中在 **`config/config.yaml`**(首次启动时自动从 `config.example.yaml` 拷贝生成)。也可手动拷贝:

```bash
cp config.example.yaml config/config.yaml
```

配置采用 YAML 嵌套结构,各部分说明:

| 配置路径 | 默认值 | 说明 |
| --- | --- | --- |
| `server.password` | 自动生成 | 访问此 API 服务的密码(Bearer Token)。首次启动自动生成随机密码(日志可见),可自行修改。 |
| `server.host` | `127.0.0.1` | 服务监听地址。容器内需设为 `0.0.0.0`。 |
| `server.port` | `8111` | 服务监听端口。 |
| `codebuddy.api_endpoint` | `https://www.codebuddy.cn` | CodeBuddy 官方 API 端点,一般无需修改。 |
| `codebuddy.creds_dir` | `.codebuddy_creds` | 存放 CodeBuddy 认证凭证的目录。 |
| `codebuddy.cli_version` | `1.0.8` | CLI 版本号(User-Agent 等请求头使用)。 |
| `codebuddy.default_user_id` | `b5be3a67-...` | 默认 X-User-Id(请求头中使用)。 |
| `codebuddy.models` | (列表) | 向客户端报告的可用模型列表(YAML 数组)。 |
| `codebuddy.credential_rotation_count` | `1` | 凭证轮换频率,每 N 次请求切换凭证,设为 `0` 关闭。 |
| `http.ssl_verify` | `false` | SSL 证书验证开关。 |
| `http.request_timeout` | `300` | 请求总超时(秒)。 |
| `http.connect_timeout` | `30` | 连接超时(秒)。 |
| `logging.level` | `INFO` | 日志级别:`DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL`。 |
| `logging.rotation` | `10 MB` | 单文件大小上限,达到后轮转(loguru 语法)。 |
| `logging.retention` | `3 days` | 日志保留时长,超期自动删除(含已压缩的 `.gz`)。 |
| `logging.compression` | `gz` | 轮转后压缩格式:`gz`/`zip`/`bz2`/`xz`,留空不压缩。 |

> 提示:通过 Web 管理后台(Settings 页)修改配置后会自动写回 `config/config.yaml`(会覆盖手动编辑的注释)。如需带注释的模板,编辑 `config.example.yaml` 后重新拷贝。

## 🐛 故障排除

- **"No valid CodeBuddy credentials found"**:
  - 确保你已经在 `.codebuddy_creds` 目录下添加了至少一个有效的凭证 JSON 文件。
  - 推荐使用 Web UI 添加，以确保格式正确。

- **"API error: 401" / "API error: 403" (来自 CodeBuddy)**:
  - 这通常意味着你的 CodeBuddy `Bearer Token` 无效或已过期。请通过官网重新获取一个新的 Token，并在 Web UI 中更新。

- **"Invalid password"**:
  - 这意味着你访问本服务时，请求头中提供的 Bearer Token 与你在 `config/config.yaml` 中设置的 `server.password` 不匹配。

- **需要查看详细日志**:
  - 在 `config/config.yaml` 中设置 `logging.level: DEBUG`，然后重启服务(或通过 Web 后台 Settings 页热更新)。