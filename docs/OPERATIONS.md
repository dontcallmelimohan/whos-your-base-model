# 运行与数据复现手册

[项目首页](../README.md) · [接口契约](./CONTRACTS.md) · [证据判定](./EVIDENCE_HANDOFF.md) · [生态研究](./生态分析与扩容验证.md)

先按[快速开始](../README.md#快速开始)安装依赖并构建前端。下文命令从 Git 仓库根目录执行。新终端先运行 `source .venv/bin/activate`。涉及数据库路径的变量须在导入数据和启动服务时保持一致。

| 目标 | 数据来源 | 首次需要准备的内容 |
| --- | --- | --- |
| 浏览小型谱系、试用本地核验 | 仓库内的 `fixtures/` | 无需额外数据 |
| 查看 Study 交互报告 | 前端内置的 `study.json` | 无需下载周档案 |
| 复现一条有原文依据的补全关系 | 固定的 Model Biome 分片 | 约 149 MiB |
| 构建 2 万、50 万或 100 万模型快照 | 2026-11-11 固定周档案 | 原始文件约 1.73 GB，另需数据库与布局空间 |
| 重新计算 Study | 同一周档案及发布账号标注 | 可复用周档案，标注文件约 14 MB |

## 运行与存储

后端在同一端口托管 API 与 `frontend/dist/`。每次更换数据库或启用后端环境变量后，在对应终端重新启动服务。

```bash
(cd backend && python -m uvicorn app:app --host 127.0.0.1 --port 8000)
```

| 变量 | 默认值或用途 |
| --- | --- |
| `PLATFORM_DATA_DIR` | 默认使用仓库内的 `data/`，存放原始材料与研究标注 |
| `PLATFORM_DB` | 默认为数据目录下的 `platform.db`，可为扩容实验指定独立 SQLite 文件 |
| `PLATFORM_HUBSTATS` | 默认指向仓库上一级的 `models.parquet`，可设置为已有档案的绝对路径 |
| `DEEPSEEK_API_KEY` | 可选，仅供后端进程读取 |
| `DEEPSEEK_MODEL` | 可选，覆盖后端默认模型 `deepseek-flash` |

> [!IMPORTANT]
> 服务面向本机使用，没有内置用户鉴权。启用在线功能时仅绑定本机地址。升级已有数据库前先备份，迁移 `003` 会将旧版已确认的非基线候选重新置为待核验，并保留原复核记录。

## 从原文复现一条补全关系

在启动服务前执行下列命令。脚本检查 `data/raw/modelbiome_partial_0000.parquet`，缺失时下载固定分片并校验 SHA-256。

```bash
(cd backend && python -m scripts.seed_verification modelbiome)
(cd backend && python -m uvicorn app:app --host 127.0.0.1 --port 8000)
```

1. 打开 [SVD XT 核验页](http://127.0.0.1:8000/#/evidence?snapshot=modelbiome-0000-29a44d0cda88-cases&model=stabilityai/stable-video-diffusion-img2vid-xt)，取消 **Look up missing sources on Hugging Face**，保持 DeepSeek 关闭，点击 **Verify**。
2. 查看模型卡第 21 行的 `finetuned from`。该句指向 14 帧的 `stabilityai/stable-video-diffusion-img2vid`，表明 25 帧的 XT 模型以它为直接上游。
3. 对比声明图和补全图。局部图从 **1 个节点、0 条边**变为 **2 个节点、1 条边**。新增边从 SVD 指向 SVD XT，类型为微调。
4. 查看同快照差分，确认上游的直接下游数从 0 变为 1。用证据 ID 回到核验报告，检查文件、位置、引文与版本。

这条关系的自动补全依赖该分片中的模型卡。另一份档案即使包含相同模型 ID，也必须独立检查证据是否与目标快照对齐。

## 构建百万模型快照

下面的命令把下载量前 100 万个模型及其直接上游导入独立数据库，预计算地图后，在 8176 端口提供服务。先试用较小样本时可将 `--limit` 改为 `20000` 或 `500000`。调整导入上限不会缩小原始档案的下载量。

```bash
export PLATFORM_DB="$PWD/data/ecosystem-lab.db"
(cd backend && python -m scripts.seed_verification hubstats --weekly --limit 1000000 --map)
(cd backend && python -m uvicorn app:app --host 127.0.0.1 --port 8176)
```

- 在 [Data](http://127.0.0.1:8176/#/data) 按脚本输出的快照 ID 选择对应版本。历史快照的选择保留在当前页面链接中。
- 在 [Map](http://127.0.0.1:8176/#/galaxy) 打开 **Search & filters**，按家族、关系类型或模型 ID 定位。按 `F` 切换浏览器全屏，按 `H` 隐藏或恢复控件。浏览器禁用全屏时仍可使用铺满窗口的地图。
- 在 [Study](http://127.0.0.1:8176/#/ecosystem/study) 切换研究范围。Study 使用随前端发布的汇总结果，与当前浏览快照相互独立。

固定周档案默认下载到 `data/raw/weekly_models_2026-11-11.parquet`。若 `PLATFORM_HUBSTATS` 已指向校验通过的周档案，脚本直接复用。需要同时导入 Model Biome 案例时，将子命令中的 `hubstats` 改为 `both`。

### 手动生成星系图

```bash
(cd backend && python -m scripts.build_galaxy)
```

省略 `--snapshot` 时使用默认快照。指定版本时在命令末尾添加 `--snapshot <快照ID>`。布局和索引写入数据库旁的 `<数据库文件名>.galaxy/` 目录。重新生成后刷新地图即可。详见[采样规则与文件结构](../backend/modules/galaxy/README.md)。

### 同步最新公开数据

在 **Ecosystem → Data** 选择 **Sync latest snapshot**。默认取下载量前 20,000 的模型及其直接上游。同步完成且地图就绪后，平台更新全站默认快照，历史版本仍可浏览。最新的 hub-stats 与固定周档案是不同的数据源，复现研究时请使用上文的 `--weekly` 选项。

```bash
# 命令行同步最新数据
(cd backend && python -m scripts.sync_hubstats --limit 20000)

# 或者从 PLATFORM_HUBSTATS 指定的本地文件导入
(cd backend && python -m scripts.seed --source hubstats --limit 20000)
```

以上两种方式任选其一。全量导入使用 `--limit 0`，请预留相应的磁盘空间。命令行导入后，可用输出的快照 ID 单独生成地图。

## 可选的 DeepSeek 辅助检索

在启动后端的终端设置密钥。以下 zsh 示例使用隐藏输入，命令历史中只保留变量名。

```zsh
read -rs 'DEEPSEEK_API_KEY?DeepSeek API key: '
export DEEPSEEK_API_KEY
```

在 **Evidence** 勾选 **DeepSeek · find additional passages** 后点击 **Verify**。每次启用最多向服务商发送一次请求，包含模型 ID 和最多 36 段、合计不超过 6,000 字符的材料摘录，可能产生费用。仅对允许向服务商披露的材料启用该功能。

后端仅保留能在原文中逐字匹配的提示。无密钥、无可用片段、响应无效、网络超时或限流时，仍返回本地规则结果。批量核验在本地运行。要完全离线核验，需同时关闭 Hugging Face 补查与 DeepSeek。

## 研究复算与开发验证

使用[研究报告中的复算步骤](./生态分析与扩容验证.md#七复算)生成汇总数据并交叉验证。重新生成前端数据后，运行 `npm --prefix frontend run build` 更新静态页面。

```bash
make test
npm --prefix frontend run build
```

若在 Windows 上运行或需对照中期测试环境，可参考[中期验收记录](../任务3与4实现及验收总结.md)。历史实验的样本和计时仅适用于记录所列的数据版本。
