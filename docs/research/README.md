# 研究材料索引（研究仓）

本目录放**研究计划、论文 outline、文献笔记**。产品侧的研究证据仍在产品仓 [`AIAOMR`](https://github.com/aleksey-45/AIAOMR) 的 `docs/research/`：

- [omr_benchmark](https://github.com/aleksey-45/AIAOMR/tree/master/docs/research/omr_benchmark)：整页五方系统级基准；
- [omr_case_studies](https://github.com/aleksey-45/AIAOMR/tree/master/docs/research/omr_case_studies)：dev-only 案例；
- [figures/blsme](https://github.com/aleksey-45/AIAOMR/tree/master/docs/research/figures/blsme)：BLSME 字体/原型研究图；
- `style_inventory.md`、`hollow_analysis.md`、`font_hollow_study.md`、`font_matrix_study.md`：与产品评估证据绑定的研究分析（暂留产品仓，由产品归档报告引用）。

## 本仓研究

- [staff_omr_plan.md](staff_omr_plan.md) / [staff_omr_outline.md](staff_omr_outline.md)：Acquisition-Aware Staff Symbol Verification。
- [printed_digits_plan.md](printed_digits_plan.md) / [printed_digits_outline.md](printed_digits_outline.md)：Acquisition-Aware Printed Digit Recognition（工作线 2）。
- [llm_omr/](llm_omr/README.md)：通用/大模型 OMR 文献笔记。

## 训练

- 所有离线训练任务规范：[docs/spec/training_spec.md](../spec/training_spec.md)
- 训练代码：[tools/training/](../../tools/training/README.md)
- 产品最小契约：[docs/contracts/product-research.md](../contracts/product-research.md)

## 迁移说明

2026-12-29 从产品仓迁入 staff/printed digits 计划与 outline、`training_spec.md`、`llm_omr/`。产品仓 `docs/research/` 保留被 README/归档报告引用的证据文件；后续若研究仓远端地址确定，可把交叉引用改为固定链接/或再迁证据。
