# 证据与许可证检索

在 `backend/` 下运行 `python -m scripts.seed_verification modelbiome`，然后运行只读命令。

```sh
python -m modules.evidence.retrieval.pipeline stabilityai/stable-video-diffusion-img2vid-xt --snapshot modelbiome-0000-29a44d0cda88-cases
```

`--parent` 指定上游，`--online` 开启 Hub 补查。线上文件固定到仓库提交。Model Biome 用分片版本标记正文与字段。hub-stats 的数据集提交和模型仓库提交具有不同的版本身份。

`modelbiome.py` 默认导入六个真实验收仓库。使用 `python -m modules.evidence.retrieval.modelbiome --all` 导入整个固定分片。已索引的 Model Biome 正文也可供其他快照检索，结果保留原始版本。

若任务 1 提供了额外本地材料，运行 `python -m modules.evidence.retrieval.material_index index.json`。JSON 示例中的版本、模型和原文均需换为实际来源。每条记录是这个仓库在索引中的完整材料，重复导入会替换该记录。

```json
{
  "snapshot_id": "your-snapshot",
  "cards": [{
    "model_id": "org/child",
    "path": "README.md",
    "revision": "actual-source-revision",
    "text": "This model was fine-tuned from org/base.",
    "config": {"config.json": {"base_model": "org/base"}}
  }]
}
```

`revision` 可填原仓库 SHA 或材料所属快照标识；缺失或不能与声明图对齐的材料可供核验展示。各来源使用实际采集版本。完整接口与统计口径见[验收总结](../../../../任务3与4实现及验收总结.md)。
