# 天池 532467 比赛资料与首版 baseline

归档时间：2026-05-20

## 文件结构

- `screenshots/competition_information_fullpage.png`：比赛信息页完整长截图。
- `docs/`：从已下载官方赛题包整理出的题面、数据、评测、提交与快速开始文档。
- `docs/初步比赛策略.md`：本次分析后的初步策略和迭代方向。
- `results/baseline_model_decision_service.py`：首版规则 baseline 的 agent 决策代码备份。
- `results/actions_202603_*.jsonl`：首版仿真逐步动作日志。
- `results/run_summary_202603.json`：首版仿真运行汇总。
- `results/monthly_income_202603.json`：官方收益脚本核算结果。

## 首版运行结果

- 仿真周期：30 天
- 完成动作步数：676
- 运行耗时：124.84 秒
- 校验失败司机数：0
- 总净收益：206705.12
- 总偏好罚分：133700.0
- Token 用量：0

首版重点是先打通可复现链路：不依赖模型 API，不直读原始数据，只通过评测接口查询状态和货源。
