# 现状盘点

## 1. 顶层文件

```
codebuddy2api/
├── web.py                        # FastAPI 应用入口（Hypercorn ASGI）
├── config.py                     # 配置加载/热重载/保存（import 时自动执行）
├── pyproject.toml
├── Dockerfile
├── docker-compose.yml
├── check.sh
├── .env / .env.container.example
├── config/config.json            # 运行时持久化配置
├── .codebuddy_creds/             # 凭据 JSON 文件
├── frontend/admin.html           # 单文件 Web UI
├── logs/                         # 日志输出
├── tests/                        # 已存在
├── docs/                         # 本目录
└── src/                          # 17 个 .py 文件全部平铺
```

## 2. `src/` 平铺目录（按文件大小排序）

| 文件 | 行数 | 类别（现有命名） | 实际职责 |
|---|---|---|---|
| `codebuddy_token_manager.py` | 460 | manager | 凭据加载 / 轮换 / 持久化 |
| `codebuddy_auth_router.py` | 448 | router | OAuth2 PKCE 业务 + 路由端点 |
| `anthropic_router.py` | 505 | router | Anthropic 协议路由 |
| `codebuddy_router.py` | 265 | router | OpenAI 协议路由（已拆分大头，剩端点） |
| `stream_handler.py` | 297 | handler | SSE 连接管理 / 流聚合 / 流服务 |
| `anthropic_adapter.py` | 303 | adapter | OpenAI ↔ Anthropic 协议双向转换 |
| `codebuddy_api_client.py` | 206 | client | CodeBuddy 协议消息转换 + header 生成 |
| `request_processor.py` | 103 | processor | 请求解析 / 验证 / payload 准备 |
| `settings_router.py` | 80 | router | `/api/settings` |
| `sse_utils.py` | 107 | utils | SSE 解析 + OpenAI 兼容（两个职责） |
| `keyword_replacer.py` | 66 | utility | 响应文本品牌名替换 |
| `models.py` | 128 | model | OpenAI 协议 Pydantic 模型 |
| `schemas.py` | 62 | model | 内部数据 Pydantic 模型（凭据 / 认证） |
| `http_client.py` | 60 | client | httpx 客户端池 + 生命周期 |
| `logger.py` | 89 | utility | loguru 配置 + 请求/响应日志 |
| `auth.py` | 46 | utility | Bearer / x-api-key 鉴权 |
| `usage_stats_manager.py` | 42 | manager | 内存计数器 |
| `frontend_router.py` | 42 | router | 静态文件挂载 |
| `dependencies.py` | 17 | utility | FastAPI Depends 工厂 |
| `__init__.py` | 0 | — | 空 |

合计 ~3000 行（src 内），加 `web.py` + `config.py` + `tests/` 共 ~4500 行。

## 3. 三个结构性问题

### 3.1 平铺无分层

17 个模块按"文件名后缀"分（`_router` / `_manager` / `_client` / `_handler` / `_adapter` / `_processor`），是**横向切分**，不是**纵向分层**。后果：

- 找一个"发送聊天请求"的功能要从头到尾跨 6–8 个目录：`codebuddy_router → request_processor → stream_handler → sse_utils → http_client → codebuddy_api_client → codebuddy_token_manager`
- 横向切分让"职责"和"实现"耦合在命名上，而不是在结构上：换一个人就要重新理解一套命名约定

### 3.2 入口与配置在 src 外

`web.py` 和 `config.py` 是项目主干，反而放在 `src/` 之外。结果：

- `src/` 内部模块和 `config.py` 形成两个"包"的边界——`from config import ...` 的 import 方向永远单向
- 入口分散在两个根目录文件 + `src/` 内部 17 个模块，**新人要先理解"src 内/外"的分界才能读懂项目**
- AGENTS.md / README.md / Dockerfile / docker-compose 全部以 `python web.py` 为入口写死，意味着挪动要联动改 4 处

> **判断**：入口在根目录是 Python 项目**允许的约定**，而非混乱。但如果可能，更好的位置是 `src/main.py` 暴露 `create_app()` 工厂，`web.py` 退化为 5 行启动脚本（详见 [05-out-of-scope.md](05-out-of-scope.md) 关于"保持现状"的说明）。

### 3.3 命名含混

| 现状 | 问题 |
|---|---|
| `models.py`（OpenAI 协议） vs `schemas.py`（内部数据） | 都叫 Pydantic 模型，外部看毫无区分；`schemas` 是过度泛用 |
| `codebuddy_*` 前缀散在 4 个文件 | 前缀是冗余的命名噪音（一旦文件移入 `providers/codebuddy/` 子包，模块名本身就表达了所属） |
| `auth.py` vs `dependencies.py` | 都是 FastAPI 依赖注入相关，却分散两个文件 |
| `codebuddy_auth_router.py` | "业务"+"路由"两层职责混在 448 行里 |
| `*_manager` / `*_processor` / `*_handler` 后缀 | 这些都是"什么活都干一点"类命名的征兆——`UsageStatsManager`、`RequestProcessor`、`SSEConnectionManager` 实际上各自只做一件事 |

## 4. 调用关系（现状的"伪分层"）

按当前 import 方向整理的隐式层次（**不是显式结构**，是阅读代码后归纳）：

```
api 边界:
  web.py
  codebuddy_router.py / anthropic_router.py
  codebuddy_auth_router.py / settings_router.py / frontend_router.py
  auth.py / dependencies.py

用例编排:
  stream_handler.py
  request_processor.py
  codebuddy_auth_router.py (业务部分)

协议适配:
  codebuddy_api_client.py
  codebuddy_token_manager.py
  anthropic_adapter.py
  sse_utils.py

横切:
  http_client.py
  logger.py
  config.py
  models.py / schemas.py
  keyword_replacer.py
  usage_stats_manager.py
```

这 4 层在现状中**没有显式目录**——全部平铺，依赖关系靠 import 路径约定。

## 5. 与 `docs/refactoring-roadmap.md` 的关系

那份 roadmap（2026/06/16 版）覆盖：

- P0：`.gitignore` / Dockerfile 修复 / SSL 统一入口 / token_preview 泄露
- P1：拆分 `codebuddy_router.py`（当时 845 行，现在已拆完大头到 265 行）/ 重复 `authenticate` 消除 / HTTP 客户端归位 / 端点 URL 统一
- P2：结构化模型 / 配置循环导入 / 全局单例 / lint 配置 / 日志语言统一 / 硬编码消除
- P3：前端工程化 / 限流 / 热重载完善 / 结构化日志 / 凭据轮换线程安全 / 健康检查深化 / 测试覆盖

**本路线图不重复以上内容**，只补**结构与命名维度**。两份路线图可以并行推进：本次的路径调整让 P1.1 的剩余工作和 P2.1–P2.3 在新结构上更顺手。
