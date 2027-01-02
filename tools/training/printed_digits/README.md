# Printed Digits 训练任务（0–9 + X 统一 11 类）

## 当前状态（2027-01-02）

- 固定标签文件：[labels/current.jsonl](labels/current.jsonl)（**35,001** 条标签：正类 **28,976** 含 `X` **616**、`other` **5,927**、`digit_fragment` **98**）与 [labels/exclusions.jsonl](labels/exclusions.jsonl)（**597** 条非数字排除）；合计 35,598 全覆盖候选池，拍号排除 0、`deferred`/未标注 0。
- 对应本地灰度视图：`build/tmp/training/printed_digits/release_reviewed/current/printed-digits/`（数据版本 `9536c60f7355`；`clean` train 17,982 / test 3,786 / external 6,615；`dedup` 17,419 / 3,771 / 6,615）。
- 已发布 GitHub Release `dataset-2026-12-31` 与本地 `release/printed-digits/` 不改（`SHA256SUMS` 32/32 一致）；历史日期快照不在工作树保留副本（看 Git 历史或已发布 Release）。
- 当前执行入口：[docs/plan/20270102_printed_digits_recognizer_plan.md](../../../docs/plan/20270102_printed_digits_recognizer_plan.md)（Track A 识别层先行）；标签规则与同步命令见 [labels/README.md](labels/README.md)。
- 标签为单人标注 + owner 规则修订口径（非独立双标注二审）；truth 全量审计、训练 harness 与 Track B 为后续（不阻塞内层 pilot）。

- 当前执行计划见顶部计划链接；模型与训练实验基建位于 `experiments/printed_digits/common.py`（独立 `experiments/` 目录，不混入本 `tools/` 工具目录）。

- 训练规范：[training_spec.md](../../../docs/spec/training_spec.md)
- 产品契约：[product-research.md](../../../docs/contracts/product-research.md)
- B0 单字基线实测报告：[printed_digits_b0_report_20270101.md](../../../docs/research/printed_digits_b0_report_20270101.md)（复跑脚本 [b0_stats.py](b0_stats.py)）

## 目标与统一类别口径（已定）

- 统一模型标签空间：**`0–9 + X` 共 11 类，一起算一起训练**。`class_order = ['0','1','2','3','4','5','6','7','8','9','X']`，索引 `0..9` 对应数字 `0–9`，索引 `10` 对应闷音 `X`（与产品 `kMuteLabel=10` 对齐）。
- **X 是正类**，进入统一模型训练并计入 11 类总指标（如 macro-F1），同时单独报 `X` 的 per-class recall/precision 作分层观察；**X 绝不进 `other` 负类**。
- **拍号排除**：走独立 `timesig_digits` 路径；拍号**既不标 `0–9/X` 也不标 `other`**（拍号的 `4/3/6` 就是真数字字形，标 `other` 会让模型学拒认真数字），单独记为 **`excluded_timesig`** 排除统计。`extract.py` 每次运行自动生成独立排除文件 `timesig_exclusions.json`（只读产品 `skeleton.json` 的 `kind="time"` 单字框、`time_sig_events` 与 `[clef_key_right, time_right]` 首部拍号区做几何屏蔽，`tab_input` 坐标先按 `tab_box` 换算到页面坐标再比较，不改写 `manifest.jsonl` 本身）。v2 候选修复后提取时命中 **1 个** `printed_measure`，但核对后是 `P/bass/ishizue_no_kakan` 第 117 小节的印刷号“1”（`ts_event_center` 的拍号事件框盖到了拍号上方的小节号带），已纠正为标签 `1`；`ts_event_center` 现要求候选中心同时落在拍号事件所属谱表纵带内。当前最终命中 **0 个**；`tab`、`multi_rest_count`、`repeat_ending`、`tempo`、`tuplet` 均为 0；v1 时期为 162 个，主要是五线内 tuplet，已随候选修复消失。后续如再命中，仍按 `timesig_exclusions.json` 排除。
- **非数字排除 `excluded_nondigit`（owner 2026-12-30）**：v2 当前 **587** 条（字母 o/O 11 + 按“小节线上方附近或 TAB 内”规则剔除的 576 条；v1 时期另有 staff 五线内采样 23,760 条，已随 v2 候选修复消失）。记 `excluded_nondigit`：**不是标签、不进 0–9/X、不进 `other` 负样本、不计未审阅**；明细 `review/state/nondigit_exclusions.json` + tracked [nondigit_exclusions_20261230_v2.jsonl](labels/exclusions.jsonl)；报告 `recovery/nondigit_exclusion_report.md`。`other` 现 **5,937** 条仍含 O 形/符号，不得整池当负样本。
- **数字残片 `digit_fragment`（2026-12-30 晚，owner 指示）**：原 `uncertain` 更名；收被截断、缺笔、只剩一部分的数字字形；**不进 11 类正类、不进主指标，也不进 `other` 负样本**；当前 97 条（tab 14 + printed_measure 76 + repeat_ending 7）。不再设 `uncertain` 分区；人类复核给每个候选确定标签，暂放 `deferred` 可以但最终要定。
- 对比模型族：B0 模板/原型（基线第 1 行，零标签成本）+ LR / Linear SVM / RBF SVM / kNN / Decision Tree / RF / HistGBDT / MLP（名册共 9 行含 B0）；CNN 单列；统一模型均输出上述 11 类（`other`/拒认机制在 PREREG 定）。
- 数据范围：全部正式 P/V 单元的候选都提取（提取不依赖 truth）；训练/评估划分**按 unit 切分**（不按 `source_group` 切分）；当前 `clean/split.json` 已固定 21 训练 P / 3 留出 P / 9 V 外部 / 3 单列，正式训练前再冻结 `PREREG.md`。

## 发布包（2026-12-31，MNIST 式）

- **位置**：`build/tmp/training/printed_digits/release/printed-digits/`；压缩包在 `release/dist/`（`printed-digits-original.zip` 120.1 MB、`printed-digits-clean.zip` 10.5 MB、`printed-digits-dedup.zip` 10.5 MB、`printed-digits.zip` 144.9 MB，均带 `.sha256`）。已发布在 [GitHub Release](https://github.com/aleksey-45/AIAOMR-research/releases/tag/dataset-2026-12-31)。
- **`original/`**：全量首轮候选池 **35,598**；原生分辨率二值 mask + 逐字灰度 `gray` + context、`manifest.jsonl`（schema 3）、`labels.jsonl`（35,011 条首轮标签）、`exclusions.jsonl`（587 条）、`timesig_exclusions.json`；无 split。
- **`clean/`**：11 类正类 **28,384** 张，MNIST 式 IDX：`train` 17,983（21 个 P 单元）、`test` 3,786（3 个 P 留出单元）、`external` 6,615（9 个 V 单元）；由 `gray/` 逐字灰度图归一化（ink 反相为亮、16×24、5-tap blur、uint8）；标签 `0–10`（10 = X）、`class-order.txt`、`examples.csv`（含 `gray_path`/`gray_sha256`）、`split.json`、`preview.png`。
- **`dedup/`**：每张唯一归一化 16×24 灰度图像一行，`train` 17,420、`test` 3,771、`external` 6,615（共 **27,806**）；若有同一图像跨 set，按 `train` → `test` → `external` 的优先级保留最早 set 中最小 `candidate_id`；`test` 只保留 train 中没有的 P 留出字形，任意归一化图像不跨 set。`examples.csv` 增加 `dedup_group_size` 与 `dedup_group_sets`；灰度下 `clean` 的 P 留出与训练 P 仅 8 行 / 7 张精确重合，train 内部重复 563 行，dedup 一并消除（test 丢 15 行、external 0）。
- **协议**：数据与标签按 MNIST 的方式采用 **CC BY-SA 3.0**（见包内 `LICENSE`）；代码 Apache-2.0。图像可公开（owner 2026-12-31 批准单字 mask 与 page context；不含产品 `dump/`、truth、V 帧或整页原件）。
- **重建**：`.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.export_release`（约 3 分钟；会重建 `release/printed-digits/` 与 `dist/`）。
- **注意**：`clean`/`dedup` 的标签仍是首轮、未二审；`other`/`digit_fragment`/排除项不进 `clean`/`dedup`，只在 `original`；`clean` 保留自然分布，灰度归一化后 P 留出与训练 P 仅 8 行 / 7 张精确重复图（V 为 0），披露字段为 `mask_sha256`/`gray_sha256`；`clean` 是数据层灰度输入，不保证等于产品当前二值分类器输入；`dedup/` 用于未见字形评测与训练消融，不替代 `clean/`。

## 来源分组口径（owner 2026-12-30 拍板：`tab` 与 `non_tab` 二分）

- **`source_group` 只分两组**：`tab` 与 `non_tab`。所有来源里的同一个数字/同一个 `X` 共享**同一套 11 类标签**，不按来源拆成子类，也不分开训练两个模型——**一个模型全部样本一起训**。
- **`source` 细源保留但只作元数据**：细 `source` 取值为 `tab`、`multi_rest_count`、`printed_measure`、`tempo`、`repeat_ending`、`tuplet`，只用于追溯、辅助诊断和粗捞碎片溯源；**`source_group` 和 `source` 都不作为模型输入特征**（避免“不是 TAB 就不输出 X”这类捷径）。
- **评估与统计配套**（下一阶段写进 `PREREG.md`）：
  - 主指标为统一 11 类 macro-F1，分层附表报 `tab` 子集与 `non_tab` 子集的 macro-F1 与样本量 `n`（及 `X` 单列 recall/precision）。
  - **Domain AUC**：用同一套冻结特征训练简单域判别器区分 `tab` vs `non_tab`（unit 级交叉验证）。AUC 接近 0.5 说明两组字形高度相似、支持直接池化；AUC 高则说明字体/尺度有系统差异，需关注多数组主导。
  - **自然池化 vs 组平衡加权消融**：同一模型对比“全部样本等权”与“训练折内把 `tab`/`non_tab` 两组总样本权重调平（`sample_weight`）”；权重只在训练折内计算，holdout 保持自然分布。
  - **置信区间按 unit 聚类重采样（cluster bootstrap）**，不按单字重采样（同一单元字体/扫描条件高度相关，按字 bootstrap 会严重低估方差）；极小样本格只报描述统计或用 Wilson 区间并标探索性，不做夸大显著性宣称。

## 当前已实现：全来源候选提取（TAB + 宽版非 TAB）

产品侧提供显式只读导出 `--dump-training-glyphs <dir>`：
- TAB 候选（`d0a1d169`）：导出进入分类管线的全部非括号单字候选，含未判读难例与细体 `x`；
- 非 TAB 宽版候选（`94217ca0` + `dcf1db72`）：在 skeleton 层导出 `multi_rest_count`、`printed_measure`、`tempo`、`repeat_ending`、`tuplet` 五个细源并去重（口径详见 [product-research.md](../../../docs/contracts/product-research.md) §2.2）。逻辑 `printed` 整数绝不作为候选导出。
- 上下文裁剪（`3ba5c00a`，`schema_version=2`）：两类导出都额外写 `contexts/*.png` 灰度上下文 + `context_bbox`/`context_width`/`context_height`（TAB 取 `tab_input` 帧、non-TAB 取 skeleton 灰度页），供人工复核看谱线/邻字；**不进分类器、不含 truth/预测标签**。
- 逐字灰度裁剪（`caf03306`，`schema_version=3`，2026-12-31）：两类导出追加 `gray/*.png` 与 `gray_path`、`gray_polarity="ink_dark"`；灰度按候选 bbox 原尺寸从同一页面灰度裁出（ink 暗、纸亮，保留抗锯齿与页面灰度），与二值 mask/context 并存。它是数据层输入，保留灰度可供 CNN/其他模型使用，不保证等于产品当前二值分类器输入。研究仓 `extract.py` 0.4.0 同时接受 v2（无 gray）与 v3；对 v3 校验 `gray_path`、PNG 尺寸 = bbox、`gray_polarity` 并记录 `gray_sha256`。

本仓脚本 [extract.py](extract.py) 对**全部正式 P/V 单元（P 27 + V 9 = 36 个，排除 `_template`）**执行提取并汇总为统一 `manifest.jsonl`；新增单元可用 [merge_units.py](merge_units.py) 把独立提取结果合并进主清单/审阅工作区（不重跑旧单元、保留已有标签）。

### 运行命令（在研究仓根目录）

```powershell
# 首次准备环境（requirements*.txt 只含 ASCII；轻量包推荐清华源）
# python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -X utf8 -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 全量提取全部 36 个正式 P/V 单元的候选（默认含 tab 与 non_tab；跳过 AI，无网络）
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.extract --workers 4

# 只把某一组写入汇总清单（产品导出文件本身两组都会生成）
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.extract --source-groups non_tab --from-existing

# 不重新跑 C++，从已有且 provenance 一致的导出重建 manifest 与汇总
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.extract --from-existing

# 测试与代码检查
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
.\.venv\Scripts\python.exe -X utf8 -m ruff check tools tests
```

常用可选参数：`--source-groups tab non_tab`（默认两组都纳入）、`--product-root <路径>`（默认 `../AIAOMR`）、`--exe <路径>`、`--out <目录>`（默认 `build/tmp/training/printed_digits`）、`--units P/bass/kletka ...`（只提取指定 unit_key 子集）、`--contact-sheet-n N`（抽样图数量，0 为不生成）。

### 新增单元（不重跑旧单元）

产品仓新增 assessment 单元后，只提取新单元再合并，保留已有候选清单与人工标签：

```powershell
# 1) 只提取新单元到独立目录（示例：本次新增的两个 V 单元）
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.extract `
  --units V/bass/nan_hai V/bass/tokyo_flash --out build/tmp/training/printed_digits/new_units --workers 2

# 2) 合并 raw/manifest/timesig_exclusions/summary 到主数据集，并把新候选加入现有审阅工作区
#    （旧预览与人工标签不动；只为新候选生成预览/上下文，随后重建初始标签建议）
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.merge_units `
  --new-out build/tmp/training/printed_digits/new_units
```

`merge_units.py` 校验新旧 exe/config 哈希一致、候选 ID 不重叠、旧 workspace 候选均在新 manifest 中且 mask/context 哈希不变；合并前把旧 manifest/排除清单/workspace.json 备份到 `recovery/`。合并后重启 `serve` 即可。

### 人工清洗工作区（初始标签建议 → 同标签矩阵复核）

[review.py](review.py) 把 manifest 物化为 `build/tmp/training/printed_digits/review/`（git 忽略）。当前工作流：

```powershell
# 1) 生成/续建：inbox/<source>/*.png（放大预览）+ contexts/<同名>.png（红框上下文）；幂等
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review prepare

# 2) 用已确认的 0-9/X 标签做 16x24 Hamming kNN，为未标候选生成初始标签建议
#    （只写 state/suggestions.jsonl，不是标签；默认 tab/printed_measure/multi_rest_count/tempo）
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review prefill

# 3) 启动矩阵复核页：按初始标签分组、每批 336 个（28 列 × 12 行）；点异常项改标，最后“通过本批”
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review serve --port 8765

# 进度 / 扫描文件夹写 state/labels.jsonl、summary.md 等快照
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review status
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review sync
```

- 服务启停：`serve` 是普通前台服务；日常可直接双击 [start_review.cmd](start_review.cmd)（或运行 `start_review.ps1`）以独立后台进程启动并打开 <http://127.0.0.1:8765/>；日志写 `build/tmp/training/printed_digits/server*.log`。服务不在时页面顶部会显示“服务未连接 + 重试”。
- 矩阵页 <http://127.0.0.1:8765/>：**待复核**按初始标签（0–9/X）+ 静态批次（每批 ≤336）展示同标签小图；点小图放大看 glyph + 上下文并改成正确标签（立即成为人工确认），“通过本批”把本批未改动项按初始标签确认；“已确认”页按标签分页展示人工标签，可继续点异常改标（当前 `other` 5,937 条，按 triage 排序：最前高 margin 短名单，之后按 margin/d_pos；modal 显示匹配建议，点开改标即可回捞真数字；`other` 仍含 O 形/符号，不能整池当负样本）；逐张模式在 `/classic`。
- 目录：`0`–`9`、`X`、`other`、`digit_fragment`（数字残片）为标签目录；**不再设 `uncertain` 分区**；`deferred` 暂缓（不是标签）；`excluded_timesig` 由排除清单自动预置、勿改；`excluded_nondigit` 为非数字排除（字母 o、五线内采样碎片等；非标签、不进负样本）；`contexts/` 只读上下文预览，不随候选移动；`state/suggestions.jsonl` 是初始建议（不是标签）；`state/labels.jsonl` 每行固定 `manifest_sha256`/`product_commit`/`product_exe_sha256`/`export_schema_version`/`mask_sha256`。
- 审阅者禁止复制（同一候选出现多份会报错）与自行删除（不要了放 `excluded_nondigit/` 或 `deferred/`）；owner 统一清理后重绑 manifest，不经审阅台删除；资源管理器拖拽同样有效，改标直接再拖到正确文件夹。冲突/未知/缺失/拍号改标都会 fail loud 且不写快照。
- 交互与性能：点标签/批次/已确认按钮立即更新高亮；矩阵内改标只移除当前 tile、不重载整页（实测约 60ms/次）；overview 走增量缓存（~20–60ms）；后台防抖和“保存”用内存快照落盘（~0.3–0.6s），不再重读 66MB manifest/重扫 59k 目录；批量通过一次写历史；“刷新”才重扫目录（约 1–2.5s）；图片/上下文一天缓存 + HTTP/1.1 keep-alive。
- 键盘（矩阵页）：方向键移动选中框（↑/↓ 一行，←/→ 一列，Home/End 首尾）；`0–9` / `X` / `o` / `f`(数字残片) / `d` 直接归类选中项（不用开大图，成功后自动落到下一项）；`Enter`/空格 打开大图+上下文，大图内方向键切换候选、PageUp/PageDown 翻页并保持大图；`PageUp`/`PageDown` 或 `[` / `]` 翻页（已确认）/翻批次（待复核）；`Esc` 关闭大图。选中项有蓝框高亮，工具栏显示“选中 x/y”。
- 历史首轮迁移（v1/v2 候选修复与早期标签快照）细节已归档在 [数据集审计](../../../docs/research/printed_digits_dataset_audit.md) 与 Git 历史中；当前标签计数以 [labels/README.md](labels/README.md) 为准。
- 标签口径见工作区 `README.md` 与 [printed_digits_dataset_audit.md](../../../docs/research/printed_digits_dataset_audit.md) §2；`repeat_ending` 的 `4x` x 归属已由 owner 2026-12-31 拍板按字形归 `X`（见 [labels/README.md](labels/README.md)），tie 口径仍需 PREREG 固定；残缺数字放 `digit_fragment`（数字残片），不再设 `uncertain`。

### 产物（全部在 `build/tmp/training/printed_digits/`，已 git 忽略）

- `manifest.jsonl`：每行一个未标注候选。公共字段：`candidate_id`、`export_id`、`unit`、`unit_key`、`cls`、`instrument`、`source`（细源）、`source_group`（`tab` 或 `non_tab`）、`page`（**0 起**，与 `skeleton.json` 一致）、`system`（**1 起**）、`cell_index`（不落在小节框内为 `0`）、`bbox`/`width`/`height`/`coord_space`（`tab_input` 或 `skeleton_virtual_page`）、`mask_path`/`mask_sha256`、`gray_path`/`gray_sha256`（v3 起）、`context_path`/`context_sha256`/`context_bbox`/`context_width`/`context_height` 与 provenance（`product_commit`/`product_exe_sha256`/`config_sha256`/`export_schema_version`，当前 3）。`tab` 记录另有真实 `tab_line_index`/`string`/`spacing`；`non_tab` 记录这三项占位为 `-1`/`0`/`0.0`。**无 `label` 字段、无产品预测标签**。
- `dataset_meta.json` / `dataset_summary.json` / `dataset_summary.md`：数据集元信息、`source_group` 与细 `source` 分布、按 P/V 乐器和逐单元盘点、失败单元清单。
- `timesig_exclusions.json`：独立的拍号区域排除清单（`schema_version=1`；当前 `count=0`，v1 历史为 162），供后续标签阶段排除并标为 `excluded_timesig`；**不改动 `manifest.jsonl`**。
- `contact_sheet_sample.png`：全池确定性步长抽样拼图；`contact_sheet_nontab.png`：**`non_tab` 专用分层抽样拼图**（按五个细源轮转抽样，保证 `tempo`、`multi_rest_count` 等小源不被 `tuplet` 淹没；图注 `pm`/`mr`/`tp`/`re`/`tu` 分别对应 `printed_measure`/`multi_rest_count`/`tempo`/`repeat_ending`/`tuplet`）。
- `raw/<cls>/<inst>/<unit>/`：各单元原始产品导出（`export/cells` + `export/glyphs` + `export/gray` + `export/contexts` + `export/nontab_items` + `export/nontab_masks`）、`--dump-level json` 的 `dump/skeleton` 与 `run.log`/`run_info.json`。
- `recovery/`：本次重提取前的旧 manifest 备份、从存活审阅服务恢复的 pilot 标签与迁移报告（仅本地，不入库）。

## 审核台改标 → 更新数据集（sync_review_dataset.py）

- **审核台操作**：矩阵复核页 <http://127.0.0.1:8765/>（逐张模式 <http://127.0.0.1:8765/classic>）支持直接改标；快捷键：`0–9`/`X` 改数字/闷音、`o` 改 `other`、`f` 改数字残片（`digit_fragment`）、`e` 移入非数字排除（`excluded_nondigit`，不当 0 也不当 other 负样本）、`d` 放暂缓（`deferred`）。顶部搜索框可按 candidate_id（或如 `c31:g1` 的局部 ID）回车直达单图大图+红框上下文；“已确认”栏可切换查看 `非数字排除`（597 条）。注意输入框聚焦时键盘不会误改标签；拍号排除（`excluded_timesig`）仍由规则锁定，不可手动改。
- **一键同步命令（推荐在审阅服务运行时执行）**：

  ```powershell
  .\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.sync_review_dataset
  ```

  它会先调 `/api/sync` 把审阅台内存状态落盘，校验无 `deferred`、无未标注残留，备份上一版到 `build/tmp/training/printed_digits/recovery/before_sync_<时间戳>/`，再原地更新 `labels/current.jsonl` 与 `labels/exclusions.jsonl`，同时重建本地灰度 `clean/` 与 `dedup/`（只写 `clean`/`dedup` 与顶部报告，不复制 `original/`、不建 `raw` 联接、不生成 `SHA256SUMS`）。仅在 owner 要求归档时加 `--archive-tag <tag>` 另存日期快照。服务未运行时可加 `--offline`（改走文件夹扫描 `sync`）；若刚手动点过“保存”可加 `--no-sync`。
- **安全边界**：脚本把本地数据集输出到 `build/tmp/training/printed_digits/release_reviewed/<tag>/printed-digits/`（默认 tag=`current`，原地替换最新本地视图；拒绝指向或落入已发布的 `release/` 目录），并校验无逻辑改动时不改写文件。若脚本在沙箱子进程内因权限无法写入 `tools/.../labels/`，文件会保留在该次输出的 `tracked_snapshot/` 下，由宿主复制进 `labels/` 并核对 sha256（报告 JSON 含 `tracked_copied` 标志）。

## 当前下一阶段（简洁版）

1. 训练/评估基建统一用 `experiments/printed_digits/common.py`（唯一训练循环、软目标 `1/11` 弃权目标处理 `other`）；超参与预处理规则按 [printed_digits_hyperparams.md](../../../docs/spec/printed_digits_hyperparams.md) 与 [printed_digits_preprocessing_aug.md](../../../docs/spec/printed_digits_preprocessing_aug.md) 执行。
2. 训练只用 `labels/current.jsonl` 与 train 21 单元的内层分组 OOF；`test` 冻结终验按纪律控制读取次数；模型定型后若需装车再做 C++ 推理与 A/B。

原始数据、特征、模型与日志只写 `build/tmp/training/printed_digits/`（已 git 忽略）。
