# 研究材料索引（实验报告与数据审计）

**现行计划与规范不在这里**：执行计划看 [20270102 计划](../plan/20270102_printed_digits_recognizer_plan.md)（`docs/plan/README.md` 说明约定），规范看 [training_spec.md](../spec/training_spec.md)、[printed_digits_hyperparams.md](../spec/printed_digits_hyperparams.md) 与 [printed_digits_preprocessing_aug.md](../spec/printed_digits_preprocessing_aug.md)。

本目录只保留仍有证据价值的实测报告与数据审计：

- [printed_digits_b0_report_20270101.md](printed_digits_b0_report_20270101.md)：B0 模板基线单字指标实测报告（Python 镜像口径）。
- [printed_digits_dataset_audit.md](printed_digits_dataset_audit.md)：候选与标签数据集审计（含早期 v1/v2 候选修复背景）。
- [llm_omr/README.md](llm_omr/README.md)：通用/大模型 OMR 文献笔记与 kletka 计时记录索引；论文 PDF 放本地 `literature/papers/`（不入 git）。

早期研究计划、outline、学习路线与旧发布计划已清理（原文完整保留在 Git 历史提交记录中，需要时 `git log` 找回）。

相关入口：[product-research.md](../contracts/product-research.md)（产品契约）、[任务 README](../../tools/training/printed_digits/README.md)。