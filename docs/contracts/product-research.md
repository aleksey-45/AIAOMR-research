# 产品 ↔ 研究/训练最小契约

状态：Draft v0.5（2026-12-31）。本文件只定义两仓之间的最小接口；训练标签、split、负样本规则、实验和论文属于研究仓内部，不是契约。当前 **TAB 与非 TAB（宽版）单字候选只读导出均已实现**（产品 commit `d0a1d169` 实现 TAB 导出与 X 候选修复，`94217ca0` 扩展非 TAB 宽版五细源，`dcf1db72` 对齐 `page` 为 0 起，`3ba5c00a` 为两类导出增加 `contexts/` 上下文裁剪并升 `schema_version=2`，2026-12-31 起两类导出追加逐字灰度裁剪 `gray/` 与 `gray_path`，升 `schema_version=3`）；模型回流仍待实现。

## 1. 总原则

- 产品运行链纯 C++；研究/训练纯 Python（dev-only）。产品运行时不依赖 Python、sklearn 或运行时外部模型文件（最终模型权重嵌入 C++ 源码编译进二进制）。
- **候选/几何/归一化只在产品侧实现**；研究仓不重写 TAB 弦带/连通域、印刷号链等候选逻辑。
- 数据导出是**只读**的：默认关闭、显式路径开启（不用环境变量暗门）、写受控输出目录；不携带 truth/人工标签/产品预测标签；不修改产品正式输出与既有 `measure.json`/`skeleton.json` schema。
- 每份数据/模型记录 **product commit / product exe sha256 / dump 或导出 schema version / config 哈希**（研究侧清单另记 mask SHA256），保证论文和复现可追溯。
- 公开版本不能包含内部语料、truth、原图裁剪或受限权重；见 [README](../../README.md) 的数据/许可部分。

## 2. 产品 → 研究：候选/glyph 导出

### 2.1 TAB 单字候选导出（`source_group = "tab"`，产品 `d0a1d169`）

- **CLI 开关**：`aiaomr run ... --until measure --dump-training-glyphs <dir>`（`RunOptions.training_glyph_dump`，默认空=关闭；不传 `--dump` 也可单独使用）。显式 `--class P`/`--class V` 时跳过 AI 分类（`class-hint`），无网络调用。同一开关同时驱动 §2.2 的非 TAB 导出。
- **来源路径**：`measure` 层 `export_training_tab_candidates`（声明于 `include/aiaomr/measure/training_export.hpp`，实现于 `src/measure/tab/training_export.cpp`）与生产 `scan_tab_digits` 共享同一候选准备函数 `prepare_tab_candidates`（弦带→尺寸/括号/X 初筛→滑音剔除），在分块与分类之前导出**全部非括号 `Candidate`**。因此产品分类未接受的难例与 `x_like` 候选也在其中。
- **导出目录结构**（按全局 `cell_index` 独立命名，多窗口不互相覆盖；同输入重跑字节一致）：

```text
<dir>/
├─ glyphs/c<cell_index>_g<glyph_index>.png   # 1 通道二值 mask PNG，255=墨、0=纸（= Candidate.mask 原样）
├─ gray/c<cell_index>_g<glyph_index>.png     # 1 通道灰度字形裁剪（bbox 原尺寸；ink 暗、纸亮；来自 tab_input 灰度页）
├─ contexts/c<cell_index>_g<glyph_index>.png # 1 通道灰度上下文裁剪（人工复核用，非分类器输入）
└─ cells/cell_<cell_index>.json              # 单格候选清单（compact JSON + 末尾换行）
```

- **cell JSON 字段**（`schema_version = 3`，2026-12-31 起；v2 无 gray，v1 无 context）：
  - 顶层：`kind = "tab_glyph_training_export"`、`cell_index`、`coord_space = "tab_input"`（bbox 所在图像帧，即 `detail::tab_input` 裁片）、`bbox_format = "[x, y, x1, y1]"`、`mask_ink_value = 255`、`gray_polarity = "ink_dark"`、`scan_reason`（整格不可扫原因码，空串表示正常扫描）、`spacing`（该格 TAB 弦距 px）、`candidate_count`、`candidates[]`。
  - `candidates[]` 每项：`candidate_id`（格内形如 `c7_g0`）、`source = "tab"`、`source_group = "tab"`、`glyph_index`（按 `(line, x, y)` 排序从 0 起）、`bbox`（`[x, y, x1, y1]` 整数）、`width`、`height`、`tab_line_index`、`string`（`context.strings - tab_line_index`，未落弦为 0）、`mask_path`（相对 `<dir>` 的 POSIX 路径）、`gray_path`（`gray/...`，相对 `<dir>`）、`context_path`（`contexts/...`，相对 `<dir>`）、`context_bbox`（与 `bbox` 同为 `tab_input` 坐标、`[x, y, x1, y1]`，含候选框并裁剪在帧内）、`context_width`、`context_height`（与上下文 PNG 尺寸一致）。
  - **gray 是逐字灰度裁剪**：取同一 `tab_input` 灰度页按候选 `bbox` 原尺寸裁出（ink 暗、纸亮；保留抗锯齿与页面灰度；可能含穿过 bbox 的弦线/邻墨），尺寸恒为 `width × height`，与二值 `Candidate.mask` 并存；它是**训练数据**，不保证等于产品当前二值分类器输入。
  - **context 是灰度页面裁剪**：取同一 `tab_input` 帧按 `context_bbox` 裁出（含谱线、邻字；横向约 `2.2×spacing`、纵向约 `1.2×spacing` 的上下文余量，受帧边界裁剪），用于人工复核/truth 对齐，**不含 truth/预测标签**。
- **明确不导出**：truth、人工标签、split、负样本标签，以及产品预测的 `value`/`fret`/`mute`/`label`/置信度。多小节休止格（`multi_rest_count > 1`）与无 TAB 行格按生产规则不导出 TAB 候选。
- **C++ 候选包络同步修复（`d0a1d169`）**：`x_like` 候选包络为宽 `0.42–1.05`、高 `0.48–1.05` 弦距、双向宽高比 ≤1.35、面积 ≥`0.06` 弦距²，且豁免滑弦斜线剔除（修复 alphaTab 细体 `x` 被旧 `0.55×0.65` 下限漏掉的问题）；既有 `skeleton.json`/`measure.json` 字段与 schema 未变。

### 2.2 非 TAB 宽版候选导出（`source_group = "non_tab"`，产品 `94217ca0` + `dcf1db72`）

- **来源路径**：skeleton 层 `export_system_nontab_candidates`（声明于 `src/skeleton/internal/printed.hpp`，实现于 `src/skeleton/api/training_export.cpp`；单字采集辅助在 `src/skeleton/system/printed/training_candidates.cpp`）。在 `process_system_plan`（`src/skeleton/api/system_plan.cpp`）内，`options.training_dump_dir` 非空时才调用（该选项由 `RunOptions.training_glyph_dump` 接线，默认空，不对应 TOML 键）。
- **坐标与编号约定**：`coord_space = "skeleton_virtual_page"`（skeleton 虚拟页坐标，bbox 为 `[x, y, x1, y1]`）；`page` **0 起**（与 `skeleton.json` 的 `measures[].page` / `systems[].page` 一致，`dcf1db72` 起），`system_index` **1 起**（与 `skeleton.json` 的 `systems[].index` / `measures[].system` 一致）。
- **导出目录结构**（每个候选一个独立 JSON + 一个独立 mask PNG）：

```text
<dir>/
├─ nontab_masks/<export_id>.png   # 1 通道二值 mask PNG，255=墨、0=纸，尺寸 = bbox width×height
├─ gray/<export_id>.png           # 1 通道灰度字形裁剪（bbox 原尺寸；ink 暗、纸亮；来自 skeleton 工作灰度页）
├─ contexts/<export_id>.png       # 1 通道灰度上下文裁剪（人工复核用；非分类器输入）
└─ nontab_items/<export_id>.json  # 单候选元数据（compact JSON + 末尾换行），schema_version = 3
```

- **item JSON 字段**（`schema_version = 3`，2026-12-31 起；v2 无 gray，v1 无 context）：`kind = "nontab_glyph_training_item"`、`export_id`（形如 `pm_p1_x286_y421_w10_h26`，含页码与页面 bbox）、`source`（细源，仅作元数据）、`source_group = "non_tab"`、`coord_space = "skeleton_virtual_page"`、`bbox_format = "[x, y, x1, y1]"`、`bbox`、`width`、`height`、`page`（0 起）、`system_index`（1 起）、`cell_index`（水平/垂直中心落入的小节全局 cell `index`，不在任何小节框内为 `0`）、`mask_path`（`nontab_masks/<export_id>.png`）、`gray_path`（`gray/<export_id>.png`）、`mask_ink_value = 255`、`gray_polarity = "ink_dark"`、`context_path`（`contexts/<export_id>.png`）、`context_bbox`（`skeleton_virtual_page` 坐标的 `[x, y, x1, y1]`，含候选框、裁剪在虚拟页内）、`context_width`、`context_height`（与上下文 PNG 尺寸一致）。
  - **gray 是逐字灰度裁剪**：从 skeleton 工作灰度页（`gray`，非原图/非缩放图）按候选 `bbox` 原尺寸裁出（ink 暗、纸亮；保留抗锯齿与页面灰度），尺寸恒为 `width × height`，与二值 mask 并存；属训练数据层，不保证等于当前产品二值分类器输入。
  - **context 是灰度虚拟页裁剪**：从同一 `gray` 按 `context_bbox` 裁出，保留谱线与邻近符头/文字，横向约 `2×deg`、纵向约 `1.5×deg` 的上下文余量；用途同 TAB context，**不含 truth/标签**。
- **宽版五个细源 `source` 与收集口径（训练导出专用宽口径，不改变生产判定）**：
  1. `multi_rest_count`（tag `mr`）：保留生产 `has_multirest_bar` 粗条几何门（避免普通音符符干大量误入），门内对谱线上方计数带用宽字高/字宽过滤提取连通域单字 `Glyph`（含未读出字形）。
  2. `printed_measure`（tag `pm`）：与生产 `number_tokens` 同源的单字候选（`Token.glyphs`，含未读出 token 的字形，不取聚合整数）。
  3. `tempo`（tag `tp`）：仅在已定位的速度文字框 `marks.tempo_text` 中 `bpm > 0` 且 `area` 非空的区域里做连通域组件提取（最小高度约 `0.35` 弦距滤尘）；**不导出 `bpm` 数值**。
  4. `repeat_ending`（tag `re`）：与结构记号 `marks` 同源的谱表上方小文字带（`text_band` 的 `text_glyphs`），覆盖 `4x` 反复次数数字与 `1./2.` 房号数字，也含少量文字字母/点号候选。
  5. `tuplet`（tag `tu`）：由于产品运行链没有专门的三连音数字检测器，采用训练导出专用的宽邻域粗捞——每格只在**谱线上方带**（`staff_top - 2.6*deg` 到 `staff_top - 0.35*deg`）按 `deg` 相对宽尺寸/长宽比/面积带提取组件并擦除谱线；`7f1b57a5` 起不再扫谱表内腔（`staff_top + 0.15*deg` 到 `staff_top + 2.2*deg`），五线内采样已被统一 guard 剔除（v1 的 25,201 条 tuplet 中 23,760 条属五线内 `excluded_nondigit`）。该源**天然含非数字碎片候选**（符干/梁端/弧线局部/文字残片等），留待标签与二审阶段分流到 `other` 或数字残片（`digit_fragment`）；不再设 `uncertain`。
- **候选修复与五线内 guard（`a19bbe7e` + `7f1b57a5`，2026-12-30）**：① `component_glyphs` 只对贴着号带左右边界的种子组件按整页同一连通域扩回（横向；面积 ≤16×、宽高 ≤8×span、须留在带内 ±2px；纵向不扩）；② 大号粘连两位数字只在候选侧拆（`collect_number_training_glyphs` 打开 `split_wide`；`number_tokens` 与 `number_tokens_light` 读数路径不拆）：整字高 > `glyph_max_height_deg+0.01`、整字 aspect 1.15–2.1、半字高 ≥0.70×、半字 aspect 0.12–1.0、半字模板分 ≥0.60 且首名-次名 margin ≥0.10；③ 五线内不再导出：非 TAB 候选 bbox 中心落在任一 staff 五线带内或与带重叠 ≥ 半高即丢弃（`add_group`，与研究侧 `inside_staff_five_lines` 同口径），`tuplet` 只扫谱线上方带。全量 36 单元 A/B：`skeleton.json`/`measure.json`/`purify/systems.json` 与 HEAD 逐字节一致（读数零变化）；候选池 59,595（HEAD）→ **35,687**（`tab` 20,790、`printed_measure` 11,780、`repeat_ending` 1,625、`tuplet` 1,271、`multi_rest_count` 214、`tempo` 7）；v2 提取 = product commit `7f1b57a5`、exe `42dbf6cf…`、manifest `a3b57352…`。
- **跨源去重与确定性**：按上述优先级顺序（先 `multi_rest_count` 后 `printed_measure`，因为计数字高宽比常落在通用号带内，若号带在前会把计数大字吸走——实测修正后多休止格覆盖恢复正常；随后 `tempo` → `repeat_ending` → `tuplet`），各组内按 `(y, x)` 排序，若候选中心落入已保留框或交叠面积 ≥ 较小框面积的 50% 则跳过重复框。最终按 `(source, y, x)` 排序写盘；文件名由 `tag + page_index(1起命名标签) + 精确坐标` 构成（文件名 `p` 后数字是 1 起的页序标签，JSON 内 `page` 字段为与 `skeleton.json` 一致的 0 起页号）。同输入重跑全部文件字节一致。
- **明确不导出**：`label`、`value`、`digits`、`bpm`、`count`、`pass`、`printed` 等任何真值或产品判读结果；逻辑 `printed` 不会作为样本产生。

### 2.3 研究仓汇总格式（`tools/training/printed_digits/extract.py`）

- 研究仓对全部正式 P/V 单元（规范路径 `assessment/<P|V>/<inst>/<unit>/manifest.json`，排除 `_` 开头目录）逐帧按 `manifest.images` 顺序调用产品 CLI（透传 `manifest.stitch_domain`、`instruments` 或 `rows`，与产品评估一致），输出到 `build/tmp/training/printed_digits/`（git 忽略）。
- CLI 参数 `--source-groups`（可选 `tab` `non_tab` 组合，默认两者都纳入）控制写入清单的来源组；产品 CLI 本身一次同时导出 TAB 与非 TAB 文件。
- 汇总 `manifest.jsonl`（canonical JSON，按 `(unit_key, source_group 序, source, cell_index, y, x, candidate_id)` 确定性排序，重复 `candidate_id` 拒绝静默去重并报错）：
  - 公共字段：`candidate_id`（全局唯一 `<unit_key>:c<cell>:g<k>` 或 `<unit_key>:<export_id>`）、`export_id`、`unit`、`unit_key`、`cls`、`instrument`、`source`（细源：`tab` 或上述五个非 TAB 细源）、`source_group`（仅 `tab` 或 `non_tab`）、`page`（0 起）、`system`（1 起）、`cell_index`、`bbox`、`width`、`height`、`coord_space`（`tab_input` 或 `skeleton_virtual_page`）、`mask_path`（相对输出根目录）、`mask_sha256`、`gray_path`（v3 起；相对输出根目录）、`gray_sha256`、`context_path`（相对输出根目录）、`context_sha256`、`context_bbox`（与 `bbox` 同坐标系、`[x, y, x1, y1]`）、`context_width`、`context_height`、`export_schema_version`（2 或 3；当前 3）、`product_commit`、`product_exe_sha256`、`config_sha256`；
  - 来源特有字段：`tab` 记录带真实 `tab_line_index`、`string` 与 `spacing`；`non_tab` 记录 `tab_line_index = -1`、`string = 0`、`spacing = 0.0`（仅占位对齐列结构，不表示弦信息）。
- 研究侧 `build_manifest` 会交叉核验 `non_tab` 的 `page`/`system_index` 与 `skeleton.json` 的 `measures`/`systems` 一致（不一致直接报错），并校验所有 mask 与 context 文件存在且解析在导出目录内、尺寸与 `context_width/height` 一致、`context_bbox` 覆盖候选 `bbox`，分别计算 `mask_sha256` / `context_sha256`；对 schema 3 还校验 `gray_path` 存在、PNG 尺寸等于 `width × height`、`gray_polarity=ink_dark`，计算 `gray_sha256`。`extract.py` 同时接受 schema 2 与 3（旧导出无 gray 字段）。

### 2.4 研究仓人工审阅工作区（研究内部，非产品契约）

- `tools/training/printed_digits/review.py` 把 manifest 物化成“文件夹位置 = 标签”的审阅工作区（`build/tmp/training/printed_digits/review/`，git 忽略）：`inbox/<source>/` 放放大预览 PNG，标签目录 `0`–`9`、`X`、`other`、`digit_fragment`（数字残片）、`deferred`、`excluded_timesig`；`contexts/<同名>.png` 为只读上下文预览（红框标出候选）；`sync` 把文件夹位置写成 `state/labels.jsonl` 并固定 `manifest_sha256` / `product_commit` / `product_exe_sha256` / `export_schema_version` / `mask_sha256`；`serve` 提供本地审阅页（矩阵复核页 + `/classic` 逐张键盘页；仍通过移动同一批文件完成标注）。
- 由于 TAB `candidate_id` 是格内序号（`c<cell>_g<k>`），标签必须与 `manifest_sha256` + 产品 commit/exe 绑定；重提取后旧标签不能按同名直接复用。
- **当前清单是未标注候选集**（`dataset_meta.json` 记 `label_status = "unlabeled_candidates_only"`），不含 `label` 字段。`labels/`、二审记录与 `split.json` 属研究仓内部、后续阶段实现，不进本契约。
- **拍号排除由研究仓离线派生（非产品契约改动）**：产品导出不做类别过滤；研究仓 `extract.py` 读取上述 `skeleton.json` 里产品已有的拍号几何框（`meta.signature_glyphs` 的 `kind="time"`、`meta.time_sig_events` 和 staff row 首部 `[clef_key_right, time_right]` 区）生成独立的 `timesig_exclusions.json`（v2 全量 36 单元仅 **1** 个 `printed_measure` 候选；v1 为 162，其中 161 为五线内 tuplet，已随五线内候选不再导出而消失），**不改动 `manifest.jsonl`**。拍号在标签阶段统一记 `excluded_timesig`（既不进 `0–9/X`，也不进 `other`）。

## 3. 研究 → 产品：最终模型（待实现）

研究仓产出的模型清单最小字段：

```text
model_id, model_version
feature_version, canvas/normalization (首版 16x24, letterbox + blur + L2)
class_order: ['0','1','2','3','4','5','6','7','8','9','X']（索引 10 = X；拍号排除）
weights: 文件/格式/量化说明，C++ 可嵌入
calibration: score/margin 语义、阈值来源
training_manifest_hash, split_hash, product_commit/dump_schema_version
metrics per source_group (tab / non_tab) + 11 类合并与 per-class（含 X）指标 + 未验证项
```

- 只移植**最终选中模型**到产品 C++；实验候选模型（模板、LR/SVM/树/MLP、CNN 对照）留在研究仓。
- 产品侧需要：C++ 推理/归一化、嵌入权重、golden/parity 测试、端到端 A/B、性能/health 验证。
- 阈值（accept/margin）按产品 calibration registry/measured 证据流程登记；不直接把研究仓阈值带进产品。
- **待办前置（后续贴标签阶段）**：产品 `gp7_truth.py` / `load_measure_truth_json` 目前不透传 `dead`/`Muted` 到 `expected/measure.json`，产品 `tab_note_f1` 也只看 `(string, fret)`。研究仓离线标签对齐可直接读原始 `dead`/`Muted`；若后续要让产品自身评估 X，应在产品仓另立任务修复 truth/计分口径。

## 4. 共享规范

- 归一化/画布（当前基线为 aspect-preserving letterbox 16×24 + blur + L2）及输入 mask 定义（1=墨、0=纸）；
- 类别顺序（统一 `0–9 + X` 11 类，X 下标 10）与拍号排除、X 正类语义；
- 来源分组与训练输入边界：`source_group` 二分（`tab` / `non_tab`）仅用于分层统计、样本权重对照与评估分层；细 `source` 仅作追溯元数据；二者均**不作为模型输入特征**。模型统一在 `0–9 + X` 11 类上一起训练，train/holdout 按 unit 切分（不按 `source_group` 切分）；
- 导出/清单/模型 manifest 的 `schema_version` 与矩形格式约定（训练导出统一 `[x, y, x1, y1]`；既有 `staff.json` 历史 `box` 是 `[x, y, width, height]`，不可混用）；`page` 与 `skeleton.json` 同为 0 起，`system` 为 1 起；
- 特征/推理 parity（固定 mask → 期望画布/输出）与确定性；
- 数据/权重许可与可发布性。

## 5. 当前状态与缺口（2026-12-30）

- 已完成产品导出：
  - TAB 候选导出与 X 候选修复（`d0a1d169`，首轮 34 单元提取 19,552 个 TAB 候选）；
  - 非 TAB 宽版五细源导出（`94217ca0`）与 `page` 0 起对齐（`dcf1db72`），产品 `ctest` 15/15、pytest 与 strict 门禁全过；关导出开关时 `kletka`/`plan_b` 的 `.gp` 与改动前逐字节一致。
  - 两类导出的上下文裁剪（`3ba5c00a`）：`contexts/*.png` + `context_bbox`/`context_width`/`context_height`，`schema_version=2`；产品 measure/skeleton 训练导出测试与 health 7/7 通过。研究仓 `extract.py` 0.3.0 校验并汇总 context 字段。
  - 新增 2 个 V 单元 `V/bass/nan_hai`、`V/bass/tokyo_flash`（产品 `d7f4e20b`、`42209918`，仅 docs/assessment；exe/config 不变）：研究仓用 `merge_units.py` 只提取新单元并合并进主清单与现有审阅工作区，全量变为 36 单元 / 59,578 候选（有效 59,416），旧 34 单元候选与已有标签全部保留（合并时 175 条；当前标签进度见任务 README；2026-12-30 又按 owner 决定把 repeat_ending + tuplet 26,742 条批量归 other）。
- 研究仓宽版全量提取结果（全 36 个正式单元，含 `tab` + `non_tab`）：见 `build/tmp/training/printed_digits/dataset_summary.md` 与 [任务 README](../../tools/training/printed_digits/README.md) 的最新实跑记录（不在本契约重复维护易变计数）。
- 缺口（2026-12-30 审计后更新，详见研究仓 `docs/research/printed_digits_dataset_audit.md`）：
  1. **truth 网格与当前产品输出未对齐**：6 个单元 expected/measure.json 的格数与现提取 dump 不一致（aitsura 136→130、black_shout 162→163、go_go_maniac 254→248、tenkyuu 215→213、yuushinron 102→97、plan_b 232→230），其中 5 个含 X（513/598 个 X 真值位置）；且 `printed` 多为 0。truth 预标前必须先审计/对齐网格，禁止改 expected 迎合当前产品。
  2. **X / dead / Muted 真值丢失且未计分**：`load_measure_truth_json`、`gp7_truth.py`、`measure_expected.py` 均不透传 `dead`/`Muted`；596 个 JSON dead（8 单元）+ 2 个 GPIF Muted（tenshi）= 598 个 X，其中 390 个 raw `fret>0`；评分只看 `(string, fret)`。研究仓离线对齐当前必须直接读原始 truth 的 dead/Muted；产品侧修复属后续独立任务。
  3. **无分组 / token ID**：TAB 导出在分组前，缺 `block_id`/`glyph_boxes`；`printed_measure` 丢失 token 关联。多位数/闷音与候选的对齐仍需研究仓做几何/顺序匹配。
  4. **candidate_id 非重提取安全**：TAB 用格内序号、non-TAB `export_id` 含 1 起页标签；标签必须绑定 manifest/产品版本（审阅工作区已固定）。
  5. **归一化 parity 缺失**：TAB 与 skeleton printed 使用两套不同归一化；统一 11 类模型训练前需选定产品一致口径并用 golden 锁定；`multi_rest_count` B0 用灰度软模板而导出只有二值 mask；`band_mask` 复制框内全部未擦除墨迹（tempo/repeat/tuplet 可能含邻接墨迹）。
  6. 研究仓标签对齐与二审流程、`labels/` 与 `split.json`/`PREREG.md` 冻结；训练/校准/导出脚本与选中模型的 C++ 回流验证。
- 契约字段与 `schema_version` 变更须同步两仓并升版本号。
