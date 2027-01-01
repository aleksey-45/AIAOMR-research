# Paper Outline

日期：2026-12-29  
状态：Draft v0.1（结构与 claim 先定；结果处用 `[TBD]`，不预填数字）  
配套计划：[printed_digits_plan.md](printed_digits_plan.md)；staff workstream：[staff_omr_outline.md](staff_omr_outline.md)

## Title

**Acquisition-Aware Printed Digit Recognition in Music Scores: Templates, Classical Models, and CNNs under Source Shift**

中文：**乐谱印刷数字的获取链感知识别：模板、经典模型与 CNN 的统一基准**

目标长度：6–8 页（workshop / short paper / 学生期刊）；如果与 staff 符号合并为 umbrella paper，则按 10–14 页 full paper 重新组织，不把数字硬塞进 staff 6–8 页稿。

合并候选标题（仅在结果支持跨符号族共同结论时）：

> *Acquisition-Aware Verification of Printed Music Symbols: Staff Glyphs and Printed Digits*

## Abstract（150–200 词，待填）

1. OMR 的印刷数字不仅是 TAB 品数，还包括小节号、多休止计数等；实际输入跨 P/V、字体/尺度与获取链。
2. 现有印刷数字工作多报 clean 准确率，缺少**统一来源/标签、acquisition shift、hard negatives、拒认与成本**的受控比较；模板/经典 ML 与 CNN 的结论也因数据/实现差异不一致。
3. 我们构建统一的 P/V 印刷数字 benchmark（TAB 品数 + 实际小节号/计数，X 正类，拍号排除），比较模板/原型、经典模型与 CNN，并分析 hard-negative/拒认/Pareto。
4. `[TBD]`：池化来源是否获益；哪类模型在何种 acquisition 下占优；拒认/hard-negative 边界；X/跨域结果。
5. 结论：给出乐谱印刷数字的 design implications；不预设 CNN 胜出，报告负结果/限制。

**Keywords**：Optical Music Recognition; Printed Digit Recognition; Template Matching; Classical Machine Learning; CNN; Source Shift; Hard Negatives; Calibration/Abstention

## 1. Introduction（约 0.75–1 页）

- 开场：乐谱里所有“印刷数字”并非同一种分布——TAB 品数、小节号、多休止计数在字体/尺度/位置/候选生成上不同，但共享 0–9 字形任务。
- 现实问题：P/V、scan/export/video、低清/压缩/模糊/线笔画变化；模板/规则长期是产品基线，SVM/CNN 是否值得替换、在哪些条件下值得？
- 缺口：
  - 缺少统一 P/V、统一来源与 label taxonomy 的印刷数字 benchmark；
  - 缺少同一候选/特征/划分下模板/经典模型/CNN 的 Pareto 与拒认比较；
  - hard-negative/负样本获取、X 正类与上下文拒绝的边界未系统化。
- 本文问题（RQ1–RQ3，见下）与贡献 1–4：
  1. 统一印刷数字数据/标签/来源协议（TAB 品数 + 小节号 + 计数，X 正类，拍号排除）；
  2. 同一候选/特征/划分下的模板/原型、经典模型、CNN 分层评测；
  3. source/acquisition shift、hard-negative 与拒认/校准分析；
  4. accuracy–cost / label-budget Pareto 与可执行建议；负结果如实报告。

### RQ

- **RQ1**：来源（TAB 品数/小节号/计数）、P/V、C0–C4 获取链如何改变数字 recall/precision、5/6/6/8 混淆与 X 行为？
- **RQ2**：同一数据/特征/划分下，模板/原型、经典模型与 CNN 的 accuracy–cost Pareto 如何变化？统一池化 vs 分源/加权训练的收益和代价？
- **RQ3**：`other`/拒认可处理哪些 hard negatives？哪些负样本只在形状上可分、哪些应由上下文门/abstain 处理？
- **RQ4（可选）**：P→V、内部→公开字体（Chars74K/TMNIST）的跨域表现；X 正类泛化。

## 2. Related Work（约 1 页）

- **Classical OCR / template & prototype matching**：NCC、模板库、medoid/原型、Tesseract 传统轮廓/自适应分类；印刷数字上的强基线。
- **Classical ML for printed digits**：HOG/BoF/统计矩/投影 + SVM/kNN/DT/RF/MLP；多字体/仪表/七段/MICR 文献（Kadir 2019、中文仪表 2023、Haseeb 2024、Chen & Huang 2023、Derdour & Mouss 2015、Uchida 2016）；引用时区分数据集/获取域。
- **CNN for printed/multi-font digits**：LeNet/轻量/VGG/ResNet；机器印刷/多字体数字的强上限（Uchida 2016）；MNIST 是手写，不能直接当印刷数字证据。
- **Acquisition/source shift & robustness**：低清、压缩、模糊、笔画变化；跨域（P→V、合成→真实）；与 staff workstream 的 C0–C4 协议对齐。
- **Open-set / rejection / hard negatives**：拒认、校准、abstain、hard-negative mining；`other` 类与上下文门的分工。
- **OMR 印刷数字**：小节号/多休止计数/ TAB 品数；现有 OMR 常把它们当模块或规则，缺少统一候选级 benchmark。
- **Gap**：没有统一 P/V/来源的印刷数字 acquisition-aware benchmark；模板/经典/CNN 与拒认/成本轴未在同一协议下连接；小节号/计数与 TAB 品数没有被同等纳入分析。

## 3. Unified Printed Digit Benchmark（约 1.25 页）

### 3.1 Task definition

- 输入：来自各层候选路径的数字/非数字 glyph（归一化画布、可选 HOG/模板分数）；统一分类输出 **`0–9 + X` 共 11 类**（`class_order` 索引 10 = `X`，另可配校准后的 abstain/拒认机制；拍号排除，`X` 绝不进 `other`）。
- 来源：TAB 品数与 X，加上非 TAB 宽版候选（实际印刷小节号 `printed_measure`、多小节计数 `multi_rest_count`、tempo 数字 `tempo`、反复/房号文字带 `repeat_ending`、三连音宽邻域 `tuplet`）；分析时 `source_group` 只分 **`tab` / `non_tab`** 两组（细 `source` 仅元数据，不作输入特征）；**拍号排除**；`0–9 + X` 11 类统一训练，X 为正类。
- 评价两层：字形/候选级（主）；端到端 note/小节/计数（验证转化）。
- 标签：11 类正类（`0–9` 与 `X` 第 11 类，按视觉字形归属，`4x` 的 `x` 归 `X`）；`other` 原始非目标研究池（不作第 12 类，不整池当负样本，去重分型后用于拒认/hard-negative 研究）；`digit_fragment`（数字残片：不进正类/主指标/负样本；2026-12-30 晚由 `uncertain` 更名）；拍号排除；形似数字字母 `o` 入排除。主标签来自冻结人工快照 `labels/reviewed_20261231.jsonl`（单人标注 + owner 规则修订口径，**如实披露、不声称独立双人二审**；见 [标签说明](../../tools/training/printed_digits/labels/README.md)）；truth 对齐作独立核对与端到端计分。hard negatives 按类型预定义、只从训练折挖掘。

### 3.2 Data

**Table 1：来源、truth 与初算量**（冻结时重算）

| Source | Units | Glyphs/候选初算 | 备注 |
|---|---|---:|---|
| TAB 品数 | P 14 + V 2 | P 13,227；V 1,166（truth 上界） | 两位数逐字形；实际检测/对齐后更少 |
| 印刷小节号 | 有 truth 的 16 单元 | `[TBD — 实际 glyph]` | 逻辑 `printed` 不能当样本；先导出 |
| 多小节休止计数 | 同上 | `[TBD]`（初估 P~19 / V~7 逻辑数字） | 量小，实际 glyph 待导出 |
| X/闷音 | 现有 X/truth/review | `[TBD]` | 正类；需补真实/合成样本 |
| `other`/hard negatives | 待 mining/复核 | `[TBD]` | 独立测试集；按类型分层 |

- 来源/truth 限制：当前有 measure/skeleton truth 的 16 单元；P/piano、P/clarinet、V dev-only 等暂无 truth；不混入主表。
- P/V 分开报；V 的 0/7/9 少量（初算 20/5/12）→ 限制。
- 数量口径更正（2026-12-30）：上表 TAB 初算 13,227/1,166 是把 `expected/measure.json` 全部 `fret`（含未透传 `dead` 的 X）当数字字符的旧上界；扣掉 X 后非 X 数字字符上界为 P 12,503 / V 1,164。当前已完成全部 36 个正式 P/V 单元（P 27 + V 9；含 2026-12-30 新增的 2 个无 truth V 单元）的无 truth 依赖全来源候选提取（59,578 个未标注候选，其中 TAB 20,803、有效池 59,416），进入训练的实际各类标签数待标签对齐与二审后实测填入结果占位处。

### 3.3 Splits & acquisition

**Table 2：获取条件（pilot 后冻结）**：C0 clean；C1 low-res；C2 compression；C3 blur+contrast；C4 line/stroke；Natural P/V；truth 坐标保持，同页多条件不跨 split。

**Splits**：P unit-level LOO/grouped CV + 固定 holdout（2–3 units）；V 外部；内层调参；test 只跑一次；禁止随机字形 50/50。

### 3.4 X / `other` / negative protocol

- X 是第 11 类正类，与 0–9 一起训练并计入 11 类合并指标，同时单独报 `X` recall/precision；绝不进 `other`；拍号/休止/符头/括号不作为数字负类。
- `other` 负样本来自 truth 对齐的真实非符号候选 + 降阈值/弱模板 baseline 的 false accepts（hard negatives）；真数字误判是 hard positive，不标负；上下文可拒的负样本留在候选层。
- 测试负样本独立标注；不参与 mining；按类型报告（残片/噪声/粘连/括号段等）。

## 4. Methods（约 1 页）

### 4.1 Baselines

**Table 3：候选级模型名册**

| # | Method | Role |
|---:|---|---|
| 1 | B0 模板/原型（cosine/双闸；统一模板库或当前产品路径） | 0-label/强基线 |
| 2 | LR | 线性概率 |
| 3 | Linear SVM | 线性 margin |
| 4 | RBF SVM | 非线性核 |
| 5 | kNN | 非参数实例 |
| 6 | Decision Tree | 可解释单树 |
| 7 | Random Forest | bagging tree |
| 8 | HistGBDT | boosting tree |
| 9 | MLP（1–2 hidden） | 浅层神经网络 |
| — | 可选 Naive Bayes/LDA/BoF+SVM | 附录/消融 |
| — | CNN：LeNet-5、轻量 CNN、VGG16/ResNet-18（单列） | 现代强模型组 |

- 同一候选/特征/划分/调参预算/3 seeds；每个模型按事前写进 PREREG 的候选超参网格调参（防因作者对 MLP/CNN 更熟而只细调 NN、给传统模型默认参数的稻草人偏差）；不因结果删模型。Python 基准保留上表全部经典名册与 CNN 单列；若正文报告产品回流模型，事前声明的 C++ 零依赖部署白名单（见 [研究计划](printed_digits_plan.md) §0.1）与实际移植模型单独标注，不拿未移植模型充当 C++ 实测延迟。

### 4.2 Features & calibration

- 灰度归一化画布 `gray_quant_l2_v1`（16×24，Track A 主线）与产品二值画布（B0 对照）、其它分辨率（24×32/32×48 对照）、HOG、template/prototype scores 特征消融；特征版本在 manifest 写明。上下文/几何特征仅拒认/候选层消融，不与纯字形特征混报。
- 自然池化（全部样本等权一起训）为默认；`source_group` 组平衡 `sample_weight` 加权与分源作预设消融；`source_group`/`source`/unit/P-V 仅作分层统计元数据（不进特征），按 unit 切分；附 Domain AUC 域判别检验与按 unit cluster bootstrap CI。
- 概率与拒认：LR/MLP/RF/GBDT 概率；SVM/kNN 做 Platt/isotonic 或 decision-score 校准；`other` 类 + abstain 双闸；阈值在训练折选。

### 4.3 Pareto & statistics

- 成本轴：模型体积/延迟/label budget（主副图）；精度：主端点 + PR-AUC/per-source。
- Dominance 定义同 staff plan；B0 作为 0-label/系统参考；3 seeds、unit 方差、CI、McNemar/bootstrap；不选择性报告。

## 5. Experiments and Results（约 2 页）

### 5.1 RQ1：source/acquisition sensitivity

- 表/图：来源 × 条件 × 指标；per-digit recall、macro-F1、5/6/6/8 混淆、X recall；候选 PR-AUC/recall@FP。
- 报告 `[TBD]`：哪些条件先坏、哪类来源/数字最敏感、P/V 差异。

### 5.2 RQ2：models, pooling, features, Pareto

- 主表：9 个经典 + CNN 单列 × 来源/条件 → 主指标 + PR-AUC；unit 方差。
- 图：accuracy–cost Pareto；池化 vs 仅 TAB vs 来源加权；分辨率/HOG/特征消融；数据量学习曲线（25/50/100% units）。
- 报告 `[TBD]`：模板/线性是否够用；CNN 何时进入前沿；池化/权重是否有益；排序是否翻转。

### 5.3 RQ3：hard negatives / rejection / X

- 表：负样本类型 × 数量 × 条件 × 规则拒绝 × 模型拒绝 × 新 false accept；X 单独 recall/precision；真数字 hard positives 效果。
- 报告 `[TBD]`：上下文 vs 分类器分工；`other` 是否帮助；校准/abstain 的代价。

### 5.4 Optional：cross-domain/external

- P→V、内部→Chars74K EnglishFnt/TMNIST（如使用）；V 稀缺类限制；外部数据仅外部验证，不混入内部主表。

### 5.5 End-to-end & ablations

- 字形/候选提升是否转为 note/小节/计数/印刷号收益；**因 `tab_note_f1`/`gp7_truth.py` 不透传 `dead`/`Muted`，端到端另报基于原始 truth `dead`/GPIF `Muted` 的独立 X precision/recall 评分**；条件/阈值敏感性；失败案例分析；同 runtime 计算/体积/训练成本。

## 6. Discussion（约 0.5–0.75 页）

- 模板/原型为什么强；学习增益落在哪些来源/条件/hard negatives；池化与 source 平衡的边界；X/拒认/上下文的分工；数据规模与域覆盖的瓶颈。
- 对 OMR 产品：何时保留模板/经典、何时学习/CNN；对“所有印刷数字统一模型”的工程建议。

## 7. Threats to Validity

- P/V 单元/字体/来源覆盖有限；小节号/计数实际 glyph 少；V 0/7/9 极少；P 由少数大单元主导。
- 逻辑 `printed` vs 实际 glyph 的标签/计数风险；对齐/破损/歧义标签；负样本 mining 选择偏置。
- 受控获取链是模拟；真实退化未全覆盖；内部数据 license 限制外部复现；结构/生成差异。
- 单 pipeline、有限 seeds、外部系统不覆盖数字；统计与多重比较风险。

## 8. Conclusion

- 回答 RQ1–RQ3 `[TBD]`；一句话工程建议；未来工作（更多字体/单元、公共数据、端到端成本、更细 rejection）。

## Figures and Tables（先定清单）

- **Table 1**：来源/truth/初算量（`[TBD]` 实际小节号/计数）。
- **Table 2**：获取条件 C0–C4。
- **Table 3**：模板/经典 9 + CNN 单列名册。
- **Table 4**：主结果（来源/条件 × 模型；per-source/per-digit）。
- **Table 5**：hard negatives/拒认/X 分类表。
- **Fig. 1**：统一数据来源与任务示意。
- **Fig. 2**：acquisition/source 敏感度（热力图/折线）。
- **Fig. 3**：accuracy–cost Pareto。
- **Fig. 4**：学习曲线 / 池化 vs 分源 / 特征消融。
- **Fig. 5**：失败案例/hard-negative patch。
- 附录：超参/特征/逐单元/负样本细表。

## Claim / 结果边界

可写：

- 统一 P/V/来源印刷数字 benchmark 与数据/标签协议；
- 同协议下模板/经典/CNN 的 per-source/per-condition Pareto；
- hard-negative/拒认/X 的边界与工程建议；
- 池化 vs 分源/加权的受控结论（含负结果）。

不写：

- “CNN 一定优于经典/模板”或反向；
- “所有 P/V/所有字体泛化”；
- 用逻辑 `printed` 数量冒充实际 glyph；
- 把 X/拍号/休止/符头当负样本；
- 用 MNIST 结果代表印刷数字；
- 未测的外部数据/系统结论。

## 合并选项（与 staff paper）

- 先独立完成/报告；若结果支持共同 RQ（acquisition shift × 多符号族、hard negatives、Pareto），再写 umbrella outline：
  *Acquisition-Aware Verification of Printed Music Symbols: Staff Glyphs and Printed Digits*；
- 合并需新增：统一 RQ/claim、来源/符号族对照表、共享协议/模型名册、rest 候选级数据（如纳入）、跨族讨论；不直接拼接两篇结果。
- 合并前不要把数字塞进 staff 6–8 页稿；staff plan/outline 保持不变。
