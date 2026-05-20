# manbang-aliyun-agent

阿里云天池“满帮集团 Agent 算法大赛：基于 Agentic AI 的卡车司机连续找货决策”本地资料、baseline agent、运行结果与提交包。

## Contents

- `demo_docs_release_20260509/`: 官方 demo 包解压后的文档、仿真代码、数据与本地 baseline 改动。
- `tianchi_532467_artifacts/`: 题面截图、整理文档、初步策略、baseline 备份与运行结果。
- `tianchi_532467_baseline_v1_submit.zip`: 可上传测试的首版提交包。

## Baseline

当前 `demo_docs_release_20260509/demo/agent/model_decision_service.py` 是首版纯规则 baseline：

- 不直读评测数据文件，决策时通过 `SimulationApiPort` 查询状态与货源。
- 不调用模型，token 用量为 0。
- 本地 30 天仿真已跑通，动作校验失败司机数为 0。

运行摘要见 `tianchi_532467_artifacts/docs/初步比赛策略.md`。
