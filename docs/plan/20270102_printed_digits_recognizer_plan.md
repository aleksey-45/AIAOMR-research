# Printed Digits 识别层学习模型与 B0 对比计划（2027-01-02）

状态：执行中（2027-01-02 已完成 6 家族 14 配置的统一几何增强内层 OOF 与补充 `test` 对照，模型配置与口径更新至超参 spec v1.3）。目标：在统一 11 类（`0–9` + `X`，`X` 下标 10）纯识别层上训练轻量 MLP（装车候选）与 CNN（对照），以“固定正类接受率下的非数字误收”和退化鲁棒性证明相对 B0 的增益，clean 闭集准确率只作正确性检查。

基线与验证（2027-01-02 只读实测）：标签真值取 [current.jsonl](../../tools/training/printed_digits/labels/current.jsonl)（35,001 条，数据版本短哈希 `9536c60f7355`）与 [exclusions.jsonl](../../tools/training/printed_digits/labels/exclusions.jsonl)（597 条）；B0 双闸在 `other` 上的误收率用产品模板做了 Python 镜像探索性实测（§3，未做 C++ 逐样本对拍）；候选模型参数量与输出形状已用 PyTorch `2.9.1+cpu` 实例化核对。产品侧含义 A 统一重构已合入 master（`7bd08d5e`），统一入口为 `common/glyph_match`。

## 1. 目标与成功标准

- 交付一套只在 `unit_key` 分组切分上选参、带拒识门的学习模型训练与评估 harness，输出与 B0 同候选、同特征口径的对比主表。
- 内层准入（在 train 的 21 个 unit 内层 4 折分组 CV 上判定）：学习模型在 `Risk@Coverage=95%`（§6）或 `FAR_other @ TPR_pos=99%` 上相对 B0 稳定改善（unit 聚类 bootstrap 95% CI 下界优于 0），且 `X` recall 不出现不可接受回退（附 TP/FP/FN 绝对数）。达到准入才允许冻结配置进 `test` 终验。
- 装车准入（内层与冻结终验均通过后另议，需 owner 单独授权改产品仓）：优先移植 MLP-64，满足 Track A 白名单 `MLP(≤64)`，导出嵌入权重并附 sha256 与 `model_manifest.json`，通过 Python↔C++ 固定向量前向 parity golden 测试，再做端到端 A/B。

## 2. 非目标

- 不在 Python 重写候选分割或几何；不碰产品识别算法、阈值、配置与端到端逻辑；不改历史标签快照与已发布 Release。
- 不把 `other` 当第 12 类训练，不把 `digit_fragment` 并入正类或 `other`；不用模型预测当训练标签；不用 `test`/`external` 选模型、超参、温度或拒识阈值。
- 不凭 `clean` 闭集 0.1%–0.3% 的 accuracy 差距选型（B0 类均值原型在 `test` 只错 9 张，含疑似错标）；本计划不含任何时间排期与耗时预算。

## 3. 当前断点与已核实基线

### 3.1 标签与像素落盘的三个断点

1. **`clean` IDX 只有 11 类正类**：`other`（5,927）与 `digit_fragment`（98）不在 `clean` 里。按 `clean/split.json` 的 unit 归属统计：`other` 在 train 4,531（tab 114 / non_tab 4,417）、test 364（tab 23 / non_tab 341）、external 842（tab 42 / non_tab 800），另有 190 个落在 3 个 `excluded_units`（评估不取）；`digit_fragment` 在 train 46 / external 52（test 为 0）。`other` 约 97% 集中在 non_tab。
2. **本地 `raw/` 已无 `gray/` PNG 目录**：`clean/examples.csv` 写的 `raw/.../export/gray/*.png` 路径在磁盘上不存在（`raw` 下只剩二值 `glyphs/`、`nontab_masks/` 和 `contexts/`）。但冻结的本地 `build/tmp/training/printed_digits/release/printed-digits/original/` 里 35,598 条候选的 `gray_path` 与 `mask_path` **100% 存在**（5,927 个 `other` 的灰度图全齐，已逐一检查文件存在）。
   - 正类与负样本**必须统一吃灰度口径**：正类读本地灰度 IDX（或同一 `original/` 灰度），负样本从只读 `original/` 按 `gray_path` 读灰度并做与 `clean` 完全一致的 `gray_quant_l2_v1` 归一化（uint8 0–255 墨亮纸暗 → float/255 → 按行 L2）。**严禁正类喂灰度、`other` 喂二值 mask**（会产生“输入是不是灰度”的伪分类捷径）。
3. **B0 闭集已饱和，差距在非数字拒识**：B0 训练集类均值原型在 `clean` test accuracy 99.76%（错 9 张）、external 99.58%（错 28 张），详见 [B0 报告](../research/printed_digits_b0_report_20270101.md)。

### 3.2 B0 双闸在负样本上的探索性实测

口径：解析统一后的产品 `digit_templates.cpp` 中 31 个模板，二值 mask 经 `normalize_glyph_mask` 镜像归一化，门控为 `score ≥ 0.75`、`margin ≥ 0.02`、X 相对最佳数字领先 ≥ 0.10。未模拟产品块上下文与 X 块约束，仅作单字探索参考：

| 子集 | split / source | n | B0 双闸误收 `k/N`（FAR） | 主要误收去向 |
|---|---|---:|---:|---|
| `other` | train / non_tab | 4,417 | 1,542 / 4,417（34.91%） | `1`（776）、`4`（654） |
| `other` | test / non_tab | 341 | 61 / 341（17.89%） | `1`（39）、`4`（9） |
| `other` | test / tab | 23 | 11 / 23（47.83%，小样本） | `7`、`8`、`4` |
| `other` | external / non_tab | 800 | 175 / 800（21.88%） | `1`（89）、`4`（47） |
| `digit_fragment` | train / non_tab | 45 | 31 / 45（68.89%） | `4`（17）、`3`（5） |

误收拼图（`study/b0_false_accepts_other.png`，本地不追踪）显示两类混杂：① **上下文/几何可拒形状**——细竖线/符干→`1`、斜杠 `/`→`7`（本应几何层拒掉，这正是不能无分层整池拿 `other` 当纯负样本下结论的原因）；② **单字像素强误认**——字母 `B`/`T`/`S`→`8`（分数 0.80–0.87）、`e`→`4`、双叉旗帜块→`4`（0.75–0.78）。两者必须分开统计。

## 4. 数据、切分与门控校准契约

- **数据预处理与增强口径**：按专篇规范 [printed_digits_preprocessing_aug.md](../spec/printed_digits_preprocessing_aug.md) v1.0 执行（训练折温和几何增强、测试干净主表 + 固定 seed 鲁棒性表、标签直接以 `current.jsonl` 为准）。
- **类别与特征**：`class_order = ["0",...,"9","X"]` 共 11 维输出；特征版本 `gray_quant_l2_v1`（MLP 拉平 384 维，逐样本 L2 已固定尺度，不套 `StandardScaler`；CNN 输入 `(N, 1, 24, 16)`，高 24 宽 16）。`source`/`source_group`、坐标、`unit_key`、产品预测字段一律不进特征矩阵。
- **切分与负样本归属**：train 21 units 内做 4 折分组内层 CV（沿用按 `SHA256(unit_key)` 排序轮转分折）；正类、`other`、`digit_fragment` **同一 `unit_key` 必须落在同一折/同一 split**，绝不对 `other` 单独随机切分。`test` 3 units 与 `external` 9 units 物理隔离，`test` 只在全部配置冻结后由 `--final-eval` 读取一次；`external` 单独报告并披露 8 处标签人工修正。
- **负样本入训与纯基线并存**：主对比同时跑两组同结构模型——纯基线（`other` 不进训练，只进验证/测试评估）与 `-NT` 弃权目标入训档（训练折 `other` 以 `1/11` 均匀软目标与正类 one-hot 拼成同一 `(B,11)` 目标矩阵，走同一个软目标 `F.cross_entropy`）。这样直接量化“负样本弃权训练”本身的增益，同时 `other` 不占第 12 个输出通道。
- **接受 / 拒识规则（从简、不在内层做参数拟合）**：内层 OOF 比较直接用无阈值的排序工作点——模型取 `max softmax`、B0 取最大模板余弦分，按正类 TPR=99% 的分位点直接读 `FAR_other`。终验 `test` 时 `τ` 用训练折 OOF 正类分位冻结后套用，不在 `test` 上重估；不做 cross-fitting 温度与多模式阈值搜索（早期方案经实测无必要，已由超参 spec v1.2 废止）。

## 5. 当前模型配置与阶段结果（2027-01-02 更新）

模型代码在 `experiments/printed_digits/`（每种模型一个文件：`b0.py`、`proto_knn.py`、`lr.py`、`mlp.py`、`cnn.py`，特征 `hog.py` 与公共训练/增强 `common.py`），当前配置、14 个对比名册与训练预算以 [printed_digits_hyperparams.md](../spec/printed_digits_hyperparams.md) v1.3 为准，预处理与测试扰动规则见 [printed_digits_preprocessing_aug.md](../spec/printed_digits_preprocessing_aug.md)。

- **当前 14 个对比配置**：`B0`、`ProtoKNN-55`；`LR`/`LR-NT`；`HOG-LR`/`HOG-LR-NT`；`MLP-64`/`MLP-64-NT`/`MLP-64-32`/`MLP-64-32-NT`；`CNN-S`/`CNN-S-NT`/`CNN-M`/`CNN-M-NT`。所有对比统一用温和几何增强训练（±1px、±5°）并在固定扰动测试输入上评估，不再出无增强对照表；SVM 家族（Linear/RBF）尚未跑，未来顶多补充 SVM。
- **阶段结果（统一增强口径）**：综合最强为 `CNN-M-NT`（OOF `other` FAR 0.48%、`test` 1.01%，闭集错分也最低）；轻量线性首选 `HOG-LR-NT`（5,951 参数，OOF FAR 3.49%、`test` 1.37%，闭集与基线持平）。CNN 系列当前作为离线强参照/候选，装车需另评估纯 C++ 卷积前向成本；HOG-LR-NT 与 MLP-64-NT 为轻量参照。
- 本轮重画的 5 张统一增强图表位于本地 `study/charts/`（不入 git），数值与 seed 明细在 `build/tmp/training/printed_digits/aug_eval/aug14_summary.json`。
## 6. 跟 B0 对比的指标体系

主表指标精简为三组（全部由 `nn_common.evaluate` 直接产出，附 `k/N` 绝对计数，无需拟合阈值）：

1. **非数字拒识 `FAR_other`**：在正类 TPR=99% 工作点下 `other` 被误收的比例（主指标，同时附 `tab` / `non_tab` 分层绝对数；`digit_fragment` 只作附加说明不混入 `other`）。终验 `test` 时 `τ` 由训练折正类 OOF 的 99% 分位冻结后套用。
2. **闭集质量**：11 类 `macro_f1`、`pos_acc` 与正类错分绝对数 `pos_err`（`test` 仅 3 个 unit，补看逐 unit 表现）。
3. **`X` 指标**：`x_tp / x_fp / x_fn`（recall/precision 一眼可算，external 真 X 仅 19 个需注明小样本）。Risk–Coverage 曲线只在附图中展示中低覆盖区间走势，不用 `Risk@Cov95` 当主排序键（实测在 `other` 占 20% 的池子里不敏感）。
4. **闭集与 `X` 参考指标 + `-NT` 不退化护栏**：`clean` 11 类 accuracy、11 类 macro-F1、错分绝对数、逐 unit 最差 accuracy（`test` 仅 3 个 unit，防均值掩盖）；`X` recall / precision 必附 TP/FP/FN（external 真 X 仅 19 个，披露小样本）。B0 门控原有 `coverage`、`accepted precision`、`gmF1` 一并保留。**`-NT` 准入护栏**：`-NT` 模型相对同结构无负样本基线，若出现闭集 macro-F1 明显下降或大类（尤其 `1`、`8`）recall 回退，说明该形态线索在当前画布/容量下未学成，不允许靠牺牲正类换 FAR 下降进入终验。
5. **退化鲁棒性与置信度辅助观察**：固定配对扰动（高斯模糊、对比度衰减、笔画膨胀/腐蚀、±1~2px 平移、JPEG 压缩；参数事前冻结且标签保持）下报 macro-F1 相对无扰动的降幅 Δmacro-F1 与 `Risk@Coverage=95%` 恶化量。辅助观察项：`other` 上的平均 `max softmax` 与平均预测熵（对比基线模型在 `other` 上的过度自信程度，以及 `-NT` 弃权训练把它拉平到接近 `1/11` / `ln 11` 的实际幅度）。

## 7. 实现任务

1. **数据集装配模块**（新建 `tools/training/printed_digits/learn_dataset.py` 与测试）：从冻结 `original/` 只读 `manifest.jsonl` 关联 `current.jsonl` 标签（按 `candidate_id` 对齐并校验集合，不做逐行哈希重绑），统一读 `gray_path` 灰度图 → `gray_quant_l2_v1`；正类 17,982/3,786/6,615 与原 `clean` 标签 0 误差对拍；按 `unit_key` 输出 train 内层 4 折索引、`test`、`external` 掩码，并缓存 `.npy` 到 `build/tmp/training/printed_digits/learn_cache/`。
2. **B0 基线分数计算（已定用 Python 镜像）**：用 `b0_stats.py` 的 Python 模板镜像算 `scores[11]`、`score`、`margin` 与双闸接受位并缓存到 `build/tmp/.../b0_scores.npz`，统一标注 `b0_score_source="python_mirror"`，报告中写明“B0 为 Python 镜像、未做 C++ 逐样本对拍”（C++ 对拍推迟到装车阶段）。**实施时要顺手修 `b0_stats.py` 的模板源路径**：含义 A 后产品默认路径 `../AIAOMR/src/measure/tab/tab_glyph_templates.cpp` 已删除，默认应改为 `../AIAOMR/src/common/glyph_match/digit_templates.cpp`，并支持解析新结构 `{16, 24, label, common::GlyphTemplateEncoding::kSoft6Bit, "hex"}`（旧正则只认裸 hex 字符串，需向后兼容两种格式）+ 补解析单测。
3. **训练与评估 harness**（`tools/training/printed_digits/harness.py`）：内层 4 折循环；所有学习模型与温度/阈值拟合只吃内层训练折；输出逐候选 OOF 预测与置信度（`build/tmp/.../oof/*.npz`），供 Risk–Coverage 与分层 FAR 计算共用。
4. **门控、校准与指标模块**（`tools/training/printed_digits/metrics_reject.py` 与测试）：实现 B0 双闸阈值搜索、温度缩放拟合（LBFGS 标量优化）、Risk–Coverage/AURC、`FAR@TPR` / `Coverage@FAR` 与几何可行域分层 FAR；全部用人工小数组手算对拍测试。
5. **模型训练器**（`tools/training/printed_digits/train_nn.py`）：PyTorch 实现 `MLP-32`、`MLP-64`、`MLP-32-NT`、`MLP-64-NT`、`CNN-S`、`CNN-M` 六款模型——结构定义上 `-NT` 与非 `-NT` 共用同一个网络类（保证参数字典逐键一致），只在数据整理器里对 `-NT` 把训练折 `other` 目标行填 `1.0/11.0`、正类填 one-hot 后调 `F.cross_entropy(logits, target_soft)`。按 §5.2 冻结网格跑 3 seeds，记录参数量、种子、数据版本短哈希（`9536c60f7355`）、特征版本 `gray_quant_l2_v1`、库版本与实测墙钟耗时。
6. **内层报告与冻结终验**：内层 CV 出 B0 vs 各学习模型主表（含 unit bootstrap CI）后由 owner 审阅；选定唯一配置并冻结超参、epoch 数、`T` 与门控阈值后，才允许运行一次 `--final-eval` 读取 `test`（`external` 同批只读一次单独出表），结果写入带日期的 `docs/research/` 报告。

## 8. 测试与门禁（轻量）

- harness 自动 fail-loud 断言：① 任意内外层折间 `unit_key` 交集为空（**含 `other`/`digit_fragment`**）、`candidate_id` 无交叉；② 特征矩阵列数恒为 384、无 `source_group`/`source` 列；③ 温度 `T`（只用正类 OOF）、拒识阈值 `τ`、几何可行域分位数只在 cross-fitting 规定的其余折 OOF / 训练折拟合（断言外层折 `other` 绝不进 `-NT` 训练池，基线模型训练池 `other` 计数恒为 0，`digit_fragment` 在所有训练池计数恒为 0）；④ 目标矩阵契约单测：`-NT` 的 `other` 行全为 `1/11` 且行和为 1，均匀分布 logits 上的软目标 `F.cross_entropy` 精确等于 `ln(11)`（容差 `1e-6`）；⑤ 32 个训练样本过拟合训练准确率接近 100%；⑥ 随机打乱训练标签后内层验证 macro-F1 掉到随机量级（约 `0.09`，阈值写进测试）；⑦ `gray/` 读取校验来自冻结 `original/` 的灰度图路径（禁止从已缺 `gray/` 的 `raw/` 静默回退到二值 mask）。
- 仓库日常门禁（提交前跑，全绿才交）：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
.\.venv\Scripts\python.exe -X utf8 -m ruff check tools tests
.\.venv\Scripts\python.exe -X utf8 -m tools.check_docs
git diff --check
```

已拍板并落入正文/spec（2027-01-02）：主训练框架用 **PyTorch**（sklearn 仅作参照、不装车）；`other` 以 **`1/11` 均匀软目标（弃权目标）进入 `-NT` 模型训练**（基于 owner 保证：`other` 中形似数字者均有可辨形态差异），不做第 12 个输出类、不换 sigmoid 头，同时保留纯 11 类无负样本基线对照；MLP 严格 1 个中间层（`MLP-32` / `MLP-64` 及对应 `-NT`）。

## 9. 待 owner 拍板

（无。2027-01-02 owner 已拍板：B0 分数用现有 Python 模板镜像并标注 `python_mirror`；超参 spec 冻结为 v1.0。装车前的 C++ 逐样本对拍作为装车准入前置项保留在 §1，不在本轮内层对比阻塞。）
