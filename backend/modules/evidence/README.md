# 依赖、许可证与自动核验

任务 3 的只读入口是 `GET /api/evidence/search`。任务 4 通过 `POST /api/verifications` 保存同一流水线的结果，并将有直接证据、无冲突且版本对齐的新增关系写入补全图。声明图和补全图沿用共享图读取层。

[实现及验收总结](../../../任务3与4实现及验收总结.md) 包含真实案例、数据准备、接口和复现命令。模块级入口见 [检索](retrieval/README.md) 和 [核验](verification/README.md)。
