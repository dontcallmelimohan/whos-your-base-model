<h1 align="center">Who Is Your Base Model?</h1>

<p align="center"><strong>开放模型供应链分析与谱系核验平台</strong></p>

<p align="center">沿着模型之间的派生关系追溯上游，回到原始模型卡核对证据，在固定数据快照上研究模型复用。</p>

<p align="center">
  <a href="./backend/app.py"><img alt="API 0.2.0" src="https://img.shields.io/badge/API-v0.2.0-2563EB?style=flat-square"></a>
  <a href="https://github.com/dontcallmelimohan/whos-your-base-model/stargazers"><img alt="GitHub Stars" src="https://img.shields.io/github/stars/dontcallmelimohan/whos-your-base-model?style=flat-square&amp;logo=github"></a>
  <a href="https://www.python.org/"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white"></a>
  <a href="./backend/requirements.txt"><img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.115-009688?style=flat-square&amp;logo=fastapi&amp;logoColor=white"></a>
  <a href="./frontend/package.json"><img alt="Vue 3" src="https://img.shields.io/badge/Vue-3-35495E?style=flat-square&amp;logo=vuedotjs&amp;logoColor=4FC08D"></a>
</p>

<p align="center">
  <a href="#项目综述">项目综述</a> ·
  <a href="#系统架构">系统架构</a> ·
  <a href="#核心能力">核心能力</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#生态研究">生态研究</a> ·
  <a href="./docs/OPERATIONS.md">运行手册</a>
</p>

<p align="center">
  <a href="./docs/images/lineage-merge.png"><img width="49%" alt="Llama 3.1 合并模型的两个直接上游与关系详情" src="./docs/images/lineage-merge.png"></a>
  <a href="./docs/images/galaxy-1m.png"><img width="49%" alt="百万模型快照中的家族分布与二十万点星系图" src="./docs/images/galaxy-1m.png"></a>
</p>

<p align="center"><sub>左图展示两个上游如何合并为一个模型。右图展示百万模型快照中不同家族的分布。点击图片可查看原图。</sub></p>

## 项目综述

**Who Is Your Base Model?** 以 Hugging Face 的公开模型仓库为研究对象，将模型 ID、上游声明、模型卡原文与仓库版本关联起来。使用者可以从一个模型出发，追踪微调、适配器、量化与合并关系，检查一条关系的依据，并观察补全关系后下游统计如何变化。

例如，`Llama-3.1-8B-SLERP-0.5` 声明了两个直接上游，分别是 Llama 3.1 的基础版与指令版。相反，在固定的 Model Biome 样本中，SVD XT 的上游字段为空，但模型卡第 21 行明确写出了微调来源。这两个例子说明了平台为何分别保存两种视图。

| 视图 | 收录范围 | 适合回答的问题 |
| --- | --- | --- |
| 声明图 `declared` | 快照中由结构化字段和标签声明的关系 | 发布者公开声明了哪些直接上游？ |
| 补全图 `completed` | 声明图及通过核验、与快照版本对齐的新增关系 | 哪些遗漏关系有原文支持？补全后哪些统计发生了变化？ |

> [!IMPORTANT]
> 图中箭头从上游指向下游。平台核验的是公开材料能否支持一条关系。模型名称相似、被文档提及或被大模型推荐，都不足以证明真实训练过程。

## 系统架构

```mermaid
flowchart TB
    Snapshot["Hugging Face 模型快照"] --> Import["DuckDB · 解析声明与去重"]
    Import --> Store[("SQLite · 模型、关系与版本")]
    Cards["模型卡、YAML 与配置文件"] --> Check["证据检索与规则核验"]
    Check -->|原文、定位与核验结论| Store
    Store --> API["FastAPI · 图查询与统计差分"]
    Store --> Layout["NumPy · 预计算家族布局"]
    Layout -->|点云与索引| API
    API --> UI["Vue 3 · SVG 局部谱系与 WebGL 2 星系图"]
    Snapshot -->|固定周档案| Study["DuckDB · 分组统计与独立复算"]
    Study -->|study.json| Report["Study · 样本对照与 CSV 导出"]
```

**在线查询**按快照读取 SQLite。局部谱系保留多上游关系，直接下游按需分页。星系图每个模型只布局一次，浏览器先读取点云，再按需请求模型详情。

**离线研究**直接读取固定周档案，按任务、创建时间和下载排名分组。研究页随前端发布汇总数据，切换本地快照或调整地图筛选条件都不会改变研究结果。

## 核心能力

| 模块 | 主要功能 | 实现 |
| --- | --- | --- |
| 数据目录 | 导入模型元数据，保留样本外的直接上游，按快照查询模型和数据集关联 | [Catalog](./backend/modules/catalog/) |
| 谱系探索 | 双向遍历、关系过滤、下游分页、沿边回查证据 | [Lineage](./frontend/src/modules/lineage/) |
| 证据检索 | 解析本地材料，按需补查 Hugging Face，保存原文、文件路径、行号与版本 | [Retrieval](./backend/modules/evidence/retrieval/) |
| 关系核验 | 区分支持、反驳、冲突与证据不足，记录核验历史，支持本地批处理 | [Verification](./backend/modules/evidence/verification/) |
| 星系图 | 全屏浏览、家族定位、关系类型筛选，在地图和局部谱系之间跳转 | [Galaxy](./frontend/src/modules/galaxy/) |
| 生态分析 | 区分直接下游与可达后代，比较家族趋势、补全差分和不同抽样范围 | [Analysis](./frontend/src/modules/analysis/) |

### 证据如何进入补全图

1. **检索声明与原文。** 从快照读取上游字段，检查模型卡正文、YAML 和配置。启用在线补查时记录实际读取的仓库提交。
2. **核对关系。** 规则逐项检查上游、下游、方向与类型。只有证据直接支持、来源无冲突、版本对齐的候选关系才自动加入补全图。
3. **追溯变化。** 在同一快照切换两种视图，从差分记录回到当次核验报告和对应原文。

可选的 DeepSeek 辅助检索用于寻找额外段落。后端逐字核对引文，单独展示提示。提示本身不会触发自动补边。详见[证据判定与版本约定](./docs/EVIDENCE_HANDOFF.md)。

## 快速开始

以下命令适用于 macOS 或 Linux，使用 Python 3.12、Node.js 24 和 npm。首次安装依赖需要网络。仓库内置样例快照，无需 API 密钥或外部数据库。

```bash
git clone --branch feat/galaxy https://github.com/dontcallmelimohan/whos-your-base-model.git
cd whos-your-base-model

python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run build

(cd backend && python -m scripts.seed)
(cd backend && python -m scripts.build_galaxy --snapshot demo-2026-11)
(cd backend && python -m uvicorn app:app --host 127.0.0.1 --port 8000)
```

打开[平台首页](http://127.0.0.1:8000/)或[交互式 API 文档](http://127.0.0.1:8000/docs)。首次启动可按以下步骤验证。

1. 打开[健康检查](http://127.0.0.1:8000/api/health)，确认 `data_ready` 为 `true`。全新样例库包含 **14 个模型、12 条关系**。
2. 搜索 `unsloth/Llama-3.2-1B-Instruct`，逆着箭头追溯到 `meta-llama/Llama-3.2-1B-Instruct`。
3. 在 [Evidence](http://127.0.0.1:8000/#/evidence?snapshot=demo-2026-11&model=unsloth/Llama-3.2-1B-Instruct) 关闭 Hugging Face 在线补查，点击 **Verify**，查看支持该微调关系的本地证据。

样例库用于验证操作流程。要复现 SVD XT 补边、构建百万模型快照或配置辅助检索，请阅读 **[运行与数据复现手册 →](./docs/OPERATIONS.md)**。

## 生态研究

### 热门模型能代表整个复用生态吗？

以 2026 年 11 月 11 日的 Hugging Face 周档案为基准，选取中美各四个上游发布账号。按下载排名截取样本后，统计 2026 年 1 至 10 月创建、跨账号复用这些上游的文本生成模型。每组按下游模型 ID 去重。

| 下载排名范围 | 中国组量化占比 | 中国组适配器占比 | 美国组量化占比 | 美国组适配器占比 |
| --- | ---: | ---: | ---: | ---: |
| 前 2 万 | 72.3% | 2.6% | 72.2% | 1.4% |
| 前 50 万 | 38.6% | 20.2% | 43.6% | 16.7% |
| 前 100 万 | 21.9% | 39.9% | 31.1% | 31.3% |
| 完整周档案 | 16.8% | 47.3% | 23.1% | 38.6% |

**抽样范围会改变两种派生方式的排序。** 在下载量前 2 万的样本中，两组均以量化更常见。扩大到完整周档案后，两组的适配器占比都超过量化。一个模型可以声明多种关系，各列占比可能重叠。

**头部上游会改变组间比较。** 完整周档案中，中国组与美国组分别关联 36,899 和 13,137 个下游模型。分别移除组内最大上游 Qwen 和 Google 的关系后，保留其他合格上游并重新去重，结果变为 2,464 和 6,732 个。

> [!NOTE]
> 组别表示八个指定上游账号的机构归属。下游发布者可来自任何地区。比较结果仅描述这些账号的公开复用关系，无法据此推断国家整体 AI 水平。

[研究报告与原始计数](./docs/生态分析与扩容验证.md) · [交互研究页](http://127.0.0.1:8000/#/ecosystem/study) · [汇总数据](./frontend/src/modules/analysis/study.json) · [独立复算程序](./backend/scripts/verify_study.py)

### 数据规模与展示范围

| 数据层 | 规模 | 统计范围 |
| --- | ---: | --- |
| 固定周档案 | 3,236,361 行 | 研究脚本读取的原始模型记录，包含重复 ID |
| [百万模型快照](./docs/images/snapshot-1m.png) | 1,013,398 个节点 · 500,512 条声明关系 | 下载量前 100 万及其直接上游 |
| [星系图](./docs/images/galaxy-1m.png) | 200,000 个点 | 在 519,526 个有关系的节点中抽取，覆盖 38.5% |

地图抽样只影响点云展示。局部谱系可查询整个已导入快照，研究统计使用独立的档案数据。

## API 概览

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/health` · `/api/snapshots?history=true` | 检查数据就绪状态、列出历史快照 |
| GET | `/api/models` · `/api/model` | 搜索模型与读取详情 |
| GET | `/api/graph` · `/api/graph/downstream` | 查询局部谱系、分页读取直接下游 |
| GET | `/api/evidence/search` | 只读检索证据及许可证声明 |
| POST | `/api/verifications` · `/api/verifications/batch` | 运行单次核验或本地批量核验 |
| GET | `/api/galaxy` · `/api/galaxy/points` | 获取地图元数据与二进制点云 |
| GET | `/api/analysis/families` · `/api/analysis/changes.csv` | 查询家族统计、导出补全差分 |

完整请求参数、返回结构与错误处理见[接口契约](./docs/CONTRACTS.md)及运行中的 [OpenAPI 描述](http://127.0.0.1:8000/openapi.json)。

## 仓库结构

```text
.
├── backend/
│   ├── app.py          # FastAPI 入口与静态页面托管
│   ├── modules/        # 目录、谱系、证据、地图和分析
│   ├── shared/         # 数据契约、读图逻辑与数据库迁移
│   └── scripts/        # 数据导入、点云构建、统计与复算
├── frontend/src/
│   ├── app/            # 应用入口与路由
│   ├── modules/        # 业务页面与可视化组件
│   └── shared/         # 请求客户端、类型和主题
├── fixtures/           # 随仓库提供的小型样例
├── tests/              # 后端模块测试与集成测试
└── docs/               # 运行手册、研究报告与接口文档
```

## 开发与贡献

在仓库根目录运行 `make test` 和 `npm --prefix frontend run build`。开发时可在两个终端分别运行 `make api` 与 `make web`，由 Vite 将 `/api` 请求代理到后端。

欢迎通过 [Issues](https://github.com/dontcallmelimohan/whos-your-base-model/issues) 提交可复现案例。涉及谱系或核验结果时，请附模型 ID、快照 ID、图视图与预期关系，并移除凭据和私有材料。协作流程见[贡献指南](./CONTRIBUTING.md)。

## 数据与许可

本项目源于北京航空航天大学《开源软件开发导论》课程实践。原始 Parquet 文件、SQLite 数据库与本地凭据不随仓库分发。第三方实现、数据来源与许可见[第三方声明](./THIRD_PARTY_NOTICES.md)。

## GitHub 仓库与开源进展

项目源码已在 [GitHub](https://github.com/dontcallmelimohan/whos-your-base-model) 公开。欢迎通过[终期演示分支](https://github.com/dontcallmelimohan/whos-your-base-model/tree/feat/galaxy#readme)查看完整实现，按[运行手册](./docs/OPERATIONS.md)启动平台，或按[研究报告](./docs/生态分析与扩容验证.md#七复算)复算结果。项目自身的开源许可证尚未确定。
