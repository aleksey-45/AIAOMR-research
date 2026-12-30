# 模型训练规范（所有离线训练任务）

状态：设计稿 v0.2（2026-12-30；首个任务印刷数字已锁定 **0–9 + X 共 11 类**统一训练口径，当前处于实验准备与候选提取阶段）。本文件位于研究仓 `AIAOMR-research`；产品仓 `AIAOMR` 只保留迁移指针、只读训练候选导出契约与最终模型 C++ 推理。适用于所有用数据拟合/更新识别模型的任务（印刷数字、staff 候选复核等）；具体任务的输入、特征、类别、画布/超参由 `tools/training/<task>/README.md` 或独立任务 spec 定义，本 spec 只定共同口径。

## 1. 目标与约束

- 产品运行链纯 C++：推理、特征/权重嵌入、确定性、固定累加顺序；不依赖 Python、sklearn、OpenCV ml 或运行时外部模型文件（最终权重以嵌入数组 `<model>_weights.inc` 编译进 C++）。
- 训练是 dev-only（研究仓 `.venv`/Python 等）；原始数据、候选裁片/mask、中间模型文件、实验产物不进产品，也不入任何一仓 git。
- 训练须可复现、可审计、无评估泄漏；新模型须证明优于旧路径且不破坏端到端与性能。
- 不自动训练/在线更新；不因“更复杂”换模型：先用简单可解释模型（如线性 SVM/模板统计），重模型须单独论证。
- **候选提取与标签解耦**：候选提取不依赖 truth，可在全部语料单元上运行；标签来自后续 truth 对齐与人工二审（见 §3）。

## 2. 位置（区分研究仓与产品仓）

| 内容 | 所属仓与位置 |
|---|---|
| 运行时公共模型（≥2 层消费） | **产品仓** `include/aiaomr/common/glyph_match/<model>.hpp`、`src/common/glyph_match/<model>.cpp`、同目录生成的 `<model>_weights.inc` |
| 运行时单层专用模型 | **产品仓** 该层 public API + 源码目录（不强制 common；权重按消费者数量决定归属，禁止层内复制同一权重或跨层 include 内部头） |
| 训练代码/任务脚本与说明 | **研究仓** `tools/training/common/`（切分/CV/校准/导出/`--check`/特征 parity，待建）；`tools/training/<task>/`（`README.md`、`extract.py`、后续 `labels/`、`split.json`、`train.py`、`export.py`、`model_manifest.json`） |
| 原始数据/候选 mask/特征/中间模型/CV/日志/图 | **研究仓** `build/tmp/training/<task>/`（git 忽略）；或 `data/internal/`（git 忽略） |
| 生成并提交的 C++ 嵌入权重 | **产品仓** 与运行时 cpp 同目录的 `<model>_weights.inc`，私有、提交、勿手改；文件头写 model/feature 版本与来源（只随最终选中模型回流） |
| 文档 | **研究仓** 本 spec、`docs/contracts/product-research.md`、任务 README 与 `docs/research/`；**产品仓** 模块契约/架构与待办（`docs/architecture/`、`docs/plan/20261217_remaining_items.md`） |

- **只提交什么**：研究仓只提交脚本、`labels/` 里的 ID→标签清单、`split.json`、`model_manifest.json` 和报告（**不提交书页裁片、单字 mask PNG、字体文件、V 帧、二进制训练模型/大 JSON**）；产品仓只提交 C++ 推理代码、最终选中权重（`.inc`）、C++ 单测和契约文档。数据由产品导出的候选与 truth/标签/合成脚本确定性重建；manifest 记 unit/page/cell/bbox、图像/mask/truth 哈希、抽取/特征版本、种子、软件版本与产品 commit/exe SHA256。
- 产品仓旧 `tools/font_*` 等保留原位（不跨仓复制进研究仓，也不在研究仓当通用候选生成器）；新训练统一在研究仓 `tools/training/` 下。

## 3. 数据与切分

- **候选来源**：只从产品层内同一条候选管线的显式只读导出获取（印刷数字统一开关 `--dump-training-glyphs` 同时导出 `source_group="tab"` 与非 TAB 宽版五细源 `source_group="non_tab"` 候选），不在研究仓 Python 重写候选分割/几何。导出物不含 truth、不含产品预测标签。
- **标签来源**：标签来自 truth 或人工复核（经二审签收）；禁止用旧模型预测当标签；对齐歧义/破损样本不进训练（残缺数字字形标 `digit_fragment`（数字残片）单独计数，不再设 `uncertain`）；每样本带来源 id 与标签复核记录。注意当前产品 `expected/measure.json` 未透传 `dead`/`Muted`，给印刷数字贴 X 标签时须读取原始 truth 的 `dead`（JSON）或 `Muted` 属性（GPIF）。
- **按 unit/page 分组**：永久保留 holdout；同一 unit 的不同来源（`tab` 与 `non_tab`）、所有 acquisition 版本必须在同一 split（绝不按 `source_group` 拆 train/test），`source_group` 只用于组内分层统计与训练折内组平衡权重；assessment 语料如参与训练必须显式划出 train/val/test，不能既训练又在全量上宣称泛化。多任务共用 holdout 规则。
- V 类本地语料不入库；可作外部测试或经声明的训练输入，manifest 注明是否使用。字体/外部数据只记来源与哈希。
- 负样本/拒认类：只用真实候选分布中形状可分的样本；上下文（原尺寸/面积/宽高/位置/并块/弦线）可拒的负样本不交给分类器；不得把难正样本标为负。**对 0–9 + X 印刷数字任务：拍号排除（不进类别/训练）；X 是正类（第 11 类），不进 `other` 负类**。其它任务排除某符号时按其任务 README 执行。
- 增强仅训练折：小位移/缩放/旋转/剪切/粗细/模糊/噪声，保持标签；禁止翻转/大角度旋转等改变类别的增强；合成/辅助数据单独报告。

## 4. 特征、模型与拒认

- **特征/归一化版本**：任务定义固定输入（mask/灰度）与预处理，训练与运行时必须逐位一致（或锁定容差并写明原因）；特征版本化并在 manifest 记录。首版统一印刷数字任务（跨 `tab`/`non_tab`）B0 与线性/树模型基线画布均为 **16×24**（letterbox + blur + L2，与产品 `tab_glyphs`/`printed` 归一化同源）；其它画布/HOG 只作后续消融。
- 默认先简单模型（如线性 SVM/模板统计）；重模型（RBF/大支持向量/大权重/CNN）须明确体积/推理成本并经评审。权重优先量化/紧凑表示，设大小预算。
- **统一类别训练**：印刷数字任务标签空间为 `0–9 + X` 共 11 类一起训练、一起算主指标，`class_order` 写死并在 manifest 登记（索引 0..9 = 数字，索引 10 = X），同时分层报告 X 的 per-class recall/precision。
- 保留 abstain：模型输出需校准 score 与 margin（或等价）；阈值按验证集 measured 分布和目标精度定，登记 calibration registry；禁止沿用旧模型阈值或凭经验改；拒认类不是 abstain 的替代，`other` 也不是 X 的替代。
- 若模型/上下文不能区分某类负样本，先修候选几何或归 abstain，不硬训；位置敏感特征需增强+分组验证防对齐/风格过拟合。

## 5. 导出与验证

- `export.py`（后续训练阶段实现）生成权重 + `model_manifest.json`；`--check` 校验提交权重与 manifest 一致。manifest 至少：model/feature 版本、输入规格、`class_order`（含 X）、超参/校准、split/数据/truth 哈希、各来源指标（accepted precision、abstain、per-class 含 X recall/precision 与混淆）、软件版本、权重 SHA256。
- 特征/推理单源：C++ 实现 + Python 训练镜像，用固定 mask→期望输出的 parity/golden 测试锁住；候选导出复用产品层内同源候选采集（TAB 用共享 `prepare_tab_candidates`；非 TAB 小节号用 `number_tokens`、计数在 `has_multirest_bar` 门内采集、tempo/`repeat_ending`/`tuplet` 在 skeleton 层只读导出）。
- **研究仓门禁（本仓改动）**：`pytest`、`ruff check tools tests`、`git diff --check`；数据提取改动还须证明确定性（同输入 `manifest.jsonl` 哈希一致）与 fail-loud 不变量测试。
- **产品仓门禁（涉及产品 C++/导出/权重改动时，在产品仓执行）**：C++ 推理/归一化/拒认单测、全量 `ctest`（8 套件 + health 7/7）+ `pytest python/aiaomr_assess/tests` + strict 门禁（`check_layers --strict-submodules`、`check_px_thresholds --strict`、`check_calibration_registry --strict-evidence`）+ `export.py --check`（接权重后）+ `git diff --check`；新 C++ 文件登记 `tools/file_size_tiers.py`；阈值变化重建 calibration registry 并走 measured 证据流程。
- 验收：grouped holdout 上 accepted precision 不降、abstain 不明显增、目标指标改善/不回归（含 X per-class 分层检查）；端到端对应层/评估门 + 同窗性能不回归；不偷改 truth/判定/阈值。按 unit 留出报告并记录未验证项。

## 6. 生命周期与收尾

1. **立项与口径锁定**：写 `tools/training/<task>/README.md`，确认任务范围、类别顺序（印刷数字为 `0–9 + X`）、数据来源和验收指标（未定不训练）。
2. **全量候选提取（当前阶段，覆盖 `tab` 与宽版 `non_tab`）**：在全部正式语料单元上做无 truth 依赖的只读候选提取，产出未标注候选 `manifest.jsonl` 与盘点；记录 `source_group`（仅 `tab`/`non_tab`，只用于分层评估与组平衡对照，不作输入特征）与细 `source`（仅元数据）。
3. **标签产生与二审（下一阶段）**：truth 对齐预标 + 人工标注/二审复核 → 写 `labels/`，冻结 `split.json` 与 `PREREG.md`（主指标、条件、模型空间、调参预算、停止规则），未冻结不训练。
4. 基线测量 → 分组 CV/校准 → 特征/模型消融（不看测试集调参）→ 导出选中模型权重+manifest。
5. 回流产品 C++ 接入并保留旧路径做 A/B；端到端与性能验证；通过后按规范清理被替代的旧路径并同步 spec/registry/架构/计划（历史归档正文不改写）。
