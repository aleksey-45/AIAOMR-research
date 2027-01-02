# AIAOMR Research / Training

AIAOMR 的研究与离线训练仓库，与产品仓 [AIAOMR](https://github.com/aleksey-45/AIAOMR) 配套。
这里保存训练规范、数据集构建与清洗工具、人工标签、评测方案、研究计划和文献笔记；产品运行链与最终推理在 C++ 产品仓。

## 数据集：Printed Digits (2026-12-31)

印刷数字数据集包含吉他 TAB 品数（`0–9`）、闷音/幽灵音 `X`、印刷小节号与相关计数。
数据、标签和发布说明在 [GitHub Release `dataset-2026-12-31`](https://github.com/aleksey-45/AIAOMR-research/releases/tag/dataset-2026-12-31)：

| 资源 | 内容 |
|---|---|
| `printed-digits-original.zip` | 完整首轮快照：**35,598** 个候选；原生分辨率 mask、context 裁片、`manifest.jsonl`、**35,011** 条首轮标签、587 条排除 |
| `printed-digits-clean.zip` | 11 类（`0–9` + `X`）自然分布训练视图，MNIST 风格 gzip IDX：**28,384** 张；`train` 17,983、`test` 3,786、`external` 6,615 |
| `printed-digits-dedup.zip` | 逐像素去重视图：每张唯一归一化 16×24 图像一行；`train` 17,420、`test` 3,771、`external` 6,615；共 **27,806** 张，无精确重复图跨 set |
| `printed-digits.zip` | `original/` + `clean/` + `dedup/` 合并包 |

- **许可**：数据与标签按 [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) 提供，与 MNIST 的协议相同；代码为 Apache-2.0。
- **状态**：标签为首轮人工结果，**尚未二审**；2026-12-31 修正了 6 条由逐像素重复冲突暴露的 train 标签，并改为从逐字灰度导出（`gray/`）生成 `clean`/`dedup`。灰度保留了页面噪声与抗锯齿，精确重复大幅减少：`clean` 中 P 留出与训练 P 仅 8 行 / 7 张精确重合，`dedup` 为每张唯一归一化图一行；两者都不是最终 benchmark。
- **来源**：产品 commit `caf03306`（逐字灰度导出 schema v3）、manifest sha256 `ad8e05e0…`、labels sha256 `1f265f09…`、exe sha256 `1a3091fd…`；不包含产品 dump、truth、V 帧或整页 assessment 原件。2026-12-31 版 `clean`/`dedup` 由 `gray/` 逐字灰度图归一化得到，`original/raw/` 保留二值 mask、gray 与 context。
- **包内文档**：`original/README.md`、`clean/README.md`、`dedup/README.md`、`LICENSE` 与 `SHA256SUMS`；当前标签与训练口径见 [任务 README](tools/training/printed_digits/README.md)。
- **标签修订快照（2026-12-31，不改 Release 包）**：owner 规则定为 `4x` 的 `x` 按字形归 `X`，`other` 中 9 个确认的完整字母 `o` 移入排除（不当 `0` 也不当负样本）。Release `dataset-2026-12-31` 与 `clean`/`dedup` 保持原字节不变（`original` 的 `other` 含少量字母 o 等杂项、不可整池当负样本）；修订标签与排除清单见 [标签说明](tools/training/printed_digits/labels/README.md)。

## 仓库内容

```text
docs/
  spec/training_spec.md          # 离线训练共同规范
  contracts/product-research.md  # 产品 ↔ 研究最小契约
  plan/                          # 当前执行计划（按日期命名）
  research/                      # 研究报告、审计与历史研究笔记（索引见 README）
tools/training/printed_digits/   # 数据提取、标签审阅、发布工具与现行标签
experiments/printed_digits/    # 模型与训练实验基建（神经网络代码放这里，不放 tools/）
tests/                           # pytest 行为测试
literature/                      # 论文清单（PDF 本地忽略）
data/                            # 数据说明（内部语料与缓存不入库）
```

关键入口：

- [AGENTS.md](AGENTS.md) — 协作者与 Agent 的操作规范、已核实陷阱
- [printed_digits 任务 README](tools/training/printed_digits/README.md) — 数据管线、审阅工具、发布脚本
- [首轮标签说明](tools/training/printed_digits/labels/README.md) — 类别口径与标签字段
- [数据集审计](docs/research/printed_digits_dataset_audit.md) — 源数据盘点、候选修复与清洗依据
- [当前执行计划](docs/plan/20270102_printed_digits_recognizer_plan.md) — Track A 识别层路线、模型结构与对比指标
- [B0 单字基线统计报告](docs/research/printed_digits_b0_report_20270101.md) — 产品固定软模板与训练集类均值原型的实测 B0 指标与口径说明
- [产品契约](docs/contracts/product-research.md) — 导出 schema、候选来源与训练/部署边界

## 快速开始

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
.\.venv\Scripts\python.exe -X utf8 -m ruff check tools tests
```

发布包重建（需要 `numpy`，已包含在 `requirements-train.txt`；数据集与原始导出在本地 `build/tmp/training/printed_digits/`，不在 git 中）：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements-train.txt
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.export_release
```

## 与产品仓的边界

- **产品 → 研究**：产品 `--dump-training-glyphs` 显式、只读导出单字候选（mask、bbox、坐标系、来源与 provenance）；导出不含 truth、标签或产品预测值。
- **研究 → 产品**：最终选中的模型以 C++ 推理/嵌入权重回产品；产品运行时不依赖 Python 或外部模型文件。
- **共享单一事实源**：16×24 归一化画布、类别顺序（`0–9` + `X` 共 11 类）、导出 schema、模型 manifest 与确定性 golden/parity 测试。

候选/几何逻辑只在产品实现；研究仓不重写候选生成。

## 当前状态（2027-01-01）

- 当前标签固定文件：[labels/current.jsonl](tools/training/printed_digits/labels/current.jsonl)（**35,001** 条标签：正类 **28,976** 含 `X` **616**、`other` **5,927**、`digit_fragment` **98**）与 [labels/exclusions.jsonl](tools/training/printed_digits/labels/exclusions.jsonl)（**597** 条非数字排除）；合计 35,598 全覆盖候选池，拍号排除 0。规则与同步命令见 [labels/README.md](tools/training/printed_digits/labels/README.md)。
- 当前执行计划：[docs/plan/20270102_printed_digits_recognizer_plan.md](docs/plan/20270102_printed_digits_recognizer_plan.md)（Track A 识别层先行，按日期命名计划；研究报告归档在 [docs/research/README.md](docs/research/README.md)）。
- 对应本地灰度视图：`build/tmp/training/printed_digits/release_reviewed/current/printed-digits/`（`clean/` 与 `dedup/`，数据版本 `9536c60f7355`，不入 git）。
- 已发布 GitHub Release `dataset-2026-12-31` 与本地 `build/tmp/training/printed_digits/release/printed-digits/` **原样不改**（`SHA256SUMS` 32/32 校验一致）；历史日期标签快照保留作里程碑。
- 标签为单人标注 + owner 规则修订口径（非独立双标注二审）；用于论文/benchmark 时如实披露。
- 尚未完成：truth 网格审计与 X 真值对齐、`PREREG-deploy.md`、训练 harness 与模型。

## 许可

- **代码**：Apache-2.0，见 [LICENSE](LICENSE)。
- **Printed Digits 数据与标签**：CC BY-SA 3.0（与 MNIST 相同），见包内 `LICENSE`；原始乐谱版权归各自权利人。
- **其他内部语料 / truth / V 帧 / 整页原件 / 内部模型权重**：不随本仓公开；`printed-digits` 的公开范围仅限包内单字 mask、page context、标签与清单。
- **公开/合成数据**：TMNIST、Chars74K EnglishFnt、OFL 字体渲染等遵循各自许可；字体二进制不入库。
- **文献 PDF**：本地阅读用，不入库。

## 参考

- 产品仓：<https://github.com/aleksey-45/AIAOMR>
- 训练规范：[training_spec.md](docs/spec/training_spec.md)
- 执行计划与规范：[当前计划](docs/plan/20270102_printed_digits_recognizer_plan.md)、[超参规范](docs/spec/printed_digits_hyperparams.md)
