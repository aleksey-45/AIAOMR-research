# 产品 ↔ 研究/训练最小契约

状态：Draft v0.1（2026-12-29）。本文件只定义两仓之间的最小接口；训练数据、标签、split、实验和论文属于研究仓内部，不是契约。

## 1. 总原则

- 产品运行链纯 C++；研究/训练纯 Python（dev-only）。产品不依赖 Python/sklearn/模型文件。
- **候选/几何/归一化只在产品侧实现**；研究仓不重写 TAB 弦带/连通域、skeleton printed 检测等逻辑。
- 数据导出是**只读**的：不携带 truth/标签；不修改产品输出/判定；默认关闭、显式开启、受控输出路径。
- 每份数据/模型记录 **product commit / exe sha256 / dump schema version / feature version**，保证论文和复现可追溯。
- 公开版本不能包含内部语料、truth、原图裁剪或受限权重；见 [README](../../README.md) 的数据/许可部分。

## 2. 产品 → 研究：glyph/evidence 导出（待实现）

建议作为显式 `--dump` 扩展（默认关闭，非环境变量暗门），最小记录字段：

```text
schema_version, product_commit, product_exe_sha256
unit, class, page, system, cell/measure
source: tab_digit | tab_tie | tab_mute | printed_measure | multi_rest_count | other
candidate_id, source_kind, bbox, mask/crop_path
optional: is_tied, string, evidence/confidence, reason
```

- **不导出**：truth、人工标签、split、负样本标签；这些由研究仓用自己的 truth/复核产生。
- TAB 可先用现有 dump 的 `measure.json` evidence + `tab.png` 在 Python 重建；正式数据以产品导出的 `glyph_boxes`/mask 为准。
- 小节号/计数目前 dump 只有逻辑 `printed`；需要产品显式导出 **printed token/count 的真实 glyph 框/掩码**，否则研究仓无法可靠裁字。
- 导出物只写本地/受控目录（例如 `build/tmp/training/...`），不入库。

## 3. 研究 → 产品：最终模型（待实现）

研究仓产出的模型清单最小字段：

```text
model_id, model_version
feature_version, canvas/normalization (例如 32x48, blur, L2)
class_order: 0..9 (+X if included) (+other/reject if model has it)
weights: 文件/格式/量化说明，C++ 可嵌入
calibration: score/margin 语义、阈值来源
training_manifest_hash, product_commit/dump_schema_version
metrics per source (TAB/小节号/计数/P/V/acquisition) + 未验证项
```

- 只移植**最终选中模型**到产品 C++；9 个经典模型 + CNN 的实验实现留在研究仓。
- 产品侧需要：C++ 推理/归一化、权重、golden/parity 测试、端到端 A/B、性能/health。
- 阈值（accept/margin）按产品 calibration registry/measured 证据流程登记；不直接把研究仓阈值带进产品。

## 4. 共享规范

- 归一化/画布（如 aspect-preserving letterbox + blur + L2）及输入定义；
- 类别顺序、X/拍号/休止等符号语义；
- dump schema 版本、模型 manifest 版本；
- 特征/推理 parity（固定 mask → 期望画布/输出）；
- 数据/权重许可与可发布性。

## 5. 当前缺口

- 产品 `--dump` 尚未导出 printed token/count 的真实 glyph 框；TAB `glyph_boxes` 也未序列化。
- 研究仓 `tools/training/printed_digits/` 尚无导出/训练脚本。
- 契约字段/版本号在首个导出实现后冻结；变更须同步两仓。
