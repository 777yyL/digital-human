# 8.130.168.42 部署配置

2026-11-20 已部署并验证：外部健康检查和 `/docs` 返回 200，OpenAPI 包含 23 个路径；未鉴权检索返回 401；独立 Worker 任务处理和 API/Worker 重启后的持久化检查通过。验证使用缺少模型凭据的受控失败任务，没有发起云模型请求，测试资源已清理。

- 服务目录：`/opt/rag-foundation`
- API 端口：`8765`，监听 `0.0.0.0`
- 接口文档：`http://8.130.168.42:8765/docs`
- 健康检查：`http://8.130.168.42:8765/health`
- 数据卷：`rag-foundation_rag_data`
- 配置：服务目录下 `.env`，权限 `600`；管理员 API Key 与数据库密码在服务器独立生成。
- 模型凭据未预置，需在服务器 `.env` 中设置对应的 `RAG_CREDENTIAL_*` 环境变量，并通过模型管理 API 创建配置。

服务器使用 `compose.override.yaml`（来源为本目录 `compose.small-host.yaml`）限制资源：API 和 Worker 各 256MiB，PostgreSQL 192MiB；每进程模型并发为 1。适合当前小规格主机的低并发验证，不代表已完成负载压测。

进入服务目录后，Compose 会自动加载该覆盖文件：

```sh
cd /opt/rag-foundation
docker compose ps
docker compose logs --tail=100 api worker
```

修改模型凭据后，仅重建本项目应用容器：

```sh
docker compose up -d --no-build --force-recreate api worker
```

旧服务 `npc-npc-1` 原占用 8765，按用户授权停止并保留。回退时先停止 RAG 释放端口，再启动旧容器，不删除任何数据卷：

```sh
cd /opt/rag-foundation
docker compose down
docker start npc-npc-1
curl -I http://127.0.0.1:8765
```

不要同时启动两个占用 8765 的服务。现有 MySQL、Nginx 和 Docker 全局配置不属于此次变更范围。
