# AIAOMR Research / Training

与产品仓 [`AIAOMR`](https://github.com/aleksey-45/AIAOMR) 同级的独立研究/训练仓库，2026-12-29 建立并从产品仓迁入研究与训练材料。

- Agent / 协作者操作规范与已核实陷阱汇总：[AGENTS.md](AGENTS.md)（**先读**）

## 定位

- **只做研究与训练**：训练规范、研究计划/论文 outline、文献、训练候选提取/标签/训练/导出/评测脚本、公开或合成数据说明、论文材料。
- **产品仓保留**：C++ 六层运行链、评估语料/基准证据（`docs/research/omr_benchmark`、`omr_case_studies`、`figures/blsme` 等）、产品报告与文档、最终选中的 C++ 推理/嵌入权重、**显式候选/证据导出**（TAB 与宽版非 TAB 训练候选导出均已实现）。
- **本仓不复制产品候选/几何逻辑**：训练候选通过产品导出的单字 mask/bbox 获得，避免 Python 重实现导致训练/部署漂移。

## 目录

```text
AIAOMR-research/
├─ docs/
│  ├─ spec/training_spec.md          # 所有离线训练任务共同规范
│  ├─ contracts/product-research.md  # 产品 ↔ 研究最小契约
│  └─ research/                      # 研究计划/outline/文献笔记
│     ├─ staff_omr_plan.md / staff_omr_outline.md
│     ├─ printed_digits_plan.md / printed_digits_outline.md
│     └─ llm_omr/（文献笔记目录，见 README.md）
├─ tools/training/                   # dev-only Python 训练/数据工具
│  └─ printed_digits/                # 0–9+X 统一任务（extract.py + README.md）
├─ tests/                            # pytest 行为测试
├─ literature/                       # 论文清单；PDF 本地忽略
├─ data/                             # 数据说明；内部语料与公开集缓存不入库
├─ pyproject.toml / requirements*.txt # 测试/风格配置与分阶段依赖
├─ build/                            # 候选数据集与实验生成物（忽略）
├─ LICENSE                           # Apache-2.0（代码）
├─ AGENTS.md                         # 给 AI/协作者的操作手册
└─ README.md
```

## 与产品仓的边界

接口很小，详见 [product-research.md](docs/contracts/product-research.md)：

1. **产品 → 研究**：显式单字候选只读导出（产品 `--dump-training-glyphs`，含候选 mask、bbox、坐标系与版本；**不带 truth、标签或产品预测标签**）；研究仓离线对齐 truth 与人工二审标签。
2. **研究 → 产品**：最终选中的模型 manifest + 嵌入权重 + C++ 推理接口 + 特征/校准版本；产品不依赖 Python/sklearn。
3. **共享**：归一化/画布、类别顺序（印刷数字统一 `0–9 + X` 11 类）、导出 schema、模型格式、确定性；用 golden/parity 测试锁定。

训练代码、标签、split、负样本规则、实验、论文不进入产品契约。

## 数据与许可

- **代码**：Apache-2.0，见 [LICENSE](LICENSE)。
- **内部语料**（产品仓 `assessment/P` `internal-only`、`assessment/V` 仅本地、truth/原图）**不随本仓或产品仓公开**；放 `data/internal/`（已忽略）或本机私有目录，由用户自行提供合规数据。
- **公开/合成数据**：TMNIST、Chars74K EnglishFnt、OFL 字体渲染等，使用各自许可；记录来源/哈希，缓存放 `data/public/`（已忽略），不提交字体二进制。
- **模型权重**：用内部受限数据训练的权重是否可发布需单独确认；公开版本优先只用公开/合成数据训练，内部权重放 `models/internal/`（忽略）。
- 文献 PDF（`literature/papers/*.pdf`）本地阅读用，不入库。

## 当前状态（2026-12-30 实测）

- **统一口径已定**：印刷数字首任务为 **`0–9 + X` 共 11 类一起训练、一起算指标**（X 索引 10，正类不进 `other`；拍号排除）。
- **最新清洗状态（2026-12-31 00:06）**：最终候选 **35,598**；首轮标签 **35,010**（正类 28,976 + `other` 5,937 + **数字残片 `digit_fragment` 97**）；非数字剔除 **587**、拍号排除 **1**。原 `uncertain` 已更名为 `digit_fragment`，不再设 uncertain；所有候选均已有确定归类。manifest sha256 `b486a16c…`；当前快照 [labels/first_pass_20261230_v2.jsonl](tools/training/printed_digits/labels/first_pass_20261230_v2.jsonl)（35,010 条）；状态以 `review/state/summary.md` 为准。
- **发布包（2026-12-31，MNIST 式，待上传）**：`original/`（全量首轮池 35,598：原生 mask/context、manifest、首轮标签与排除清单）与 `clean/`（11 类正类 28,383：train 17,982、test 3,786、external 6,615）已生成；本地 `build/tmp/training/printed_digits/release/printed-digits/`，压缩包在 `release/dist/`（`printed-digits-original.zip`、`printed-digits-clean.zip`、`printed-digits.zip`）。数据与标签采用与 MNIST 相同的 **CC BY-SA 3.0**；不包含产品 dump、truth、V 帧或整页原件；脚本 [export_release.py](tools/training/printed_digits/export_release.py)。
- **产品与导出已落地**：产品仓修复了 X 候选尺寸包络过窄与滑音误删（`d0a1d169`），实现统一只读开关 `--dump-training-glyphs` 同时导出 TAB 与 non-TAB 宽版五细源候选（`94217ca0` + `dcf1db72`），并为两类导出增加**上下文裁剪** `contexts/*.png` + `context_bbox`（`3ba5c00a`，`schema_version=2`；不含 truth/预测标签、不进分类器；产品导出测试与 health 7/7 通过）。
- **宽版全来源候选提取已完成**：本仓 `.venv`（当前阶段轻量依赖）就绪，`pytest` **34 passed**（extract 23 + review 11）、`ruff` 通过；[extract.py](tools/training/printed_digits/extract.py) 对全部 **36 个正式 P/V 单元（P 27 + V 9；本轮新增 `V/bass/nan_hai`、`V/bass/tokyo_flash`）**完成**无 truth 依赖的全量候选提取**（36/36 exit 0），共 **59,578 个未标注候选**（`source_group=tab` **20,803** + `non_tab` **38,775**，全部带 context），`manifest.jsonl` sha256 `e1e4c9c5f8c205f48ca089e128c1bac037360c78b019517983cdd3987f125086`（base 34 单元产品 `3ba5c00a` + 新增 2 单元产品 `42209918`，两者 exe sha256 相同 `0ff67f3c...`；旧 34 单元候选 ID 与 mask 哈希不变；新增单元用 [merge_units.py](tools/training/printed_digits/merge_units.py) 合并），产物在 `build/tmp/training/printed_digits/`（不入库）。
- **印刷号候选修复 v2（2026-12-30 22:xx，提取阶段；最终清洗见上）**：产品 `a19bbe7e`+`7f1b57a5` 修复候选截断恢复、大号粘连两位号候选拆分，并停止导出五线内采样（`tuplet` 内腔带）；全量 36 单元重提取 `printed_digits_ab_full_v2`（manifest `a3b57352…`）**35,687 个候选**（原 59,578）：`tab` 20,790、`printed_measure` 11,780、`repeat_ending` 1,625、`tuplet` 1,271（仅谱线上方）、`multi_rest_count` 214、`tempo` 7；拍号排除 162→**1**；36 单元 `skeleton.json`/`measure.json`/`purify/systems.json` 与 HEAD 逐字节一致（读数零变化）；u 组 18 条恢复/并回、105 条不变、1 条缺失。**2026-12-30 22:xx 已完成 v1→v2 live 迁移**：`build/tmp/training/printed_digits/` 现为 v2（35,687 候选，v1 归档 `printed_digits_v1/`）；审阅工作区重建并重启（<http://127.0.0.1:8765/>），标签继承 **34,721**（正类 28,755 + other 5,845 + uncertain 121；同 ID 34,670 + 恢复/近邻/跨源 55、合并去重 4），继承 `excluded_nondigit` 587（字母 o 11 + pending1 576；原 23,760 五线内 tuplet 随候选消失）、`excluded_timesig` 1，待复核 **378**（旧未审 212 + 拆分/新增 166；77 个旧宽 `other` 父候选 → 154 子候选留审，不继承 other）；丢失旧标签 53（正类 40=39 数字+1 X、other 11、uncertain 2；其中 45 条为 v1 旧提取与 HEAD 基线漂移、8 条为 tuplet 碎片且无正类）。明细 `build/tmp/training/printed_digits/recovery/v2_migration_report.json`；报告 `build/tmp/training/printed_digits/recovery/printed_candidate_fix_report.md`。
- **人工清洗工作区（当前）**：[review.py](tools/training/printed_digits/review.py) 把 35,598 个候选物化为 `build/tmp/training/printed_digits/review/`（预览 + contexts）；`serve` 的矩阵页按初始标签建议分组、每批 336 个（28 列 × 12 行），点异常项改标、“通过本批”后才写入标签，`/classic` 保留逐张页；快捷键 `0–9` / `X` / `o`(other) / `f`(数字残片) / `d`(deferred)。当前 35,010 条已标（正类 28,976 + `other` 5,937 + 数字残片 97）、非数字剔除 587、拍号排除 1；所有候选均已有确定归类；`other` 5,937 仍含 O 形/符号，不得整池当负样本。服务用独立后台进程启动（[start_review.cmd](tools/training/printed_digits/start_review.cmd)），停止时页面显示“服务未连接 + 重试”；改标约 60ms，后台/保存走内存快照。标签快照 [labels/first_pass_20261230_v2.jsonl](tools/training/printed_digits/labels/first_pass_20261230_v2.jsonl)；数据构成与历史清洗顺序见 [数据集审计](docs/research/printed_digits_dataset_audit.md)。
- **来源与训练口径已定**：`source_group` 只分 `tab` / `non_tab` 两组（细 `source` 仅作元数据，均不作输入特征），统一模型在 `0–9 + X` 11 类上一起训练，train/holdout 按 unit 切分；相似性与池化用 Domain AUC、自然池化 vs 组平衡加权消融和按 unit cluster bootstrap 检验。
- **当前阶段明确未做**：人工二审与 tracked `labels/`、truth 预标（**前置：6 个 truth 单元格数不一致、覆盖 513/598 X；产品仍丢 `dead`/`Muted`**）、`split.json`/`PREREG.md`、训练 harness 与权重回流。下一步先锁定 unit holdout 名单，并审计 truth 网格后再做对齐与二审。

## 参考

- 产品仓：https://github.com/aleksey-45/AIAOMR
- 训练规范：[training_spec.md](docs/spec/training_spec.md)
- 研究计划：[printed_digits_plan.md](docs/research/printed_digits_plan.md)、[staff_omr_plan.md](docs/research/staff_omr_plan.md)
