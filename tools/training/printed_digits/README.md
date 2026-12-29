# Printed Digits 训练任务

状态：Draft / M-1 未开始（2026-12-29）。

- 研究计划：[docs/research/printed_digits_plan.md](../../../docs/research/printed_digits_plan.md)
- 论文 outline：[docs/research/printed_digits_outline.md](../../../docs/research/printed_digits_outline.md)
- 训练规范：[docs/spec/training_spec.md](../../../docs/spec/training_spec.md)
- 产品契约：[docs/contracts/product-research.md](../../../docs/contracts/product-research.md)

## 目标

P/V 印刷数字（TAB 品数、实际印刷小节号、多小节休止计数等；拍号排除；X 正类）+ `other` 负样本；统一标签/归一化/模型；模板/原型、经典 ML、CNN 对比；按 unit/page 分组；P 做 LOO/grouped CV + holdout，V 外部。

## 待建

1. 产品 `--dump` 显式 glyph/evidence 导出（TAB `glyph_boxes`、printed token/count glyph；不导出 truth）。
2. `extract.py`：读产品 dump → 生成 `build/tmp/training/printed_digits/manifest.jsonl` / 归一化画布；逻辑 `printed` 不能当实际 glyph。
3. truth 对齐与人工复核：数字 0–9、X、负样本/uncertain 分层；负样本不得混入真数字/X/拍号/休止。
4. 模型：B0 模板/原型 + LR/Linear SVM/RBF SVM/kNN/Decision Tree/RF/HistGBDT/MLP；CNN 单列；source/P-V 分层；校准/abstain；Pareto。
5. 导出选中的模型权重/manifest，按契约回产品仓做 C++ 推理验证。

原始数据/产物只写 `build/tmp/training/printed_digits/` 或 `data/internal/`；不入库。
