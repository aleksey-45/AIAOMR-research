# AIAOMR Research / Training

与产品仓 [`AIAOMR`](https://github.com/aleksey-45/AIAOMR) 同级的独立研究/训练仓库，2026-12-29 建立并从产品仓迁入研究与训练材料。

## 定位

- **只做研究与训练**：训练规范、研究计划/论文 outline、文献、训练/导出/评测脚本、公开或合成数据、可发布权重、论文材料。
- **产品仓保留**：C++ 六层运行链、评估语料/基准证据（`docs/research/omr_benchmark`、`omr_case_studies`、`figures/blsme` 等）、产品报告与文档、最终选中的 C++ 推理/嵌入权重、**显式 glyph/evidence 导出契约**（待实现）。
- **本仓不复制产品候选/几何逻辑**：训练数据通过产品导出的 dump/glyph 证据获得，避免 Python 重实现导致训练/部署漂移。

## 目录

```text
AIAOMR-research/
├─ docs/
│  ├─ spec/training_spec.md          # 所有离线训练任务共同规范
│  ├─ contracts/product-research.md  # 产品 ↔ 研究最小契约
│  └─ research/                      # 研究计划/outline/文献笔记
│     ├─ staff_omr_plan.md / staff_omr_outline.md
│     ├─ printed_digits_plan.md / printed_digits_outline.md
│     └─ llm_omr/
├─ tools/training/                   # dev-only Python 训练/导出/评测
│  └─ printed_digits/
├─ literature/                       # 论文清单；PDF 本地忽略
├─ data/                             # 数据说明；内部语料不入库
├─ build/                            # 生成物（忽略）
├─ LICENSE                           # Apache-2.0（代码）
└─ README.md
```

## 与产品仓的边界

**接口很小**，详见 [docs/contracts/product-research.md](docs/contracts/product-research.md)：

1. **产品 → 研究**：显式 dump/glyph evidence（候选 id、来源、bbox、mask/crop、schema 版本、产品 commit/exe）；不导出 truth/标签。
2. **研究 → 产品**：最终选中的模型 manifest + 嵌入权重 + C++ 推理接口 + 特征/校准版本；产品不依赖 Python/sklearn。
3. **共享**：归一化/画布、类别顺序、dump schema、模型格式、确定性；用 golden/parity 测试锁定。

训练代码、标签、split、负样本、实验、论文不进入产品契约。

## 数据与许可

- **代码**：Apache-2.0，见 [LICENSE](LICENSE)。
- **内部语料**（产品仓 `assessment/P` `internal-only`、`assessment/V` 仅本地、truth/原图）**不随本仓或产品仓公开**；放 `data/internal/`（已忽略）或本机私有目录，由用户自行提供合规数据。
- **公开/合成数据**：TMNIST、Chars74K EnglishFnt、OFL 字体渲染等，使用各自许可；记录来源/哈希，不提交字体二进制。
- **模型权重**：用内部受限数据训练的权重是否可发布需单独确认；公开版本优先只用公开/合成数据训练，内部权重放 `models/internal/`（忽略）。
- 文献 PDF（`literature/papers/*.pdf`）本地阅读用，不入库。

## 当前状态（2026-12-29）

- 已迁入：`training_spec.md`、staff/printed digits 计划与 outline、`llm_omr/`、3 篇下载论文到本地 `literature/papers/`。
- 产品仓 `docs/spec/training_spec.md` 变为迁移指针；`docs/research/` 保留产品侧证据（`omr_benchmark`、`omr_case_studies`、`figures` 等）。
- 尚未实现：产品 glyph/evidence 导出、`tools/training/printed_digits/` 导出/训练脚本、训练数据/权重。下一步先定/实现导出契约与 M-1 数据盘点。

## 参考

- 产品仓：https://github.com/aleksey-45/AIAOMR
- 训练规范：[docs/spec/training_spec.md](docs/spec/training_spec.md)
- 研究计划：[docs/research/printed_digits_plan.md](docs/research/printed_digits_plan.md)、[docs/research/staff_omr_plan.md](docs/research/staff_omr_plan.md)
