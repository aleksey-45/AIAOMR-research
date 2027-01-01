# 印刷数字识别研究计划（小论文 / Workstream 2）

日期：2026-12-29（最近修订：2026-12-31）

状态：Draft v0.2（首轮提取/清洗/发布已完成；2026-12-31 owner 路线修订见 §0.1，装车主干先行、论文矩阵后挂）

配套：[printed_digits_outline.md](printed_digits_outline.md)、[staff_omr_plan.md](staff_omr_plan.md)、[staff_omr_outline.md](staff_omr_outline.md)、[training_spec.md](../spec/training_spec.md)、[执行者学习路线](printed_digits_learning_route.md)

## 0. 一句话目标

做一篇 6–8 页的小论文（或作为后续 umbrella paper 的“印刷数字”符号族）：在 P/V 乐谱的**所有印刷数字**上——TAB 品数、印刷小节号、多小节休止计数等，拍号排除，X 作为第 11 类正类与 0–9 统一训练/评测——统一标签、归一化与候选口径，比较**模板/原型、经典机器学习与 CNN**，分析 acquisition/source shift、hard negatives、拒认/校准与 accuracy–cost Pareto，并回答“不同来源统一池化训练是否值得”。

工作标题（独立论文）：

> **Acquisition-Aware Printed Digit Recognition in Music Scores: Templates, Classical Models, and CNNs under Source Shift**

中文：**乐谱印刷数字的获取链感知识别：模板、经典模型与 CNN 的统一基准**

若后续与 staff 论文合并，候选标题见 [printed_digits_outline.md](printed_digits_outline.md) 的“合并选项”。

## 0.1 2026-12-31 路线修订总纲（owner 定版；下文旧表述冲突时以本节为准）

本轮修订针对三点现实约束：① AIAOMR 产品与研究实验均由单人 owner 承担、无外部硬截止；② 数据已完成首轮人工清洗与灰度发布包，当前训练输入与标签快照已就绪；③ 执行者 Python 主要靠 Agent 代写、ML 原理正在系统补齐中（防“沉默作弊”与防偏误调参是核心纪律）。路线按研究与工程的真实依赖顺序组织，**只规定阶段先后、前置依赖与验收门槛，不规定任何时间排期、截止日期或耗时预算**；具体推进节奏完全由 owner 自行安排。据此确定以下六条：

1. **双轨推进：装车主干（Track A）先行，论文完备矩阵（Track B）后挂**。Track A 完成把一个选中的模型从冻结内层实验回流进 AIAOMR 并通过端到端 A/B 与门禁的最小闭环；Track B 完成完整论文 benchmark（经典 9 行 + CNN、来源/退化、校准拒认与 hard negatives），利用 Track A 离线批跑与回流的间隙穿插推进。Track B 的附属实验不得阻塞 Track A 的内层 pilot 与 C++ 回流。
2. **标签快照与单人标注口径定版**：训练与评测使用修订快照 [reviewed_20261231.jsonl](../../tools/training/printed_digits/labels/reviewed_20261231.jsonl)（35,002 条标签：正类 28,977，其中 `X` 615；`other` 5,928；`digit_fragment` 97）与 [excluded_nondigit_20261231.jsonl](../../tools/training/printed_digits/excluded_nondigit_20261231.jsonl)（596 条排除，`letter_o_in_text` 共 20 条）。标签协议如实声明为**单人首轮人工标注（含 kNN 辅助整批确认与批量归入后回捞）+ owner 规则修订**，不声称独立双标注者二审。由于训练标签来自人工标签快照而非 truth 自动预标，**全量 truth 网格对齐与全量独立二审不再作为 Track A 训练启动的硬阻塞**；pilot 标 `exploratory`，终验在 `PREREG-deploy.md` 冻结后执行。GitHub Release `dataset-2026-12-31` 不原地修改（首轮快照哈希与 `SHA256SUMS` 保持有效），`clean`/`dedup` 仅含正类、不受 `other` 调整影响。
3. **owner 2026-12-31 标签规则已定**：① `repeat_ending` 中 `4x` 的 `x` 按视觉叉形字形归 `X`（分类器输入无上下文，`X` 是否构成音乐闷音交由产品上下文门判定；首轮标签中这 5 个本已标 `X`，故标签值不变）；② 完整字母 `o`/`O` 不进 `0`、也不留在 `other` 作拒认负样本（避免教拒真 `0`），统一入 `excluded_nondigit`（`reason=letter_o_in_text`），切坏的字母残片不在此列。详见 [标签说明](../../tools/training/printed_digits/labels/README.md) 与 `freeze_labels.py`。
4. **特征双版本与灰度主线**：Track A 装车模型按 owner 在数据集博客中的原设计采用**灰度输入** `gray_quant_l2_v1`（16×24 letterbox + 5-tap blur → uint8 量化 → L2 归一化，与 `clean/` 加载后口径一致）；产品 B0 模板保留二值画布口径，并增设**同灰度画布模板/类原型 B0 对照**以区分“灰度信息增益”与“模型学习增益”。二值 16×24 归一化画布与 HOG、更高分辨率画布作为 Track B 特征消融，写入各自 `feature_version`，不混称同一版本。
5. **Python 全名册公平比较，C++ 只移植事前声明的部署白名单**：内层 CV 与论文实验仍覆盖经典 9 行（含 B0 与 DT）及 CNN 单列，遵循可比调参预算、同特征表与同划分、3 seeds，不因结果差删模型。**为避免为 RF/DT/HistGBDT 等编写复杂 C++ 树导出器拖垮两周装车，`PREREG-deploy.md` 事前声明产品零依赖部署白名单为 `{LR, Linear SVM, MLP(≤64 隐藏单元)}`（B0 为现有对照）**。白名单外模型即使在 Python 中更优，也如实写入 accuracy–cost Pareto 报告，不静默删除；装车只在白名单内按冻结规则选 winner。CNN 首轮只用轻量结构（改造 LeNet-5 或小卷积网，输入 1 通道 24×16）在 Python 侧对照，VGG16/ResNet-18 不作为装车期目标；CNN 只有在显著领先且收益值得额外 C++ 前向移植成本时才另行立项回流。
6. **C0–C4 分两级、装车只先接 TAB 消费端、补 X 真值计分**：
   - **退化分级**：Track A 在已裁单字灰度/画布上做保持画布尺寸不变的扰动（C1 缩小后放大回原尺寸、C2 JPEG 重压缩、C3 模糊+低对比、C4 形态学笔画粗细近似），坐标框不变、无需整页 bbox 映射，参数在训练折内层验证后冻结；Track B 若做整页获取链 C0–C4（含候选提取与端到端变化），坐标保持映射后单独成表，绝不与单字级退化结果混报。
   - **装车消费者**：Track A 只接 `measure` 层 TAB `GlyphClassifier`（生产唯一调用点 `src/measure/tab/digits/blocks.cpp`），不动 `skeleton` 的小节号链与 `multi_rest_count` 路径。模型仍按 11 类统一训练（池化 vs 仅 TAB 训练作为训练折内预设消融）。C++ 在 `measure` 层内部把 `tab_input` 灰度图传入 `build_tab_blocks` 并加灰度分类入口；学习模型下关闭/消融旧模板专用的 5/6、6/8 特判；在训练折内层验证集重标定 `accept_min`/`margin_min` 与 X 门控（不得沿用 cosine 的 `kMuteOverDigitMarginMin=0.10`），走 calibration registry measured 证据流程。
   - **端到端裁判**：产品现有 `tab_note_f1` 与 `gp7_truth.py` 不透传 `dead`/`Muted`，对闷音 `X` 存在计分盲区。Track A 合入前必须编写离线只读评分脚本，直接读取原始 `truth/<id>.json` 的 `dead` 与 GPIF `Muted`，由同一对齐器分别评估 B0 与新模型输出 `.gp` 的 X precision/recall 与数字音符表现，并同硬件实测 `page → .gp` 延迟 p50/p95。**不过预设门禁或端到端无收益时执行停止规则：保留 B0、不合入主干，如实记录负结果。**
   - **内层与外层物理隔离纪律**：离线批跑与调参脚本默认只加载训练单元子集（`test`/`external` 仅由独立的 `--final-eval` 入口在冻结后读取），从代码结构上防止“顺手看一眼测试分数再改参”。

执行者自身的 ML 原理与模型学习路线（按知识与机制的真实依赖顺序）单独成文：[printed_digits_learning_route.md](printed_digits_learning_route.md)。

## 1. 范围与非目标

### 在范围内

- **印刷数字统一任务**：P/V 中有 truth 的单元；来源包括 TAB 品数、实际印刷小节号、多小节休止计数，以及（若有 truth/可复核）其他印刷数字；**拍号排除**（走独立 `timesig_digits` 路径）。
- **X/闷音为第 11 类正类（owner 2026-12-30 已拍板）**：X 与 0–9 一起训练、一起计入 11 类主指标（如 macro-F1），同时单独报 `X` 的 recall/precision 作分层诊断；X 是真实符号正类，**绝不能进 `other` 负类**。不再保留“首版只做 0–9”的备选。
- **统一训练 vs 分源训练（owner 2026-12-30 拍板）**：固定标签空间为 **`0–9 + X` 共 11 类**（`class_order` 索引 0..9 为数字、索引 10 为 `X`）与同一归一化/分类器训练目标，**所有来源一个模型一起训**。来源分析只按 **`source_group`（`tab` / `non_tab`）二分**做分层评估与组平衡对照（细 `source` 字符串保留作元数据，但 `source_group` 与 `source` **都不作为模型输入特征**）；train/holdout **按 unit 切分**（同一 unit 内所有来源进同一侧）。
- **获取链/来源偏移**：复用 staff 计划的 C0–C4 条件（低清、压缩、模糊/对比度、线/笔画变化）+ 自然 P/V；对数字同样做受控版本，truth 坐标映射。
- **候选/字形级验证与拒认**：真数字 vs 非符号候选；`other` 类、校准 score/margin、abstain、hard negatives。
- **模型族**：模板/原型基线（B0）；经典模型；CNN 单独成组；accuracy–cost / label-budget Pareto。
- **P/V 域与来源分层**：按 unit/page 分组；V 整体外部或独立评估；不随机按字形切分。

### 非目标（本小论文不做）

- 不篡改、不重造产品 truth；但**候选提取覆盖全部正式 P/V 单元（36 个：P 27 + V 9；2026-12-30 新增 `V/bass/nan_hai`、`V/bass/tokyo_flash` 两个 dev-only 无 truth 单元），不依赖 truth**。后续进入有标签训练/主指标评估的样本须来自冻结的人工标签快照（当前为 `reviewed_20261231.jsonl`，单人标注口径在报告如实披露）或经核验的 truth 对齐标签，具体纳入范围与规则在对应 PREREG（Track A 用 `PREREG-deploy.md`，Track B 用 `PREREG.md`）写死；未贴标候选本身不冒充有标签数据。
- 不把拍号、休止、符头、括号、符干等塞进数字分类器；它们属于各自任务/独立 workstream。
- 不做整页端到端 SOTA 比较；外部系统（Audiveris/homr/oemer）仅作 staff-only 参考。
- 不重新做一套候选分割；候选生成仍由各层现有/可审计的路径提供。
- 不训练超大端到端网络；CNN 只作为打印数字分类/验证的对照。
- 不改 archive / truth / 原图 / 产品判定；数据只写 `build/tmp/training/`，脚本/清单按 `training_spec.md` 入库。

## 2. 与 AIAOMR、staff 计划的关系

- **这是第二个 workstream**：staff 论文“Acquisition-Aware Staff Symbol Verification”保持自己的范围、数据和 8 模型名册，不因本计划改标题/表格。本计划先独立推进；是否合并成 umbrella paper，等两边结果出来再决定。
- **共享协议**：C0–C4 获取条件、truth 对齐/positive / `other` / 数字残片（`digit_fragment`）定义、unit-level 划分、8 模型 + CNN 单列、3 seeds、accuracy–cost Pareto、hard-negative taxonomy。
- **共享代码/数据规范**：训练按 [training_spec.md](../spec/training_spec.md)；运行时不依赖 Python/sklearn；候选导出调用层内同一路径；报告拆开，论文可后续整合。
- **基线冻结**：开始训练/评测前记录 commit、exe sha256、config/阈值、truth 与 candidate export；当前工作树未提交内容不进入冻结；任何产品改动另立 commit。
- **workspace**：研究文档留 `docs/research/`；训练脚本/清单进 `tools/training/printed_digits/`；原始特征/模型/CV/图只写 `build/tmp/training/printed_digits/`。

## 3. 研究问题与工作假设

### RQ

- **RQ1（数据/acquisition）**：在统一印刷数字任务中，来源（TAB 品数 / 小节号 / 计数）、P/V、以及 C0–C4 获取链如何影响各类数字的 recall/precision、5/6/6/8 等混淆、X 漏检/误判与候选误报结构？
- **RQ2（模型与池化）**：在相同候选、特征、划分和调参预算下，模板/原型、经典模型与 CNN 的 accuracy–cost Pareto 如何随来源/获取条件变化？统一池化 P/V 与所有印刷数字相对“分源/仅 TAB”的收益与代价是什么？
- **RQ3（拒认/hard negatives）**：`other`/拒认能否处理真实非符号候选？降低阈值 mining 得到的 hard negatives 有哪些类型、哪些形状可分、哪些只能靠上下文门或 abstain？
- **RQ4（可选，external）**：P→V、以及内部→公开字体数据（Chars74K EnglishFnt/TMNIST）的跨域表现；X 正类的独立泛化。

### 工作假设（实验前写死，允许被否定）

- **H1**：干净/已知字体下模板或原型匹配很强；学习模型的增益集中在污染、退化、字体变化和 hard-negative 候选，而不是 clean 总量。
- **H2**：在 13k 级 P 数据上，线性/浅层模型可能已接近 CNN；CNN 只有在多字体/合成增强/数据量或退化覆盖显著增加时才稳定胜出。
- **H3**：池化多来源能增加字体/字形多样性、帮助 V 与稀有类，但 TAB 数量占绝对优势；若不做 source 平衡，小节号/计数几乎不会被模型学到。
- **H4**：hard negatives 并非都能从字形区分；上下文/几何可拒的负样本应留在候选层，字形 `other` 只负责形状上可分的那部分。
- **H5**：把 X 作为第 11 类正类与 0–9 统一训练（相对把 X 排除在模型外、误标为负类或候选层漏采），能保持 X 的独立 recall/precision 且不损害数字主指标；若把 X 当负类或与其余碎片混作一类，会伤害真实系统的 mute 行为。

## 4. 数据与标签

### 4.1 来源与初算量

| 来源 | 当前可用 truth | 初算字形量（2026-12-29 快照） | 备注 |
|---|---|---:|---|
| TAB 品数（0–9） | 16 单元（P 14 + V 2）`expected/measure.json` | P **13,227**；V **1,166**（truth 上界） | 两位数逐字形拆位；实际检测/对齐后会更少 |
| X/闷音 | 现产品/X 路径与 truth/review | `[TBD]` | 真实 X 少；需补真实/合成样本；正类 |
| 印刷小节号 | `expected/skeleton.json` 的 `printed` 链 + 实际 printed 检测 | **`[TBD — 实际 glyph 数]`** | P 逻辑 printed cell 1,954/4,560 逻辑数字**不能**当样本；实际只在系统首/计数处 |
| 多小节休止计数 | `multi_rest_counts > 1` 的 cell | P 16 个/约 19 逻辑数字；V 4 个/约 7 逻辑数字；实际 glyph `[TBD]` | 量很小，需真实导出 |
| 其他印刷数字（重复计数等） | 若 truth 可对齐 | `[TBD]` | 先盘点再决定纳入 |

> **2026-12-30 数量与候选口径核实更正**：上表 13,227 / 1,166 是按 `len(str(fret))` 对 `expected/measure.json` 直接求和的“truth 字符上界”（已精确复现），但 `gp7_truth.py` 与 `load_measure_truth_json` 未透传 `dead`/`Muted`，把 X 音符的 `fret` 也拆成了数字字符。16 个有 truth 单元中真实 X（JSON `dead` 或 GPIF `Muted`）共 **598 个位置**（吉他 `plan_b` 335、Bass P 261、V 2），扣除 X 后非 X 数字字符上界实为 **P 12,503、V 1,164**（V 的 `0` 为 18 而非 20）。此外产品 `--dump-training-glyphs` 已支持在**不依赖 truth** 的情况下提取全部非括号候选；2026-12-30 已对全部 **34 个正式 P/V 单元**完成首轮 TAB 候选提取（34/34 成功，共 **19,552 个未标注 TAB 候选**，产品 commit `d0a1d169`）——这是未贴标候选数，实际入模型的 0–9/X 标签数待下一阶段标签对齐与二审实测。

粗估（每系统首个印刷号 + 多小节计数）实际小节号/计数 glyph：**P 约 140、V 约 33**，需导出确认。当前有 truth 的 16 单元之外（P/piano、P/clarinet、V dev-only 等）没有 measure/skeleton truth；要纳入“全 P/V”需先补 truth。

### 4.2 标签定义

- **positive**：来自冻结人工标签快照 `reviewed_20261231.jsonl` 的 `0–9` 与 `X` 共 11 类（`class_order` 下标 `0..10`，`10` 为 `X`）；两位数按单字形拆分。truth 对齐用于独立审计与端到端终验核对，不作自动覆盖人工标签的唯一来源。
- **标签规则（owner 2026-12-31 定版）**：分类器标签按单字视觉字形归属，`4x` 的 `x` 归 `X`（类别 10，闷音语义由产品上下文门决定）；完整字母 `o`/`O` 归 `excluded_nondigit`（`reason=letter_o_in_text`），既不作 `0` 也不作 `other`；拍号排除，不设 `uncertain`。
- **other（非目标原始研究池）**：修订快照中为 5,928 条。**不作第 12 类、不进 11 类正类训练，也不得整池直接当干净拒认负样本**（仍混有字母、实心块、符干碎片与仅上下文可拒项）；用于拒认/负样本评估前须按预先规则去重与分型（Track B 重点整理），训练负样本挖掘只用训练单元子集 `neg_train`。
- **digit_fragment（数字残片）**：被截断、缺笔、只剩一部分的数字字形（当前 97 条）；不进 11 类正类与主指标，也不进 `other` 负样本；不再设 `uncertain` 分区。
- **excluded_nondigit 与排除项**：当前修订清单 596 条（含 20 条 `letter_o_in_text`），不是标签、不进正类也不进负样本，仅作审计排除记录。
- **标签来源与防泄漏**：标签来自人工标注快照（单人标注口径如实披露）；**禁止用模型预测当标签**（包括用测试集上的模型预测去“清洗”测试标签从而造成偏向）；X 绝不进 `other`，拍号与休止/符头/括号/符干不进数字正类或负类。

### 4.3 划分

- **固定外层划分**：沿用 `clean/split.json` 已锁定的 unit 级划分——21 个训练 P 单元（`train`）、3 个 P 留出单元（`test`：`black_shout`、`go_go_maniac`、`night_dancer`）、9 个 V 外部单元（`external`）与 3 个单列不纳入单元；`split.json` 绑定 manifest 与标签哈希，训练前在对应 PREREG 中记录同一划分与哈希，不再临时改名单。
- **组内边界**：同一 `unit_key` 的所有来源（`tab`/`non_tab`）、页面与退化版本必须落在同一 split；`source_group` 与细 `source` 仅作分层统计元数据，不作输入特征。
- **内层 CV**：所有超参搜索、校准器拟合、阈值与接受线选择、hard-negative mining 只在 21 个训练单元内部按 `unit_key` 分组 CV（Track A 默认 `StratifiedGroupKFold` 4 折，精确折数与随机种子写进 `PREREG-deploy.md`）完成。
- **holdout 纪律**：固定 `test` 与 `external` 在模型、超参和阈值冻结后各跑一次；pilot 阶段的探索与 PREREG 前调整只能依据内层 CV，凡在看过 holdout 后的改动一律标 `exploratory` 并单独注明，不混入主表。
- **随机切分禁用与小样本限制**：禁止随机按字形 50/50 或按字随机 K 折作为泛化结论。V 外部 `X` 仅 19 个正类（全在 `tab`），0/7/9 等类别也有限：极小样本格只报描述统计或 Wilson 区间并标探索性/限制，不声称 V 广泛泛化。

## 5. 获取链与来源条件

复用 staff 计划的条件（参数 pilot 后冻结，写进 `PREREG.md`）：

| 条件 | 获取因素 | 对数字的主要风险 |
|---|---|---|
| C0 clean | 原图/基准 | 模板/clean 基线 |
| C1 low-res | 降采样/低 DPI/小字 | 小数字、两位品数、细笔画 |
| C2 compression | JPEG/截图/视频压缩 | 抗锯齿/边缘、低对比 |
| C3 blur+contrast | 模糊/低对比/噪声 | 5/6/6/8、0/4/9、X 与数字 |
| C4 line/stroke | 谱线/笔画粗细变化 | 数字与谱线/括号粘连 |
| Natural | 现有 P/V（scan/export/video） | 真实域；V 单独报 |

- **两级退化协议（2026-12-31 修订）**：Track A 先做**单字裁片级**退化（缩小后再放大回原尺寸、JPEG 压缩、模糊/低对比、形态学笔画粗细近似），始终保持 16×24 目标画布尺寸不变，坐标框零变化，在训练折内层验证退化强度后冻结参数；Track B 再做**整页/候选级** C0–C4（含候选提取缺失与端到端影响），要求 truth 坐标可映射（如降采样后放大回原页面画布尺寸）、固定派生 seed，结果与单字级退化分开列表报告。
- 所有整页条件保留 truth 坐标映射；同一页面多条件版本只在同一个 split；正式参数先内层 pilot 再冻结。
- 若数字来源（小节号/计数）在退化后不可检测，记录为 missing / 不可判读（不硬补标签）；不设 uncertain 标签。

## 6. 方法、特征、指标与 Pareto

### 6.1 基线与模型名册

| # | 方法 | 角色 |
|---:|---|---|
| 1 | **B0 模板/原型**（当前 cosine/双闸或统一模板库；可加 B1 原型扩容） | 0-label/强基线；与 staff B0 对应 |
| 2 | **LR** | 线性概率 |
| 3 | **Linear SVM** | 线性 margin（raw/HOG 特征） |
| 4 | **RBF SVM** | 非线性核 |
| 5 | **kNN** | 非参数实例（cosine/Euclidean） |
| 6 | **Decision Tree** | 可解释单树（相对 staff 计划新增） |
| 7 | **Random Forest** | bagging tree |
| 8 | **HistGBDT** | boosting tree |
| 9 | **MLP（1–2 hidden）** | 浅层神经网络 |
| — | 可选：Naive Bayes / LDA / BoF+SVM | 时间够放附录；不占主线 |
| — | **CNN 单列**：LeNet-5 / 轻量 CNN / VGG16 或 ResNet-18 | 现代强模型组；不进“经典 9”计数 |

- 所有模型同候选/同 truth/同 splits/同标准化/同调参预算/3 seeds；每个模型都调参，RF/MLP 不作稻草人。
- 特征组：raw 归一化画布（16×24/24×32/32×48 对照）、HOG、template/prototype scores；上下文/几何特征只作消融/拒认对照，不与纯字形混淆。
- 类别权重/source-balanced sampling 的配置预先定义；自然池化（全部样本等权）是默认训练设置，`source_group` 组平衡加权（训练折内计算 `tab`/`non_tab` 两组 `sample_weight`）与分源对照作为预设消融。
- 跨来源相似性与池化统计方法（预先冻结进 PREREG）：① **Domain AUC**（冻结 16×24 特征上训练简单 LR 域判别器区分 `tab` vs `non_tab`，unit 级 CV；接近 0.5 支持“高度相似、无需复杂分组”的判断）；② **自然池化 vs 组平衡加权**消融；③ 置信区间用**按 unit cluster bootstrap**（不按单字 bootstrap），极小样本格用 Wilson 区间或只报描述统计并标探索性。
- CNN 若纳入，必须与经典模型同划分、可比的调参预算；训练资源/轮数/设备记录，不能只跑一个未调 CNN 就下结论。首轮 CNN 只要求轻量结构（改造 LeNet-5 或小卷积网，1 通道 24×16 输入）；装车阶段不以 VGG16/ResNet-18 为目标。
- **B0 同输入公平对照**：除产品现有二值模板 B0（单独记录产品版本与 exe 哈希）外，Track A 增设在同一灰度特征画布上的模板/类原型 cosine B0（原型仅从训练折估计），避免把输入信息差异误判为学习算法优势。
- **部署白名单与全名册分离（§0.1 第 5 条）**：论文与内层 CV 的经典 9 行 + CNN 全名册公平跑齐；C++ 回流候选限定在 `PREREG-deploy.md` 事前声明的白名单（Track A 初版：`LR`、`Linear SVM`、`MLP(≤64 hidden)`）内。白名单外更优结果写进 Pareto 讨论，不删也不隐瞒。
- **防稻草人调参纪律**：执行者对 MLP/CNN 相对熟悉、对传统模型生疏，所有模型超参网格必须在训练前以同等搜索预算写进 PREREG 并由统一网格搜索代码在内层 CV 执行，禁止靠临场手感只调神经网络。sklearn `MLPClassifier` 在内层 unit CV 中关闭随机切分的 `early_stopping`（`early_stopping=False`），用固定 `max_iter` 候选值防同 unit 内部验证泄漏。

### 6.2 指标

- 字符/字形层：per-digit recall、macro-F1、accuracy、5/6/6/8/0/4/9 混淆；X 单独 recall/precision。
- 拒认：`other` 接受/拒绝、accepted precision、coverage、abstain、AUROC/AUPRC（按负样本类型与来源）；hard-negative 拒绝率。
- 分层报告：主表按 `source_group`（`tab` / `non_tab`）两组分别报 macro-F1 与样本量 `n`（主指标仍是合并 11 类 macro-F1），细 `source` 仅作补充诊断；另报 P / V 与 acquisition condition 分层。
- 端到端：note/小节/F1、印刷号/计数门（避免字形提升不转化为整谱收益）。**Track A 必须另报原始 `dead`/`Muted` 独立对齐得到的闷音 X precision/recall**（弥补 `tab_note_f1` 不透传 `dead`/`Muted` 的盲区），B0 与新模型共用同一离线对齐与评分器。
- 成本：推理延迟、模型体积/参数量、训练成本/label budget；定义 Pareto dominance（成本低且精度高；至少一项严格）。延迟只在同一 runtime 内横向比较（Python/sklearn 之间比，或 C++ 候选之间比）；B0 C++ 延迟单列或同 C++ harness 复算后入图，绝不把 purify/单层耗时与外部系统整页耗时混报，也不把 label budget 轴与延迟轴混成同一横轴。
- **Primary endpoint（分轨冻结）**：Track A 在 `PREREG-deploy.md`（训练前冻结）中分开写明**内层选模型主指标**（如内层 CV 的 11 类 macro-F1 或目标 coverage 下 accepted precision，选定其一）与**装车准入终验门**（如固定 `test` 上宏平均表现与端到端 X/数字门不劣于 B0）；Track B 论文主端点 `PREREG.md` 定为 `[TBD after pilot]`（建议候选：clean holdout macro-F1 或 open-set accepted precision@目标 coverage），不用 test 选主端点。

## 7. 实验执行顺序与里程碑

- **M-1a 候选提取（已完成）**：产品 `--dump-training-glyphs`（schema v3，含 `gray/`）已对全部 36 个正式 P/V 单元完成候选只读导出与汇总（见 [product-research.md](../contracts/product-research.md) §2 与 [任务 README](../../tools/training/printed_digits/README.md)）。
- **M-1b 首轮标签与修订快照（已完成首轮；按单人协议口径冻结）**：35,598 候选首轮人工清洗完成，2026-12-31 owner 修订规则后冻结 `labels/reviewed_20261231.jsonl`（35,002 条标签，`other` 5,928，`excluded_nondigit` 596）与 `clean/split.json` unit 划分；标签为单人标注口径（非全量独立双人二审），如 Track B 正式论文要求额外标签核验，届时另起带日期快照且不覆盖已发布包。

### Track A：装车主干（先完成端到端闭环）

- **A0（标签、PREREG 与 harness 就绪）**：安装 `requirements-train.txt`；实现训练 harness 最小骨架与 [学习路线 §2](printed_digits_learning_route.md) 的四条防泄漏/负控制门禁（`tools/training/common/` 最小模块 + 本任务 `train.py` 雏形，先通过内层 harness 自检再跑真实模型）；写 1–2 页 `PREREG-deploy.md`（内层 CV 折数与 seed、特征版本 `gray_quant_l2_v1`、白名单超参网格、内层选模型主指标与终验准入门、阈值选择规则、停止规则、绑定修订标签与 `split.json` sha256）并冻结 B0（产品 commit/exe sha256/config，确保干净提交点）。
- **A1（冻结配置的内层批任务与内层选型）**：离线批跑全部只读取训练单元数据，运行 `PREREG-deploy.md` 冻结的内层 unit CV（白名单全网格 3 seeds、经典其余模型与轻量 CNN 内层 CV 对照、池化/组平衡加权、单字级退化与 25/50/100% 学习曲线预实验），全部预测与指标写 `build/tmp/training/`。出口条件：负控制通过、内层选模型规则已按冻结主指标锁定候选配置与超参范围。
- **A2（终验与 C++ 回流 A/B）**：① 按内层 CV 与事前规则选定白名单 winner、超参与训练折校准阈值，在固定 `test` 与 `external` 各跑一次终验（此后不据 holdout 改模型）；② `export.py` 产出 `<model>_weights.inc` 与 `model_manifest.json`（含 `--check`），C++ 灰度归一化与前向与 Python 做 parity golden；③ 在干净提交点单独 commit 接入 `measure` 层 TAB 灰度入口、关旧模板特判、重标定阈值入 calibration registry；④ 过产品全量 strict 门禁与独立 truth `page → .gp` A/B（含补评 `dead`/`Muted` 的 X precision/recall 与同硬件延迟 p50/p95）。过门合入并单独 commit；不过门保留 B0、保留分支与 manifest 记录负结果。

### Track B：论文完备矩阵与拒认专题（主干之后/后台穿插推进）

- **B1（经典名册与特征/来源消融）**：补齐经典 9 行完整内层/分组 CV 表与正式协议外验证（同调参预算、3 seeds、按 unit cluster bootstrap 95% CI）；特征（二值 vs 灰度、分辨率、HOG）、自然池化 vs 组平衡 `sample_weight` vs 仅 TAB、Domain AUC、学习曲线；输出同 runtime 精度–延迟/体积 Pareto。
- **B2（CNN 正式对照与整页退化）**：轻量 CNN（及若内层证据支持再扩展的模型）公平预算对照；在训练折内层确定整页 C0–C4 参数并冻结进 `PREREG.md` 后，做坐标保持的整页退化与 missing/不可判读统计，与 Track A 单字级退化分表报告。
- **B3（RQ3 拒认、校准与 hard negatives）**：`other` 去重分型（剔除 O 形残留、实心块与仅上下文可拒项）并划分训练单元 `neg_train` 与独立评测 `neg_eval`；做 Platt/isotonic/温度缩放校准、abstain 与 risk–coverage 曲线、仅训练折 false accepts 的 hard-negative mining、人工复核 150～300 个记录抽样规则与类型分布；独立测负样本永不参与训练、调阈值或 mining。
- **B4（外部验证与论文成稿）**：P→V 与公开字体（Chars74K/TMNIST 等）外部验证单独成表（标明来源与许可，不混入内部主表）；先写博客（二）（三）整理实测素材，再按 [printed_digits_outline.md](printed_digits_outline.md) 独立成稿 6–8 页，保留负结果与单人标注局限；与 staff 是否合并等两边实测形成共同 RQ 后再议。

## 8. 结果判读与停止规则

- 若 B0 模板/原型在 clean 与多数条件下已饱和，**如实报告强基线与有限 headroom**，不强迫 CNN 赢。
- 若 CNN 只在某些条件/字体/数据量下赢，按条件给结论，不写“CNN 普遍更好”。
- 若小节号/计数实际数据太少（如 <100–200 个/来源），只作辅助/探索性报告，不单独主张其泛化；必要时用公开字体/合成数据补，但单独标源。
- 若池化伤害某来源，报告并尝试 source 权重/校准/独立 head；不能静默删掉不利来源或改成只报 pooled。
- 若 `other`/拒认收益主要来自上下文门，明确规则与学习的边界；不把上下文可拒的负样本计入分类器收益。
- 任何负结果/失败实验保留，用于 paper 的 negative results/limitations；不删模型、不换测试集。

## 9. 防操纵与审计协议

- 预注册 `PREREG.md`：split、主端点、条件参数、模型空间/调参预算、阈值/校准规则、停止规则；变更记录日期/原因。
- truth/原图/expected 不改；本计划只做导出/训练/评测；硬负样本 mining 只用训练折；test 负样本独立标注且不参与 mining。
- 所有模型/特征/条件/来源同口径；3 seeds；报告均值/方差/CI；显著性检验（McNemar/bootstrap）在预注册后使用。
- 数据/代码/manifest 可复现：记录 unit/page、truth 哈希、source、split、抽取/特征版本、种子、库版本；原始图/字体/V 帧不入库。
- 外部系统/公开集仅作参考/外部验证，不与内部表混报；数据许可限制写 limitations。

## 10. 风险与应对

| 风险 | 应对 |
|---|---|
| 小节号/计数实际 glyph 很少（粗估 P~140、V~33） | 先导出实测；作辅助/探索性；source 加权/过采样；公开字体/合成补，但分源报告 |
| 逻辑 `printed` 被误当样本 | 只取实际印刷 glyph/候选；PREREG/数据 manifest 明确排除逻辑传播值 |
| V 只有 2 个 truth 单元、0/7/9 极少 | V 整体外部；合并 P 训练；per-class 不足写限制；不声称 V 泛化 |
| P 由 TAB 主导（`plan_b` 3,036 字形占 23%） | unit-level 划分；检查每 fold 每类计数；报告 unit 方差；source 平衡对照 |
| 负样本没有标签/偏置 | truth 对齐 + 人工复核 + 降阈值 hard-negative mining；独立 test 负样本；按类型分层 |
| X 数据少且易与数字混 | 正类、独立指标；保留 X 门控/合成补；绝不进 `other`；不用旧模型预测当标签 |
| 小节号与 TAB 字体/尺度差异 | 统一归一化但分来源报告；若 pooled 伤害，source 权重/校准/head 消融 |
| P 只有 GP-style/有限字体；CNN 过拟合 | 公开字体/TMNIST/Chars74K/合成字体增强；CNN 单独预算；报告域限制 |
| 50/50 随机切分泄漏 | 禁止；unit/page 分组 + 固定 holdout；V 外部 |
| 模型比较不公平 | 同候选/同特征表/同调参预算/3 seeds；CNN 与经典同数据；保留负结果 |
| 论文范围膨胀/与 staff paper 冲突 | 先独立 workstream；umbrella 合并需结果与共同 RQ；不把数字硬塞进 staff 小论文 |

## 11. 交付物

- 本计划 + [outline](printed_digits_outline.md) + [执行者学习路线](printed_digits_learning_route.md)；当前冻结标签 `labels/reviewed_20261231.jsonl` 与排除清单 `excluded_nondigit_20261231.jsonl`、固定 `clean/split.json`；Track A 用精简 `PREREG-deploy.md` 先行冻结，Track B 用完整 `PREREG.md`；回流产出 `model_manifest.json` 与 `<model>_weights.inc`（按 training_spec）。
- `tools/training/printed_digits/`：导出/标签/训练/校准/export 脚本（dev-only）；原始数据/模型/日志只写 `build/tmp/training/printed_digits/`。
- 报告（拆）：数据/来源统计；acquisition/来源偏移；经典 vs CNN/Pareto；hard-negative/拒认/X；端到端/外部验证；以及 staff workstream 的独立报告。
- 如选定模型：common/glyph_match 或所在层的 C++ 推理 + 权重 + 单测；否则只保留研究结论。
- 论文：先独立 6–8 页 draft；若与 staff 结果形成共同 RQ，再写 umbrella outline；不预先承诺合并。

## 12. 实验前待定项

### 已决定（owner 拍板）

1. **统一 11 类（2026-12-30）**：`0–9 + X` 共 11 类一起算一起训练（`class_order` 下标 `10` = `X`，与产品 `kMuteLabel=10` 对齐）。X 是正类，绝不进 `other`；拍号排除。
2. **标签修订规则与协议（2026-12-31）**：`4x` 的 `x` 按视觉叉形字形归 `X`；完整字母 `o`/`O` 移入 `excluded_nondigit`（`reason=letter_o_in_text`）不当 `0` 也不当 `other`；采用修订快照 `labels/reviewed_20261231.jsonl` 与排除清单 `excluded_nondigit_20261231.jsonl`，如实按单人标注 + 规则修订口径披露（不冒充独立双人二审）；不原地修改已发布 Release。
3. **双轨顺序与 Track A 装车范围（2026-12-31）**：Track A 装车主干先行、Track B 论文矩阵后挂；Track A 只接 `measure` 层 TAB `GlyphClassifier` 消费者（不动 `non_tab` 小节号/计数路径），模型 11 类统一训练、灰度输入 `gray_quant_l2_v1`、增设同灰度 B0 对照。
4. **部署白名单与 Python 全名册（2026-12-31）**：Python 内层 CV 与论文保留经典 9 行 + CNN 全名册公平调参；C++ 回流事前限定零依赖部署白名单（Track A：`LR`、`Linear SVM`、`MLP(≤64 hidden)`），白名单外更优结果写入 Pareto 报告不隐瞒。
5. **退化分级与数学学习进度（2026-12-31）**：Track A 先做画布尺寸不变的单字级退化，整页坐标保持 C0–C4 归 Track B 分表；执行者数学与原理学习按 [printed_digits_learning_route.md](printed_digits_learning_route.md) 沿知识与机制依赖自主推进，不设先后顺序限制。

### 仍待定（冻结对应 PREREG 前关闭，不填预测结果）

1. Track A `PREREG-deploy.md` 中的内层选模型主指标（macro-F1 vs accepted precision@coverage）、内层 CV 精确折数、白名单超参候选网格、单字退化参数与终验准入门阈值；Track B `PREREG.md` 论文主端点 `[TBD after pilot]`。
2. 整页 C1–C4 坐标保持扰动参数（B2 内层 pilot 后冻结）；轻量 CNN 最终结构数量与 epoch 预算；是否补充公开字体训练增强（若用单独标源）。
3. `other` 负样本分型细则、`neg_eval` 目标规模与拒认主报告指标（accepted precision@目标 coverage 或 risk@coverage budget）；tie/连音与逻辑 `printed` 相关的 truth 审计口径在涉及端到端与 Track B 审计时写死。
4. 是否引入公开数据（Chars74K/TMNIST）作外部验证与权重是否可公开的许可确认（内部语料/标签权重默认不公开，需单独确认许可链）。
5. 与 staff 论文关系：默认独立推进；umbrella 合并触发条件须两边实测形成共同 RQ（共同 acquisition 结论 / Pareto 排序 / hard-negative 结构）后再由 owner 决定。
