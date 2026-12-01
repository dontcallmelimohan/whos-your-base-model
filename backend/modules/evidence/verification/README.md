# 自动核验与谱系补全

`judge.py` 结合该下游全部可用材料给出支持、反驳、来源冲突或证据不足。单边查询也检查其他来源，以便识别矛盾。负面结论不会覆盖原始声明。

`runs.py` 将运行报告、证据和入图状态写入同一个事务。历史报告保留当时的许可证和来源。规则复查时，一个曾获支持的候选可能因新发现的冲突退出补全图。

在 `backend/` 下运行本地批处理：

```sh
python -m modules.evidence.verification.batch --snapshot modelbiome-0000-29a44d0cda88-cases --limit 6
```

HTTP 入口及真实案例见[验收总结](../../../../任务3与4实现及验收总结.md)。
