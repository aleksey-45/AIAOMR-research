# 印刷数字 B0 单字基线统计报告（2027-01-01）

状态：已实跑生成（基线统计报告，非 PREREG 正式主表）。对应计划 [printed_digits_plan.md](printed_digits_plan.md) Track A 的 B0 基线。

- 计算脚本：[b0_stats.py](../../tools/training/printed_digits/b0_stats.py)；单元测试：[test_b0_stats.py](../../tests/test_b0_stats.py)（6 项行为测试全过）。
- 机器可读全量结果（逐 unit、逐细源、完整混淆矩阵）与 PNG 在本地 `build/tmp/training/printed_digits/b0_stats/`（已 git 忽略）；`report.json` sha256 为 `bace773e2c1922544610a6896b0d265f5e552e4c801a926e6f34158d2e9d1ba2`。

## 1. 实跑命令与数据来源

```powershell
.venv/Scripts/python.exe -X utf8 -m pytest tests/test_b0_stats.py -q
.venv/Scripts/python.exe -X utf8 -m ruff check tools/training/printed_digits/b0_stats.py tests/test_b0_stats.py
.venv/Scripts/python.exe -X utf8 -m tools.training.printed_digits.b0_stats
```

- 环境：本仓独立 `.venv`（Python 3.10，`numpy 2.2.6` + `Pillow`），纯 numpy 矩阵计算，未安装 sklearn。
- 输入视图：本地发布包 `clean/` 与 `dedup/`。标签为发布首轮人工标签；昨天的 9 个字母 `o` 排除均在 `other` 桶内，与 `clean`/`dedup` 重合为 0，因此两者与发布包完全一致。
- 产品固定模板：直接解析产品 `tab_glyph_templates.cpp` 中 `kSoftDigitHex` 和 `kMuteHex`（`kSoft6Bit` 编码，`int / 63.0` 解码为 float32，与 `glyph_template.cpp` 一致）。实测总模板数 **31** 个：`0,1,2,3,5,6,7,8` 与 `X` 各 3 个，`4` 与 `9` 因重复模板删减各 2 个（与源码文件头注释一致）；源文件 sha256 `见 report.json templates.source_sha256`。
- 门控阈值：产品代码默认 `accept_min=0.75`、`margin_min=0.02`（已核查产品 `configs/` 无覆盖项），X 相对最佳数字最小领先门 `kMuteOverDigitMarginMin=0.10`。

## 2. 读表前必看的口径与限制

1. **闭集模型与门控模型分开**：闭集模型强制输出 11 类之一（与后续 LR/SVM/kNN/MLP/CNN 的 11 类 macro-F1 直接可比）；门控模型按产品双闸与 `mute_gate_accepts` 决定接受或拒识（abstain），报接受率 coverage、接受中的准确率 accepted precision 与含拒识惩罚的指标（`gmF1`）。
2. **这是单字候选级 B0，不等于产品整页端到端 B0**：未模拟产品块级分组（两位数同块）、括号剥离、真实块内单候选才允许 mute 的约束（此处按 `single_mute_candidate=True` 隔离模拟）、候选包络/滑音预筛，也未走非 TAB 小节号的 `number_match`/`PrintedChain` 号链逻辑。产品真实端到端 B0 需在产品仓按正式基准另跑。
3. **灰度与二值输入分开报**：`gray` 用 IDX 灰度画布（L2 归一化算余弦）；`binary` 用原生二值 mask 经产品 `normalize_glyph_mask` 的 Python 镜像（二值化、area-average letterbox、`lround` 四舍五入远离零、5 抽头模糊）。
4. **macro-F1 口径**：表中 macro-F1 对固定 11 个标签求平均（分层子集若某类真值缺席该类 F1 记 0，与固定标签空间口径一致）。`train_oof` 指仅在 `train` 的 21 个训练单元内部按 SHA256(unit) 排序轮转分 4 折做分组 CV 的 out-of-fold 预测（模型只用其余折拟合）；`train_all` 为固定模板或全 train 原型在训练集上的直接指标（非 OOF，仅供参考）。
5. **小样本看绝对计数**：P 留出仅 3 个 unit 聚类，按 unit cluster bootstrap 95% CI 极宽（原型模型 `mf1` 区间约 `[0.902, 1.000]`），0.1%–0.3% 差距只是两三张图；X precision 0.95 实际只是 19 个真 X 全对 + **1** 个假阳性。

## 3. `clean` 闭集基线结果（主表）

| B0 模型（输入） | 数据段 | n | 错分数 | accuracy | macro-F1 (11 类) | tab acc (n) | non_tab acc (n) | X recall (support) | X precision |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| train_prototype（灰度原型） | train_oof | 17,983 | 141 | 99.22% | 99.05% | 99.94% (12,825) | 97.42% (5,158) | 100% (470) | 96.7% |
| train_prototype（灰度原型） | test | 3,786 | **9** | **99.76%** | **99.73%** | 100.00% (2,574) | 99.26% (1,212) | 100% (126) | 100% |
| train_prototype（灰度原型） | external | 6,615 | **28** | **99.58%** | **99.13%** | 99.71% (4,878) | 99.19% (1,737) | 100% (19) | 90.5% |
| train_prototype（二值原型） | train_oof | 17,983 | 149 | 99.17% | 99.02% | 99.94% (12,825) | 97.27% (5,158) | 100% (470) | 96.7% |
| train_prototype（二值原型） | test | 3,786 | 9 | 99.76% | 99.73% | 100.00% (2,574) | 99.26% (1,212) | 100% (126) | 100% |
| train_prototype（二值原型） | external | 6,615 | 28 | 99.58% | 99.12% | 99.75% (4,878) | 99.08% (1,737) | 100% (19) | 90.5% |
| 产品固定模板（灰度 argmax） | train_all | 17,983 | 224 | 98.75% | 98.15% | 99.94% (12,825) | 95.81% (5,158) | 100% | 86.6% |
| 产品固定模板（灰度 argmax） | test | 3,786 | 18 | 99.52% | 99.17% | 100.00% (2,574) | 98.51% (1,212) | 100% (126) | **92.6%** |
| 产品固定模板（灰度 argmax） | external | 6,615 | 45 | 99.32% | 98.28% | 99.63% (4,878) | 98.45% (1,737) | 100% (19) | **79.2%** |
| 产品固定模板（二值 argmax） | train_all | 17,983 | 158 | 99.12% | 99.04% | 99.94% (12,825) | 97.09% (5,158) | 100% | 99.6% |
| 产品固定模板（二值 argmax） | test | 3,786 | **8** | **99.79%** | **99.74%** | 100.00% (2,574) | 99.34% (1,212) | 100% (126) | 100% |
| 产品固定模板（二值 argmax） | external | 6,615 | 34 | 99.49% | 98.82% | 99.71% (4,878) | 98.85% (1,737) | 100% (19) | 86.4% |

注：上面原型/固定模板名字均为缩写（完整模型键名见 `report.json`：`b0_train_prototype_gray`、`b0_train_prototype_binary`、`b0_prod_template_argmax_gray`、`b0_prod_template_argmax_binary`）。灰度原型 X precision 96.7% 对应 train 集预测 X 数略多于 470；外部灰度原型 X 为 19 个 TP + 2 个 FP（21 次预测），固定模板灰度外部 X 为 19 个 TP + 5 个 FP（24 次预测）。

## 4. `dedup` 去重视图对照（关键指标）

| 模型 | 数据段 | n | 错分数 | accuracy | macro-F1 (11 类) |
|---|---|---:|---:|---:|---:|
| 类均值原型（灰度） | train_oof | 17,420 | 140 | 99.20% | 99.04% |
| 类均值原型（灰度） | test | 3,771 | 9 | 99.76% | 99.72% |
| 类均值原型（灰度） | external | 6,615 | 30 | 99.55% | 99.10% |
| 产品固定模板（二值 argmax） | test | 3,771 | 8 | 99.76% | 99.74% |
| 产品固定模板（二值 argmax） | external | 6,615 | 34 | 99.49% | 98.82% |

去重视图与 `clean` 几乎一致（test 错分仍是那 9 个非重复样本；external 在灰度原型下由 28 错变 30 错，是因为部分类原型随训练集去重略微移动）。结论不变。

## 5. 门控模型 `GlyphClassifier` 单候选行为（含双闸、特判与 X 门控）

拒识不计 FP（不误伤其他类）、但对真值类计 FN（拒识多 recall 降）；gmF1 为含拒识惩罚的 11 类 macro-F1。

| 门控模型 | 视图 | 数据段 | 接受率 coverage | 接受中准确率 | gmF1 (11 类) | X 预测数 / 真值 support | X recall | X precision |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 产品单候选（二值输入） | clean | test | 99.84% | 99.92% | 99.84% | 126 / 126 | 100% | **100%** |
| 产品单候选（二值输入） | clean | external | 99.68% | 99.67% | 99.30% | 20 / 19 | 100% | **95.0%**（仅 1 个 FP） |
| 产品单候选（灰度输入） | clean | test | 99.87% | 99.89% | 99.81% | 126 / 126 | 100% | 100% |
| 产品单候选（灰度输入） | clean | external | 98.79% | 99.68% | 98.74% | 21 / 19 | 100% | 90.5% |

分层看 `b0_prod_classifier_single_binary`：P 留出的 `tab` 子集（2,574 个）coverage 100%、accepted precision 100%；错误与拒识集中在 `non_tab`（coverage 99.50%、accepted precision 99.75%）。

## 6. 主要混淆与逐单元表现（`clean` / 类均值原型灰度）

- **P 留出（9 个错分的全部非对角项）**：`2→9: 4`、`5→3: 2`、`3→8: 2`、`5→6: 1`（其余所有非对角均为 0；X 的 126 个真值 TP=126、FP=0）。
- **V 外部（28 个错分的主要混淆）**：`2→9: 5`、`3→8: 4`，其余为分散的零星单样本错误（含 `8→X: 1` 等）；完整矩阵见本地 `report.json` 与混淆矩阵 PNG。
- **逐单元 accuracy**（n 为样本数）：
  - P 留出：`black_shout` 99.52% (n=1,255，全部 5 个该单元错分)、`go_go_maniac` 100% (n=2,009)、`night_dancer` 99.43% (n=522，4 个错分)。
  - V 外部：`da_shi_sui_xiong_kou` 99.92% (n=1,289)、`hanabi` 99.00% (n=400)、`haruhikage` 99.55% (n=881)、`nan_hai` 99.58% (n=473)、`stay_with_me` 99.22% (n=898)、`tenshi_ni_fureta_yo` 99.29% (n=990)、`tokyo_flash` 100% (n=1,097)、`yuai` 99.82% (n=558)、`V/piano/cut_your_rings` **93.1% (n=29，仅错 2 个)**。
- 注意：若某单元首轮标签中无 `X`（如 `night_dancer` 等），其 `X recall` 无意义（support=0），不代表漏检 X。

## 7. 结论与对后续实验的直接指导

1. **闭集 `clean` 上 B0 已高度饱和，直接支持 H1/H2 前提**。仅用训练集类均值原型就在 P 留出拿到 **99.73% macro-F1（错 9 张）**，V 外部 **99.13% macro-F1（错 28 张）**。后续 kNN / LR / SVM / MLP / CNN 在 `clean` 闭集上的差距预计只在十几张图量级，**绝不可凭闭集 0.1%–0.3% 差距选模型或挑超参**。
2. **train OOF（99.05%）低于 test（99.73%）不是反向过拟合**。train 的 21 个单元包含更多非 TAB 与单簧管/钢琴扫描件等复杂来源（non_tab OOF accuracy 97.42%），而 test 三个单元全是贝斯、字形干净（test tab 100%）。跨数据段要看分层指标。
3. **输入画布与拒认门控显著影响 X 误报**。产品固定模板在灰度画布无门控 argmax 下出现 `8→X` 混淆（P 留出 10 个、V 外部 4 个），把 X precision 拉低到 92.6% / 79.2%；换到二值画布后 `8→X` 消失；加产品双闸与 X 门控后单候选模拟 P 留出 X recall/precision 达 **100%/100%**，V 外部 **100%/95.0%**（仅 1 个 FP）。对 `X` 而言门控与输入口径比盲目加大模型更关键。
4. **目视错分图发现标签噪声与信息退化混杂**。核对全部错分样本拼图（本地 `all_errors_*.png`）可见：部分 `3` 左半笔画闭合成圈（像素上极似 `8`）、部分 `5` 顶横变淡（形似 `3`）属于采集/笔画退化的单字级信息丢失；同时 `V/bass/stay_with_me` 有 1 个标签为 `3` 但图像为完整椭圆 `0` 的疑似错标。后续模型若接近 100%，先查标签噪声与泄漏，别先归功于模型。
5. **真正有 headroom 的方向在退化与拒认，不在 clean 闭集**。clean 只含洗净正类，掩盖了模板对非数字候选的 false accept（如 `B` 被误收为 `8`）。后续对比重点应放在：① 单字级退化（模糊/低清/JPEG/笔画粗细）下 B0 与模型的降幅差；② 清洗分型后的 `other` 负样本误收率。

## 8. 未验证项与限制

- **未做 C++ 逐样本对拍**：模板解码、二值归一化、`classify` 特判与 `mute_gate` 均按 C++ 源码逐行镜像成 Python/numpy，但尚未编译临时 C++ 程序调用产品 `GlyphClassifier` 对全部样本做分数对拍；用于 C++ 回流 golden 前须补做。
- **标签为首轮人工口径**：报告未改动任何标签；疑似错标仅作观察记录，正式使用需知悉单人首轮标签限制。
- **无 `other`/负样本与退化统计**：本次只算 C0 下 11 类正类闭集与门控表现。
