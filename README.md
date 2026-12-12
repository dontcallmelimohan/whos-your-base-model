# Who Is Your Base Model? — 开放模型谱系查询与证据核验平台

课程大作业（北航 · 开源软件开发导论）。输入一个模型，查它基于谁、有哪些下游，
以及每条关系的**依据**：原文、出处、版本与检索状态。

核心交付是**可追溯的自动依赖核验与补全**：检查公开文档是否支持一条直接上游关系，
保留出处，并展示补全如何改变图和统计。

## 中期检查版本（2026-12-07）

| 工作包 | 本版可演示的内容 |
|---|---|
| 1 · 数据、目录与生态分析 | 单一快照、模型目录和关系字段、家族趋势、按关系类型查看补边差分及 CSV 导出 |
| 2 · 谱系探索 | 上下游局部图、声明图和补全图切换、直接下游分页、从边跳到同快照的证据 |
| 3 · 证据检索 | 本地模型卡和配置检索、按固定提交补查 Hugging Face、上下游许可证声明与证据定位 |
| 4 · 核验与补全 | 单模型和本地批处理、四类结论、版本对齐检查、核验历史和自动补边 |

Ecosystem 集中展示 Catalog、Rankings、Trends、Map、Analysis 和 Data。首页搜索进入 Lineage，可在图中查看关系证据，并在同一快照的 Map 中定位模型。批量核验和历史报告可从 Data 的 Evidence Tools 打开。 [Galaxy 说明](frontend/src/modules/galaxy/README.md)

## 启动演示

在本仓库根目录执行以下命令。安装依赖需要网络，仓库自带样例数据。后端在同一端口提供网页和 API。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run build
(cd backend && python -m scripts.seed)
(cd backend && python -m uvicorn app:app --host 127.0.0.1 --port 8000)
```

打开 [平台首页](http://127.0.0.1:8000/) 或 [API 文档](http://127.0.0.1:8000/docs)。
使用样例快照 `demo-2026-11` 可以浏览数据、目录和谱系。进入核验页，输入
`unsloth/Llama-3.2-1B-Instruct` 并关闭 Hugging Face 补查，可以离线查看一条已有微调关系的支持证据。

### 真实案例 · 从模型卡原文到补全图

在启动服务前，从本仓库根目录执行下列命令。已有固定的 Model Biome 分片时，将
`modelbiome_partial_0000.parquet` 放到 `data/raw/`，或用 `PLATFORM_DATA_DIR` 指向包含 `raw/` 的目录。
缺少分片时脚本会下载约 149 MiB 的数据并校验 SHA-256。

```bash
(cd backend && python -m scripts.seed_verification modelbiome)
```

1. 在 [核验页](http://127.0.0.1:8000/#/evidence?snapshot=modelbiome-0000-29a44d0cda88-cases&model=stabilityai/stable-video-diffusion-img2vid-xt) 关闭线上补查，点击「运行核验」。
2. 查看 README 第 21 行的 `finetuned from`，确认上游为 `stabilityai/stable-video-diffusion-img2vid`。结果应显示「支持」「版本已对齐」「已进入补全图」。
3. 点击「查看补全谱系」，对照声明图和补全图。该模型的局部图从 **0 条边增至 1 条**，点边可回到证据。
4. 点击「查看同快照差分」，查看父模型直接下游数 **0 → 1**。点击证据 ID 可回查历史核验，CSV 使用同一份差分结果。

版本隔离、家族统计和 Windows 启动命令见 [任务 3 与 4 验收报告](任务3与4实现及验收总结.md)。

### 同步 hub-stats

在 Ecosystem → Data 点击 Sync latest snapshot。默认取下载量前 20,000 的模型及其直接上游，首次同步约下载 1.8 GB。平台按上游提交和 SHA-256 校验，新快照和地图准备好后，全站统一使用该快照。历史数据留在本地库中。

也可从本仓库根目录运行下列命令准备数据。

```bash
(cd backend && python -m scripts.sync_hubstats --limit 20000)
```

全量导入使用 `--limit 0`。导入已有的 `models.parquet` 可通过 `PLATFORM_HUBSTATS` 指定文件路径，再运行 `(cd backend && python -m scripts.seed --source hubstats)`。
SQLite 默认为仓库下的 `data/platform.db`，也可通过 `PLATFORM_DB` 指定。升级旧库前请备份，迁移 `003` 会将旧版已确认的非基线候选改为待核验并保留原复核记录。

### 生成 Galaxy 大图

导入快照后，从本仓库根目录执行 `(cd backend && python -m scripts.build_galaxy)`，再打开 [模型星系](http://127.0.0.1:8000/#/galaxy)。附加 `--snapshot <快照 ID>` 可以生成指定快照。生成文件保存在平台数据库旁，不必重新构建前端。

### 开发与验证

```bash
make test
npm --prefix frontend run build
```

开发时可分别运行 `make api` 和 `make web`，前端在 `http://127.0.0.1:5173` 并代理 `/api`。
中期检查已验证 **85 项后端测试**、前端生产构建、真实案例补边与证据回跳，以及直接下游分页追加。

## 目录

```text
backend/
  app.py                  只注册路由
  shared/                 冻结契约：contracts / db / errors / config / graph_read / migrations
  modules/
    catalog/              任务 1：导入、搜索、详情、数据集
    analysis/             任务 1：核验汇总、差分、CSV
    lineage/              任务 2：局部谱系图
    evidence/
      retrieval/          任务 3：来源读取、规则提取、候选与证据
      verification/       任务 4：判定、核验记录、入图状态、批处理
    galaxy/               扩展：声明图点云预计算与读取
  scripts/seed.py         初始化数据
frontend/
  src/app/                导航、路由、占位页
  src/shared/             请求客户端、类型、样式（冻结层）
  src/modules/            每个工作包一个目录
fixtures/                 公共样例数据（冻结层，改动需四人同意）
tests/                    按工作包分目录：catalog / analysis / lineage /
                          evidence/retrieval / evidence/verification / integration
docs/                     契约、证据交接、分工与排期
```

## 接口一览

| 方法与路径 | 归属 | 说明 |
|---|---|---|
| `GET /api/health` | 公共 | 就绪检查 |
| `GET /api/meta` | 公共 | 上限常量、关系类型 |
| `POST /api/imports` | 1 | 导入（fixtures / hubstats / modeltree） |
| `GET /api/imports` | 1 | 导入记录 |
| `GET /api/snapshots` | 1 | 数据版本 |
| `GET /api/snapshots/{id}/stats` | 1 | 快照概况 |
| `GET /api/datasets` | 1 | 数据集关联 |
| `GET /api/models` | 1 | 搜索与分页 |
| `GET /api/model` | 1 | 模型详情 |
| `GET /api/graph` | 2 | 局部上下游图（`view=declared\|completed`） |
| `GET /api/graph/downstream` | 2 | 直接下游分页及总数 |
| `GET /api/analysis` | 1 | 统计指标（`view=declared\|completed`） |
| `GET /api/diff` | 1 | 补全前后差分 |
| `GET /api/analysis/export.csv` | 1 | 带快照与口径的 CSV |
| `GET /api/analysis/families` | 1、4 | 家族后代趋势与关系类型构成 |
| `GET /api/analysis/changes` · `GET /api/analysis/changes.csv` | 1、4 | 可回溯到证据及核验记录的自动补边差分 |
| `GET /api/evidence/search` | 3 | 只读检索上游证据与许可证 |
| `POST /api/extractions` | 3 | 规则抽取，生成候选与证据 |
| `POST /api/verifications` · `POST /api/verifications/batch` | 4 | 运行单模型核验或本地批处理 |
| `GET /api/verifications` · `GET /api/verifications/{run_id}` | 4 | 查询最近核验与历史报告 |
| `GET /api/candidates` | 4 | 候选列表（按状态过滤） |
| `GET /api/relations/{id}` | 4 | 关系详情 + 证据 + 核验历史 |
| `POST /api/relations/{id}/reviews` | 4 | 人工复核（兜底，自动核验为主） |

基础接口见 [接口契约](docs/CONTRACTS.md)，新增接口的参数与演示见 [谱系模块说明](frontend/src/modules/lineage/README.md) 和 [任务 3 与 4 验收报告](任务3与4实现及验收总结.md)。

## 文档

- [docs/CONTRACTS.md](docs/CONTRACTS.md) — 接口契约（冻结层，改动需四人同意）
- [docs/EVIDENCE_HANDOFF.md](docs/EVIDENCE_HANDOFF.md) — 任务 3 → 4 的字段、四类结论与入图门槛
- [CONTRIBUTING.md](CONTRIBUTING.md) — 代码归属、分支、迁移编号
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) — 第三方代码与数据许可
- [docs/平台搭建两周任务分工.md](docs/平台搭建两周任务分工.md) — 四人分工与排期

## 数据与许可

- 原始数据：[hub-stats](https://huggingface.co/datasets/cfahlgren1/hub-stats)（Apache-2.0），`models.parquet` 不进 Git。
- 参考实现：model-family-tree（MIT）。
- 本项目代码许可证待小组确认。
