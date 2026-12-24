# 生态分析

`FamilyCharts.vue` 绘制三个家族的月度累计后代和衍生类型构成，展示同快照差分，并按当前类型筛选导出 CSV。可展开根模型清单和月度数值。点击差分中的证据 ID 打开当次核验记录。

根清单、遍历与统计见 [families.py](../../../../backend/modules/analysis/families.py)。复现命令和固定快照的实际数字见[验收总结](../../../../任务3与4实现及验收总结.md)。

## 固定档案研究

`StudyPage.vue` 读取 `study.json`，不依赖当前工作区数据库。通过 `python -m scripts.study_ecosystem` 生成，`python -m scripts.verify_study` 复核。账号范围、分母、统计限制和性能结果见[研究报告](../../../../docs/生态分析与扩容验证.md)。
