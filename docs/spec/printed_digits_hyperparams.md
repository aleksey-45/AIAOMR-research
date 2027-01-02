# 印刷数字学习模型与实验配置规范（当前生效版）

状态：v1.3（2027-01-02 按当前 `experiments/` 代码与统一增强对比结果更新；替代 v1.0–v1.2 旧限制）。公共数据、软目标与唯一训练循环在 `experiments/printed_digits/common.py`，模型每种一个文件。数据/标签红线见 [training_spec.md](training_spec.md) 与 AGENTS，增强细则见 [printed_digits_preprocessing_aug.md](printed_digits_preprocessing_aug.md)。

## 1. 代码与模型结构清单（当前真实代码）

| 模块文件（`experiments/printed_digits/`） | 内容 | 输入特征 | 参数量 / 规模 |
|---|---|---|---|
| `common.py` | 数据加载（`load_data`）、软目标 `soft_targets`（`-1` 行自动填 `1/11`）、唯一训练循环 `train`、统一 `predict`、公共几何扰动 `perturb_u8` | — | — |
| `b0.py` | 固定产品 31 个软模板余弦打分（无训练，`lru_cache` 缓存模板库） | 灰度画布行 L2 | 固定模板 |
| `proto_knn.py` | `ProtoKNN(per_class=5)`：每类 5 个 k-means 原型共 55 原型，类内最大余弦 | 灰度行 L2 | 55 个原型向量 |
| `lr.py` | 线性 LR：`nn.Linear(in_dim, 11)`（`build(in_dim=384)`） | 像素行 L2（384）或 HOG（540） | 像素 4,235；HOG 5,951 |
| `hog.py` | HOG 特征提取器（4×4 cell、9 无向 bin、2×2 block，540 维，特征非分类器） | uint8 灰度图 | 输出 540 维 |
| `mlp.py` | `build(64)`（`MLP-64` 1 隐藏层）与 `build2(64,32)`（`MLP-64-32` 2 隐藏层） | 像素行 L2（384） | `MLP-64` 25,355；`MLP-64-32` 27,083 |
| `cnn.py` | `build()`（`CNN-S` 小卷积）与 `build_m()`（`CNN-M` 大分类头卷积） | `uint8/255` `(N,1,24,16)` | `CNN-S` 6,219；`CNN-M` 54,731 |

- **`-NT` 后缀统一含义**：训练时吃训练折 `other`（目标为全 `1/11` 均匀软目标），正类目标为 one-hot，走同一个软目标交叉熵 `common.train`；不带 `-NT` 的同结构模型训练池只含正类。`digit_fragment` 永不进训练池，`other` 不占第 12 个输出节点。

## 2. 当前对比名册：6 家族 14 个配置

- **参照（2）**：`B0`、`ProtoKNN-55`；
- **像素 LR 家族（2）**：`LR`、`LR-NT`；
- **HOG-LR 家族（2）**：`HOG-LR`、`HOG-LR-NT`；
- **MLP 家族（4）**：`MLP-64`、`MLP-64-NT`、`MLP-64-32`、`MLP-64-32-NT`；
- **CNN 家族（4）**：`CNN-S`、`CNN-S-NT`、`CNN-M`、`CNN-M-NT`。

- **当前未跑 SVM**：Linear SVM / RBF SVM 尚未实现也未跑；**未来若要扩展，顶多再加 SVM 家族**（DT/RF/HistGBDT 等不在当前范围内）。

## 3. 统一增强实验口径（当前唯一执行口径，不再出无增强对照表）

- **训练侧**：所有可训模型使用温和几何增强（横竖平移 `dx, dy ∈ {-1,0,1}` 像素、旋转 `angle ∈ [-5°,5°]`，不翻转），训练池按“1 原图 + 2 独立增强副本”组成 `3×` 池（`other` 与正类同样扰动），固定训练 `ceil(40/3) = 14` epochs，`AdamW(lr=1e-3, weight_decay=1e-4)`、`batch_size=128`；非确定性模型跑 `seeds=(0,1,2)`，逐 seed 独立算指标再求均值；B0 与增强库固定的 ProtoKNN 按各自 seed 规则执行（`B0` 无训练跑 1 次）。kNN/ProtoKNN 等也在同一 `3×` 增强池上拟合原型/邻居库。
- **测试侧**：所有指标都在**加过同一温和扰动（`±1px`、`±5°`）的测试输入**上计算，固定随机种子（内层 OOF `seed=12345`，`test` `seed=54321`），所有模型吃同一批扰动数组。阈值 `τ` 用训练折 OOF 正类置信度的 99% 分位冻结后套到 `test`；不在测试集上拟合阈值。
- **主指标**：`FAR_other`（附 `other_fp / other_n`）、正类错分绝对数 `pos_err` 与 11 类 `macro_f1`、`X`（TP/FP/FN）。
- **切分与披露**：内层 4 折按 `unit_key`（train 21 units）分组 CV；`test` 3 单元此前已被读过，其当前结果属于**看过 `test` 后的探索性补充对照**（超参已在先固定、阈值由 OOF 冻结），图表与文档中如实披露。

## 4. 本轮统一增强结果摘要与配置候选圈（2027-01-02 实测）

- 结果缓存：`build/tmp/training/printed_digits/aug_eval/`（每配置 `*_s*.npz` 与汇总 `aug14_summary.json`）；图表在本地 `study/charts/` 下（`chart1_family_grouped.png`、`chart2_far_vs_tpr.png`、`chart3_capacity.png`、`chart4_seed_stability.png`、`chart5_test_family_grouped.png`，均过 `save_checked` 排版审计，不入 git）。
- **综合最强**：`CNN-M-NT`——OOF `other` FAR **0.48%**（22/4,531）、正类错分 **28.3**；`test` FAR **1.01%**（3.7/364）、正类错分 **1.67**。
- **轻量线性首选**：`HOG-NT`（`HOG-LR-NT`，5,951 参数 + HOG 540 维）——`other` 均匀软目标几乎不掉闭集（OOF `pos_err` 31.7 与基线持平），OOF FAR 从 23.44% 降到 **3.49%**、`test` FAR 降到 **1.37%**；对比之下像素 `LR-NT` 因线性超平面容量不足，FAR 仍高（41.8%）且 OOF 正类错分上升（212 vs 120）。
- **容量与特征观察**：`MLP-64-32-NT`（2 隐藏层）OOF FAR **1.49%** 优于 `MLP-64-NT`（3.11%）；CNN 家族 `-NT` 拒识与闭集均衡最好，CNN 装车仍需纯 C++ 卷积前向（离线强参照/候选，移植成本单独评估）。