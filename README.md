# 企业内部人工智能知识库问答门户（容器化部署与访问控制）

> **新手请先看 [docs/从0到1搭建指南.md](docs/从0到1搭建指南.md)** —— 从装虚拟机开始的手工全流程，含每步原理解释和排错表，不依赖任何 AI 工具。

## 文档索引

| 文档 | 内容 |
|---|---|
| [docs/从0到1搭建指南.md](docs/从0到1搭建指南.md) | 手工搭建全流程：虚拟机 → Docker → 嵌入服务 → 本地模型 → 平台配置 → 限流 → 监控 → 备份 → 排错 |
| [docs/企业云服务器运维与安全制度.md](docs/企业云服务器运维与安全制度.md) | 示例知识库语料（7 个分段） |
| [docs/论文正文.md](docs/论文正文.md) | 毕业设计正文源稿 |
| [docs/毕业设计正文.docx](docs/毕业设计正文.docx) | 排版后的论文终稿 |
| [img/](img/) | 自绘架构图与流程图 |
| [shots/](shots/) | 部署、问答、监控、限流、排错的实际运行截图 |

基于 Docker Compose 的知识库检索增强问答（RAG）门户，全链路本地化运行：知识库应用 + 本地嵌入服务 + 本地大模型推理服务 + Nginx 限流网关 + 可用性监控 + 在线备份脚本。不依赖任何外部云模型 API，适合在企业内网或毕设实验环境中一键复现。

## 1. 系统架构

```
              ┌──────────────────────────── 内网用户 ────────────────────────────┐
              │                                                                  │
        :8080 │  Nginx 网关（限流 10r/s、burst 20、并发 20、SSE 直通）            │
              └───────────────┬───────────────────────┬──────────────────────────┘
                              │                       │
                    MaxKB 应用 mk-app          监控 mk-kuma :3001
                    （知识库 / 问答应用 /              │
                     内置 PostgreSQL+pgvector）  ← 探测 ┘
                              │
              ┌───────────────┴────────────────┐
              │                                │
    嵌入服务 mk-embed :8000           本地推理服务 mk-llm :8100
    bge-small-zh-v1.5 (ONNX, 512维)   Qwen2.5-1.5B-Instruct Q4_K_M（OpenAI 兼容）
```

## 2. 目录结构

```
maxkb-qa-portal/
├── docker-compose.yml            # 四服务编排（maxkb / embed / nginx / uptime-kuma）
├── nginx.conf                    # 限流与流式代理配置
├── backup.sh                     # 知识库数据库 + 配置在线备份脚本
├── .env.example                  # 备份脚本所需环境变量示例
├── embed_service/                # 本地嵌入服务（OpenAI 兼容 /v1/embeddings）
│   ├── app.py
│   ├── Dockerfile
│   └── download_model.py
├── llm_service/                  # 本地大模型推理服务（OpenAI 兼容 /v1/chat/completions）
│   └── app.py
├── docs/                         # 知识库语料、搭建指南与论文稿件
│   ├── 从0到1搭建指南.md
│   ├── 企业云服务器运维与安全制度.md
│   ├── 论文正文.md
│   ├── 表格素材.md
│   └── 毕业设计正文.docx
├── img/                          # 自绘图（总体架构、RAG 流程、备份恢复）
└── shots/                        # 实际运行截图（部署、问答、监控、限流、排错）
```

## 3. 环境要求

| 项目 | 最低要求 |
|---|---|
| 操作系统 | Ubuntu 22.04 LTS（或同等内核的 Linux 虚拟机） |
| CPU / 内存 | 4 核 / 4 GB（本地模型推理需要额外约 1.5 GB 空闲内存） |
| 磁盘 | 20 GB（模型文件约 1.2 GB，镜像约 3 GB） |
| 软件 | Docker 24+、Docker Compose v2、Python 3.10+、git |
| 网络 | 首次拉取镜像与下载模型需要外网；运行期完全离线 |

## 4. 部署步骤

### 步骤一：准备基础环境

```bash
sudo apt update && sudo apt install -y git curl
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER && newgrp docker
docker --version && docker compose version
```

> 说明：容器化让服务与其依赖一起打包，避免"这台机器能跑、那台跑不起来"。`restart: always` 会让服务在宿主机重启后自动拉起。

### 步骤二：拉取项目并启动编排

```bash
git clone https://github.com/Zzy-six/maxkb-qa-portal.git maxkb-qa-portal
cd maxkb-qa-portal
cp .env.example .env          # 修改其中的数据库密码
docker compose up -d
docker compose ps
```

启动后共四个容器：`mk-app`（知识库）、`mk-embed`（嵌入）、`mk-nginx`（网关）、`mk-kuma`（监控）。

> 说明：Compose 会按 `docker-compose.yml` 创建自定义桥接网络，容器之间可以直接用服务名互访，例如 Nginx 用 `proxy_pass http://maxkb:8080`。对外只暴露 8080、8081、3001 三个端口。

### 步骤三：部署本地嵌入服务

```bash
cd embed_service
python3 download_model.py          # 下载 BAAI/bge-small-zh-v1.5 到 ./model
docker compose up -d --build embed
curl http://127.0.0.1:8080/health  # 或用容器内地址验证
```

> 说明：知识库要先把文档切成分段，再把每段变成向量才能做相似度检索。这里用 512 维的中文嵌入模型，跑在本地，避免调用外部 embedding 接口产生费用或数据出境。

### 步骤四：准备本地大模型并启动推理服务

```bash
mkdir -p ~/models && cd ~/models
curl -L -o qwen1.5b-q4km.gguf \
  https://modelscope.cn/models/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/master/qwen2.5-1.5b-instruct-q4_k_m.gguf

pip3 install llama-cpp-python==0.3.4 fastapi uvicorn
# 若预编译 wheel 安装失败，改用源码编译：
# CMAKE_ARGS="-DGGML_NATIVE=ON" pip3 install llama-cpp-python --no-cache-dir --force-reinstall
```

创建 systemd 服务 `/etc/systemd/system/mk-llm.service`：

```ini
[Unit]
Description=Local OpenAI-compatible LLM service
After=network.target

[Service]
WorkingDirectory=/home/ubuntu/llm_service
Environment=MODEL_PATH=/home/ubuntu/models/qwen1.5b-q4km.gguf
Environment=N_CTX=4096
Environment=N_THREADS=4
Environment=CHAT_FORMAT=qwen
ExecStart=/usr/bin/python3 -m uvicorn app:app --host 0.0.0.0 --port 8100
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now mk-llm
curl -s http://127.0.0.1:8100/v1/models
```

> 说明：`systemd` 负责进程守护，服务崩溃会自动重启，比 `nohup` 更适合长期运行。接口遵循 OpenAI 协议，因此上层知识库平台可以像接云端模型一样接本地模型。

### 步骤五：在知识库平台注册两个模型

登录 `http://<宿主机IP>:8080/admin/login`，进入"系统设置 → 模型设置"：

| 类型 | 供应商 | API 地址 | 模型名 | 说明 |
|---|---|---|---|---|
| 向量模型 | OpenAI 兼容 | `http://mk-embed:8000/v1` | `bge-small-zh-v1.5` | 容器内服务名互访 |
| 大语言模型 | OpenAI 兼容 | `http://172.17.0.1:8100/v1` | `qwen2.5-1.5b-instruct` | 宿主机桥接地址，API Key 随意非空 |

> 说明：容器里的 `127.0.0.1` 指容器自己，不是宿主机。所以推理服务要用 docker 默认网桥网关 `172.17.0.1` 访问；如果推理服务也在 compose 网络里，则应写成服务名。

### 步骤六：建知识库、导文档、发布问答应用

1. 新建知识库 → 选择上一步的向量模型 → 导入 `docs/企业云服务器运维与安全制度.md`；
2. 在知识库"检索测试"中输入"服务器备份周期是多少天"，确认能召回分段；
3. 新建"简易智能体"应用，绑定大语言模型与该知识库，设置相似度阈值与召回数量；
4. 提示词建议：`仅依据【已知信息】作答；找不到就回答"制度未收录"；分条回答并标注章条编号`；
5. 发布应用，得到公开访问地址 `http://<IP>:8080/chat/<access_token>`。

> 说明：提示词决定了模型的"边界"。要求引用章条可以让回答可追溯，答辩或审计时能直接核对制度原文。

### 步骤七：开启限流与访问控制

`nginx.conf` 中已配置好两条规则：

- 普通页面与后台接口：只限制并发连接数（`limit_conn 20`），不做速率限制，避免登录被误伤；
- 问答流式接口（`chat_message / chat_open / chat_record`）：`limit_req rate=10r/s burst=20 nodelay`，超限返回 429，并关闭 `proxy_buffering` 保证 SSE 流式输出不被缓冲截断。

应用层访问控制：在应用"概览 → 访问限制"中开启认证，未认证访问会被重定向到登录页。

> 说明：访问控制分两层——网关负责"防刷"，应用负责"防未授权"。只做网关限流无法阻止匿名提问，只做应用认证无法防止登录用户高频刷接口，两者叠加才完整。

### 步骤八：监控与备份

```bash
# 监控：浏览器打开 http://<IP>:3001，初始化管理员后添加两个 HTTP 监控项
#   MaxKB 门户   -> http://mk-nginx/admin/login
#   MaxKB 后端   -> http://mk-app:8080/admin/login

# 备份
cp .env.example .env && vi .env      # 填 PG_PASSWORD
bash backup.sh
ls -lh backups/
```

`backup.sh` 做三件事：`pg_dump` 在线导出知识库数据库（含分段向量与应用配置）、打包 `nginx.conf` 与 `docker-compose.yml`、清理 7 天前旧备份。

> 说明：`pg_dump` 是在线逻辑备份，不锁表、不停机；恢复时把 `.sql` 灌回即可，适合知识库这种数据量不大但配置复杂的场景。

### 步骤九：恢复演练

```bash
docker compose stop maxkb
docker exec -i mk-app psql -U root -d postgres -c "DROP DATABASE maxkb;"
docker exec -i mk-app psql -U root -d postgres -c "CREATE DATABASE maxkb;"
docker exec -i -e PGPASSWORD="$PG_PASSWORD" mk-app psql -U root -d maxkb < backups/maxkb_vector_db_YYYYMMDD_HHMM.sql
docker compose start maxkb
```

## 5. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 页面/登录返回 503、429 | 限流规则写成了全局 `limit_req` | 只对问答接口启用 `limit_req`，普通 location 用 `limit_conn` |
| 模型答非所问、输出英文 | 平台下发 `content` 为数组（多模态格式），推理服务按字符串解析 | 已在 `llm_service/app.py` 的 `_normalize_messages()` 中拍平为纯文本 |
| 容器访问 `127.0.0.1:8100` 失败 | 容器内 localhost 指向容器自身 | 用 `172.17.0.1`（docker0 网关）或同网络服务名 |
| `pg_dump: role "postgres" does not exist` | MaxKB 内置库超级用户是 `root` 而非 `postgres` | 用 `-U root` 并设置 `PGPASSWORD` |
| 推理服务隔夜挂掉 | `nohup` 进程随会话结束被回收 | 改用 systemd 托管并设置 `Restart=always` |
| 嵌入服务构建卡在拉取基础镜像 | Docker Hub 访问受限 | 使用镜像加速地址或离线导入镜像 |

## 6. 安全说明

仓库中的示例配置不包含任何真实口令。部署时请：

1. 通过 `.env` 设置数据库密码，不要把 `.env` 提交到仓库；
2. 管理后台使用强口令，并限制仅内网访问；
3. 公开问答应用开启访问认证，定期轮换访问令牌；
4. 备份文件包含业务数据，应设置目录权限并异地留存。

## 7. 许可

本项目仅用于教学与技术验证，代码部分可自由参考与修改；文档内容为示例制度，请勿用于真实企业管理。
*（内容由AI生成，仅供参考）*
