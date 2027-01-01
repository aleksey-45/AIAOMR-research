# AGENTS.md

AIAOMR 的独立研究 / 离线训练仓库，与产品仓 `AIAOMR` 同级（本机默认 `../AIAOMR`，远端 <https://github.com/aleksey-45/AIAOMR>）。本仓用 Python（dev-only）做数据盘点、truth 对齐与人工复核、特征与模型实验、校准/拒认、评测和论文；产品运行链是纯 C++20（`recognition → purify → skeleton → measure → assemble → writers`），不依赖 Python、sklearn 或运行时外部模型文件。

**本文件只留红线、当前状态与门禁；执行计划以 [docs/plan/current.md](docs/plan/current.md) 为准。** 动手前另读 [README.md](README.md)、[training_spec.md](docs/spec/training_spec.md)、[product-research.md](docs/contracts/product-research.md)、[tools/training/README.md](tools/training/README.md) 与 [labels/README.md](tools/training/printed_digits/labels/README.md)；改动产品侧导出或 C++ 推理前先读产品仓 `AGENTS.md`（`../AIAOMR/AGENTS.md`）及其 `docs/architecture/` 规范。

## 1. 双仓边界（强制）

- **本仓负责**：训练规范与契约（`docs/spec/`、`docs/contracts/`）、研究计划 / 文献笔记（`docs/research/`）、训练/导出后处理/标签对齐/评测脚本（`tools/training/`）、文献清单（[literature/README.md](literature/README.md)）、实验产物与论文材料。
- **产品仓负责**：C++ 六层运行链与测试、`assessment/`（原图、`expected/`、`truth/`）、`--dump` 与显式 glyph 导出、产品侧基准与案例证据、最终选中模型的 C++ 推理与嵌入权重（`<model>_weights.inc`）、阈值 calibration registry 与 health 门禁。
- **产品仓当前唯一已授权改动（含义 A）**：owner 已授权子代理在产品仓做 `common/glyph_match` 单字识别器统一纯重构（识别数值与行为零变化、旧双闸与 5/6、6/8 特判保留、`mute_gate` 留在 `measure`），**其余未经授权的产品改动一律禁止**；保护产品仓其它会话的未提交改动，**禁止并发构建**，不自动 commit。
- **本仓不重写候选/几何**：不在 Python 里重实现 TAB 弦带/数字块分割、连通域候选生成、skeleton 印刷号链或 staff 候选检测。候选必须来自产品层内同一条代码路径的显式导出。
- **共享单一事实源**：归一化/画布、类别顺序、dump schema、模型 manifest 版本、特征/推理 parity。训练侧 Python 特征只是产品 C++ 的镜像，必须用固定 mask → 期望画布/输出的 golden 测试锁住，不能各写一套。
- **产品侧最小侵入**：产品仓里只允许与导出契约、最终模型 C++ 推理/嵌入直接相关的改动，单独成 commit，不夹带研究实验代码或大 JSON。

## 2. 数据、标签、许可红线（强制）

- **禁止用模型预测当标签**：dump 里的 `evidence.label`、`confidence`、`printed`、`count_digit`、`multi_rest_count`、模板分数都是产品当前输出/判定，最多作 B0 基线对照或隔离调试字段，**绝不能作为训练标签或默认特征**。标签只能来自人工复核与 `expected/`/`truth/` 的空间对齐（只读）。
- **统一 11 类一起训**：`class_order = ["0","1","2","3","4","5","6","7","8","9","X"]`，`X` 下标 10（与产品 `kMuteLabel=10` 对齐）。`X` 是真实正类，**绝不进 `other`**；`source`/`source_group` 不作模型输入特征。
- **标签规则（owner 已拍板，不得再改）**：
  - `repeat_ending` 中 `4x` 的 `x` 按视觉叉形字形归 `X`（分类器不看上下文，音乐闷音语义由产品上下文门负责）。
  - 完整字母 `o`/`O` 进 `excluded_nondigit`（`reason=letter_o_in_text`），不当 `0` 也不留 `other` 作负样本。
  - 拍号排除走独立 `timesig_digits` 路径：既不标 `0–9/X` 也不标 `other`，单列 `excluded_timesig`。
  - `digit_fragment`（数字残片）不进 11 类正类/主指标，也不进 `other` 负样本；不再设 `uncertain` 分区。
  - `other` 不作第 12 类、**不得整池当负样本**（仍含 O 形/符号杂项）；hard-negative 只用训练折 false accepts。
  - 逻辑 `printed`（`expected/measure.json` 的整数小节号）**不是实际 glyph**，绝不能当样本。
  - 单人标注 + owner 规则修订口径，**非独立双标注二审**；用于论文/benchmark 时如实披露，不声称 inter-annotator agreement。
- **划分与防泄漏**：按 unit 切分（绝不按 `source_group` 或随机按字形切分；同一 unit 的所有来源进同一 split）；标准化、校准、超参、阈值、类别权重只在训练折/内层 CV fit；test 只在选择完成后跑一次，看过 test 后的改动标 `exploratory`。
- **导出物不携带 truth**：产品 → 研究的导出默认关闭、显式开启、只读，只写受控目录；truth、split、标签、hard-negative 规则都在研究仓离线产生。
- **内部语料与原图默认不入库、不公开；printed-digits 已获 owner 例外**：`truth`、V 帧、未裁剪整页原件、内部模型权重不进 git；printed-digits 单字 mask 与 page context 已按 CC BY-SA 3.0 发布在 GitHub Release `dataset-2026-12-31`，该 Release 与本地 `build/tmp/training/printed_digits/release/printed-digits/` **原样冻结不改**。
- **产物目录与入库纪律**：训练特征、CV 预测、日志、图、中间模型只写 `build/tmp/training/<task>/`（已忽略）；内部权重放 `models/internal/`；人工复核标签可放 `tools/training/<task>/labels/` 入库，**不放裁片图片**。提交前看 `git status --short`，不无脑 `git add -A`。
- **不改历史证据**：不改产品 `archive/`、原图、`expected/`、`truth/`、产品判定；历史报告/已归档正文不改写，新结论另起带日期的报告并写清基线。
- **权重可发布性单独确认**：内部受限语料训练的权重默认不可公开；代码许可 Apache-2.0（[LICENSE](LICENSE)），第三方系统遵守各自许可。

## 3. 已核实的口径陷阱（必读）

- **候选与坐标系**：`--dump-training-glyphs <dir>` 只读导出进入分类管线的单字候选（TAB `cells/`+`glyphs/`+`gray/`+`contexts/`，non-TAB `nontab_items/`+`nontab_masks/`+`gray/`+`contexts/`，`schema_version=3`），不含 truth/标签/预测值。`measure/staff.json` 的 `box` 是 `[x, y, w, h]`，其余多为 `[x, y, x1, y1]`；`coord_space` 必须显式区分（`tab_input` / `skeleton_virtual_page`）。`page` 与 `skeleton.json` 同为 0 起，`system` 为 1 起。
- **当前产品归一化是 16×24**（二值 mask → area-average letterbox → 5-tap blur → L2）；`gray_quant_l2_v1` 是研究侧灰度输入（墨亮纸暗 16×24 uint8，按行 L2）。其它画布/HOG 只作实验对照，冻结时写死 `feature_version`。
- **truth 陷阱**：`expected/measure.json` 丢失 `dead`/`Muted`（X 写成普通 fret），`truth/<id>.gp` 是无音符 stub；X 真值必须直接读 `truth/<id>.json` 的 `dead` 或 GPIF `<Property name="Muted">`；6 个单元 expected 格数 ≠ 现提取 cell 数，truth 网格审计完成前禁止自动预填 truth 标签，禁止改 `expected/` 迎合当前产品。
- **获取链 C0–C4**：产品 `transform.py` 的 `scale_070`/`rotate_p2deg` 改像素坐标（`geometry_preserving=False`），不能直接映射 truth bbox；研究 C1–C4 必须保持坐标映射可验证、固定 seed 派生，参数冻结进 `PREREG`。
- **模型名册不同别混**：printed digits 经典 9 行（含 B0 与 DT）+ CNN 单列；staff 8 行（无 DT、CNN 默认不做）。同候选、同特征表、同划分、同调参预算、3 seeds；不因结果差删模型。
- **速度与文献口径**：candidate-level Pareto 只在同一 runtime 内比延迟；系统级耗时同硬件实测 `page → .gp` 端到端；Cecilia 的 `27.73` 是 token 长度比不是速度；kletka “约快 76×” 是外部单次粗对照。

## 4. 当前真实状态（2027-01-01 核实）

- **执行入口**：[docs/plan/current.md](docs/plan/current.md)（唯一当前执行计划；决策变更直接改这一份，历史看 Git）；[docs/plan/README.md](docs/plan/README.md) 说明目录约定。
- **总路线**：printed digits 为端到端样板，统一 11 类一起算一起训练；Track A（内层 CV harness → 内层 pilot → 冻结配置的内层 CV 批任务 → 冻结后 holdout 终验 → C++ 只移植事前声明白名单 `LR`/`Linear SVM`/`MLP(≤64)`）先行，Track B（经典 9 行 + CNN、C0–C4 坐标保持、校准拒认与 hard negatives）后挂补论文；staff 复用公共 harness 协议跟进。
- **标签口径**：`other` 只收 truth 覆盖内、实际进入分类器、形状上可分且不匹配真符号的候选；上下文/几何可拒的不塞给 `other`；拍号、休止、符头、括号、符干、真实 X 都不是数字负样本；误检的真数字是 hard positive，绝不能标负。
- **truth 与候选现状**：有 measure/skeleton truth 的单元 16 个（P 14 + V 2）；`V/bass/tenshi_ni_fureta_yo` 在 staff 线只作 stress、在印刷数字线属 V 外部测试单元，两个任务规则不混用。单元枚举必须锚定 `assessment/<P|V>/<inst>/<unit>/manifest.json` 三层目录并排除 `_` 开头目录（递归会误捞子目录 `expected/manifest.json`）。
- **参考数据（仅供溯源）**：P/V 正式单元 36 个（P 27 + V 9），其中 27 个有 TAB 候选；`V/bass/nan_hai`、`V/bass/tokyo_flash` 为 dev-only 无 truth 单元；产品侧导出 schema 当前 3（含 `gray/` 逐字灰度与 `contexts/` 红框上下文）。


- **固定标签文件（历史交给 Git）**：`tools/training/printed_digits/labels/current.jsonl` 与 `labels/exclusions.jsonl` 是唯一日常工作标签。当前 `current.jsonl` **35,001** 条标签（正类 **28,976**，其中 `X` **616**；`other` **5,927**；`digit_fragment` **98**），sha256 `9536c60f73558a550faaa6ef379a30982ccfeab4ecc2399503f03d1371d64bc4`；`exclusions.jsonl` **597** 条（`letter_o_in_text` 20、`pending1_not_near_measure` 576、`manual_nondigit_exclusion` 1），sha256 `face4afab57471183a3179b1a2dfbbd7d76745e6ca39bd7515cc5a47d6f7b207`。35,001 + 597 = 35,598 全覆盖候选池，拍号排除 0，`deferred`/未标注 0。逐类：0=2,155 1=4,825 2=2,667 3=3,483 4=2,203 5=4,600 6=2,617 7=2,639 8=1,998 9=1,173 X=616。标签行**不再写逐行 `manifest_sha256`**（数据版本短标识取标签内容 sha256 前 12 位）。
- **历史标签快照与已发布 Release 一律冻结保留**：`first_pass_*.jsonl`、`reviewed_20261231*`、`reviewed_20270101*`、`reviewed_20270101_v2*`、`excluded_nondigit_*.jsonl` 原样不动；GitHub Release `dataset-2026-12-31` 与本地 `build/tmp/training/printed_digits/release/printed-digits/` 不改（`SHA256SUMS` 32/32 校验一致）。
- **本地灰度视图**：`sync_review_dataset.py` 默认原地更新 `labels/current.jsonl` 与 `labels/exclusions.jsonl`（先把上一版备份到 `build/tmp/training/printed_digits/recovery/before_sync_<时间戳>/`），只重建 `clean/` 与 `dedup/`（不复制 `original/`、不建 `raw` 联接、不生成 `SHA256SUMS`）；当前本地视图 `build/tmp/training/printed_digits/release_reviewed/current/printed-digits/`（数据版本 `9536c60f7355`；`clean` train 17,982 / test 3,786 / external 6,615，`dedup` 17,419 / 3,771 / 6,615；`test` IDX 与已发布 Release 逐字节一致）。`--archive-tag <tag>` 仅在 owner 要求归档时另存日期快照。
- **审阅服务**：跑在 <http://127.0.0.1:8765>（不要无故停/重启）。改标后在审阅台保存，再跑 `sync_review_dataset` 更新 current。
- **研究仓与产品仓**：本仓 `origin = git@github.com:aleksey-45/AIAOMR-research.git`；产品仓 `origin` 已同步、`hust` 镜像落后。
- **环境**：本仓独立 `.venv`（Python 3.10.11）已装 `numpy 2.2.6`、`scipy 1.15.3`、`scikit-learn 1.7.2`、`pillow 12.3.0`、`pytest 9.2.0`、`ruff 0.17.8`（未装 torch）；`requirements*.txt` 只写 ASCII，轻量包用清华源；不要往产品 `.venv` 装研究依赖。`pip` 避坑：直连 PyPI wheel CDN 可能卡死。
- **已核实但当前不阻塞**：36 个正式 P/V 单元（P 27 + V 9）候选提取、审阅、清洗、发布均已完成；truth 网格审计、`PREREG-deploy.md`、训练 harness 与模型是下一步（见 [docs/plan/current.md](docs/plan/current.md)）。
- **测试数**：本仓 `.venv` 下 `pytest -q` 当前 **62 passed**、`ruff check tools tests` All checks passed。

## 5. 验证门禁与测试纪律

### 5.1 本仓日常门禁（研究仓根目录）

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
.\.venv\Scripts\python.exe -X utf8 -m ruff check tools tests
.\.venv\Scripts\python.exe -X utf8 -m tools.check_docs
git diff --check
```

- 活文档只有 [AGENTS.md](AGENTS.md)、[docs/plan/current.md](docs/plan/current.md)、[README.md](README.md)、[tools/training/printed_digits/README.md](tools/training/printed_digits/README.md)、[labels/README.md](tools/training/printed_digits/labels/README.md) 与 [docs/plan/README.md](docs/plan/README.md)；`tools.check_docs` 默认就检查这组文件（代码围栏配平且带语言标签、相对链接指向存在文件、忽略方括号占位）。
- 历史归档文档（如 [printed_digits_plan.md](docs/research/printed_digits_plan.md)、[printed_digits_outline.md](docs/research/printed_digits_outline.md)）里的 `[TBD]` 类方括号占位是刻意保留，**不要为过检查删占位或预填数字**。
- 测试只守护真实行为与不变量；**边界 fail loud**，读取外部 JSON/路径/坐标/哈希要显式校验并抛带文件/字段/ID 的异常，严禁 `try/except: continue` 静默跳过坏样本。
- 常跑命令：`extract --workers 4`（全量提取）、`extract --from-existing`（同 provenance 重建 manifest）、`sync_review_dataset`（更新 current 与本地灰度视图）。

### 5.2 产品仓门禁（仅在 `../AIAOMR` 改了 C++ / 导出 / 权重时跑，且先读产品 `AGENTS.md`）

```powershell
cmake --preset dev-ninja
cmake --build --preset dev-cli
ctest --test-dir build/ninja -L health --output-on-failure
ctest --test-dir build/ninja --output-on-failure
.\.venv\Scripts\python.exe tools\check_layers.py --strict-submodules
.\.venv\Scripts\python.exe tools\check_px_thresholds.py --strict
.\.venv\Scripts\python.exe tools\check_calibration_registry.py --strict-evidence
.\.venv\Scripts\python.exe tools\assessment\check_units.py --strict
```

- 不并发构建；新 `.cpp`/独立 `.hpp` 需在产品 `tools/file_size_tiers.py` 登记档位；`check_layers --strict-submodules` 守护跨层 include；`health_format` 需 PATH 有 clang-format。

## 6. 报告、提交与协作纪律

- **小步闭环**：一次只做一件可验证的事；新想法记 backlog，不顺手改无关文件、不扩范围。
- **Conventional Commits**：`feat(training): ...`、`fix(extract): ...`、`test: ...`、`docs(research): ...`、`chore: ...`，一次一事；产品仓改动独立 commit。提交前跑对应门禁并审查 `git diff`。
- **实验可追溯**：正式实验保存配置、seed、库版本、数据版本短哈希（labels sha256 前 12 位）+ 特征版本、split/truth 哈希、产品 commit 与 exe sha256、预测明细与指标；报告写真实跑过的命令与结果，明确列出**未验证项**、数据限制与失败实验。
- **AI 与人的分工**：AI 负责实现、运行、整理表格/图与一页审计摘要；人负责标签协议 sign-off、抽样复核、最终主端点与 claim 判断、权重是否可公开的许可决定。AI 不替人签核未复核的标签。
- **文档同步**：改了目录结构、任务状态、命令、契约字段或模型口径，同步 [README.md](README.md)、对应任务 README 与 [docs/plan/current.md](docs/plan/current.md)；写真实更新日期，不重复维护历史编年计数。
