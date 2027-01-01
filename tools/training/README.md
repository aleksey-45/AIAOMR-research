# 训练工具（dev-only）

本目录放离线数据提取、标签对齐/复核、训练/导出/评测脚本；不进入产品运行链。共同规则见 [training_spec.md](../../docs/spec/training_spec.md)。

约定：

- 当前阶段依赖装 `requirements.txt`（轻量），后续训练阶段再装 `requirements-train.txt`；测试与风格配置在 `pyproject.toml`（pytest/ruff/black，`line-length=100`、`py310`）。
- `tools/training/common/`（后续训练阶段建）：切分、CV、校准、权重导出/`--check`、特征 parity 等通用设施；
- `tools/training/<task>/`：任务 README、`extract.py`、后续 `labels/`、`split.json`、`train.py`、`export.py`、`model_manifest.json`；
- 原始数据/候选 mask/特征/CV/模型/日志只写 `build/tmp/training/`（或 `data/internal/`），均已 git 忽略；不提交裁片、大文件或内部语料；
- 候选只通过产品显式只读导出获取（统一开关 `--dump-training-glyphs` 同时导出 TAB 与非 TAB 宽版五细源候选），提取不依赖 truth；不在本仓重写候选几何；
- 来源分析只分 `source_group = tab / non_tab` 两组（细 `source` 仅作追溯元数据），两组均不作模型输入特征；统一 `0–9 + X` 一起训，按 unit 切分；
- 印刷数字任务统一为 `0–9 + X` 11 类一起训练/评测（X 索引 10，拍号排除，X 不进 `other`）；标签规则与当前固定文件见 [printed_digits/labels/README.md](printed_digits/labels/README.md)；
- 最终模型只把选中的权重/manifest/C++ 推理带回产品仓；候选实验模型与训练代码留在本仓。

当前任务：

- [printed_digits/README.md](printed_digits/README.md)（`0–9 + X` 统一任务；TAB + 宽版 non_tab 全量候选提取与上下文导出已实现；`review.py` 提供同标签矩阵批量复核工作区；`merge_units.py` 支持只提取新增单元并合并进现有数据集/工作区；首轮人工清洗与 owner 复核已完成，当前固定标签为 `labels/current.jsonl`（35,001 条标签，正类 28,976；`labels/exclusions.jsonl` 597 条非数字排除）；训练 harness 与 Track A 装车 pilot 为下一阶段（见 [docs/plan/current.md](../../docs/plan/current.md)））
- staff OMR 研究（候选复核任务，计划见 [staff_omr_plan.md](../../docs/research/staff_omr_plan.md)；代码目录待建，建议 `tools/training/staff_verifier/` 并在动手时在此登记，复用 `tools/training/common/`）