# 印刷数字识别研究计划（小论文 / Workstream 2）

日期：2026-12-29  
状态：Draft v0.1（先定范围、数据口径与实验协议；实验前冻结 `PREREG.md`）  
配套：[printed_digits_outline.md](printed_digits_outline.md)、[staff_omr_plan.md](staff_omr_plan.md)、[staff_omr_outline.md](staff_omr_outline.md)、[training_spec.md](../spec/training_spec.md)

## 0. 一句话目标

做一篇 6–8 页的小论文（或作为后续 umbrella paper 的“印刷数字”符号族）：在 P/V 乐谱的**所有印刷数字**上——TAB 品数、印刷小节号、多小节休止计数等，拍号排除，X 作为第 11 类正类与 0–9 统一训练/评测——统一标签、归一化与候选口径，比较**模板/原型、经典机器学习与 CNN**，分析 acquisition/source shift、hard negatives、拒认/校准与 accuracy–cost Pareto，并回答“不同来源统一池化训练是否值得”。

工作标题（独立论文）：

> **Acquisition-Aware Printed Digit Recognition in Music Scores: Templates, Classical Models, and CNNs under Source Shift**

中文：**乐谱印刷数字的获取链感知识别：模板、经典模型与 CNN 的统一基准**

若后续与 staff 论文合并，候选标题见 [printed_digits_outline.md](printed_digits_outline.md) 的“合并选项”。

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

- 不篡改、不重造产品 truth；但**候选提取覆盖全部正式 P/V 单元（36 个：P 27 + V 9；2026-12-30 新增 `V/bass/nan_hai`、`V/bass/tokyo_flash` 两个 dev-only 无 truth 单元），不依赖 truth**。后续进入有标签主指标训练/评估的样本必须带 truth 对齐或人工二审确认的标签：无 truth 单元样本须先经人工标注/二审赋标才可入表（纳入比例与规则在 `PREREG.md` 写死），未贴标候选本身不冒充有标签数据。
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

- **positive**：候选/字形与 truth 数字一致（0–9；X 若纳入为正类）；两位数按单字形。
- **negative / `other`**：真实候选分布中、truth 覆盖内、不匹配任何真数字/真符号、形状上可分且确实进入分类器的非符号片段；上下文/几何可拒的负样本不进 `other`。
- **digit_fragment（数字残片，2026-12-30 晚由 uncertain 更名）**：被截断、缺笔、只剩一部分的数字字形；排除训练/主指标，也不进 `other` 负样本；不再设 `uncertain` 分区，所有候选最终由人类复核落到确定标签。
- 原 `uncertain` 的 truth 未覆盖/对齐歧义/粘连等问题按“能定则定”处理：完整非数字归 `other`，残缺字形归 `digit_fragment`，一时判断不了暂放 `deferred` 但最终要定。
- **hard-negative**：按类型预先定义，再从阈值放松/弱模板 baseline 的**false accepts** 中按规则抽样；用 truth/人工复核，不能把误判真数字当负类。
- 标签来自 truth/人工；**禁止用旧模型预测当标签**；X/拍号/休止/符头等真实符号不得标负。

### 4.3 划分

- 外层按 **unit/page 分组**：P 上 leave-one-unit-out（或 grouped 5-fold）+ 预先锁定 2–3 个 P holdout；V 整体外部测试/单独报。
- 同一单元/页的所有来源与 acquisition 版本不跨 train/test；source（TAB/小节号/计数）分布要检查并报告。
- 内层在训练单元内做 LOO/3–4 折选超参、阈值、校准；test 只在选择完成后跑一次；看 test 即标 exploratory。
- 不做随机按字形 50/50。若需要固定划分，按 unit 70/30 或 80/20，并预留 holdout；V 不参与拆分训练。
- V 的 0/7/9 极少（初算 0=20、7=5、9=12）；其 per-class 结果只能作限制说明，不能声称 V 泛化。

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

- 所有条件保留 truth 坐标映射；同一页面多条件版本只在同一个 split；正式参数先 pilot 再冻结。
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
- CNN 若纳入，必须与经典模型同划分、同输入归一化、可比的调参预算；训练资源/轮数记录，不能只跑一个未调 CNN 就下结论。

### 6.2 指标

- 字符/字形层：per-digit recall、macro-F1、accuracy、5/6/6/8/0/4/9 混淆；X 单独 recall/precision。
- 拒认：`other` 接受/拒绝、accepted precision、coverage、abstain、AUROC/AUPRC（按负样本类型与来源）；hard-negative 拒绝率。
- 分层报告：主表按 `source_group`（`tab` / `non_tab`）两组分别报 macro-F1 与样本量 `n`（主指标仍是合并 11 类 macro-F1），细 `source` 仅作补充诊断；另报 P / V 与 acquisition condition 分层。
- 端到端：note/小节/F1、印刷号/计数门（避免字形提升不转化为整谱收益）。
- 成本：推理延迟、模型体积/参数量、训练成本/label budget；定义 Pareto dominance（成本低且精度高；至少一项严格）。
- **Primary endpoint**：`[TBD after pilot]`（建议候选：clean holdout macro-F1；open-set 的 accepted precision@目标 coverage 或 recall@FP budget）。其余为 secondary，不用 test 选主端点。

## 7. 实验执行顺序与里程碑

- **M-1（分两步）**：**M-1a 候选提取（产品侧 TAB 与非 TAB 宽版导出均已实现，见 [product-research.md](../contracts/product-research.md) §2）**——用产品只读 `--dump-training-glyphs` 在全部 36 个正式单元同时导出 TAB 非括号单字与 skeleton 宽版五细源（`multi_rest_count`/`printed_measure`/`tempo`/`repeat_ending`/`tuplet`）单字候选（不依赖 truth，见 [printed_digits/README.md](../../tools/training/printed_digits/README.md)）；**M-1b 标签与二审（下一阶段）**——先按 unit 锁定 holdout 名单再洗标签：truth 对齐预标（TAB 先读原始 `dead`/`Muted` 把 X 从数字标签分离；非 TAB 对齐实际印出字形而非逻辑 `printed`）+ 人工标注与二审复核，预先写死 `repeat_ending` 中反复 `x` 的归属规则，产出 `labels/` 与按 `source_group`/单元/类别的实测计数。
- **M0**：标签/负样本/hard-negative 抽样与人工复核；冻结 split、PREREG、baseline commit/exe/config；先定主端点与停止规则。
- **M1（pilot）**：当前模板 B0 + 简单经典模型在 clean + C1–C4 上跑一轮，确认 acquisition 是否制造 headroom；调整条件强度后冻结。
- **M2（经典模型）**：9 个经典模型 + 特征/分辨率/数据量学习曲线 + source 池化/加权/分源对照；输出 Pareto 与 per-source 表。
- **M3（CNN / 拒认 / X）**：CNN 单列公平对照；`other`、校准、abstain、hard negatives、X；P→V、公开字体外部验证（可选）。
- **M4（收尾）**：端到端评估、报告拆分、论文决定（独立 vs umbrella）、权重/代码归档、limitations。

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

- 本计划 + [outline](printed_digits_outline.md)；后续 `PREREG.md`、`split.json`、`labels/`、`model_manifest.json`（按 training_spec）。
- `tools/training/printed_digits/`：导出/标签/训练/校准/export 脚本（dev-only）；原始数据/模型/日志只写 `build/tmp/training/printed_digits/`。
- 报告（拆）：数据/来源统计；acquisition/来源偏移；经典 vs CNN/Pareto；hard-negative/拒认/X；端到端/外部验证；以及 staff workstream 的独立报告。
- 如选定模型：common/glyph_match 或所在层的 C++ 推理 + 权重 + 单测；否则只保留研究结论。
- 论文：先独立 6–8 页 draft；若与 staff 结果形成共同 RQ，再写 umbrella outline；不预先承诺合并。

## 12. 实验前待定项

1. **已决定（2026-12-30，owner）**：X 纳入统一模型，与 0–9 组成 **`0–9 + X` 共 11 类**一起算一起训练（X 下标 `10`，与产品 `kMuteLabel=10` 对齐；原文“第 10 类”系算术笔误，0–9 本身已是 10 类）。X 是正类，绝不进 `other`。
2. 小节号/计数的实际 glyph 数量与可用标签；若过少，是否只作辅助/外验。
3. 主端点选择（clean macro-F1 vs open-set accepted precision/coverage）。
4. CNN 名册数量与训练预算；是否包含公开字体预训练。
5. 是否引入公开数据（Chars74K/TMNIST）作外部验证；内部数据不可公开的声明。
6. 与 staff 论文的关系：先独立；umbrella 合并的触发条件（共同 acquisition 结论/Pareto 排序/hard-negative 结构）。
7. 小节号/计数是否要求 T 列表；P 中非 TAB 单元是否补 truth（当前无 truth 的 unit 不纳入主表）。
