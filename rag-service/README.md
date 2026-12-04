# RAG Foundation

Python/FastAPI 后端，PostgreSQL + pgvector 持久化，API 和索引 Worker 独立运行。此目录是后续开发入口，Docker 部署不依赖 Java、Node.js 或 GPU。原 `backend/` 的 Java 代码保留用于对照，不进入本版镜像。

## 已实现能力

| 模块 | 能力 |
|---|---|
| 模型管理 | 在管理页面配置 LLM、Embedding、Rerank、ASR、TTS，支持启停、参数校验、API Key 加密保存及 OpenAI-compatible HTTP 适配 |
| 知识库 | 多知识库、namespace 隔离、可配置配额、Embedding 与分段配置独立绑定 |
| 文档入库 | UTF-8 TXT/Markdown/CSV、PDF 文本、DOCX 段落和表格；直接文本导入；SHA-256 去重；并发配额锁 |
| 分段 | fixed/recursive 两种策略、重叠长度、页码与字符位置、分段列表查看 |
| 索引 | 批量 Embedding、数据库持久向量、后台任务、进度、取消、失败后显式重试、租约超时回收、批次心跳、事务发布 |
| 索引一致性 | 模型及分段配置指纹、过期识别、构建期间模型切换校验、维度漂移报错、旧任务写入隔离 |
| 检索 | 单/多知识库向量检索、中文分词全文检索、RRF 混合召回、TopK、候选池、向量阈值 |
| 检索增强 | JSON 元数据包含过滤、文档 ID 过滤、文档启停、可选 LLM 查询改写、可选云 Rerank、相邻分段补充 |
| RAG 问答 | 上下文长度限制、来源编号、文档/页码/分段引用、引用编号校验、无结果时明确拒答 |
| 智能体接入 | `/v1/retrieve` 独立检索 API、namespace API Key、read/write/query/invoke 权限、OpenAPI、Python Tool 示例 |
| 评测反馈 | 文档级 Recall@K、MRR、Hit Rate、每条耗时、检索 trace、用户反馈持久化 |
| 用量与安全 | 供应商实际 Token、TTS 字符数、延迟和调用状态；请求限流、模型并发上限、超时、请求体/响应体限额 |

关键词检索使用 PostgreSQL `ts_rank_cd`，**不是 BM25**。向量使用 pgvector 精确 cosine 检索，目前没有配置 ANN/HNSW 索引。这样允许每个知识库使用不同维度的模型，不能据此承诺百万级文档性能。

## Docker 启动

Windows 安装 Docker Desktop，使用 Linux containers。在项目根目录运行：

```powershell
.\start-backend.ps1
```

首次运行生成 `rag-service/.env`，随机创建管理员 Key 和数据库密码，不在终端打印。该文件已被 Git 和 Docker build context 排除。启动后：

- OpenAPI UI：`http://localhost:8080/docs`
- OpenAPI JSON：`http://localhost:8080/openapi.json`
- 健康检查：`http://localhost:8080/health`
- 内网访问：`http://后端服务器内网IP:8080`，绑定 `0.0.0.0`。

管理员调用使用 `.env` 中的 `RAG_ADMIN_KEY`，请求头为 `Authorization: Bearer <key>`；在 Swagger 的 Authorize 中填写 Key。管理员 Key 只用于管理，前端或智能体应使用权限受限的 namespace Key。不要把管理员 Key 写入浏览器代码。

修改端口：`./start-backend.ps1 -Port 8088`。已构建镜像时可加 `-SkipBuild`。

Linux 或手动启动：复制 `.env.example` 为 `.env`，将两个密码占位符替换为随机值（数据库密码采用随机十六进制，避免 URL 转义问题），然后在 `rag-service` 目录运行：

```sh
docker compose up -d --build --wait
```

Compose 只发布 API 端口，数据库不对宿主机开放。`rag_data` 命名卷持久化业务数据。当前 Docker 镜像固定 Python 基础镜像 digest 和 Python 依赖版本；PostgreSQL 镜像固定版本标签。API 使用非 root 用户运行。

## 模型与环境变量

管理员在工作台添加或编辑模型，填写服务地址、模型 ID、供应商 API Key 和调用参数后保存即可生效。再次编辑时凭据留空会保留原值。

部署时 API 和 Worker 必须共用同一个 `RAG_MODEL_MASTER_KEY`。Windows 启动脚本会自动生成；Linux 手工部署时用 `openssl rand -hex 32` 生成一次，写入服务端 `.env` 并单独安全备份。恢复数据库时需要原主密钥才能读取已保存的供应商凭据。

以下为部署级设置示例：

```dotenv
RAG_CORS_ORIGINS=http://localhost:5173,http://192.168.1.50:5173
RAG_ALLOW_HTTP_MODELS=false
```

历史配置仍可通过 `credential_env` 引用以 `RAG_CREDENTIAL_` 开头的环境变量。在页面保存新 Key 后，服务优先使用数据库中的加密凭据。

`base_url` 默认只接受 HTTPS；内部模型网关必须使用 HTTP 时显式设置 `RAG_ALLOW_HTTP_MODELS=true`，同时限定管理员 Key 的持有人。只适配 OpenAI-compatible 协议；不是所有厂商接口都兼容。

模型配置示例，POST `/v1/admin/models`：

```json
{
  "name": "primary-embedding",
  "kind": "EMBEDDING",
  "base_url": "https://api.siliconflow.cn/v1",
  "model": "BAAI/bge-m3",
  "credential_env": "RAG_CREDENTIAL_SILICONFLOW",
  "parameters": {},
  "enabled": true
}
```

模型 ID 从响应中取得，模型名称和参数必须符合供应商的实际可用范围。本项目未验证示例模型当前账户权限。

可选运行参数：

| 环境变量 | 默认值 | 说明 |
|---|---:|---|
| RAG_MODEL_TIMEOUT | 60 | 单次云请求网络超时，秒 |
| RAG_MODEL_CONCURRENCY | 4 | 每进程模型请求并发上限 |
| RAG_JOB_LEASE_SECONDS | 180 | Worker 任务租约，须长于模型超时 |
| RAG_UPLOAD_MB | 20 | 单文件 MiB 限制 |
| RAG_RATE_LIMIT_PER_MINUTE | 120 | 每 API 进程、每 Key 请求数 |
| RAG_DATABASE_URL | Compose 自动设置 | PostgreSQL 连接串 |

默认每个知识库限 30 份、累计 300MiB，可通过知识库配置修改；单文件仍受全局限制。解析后文本限 200 万字符；DOCX 解压大小限 100MiB。扫描 PDF 不自动 OCR。

## API 接入顺序

1. 管理员创建 Embedding 配置，取得模型 ID。
2. POST `/v1/knowledge-bases`：指定 namespace、名称、Embedding ID、分段参数。
3. POST `/v1/knowledge-bases/{id}/documents`，multipart 的 `file` 和可选 `metadata` JSON；或调用 `/documents/text` 直接写入文本。
4. POST `/v1/documents/{id}/index`，返回 202 和任务 ID；GET `/v1/jobs/{id}` 轮询状态。
5. POST `/v1/retrieve` 查询；需要生成答案时使用 `/v1/chat`。
6. 管理员 POST `/v1/admin/keys` 创建 namespace Key，给智能体分配 `query`（检索/问答）及按需 `read` 权限。

知识库示例：

```json
{
  "namespace": "safety-agent",
  "name": "安全生产制度",
  "embedding_model_id": "替换为模型UUID",
  "chunk_size": 900,
  "chunk_overlap": 150,
  "strategy": "recursive",
  "max_documents": 30,
  "max_bytes": 314572800
}
```

检索示例：

```json
{
  "kb_ids": ["替换为知识库UUID"],
  "query": "进入施工区域有哪些防护要求？",
  "mode": "hybrid",
  "top_k": 5,
  "candidate_k": 30,
  "min_score": 0.35,
  "metadata_filter": {"category": "safety"},
  "neighbor_window": 1
}
```

`metadata_filter` 是 JSON 包含匹配；没有过滤需求时用 `{}`。`min_score` 只过滤 cosine 候选，不应用于关键词分数或 RRF 分数。三种分数尺度不同，不要混用。`rerank_model_id` 启用重排；`rewrite_model_id` 启用查询改写，两者均会增加云调用和费用。

返回 `trace_id`、`effective_query`、`hits`、`warnings`、`elapsed_ms`、`score_type`。命中包含 `id`（chunk）、`document_id`、`kb_id`、`filename`、`page`、`content`、`context`、字符位置及排序分数。页码从 1 开始；DOCX 没有可靠页码，返回 null。

检索仅使用启用、READY 且指纹匹配的文档；被排除文档数在 `warnings` 中返回。不会因为一个文档索引失败而阻断整个知识库，也不会把失败文档冒充已参与检索。

RAG 问答 POST `/v1/chat`：

```json
{
  "retrieval": {"kb_ids": ["知识库UUID"], "query": "需要佩戴什么防护装备？", "mode": "hybrid"},
  "llm_model_id": "LLM模型UUID",
  "max_context_chars": 16000
}
```

`citations_valid` 只表示答案中的引用编号有对应来源，**不代表已经验证每个事实与资料相符**。前端应展示引用和警告，不把该字段当成事实置信度。

## API 范围

精确请求结构、必填项和默认值以 `/openapi.json` 为准。

| 路径 | 用途 |
|---|---|
| `/v1/admin/models`、`/{model_id}` | 配置列表、创建、替换、删除 |
| `/v1/admin/keys`、`/{key_id}` | 创建一次性返回明文的 Key、查看元数据、撤销 |
| `/v1/knowledge-bases`、`/{kb_id}` | 知识库管理与统计 |
| `/v1/knowledge-bases/{kb_id}/documents` | 上传和分页列表 |
| `/v1/knowledge-bases/{kb_id}/documents/text` | 文本导入 |
| `/v1/documents/{doc_id}`、`/chunks` | 文档状态、启停、元数据更新、删除和分段查看 |
| `/v1/documents/{doc_id}/index` | 创建任务；已有活动任务时返回原任务 |
| `/v1/knowledge-bases/{kb_id}/index` | 为知识库所有启用文档创建任务 |
| `/v1/jobs/{job_id}`、`/cancel` | 查询进度与取消 |
| `/v1/retrieve`、`/v1/chat` | 独立召回及带来源的生成问答 |
| `/v1/evaluate` | 带文档级期望答案集合的检索评测 |
| `/v1/traces`、`/{trace_id}/feedback` | 检索记录和反馈 |
| `/v1/usage` | 分 namespace 查询用量 |
| `/v1/tts`、`/v1/asr` | 文本转 MP3、上传音频转文字 |

状态码：401 未鉴权；403 越权；404 不存在；409 配额/索引/外键冲突；413 超过容量；422 请求或解析失败；429 限流；502 模型协议/网络失败；503 配置不可用；504 模型超时。异常响应不包含供应商响应正文或密钥。

## 任务、数据和运维

任务状态为 QUEUED、RUNNING、SUCCEEDED、FAILED、CANCELLED；文档额外有 UPLOADED、INDEXING 和计算得到的 STALE 状态。

任务由 PostgreSQL 队列和 `SKIP LOCKED` 领取，可启动多个 Worker。每批处理刷新租约，最终发布使用租约 token 和状态校验。任务失败不自动重试云调用；显式再次调用索引 API 重试。取消阻止后续批次与发布，不能撤回供应商已受理的请求。Worker 崩溃后的过期任务标记 FAILED，需手动重试。

模型或分段配置更新后应重建索引；只换凭据不使索引失效。索引原子替换，删除文档会级联清除分段和任务。原始文件不保存，数据库保存解析后的文本、结构位置、元数据和向量；需要原文件下载功能时再加入对象存储。

运维命令在 `rag-service` 目录执行：

```sh
docker compose ps
docker compose logs --tail=100 api worker
docker compose restart api worker
docker compose down
```

`down` 停止本项目容器，保留命名卷；不要加 `-v`，否则会删除数据库数据。服务更新前先备份数据库。以下命令在数据库容器内产生备份，再复制到宿主机：

```sh
docker compose exec db pg_dump -U rag -d rag -Fc -f /tmp/rag.dump
docker compose cp db:/tmp/rag.dump ./rag.dump
```

首次启动通过版本表和幂等 SQL 创建 `rag_*` 表，不读取或覆盖旧 Java 数据。本版 API 使用 `/v1`，不兼容旧 `/api/admin/login` 会话接口；前端同事需按新 OpenAPI 接入。历史数据迁移应先确认旧库数据与映射，再执行独立迁移，不会在启动时偷偷转换。

## 验证

无需云 Key 的容器集成测试：

```sh
docker compose --profile test run --rm tests
docker compose --profile test stop test-db
```

测试只连接独立的 `test-db` 临时数据库，不清空业务库。覆盖实际 PostgreSQL/pgvector、模拟供应商 HTTP、权限隔离、并发配额、任务取消和租约、模型变更失效、分段引用、混合检索、评测及语音协议。Mock 音频不证明语音质量；没有真实供应商 Key 时不声称云服务已联调。

`python tests/smoke_deployment.py` 可验证已经启动的 Compose 栈：通过 HTTP 创建临时资源，确认独立 Worker 处理缺少凭据的任务并明确失败，重启 API/Worker 后核对持久化，最后删除该测试创建的资源。该检查会重启本项目服务，仅在联调环境运行，不会调用云模型。

## 后续扩展边界

当前明确未实现：OCR、网页抓取、文件系统持续同步、GraphRAG、图片/视频多模态、ANN 大规模压测、SSO/RBAC 用户体系、分布式全局限流、流式 LLM 输出、供应商费用换算。ASR/TTS 没有真实 Token/时长时保持 null，不伪造换算。检索 trace 不保存查询明文，只保存 hash、资源 ID、耗时和命中 ID。

智能体通常只需要调用 `/v1/retrieve`，将返回的来源上下文放入自己的推理流程；无需绑定本项目的 `/v1/chat`，也无需将 LangChain、LlamaIndex 或特定 Agent 框架耦合到存储层。可参考 `examples/agent_client.py`。

## 离线内网部署

在可联网且与目标同架构的机器构建并导出镜像：

```sh
docker compose build
docker save -o rag-images.tar rag-foundation:local pgvector/pgvector:0.8.7-pg17-trixie
```

将镜像包及 `rag-service` 部署目录带入内网，在目标机器运行 `docker load -i rag-images.tar`，配置该机器的 `.env`，再执行 `docker compose up -d --no-build --pull never --wait`。云模型仍需要可达的供应商出口或内网兼容网关；镜像离线部署不等于云模型离线运行。
## 管理工作台前端

### 数字人服务接入

使用 `exhibition` 命名空间的 Bearer Key。启动时调用 `GET /v1/exhibit/config`（read），从 `entries` 按 kind 和 position 读取开机播报、区域讲解和 FAQ；有预录音的条目提供同源 `audio_url`，下载录音时也携带该 Key。

`knowledge_bases` 返回可选知识库及其向量模型绑定。`models` 按类型返回已启用且已配置凭据的模型、参数和后端调用 ID。每种类型按名称和 ID 排序取第一项；没有可用模型的类型省略。LLM 配置包含 `system_prompt`，TTS 的 `parameters.voice` 是已保存的音色。前端自己编排 LLM 时，将该提示词作为系统消息使用。供应商密钥由受信服务持有。

检索时调用 `POST /v1/retrieve`（query），请求示例中的 ID 替换为启动响应中所选知识库的 ID。

```json
{"kb_ids":["<knowledge_bases 中的 id>"],"query":"焊接现场旁边新增纸箱，还能继续作业吗？","top_k":3}
```

默认执行混合召回和重排。按响应数组顺序读取 `hits`，使用 `content` 或 `context` 获取证据，使用 `filename`、`page`、`document_id` 标注来源。`reranked_by` 是实际参与排序的模型 ID；没有候选或没有可用重排模型时为 null。没有可用模型且存在候选时会附带 warning；已选供应商调用失败时返回错误。可显式传 `rerank_enabled: false` 做对照。

由本服务生成答案时直接调用 `POST /v1/chat`（query），传 `{"llm_model_id":"<models.LLM.id>","retrieval":{"kb_ids":["<库 ID>"],"query":"访客的问题"}}`。该接口内部完成召回和问答，无需另外调用 retrieve。语音接口地址从 `endpoints` 获取，ASR 和 TTS 需要 invoke 权限。

源码在 `console/src`。进入 `console` 执行 `npm ci` 和 `npm run dev` 即可开发，开发服务器将 API 请求代理到本机 8080。执行 `npm run build` 先检查 TypeScript，再由 Vite 打包，并生成 Docker 镜像使用的 `app/console.html`。更新前端源码后需重新运行该构建并打包 API 镜像。

## A 版竖屏设计交付

[交互原型](design-handoff/prototype.html) · [设计标注](design-handoff/spec.md) · [页面设计稿](design-handoff/screens/) · [切图](design-handoff/assets/)
