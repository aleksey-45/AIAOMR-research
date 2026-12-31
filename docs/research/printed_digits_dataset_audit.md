# Printed Digits 候选数据集与清洗工作区审计（2026-12-30）

状态：工作笔记 / 数据审计，不是训练结果，也不含人工签核结论。当前阶段是“最终候选池 + 首轮人工清洗（未二审）”。**最新状态见文末“2026-12-31 16:25 逐字灰度重提取与发布”**；文中更早时间的候选数、`uncertain`、`excluded_nondigit` 等为历史记录，`uncertain` 为旧名。

关联：[printed_digits README](../../tools/training/printed_digits/README.md)、[product-research.md](../contracts/product-research.md)、产品仓 AIAOMR。本次审计同时产生了产品仓 commit `3ba5c00a`（上下文裁剪导出，schema v2）；2026-12-30 晚些时候又新增 `V/bass/nan_hai`、`V/bass/tokyo_flash` 两个 V 单元（产品 `d7f4e20b`、`42209918`，仅 docs/assessment，exe 不变），已合并进数据集与审阅工作区，本审计同步更新为 36 单元口径（像素/truth 分析均在合并后清单上重跑，输出在 `build/tmp/training/printed_digits/recovery/*_36units.*`）。

## 1. 数据集快照（2026-12-30 合并新增 2 个 V 单元后）

- 36 个正式 P/V 单元（P 27 + V 9；新增 `V/bass/nan_hai` 932 候选 = tab 361 + non_tab 571、`V/bass/tokyo_flash` 2,167 候选 = tab 890 + non_tab 1,277，两者均无 truth）；**59,578 个未标注候选**（`tab` 20,803；`non_tab` 38,775）；`timesig_exclusions.json` 排除 **162** 个（`tuplet` 161 + `printed_measure` 1；`tab` 0；新增命中 8 个全在 `nan_hai` 的 `tuplet`，`tokyo_flash` 0 个）后，有效池 **59,416**。
- provenance：base 34 单元用产品 commit `3ba5c00a4587bdb8bbad42d5a9aa98ef30f11667` 提取（含 context 导出），新增 2 单元用 `42209918e5cb40086bfb37dacf503a875fb1a8dc` 提取（仅 docs/assessment 变化；exe sha256 `0ff67f3c22d4312e248512202d5f56be7a0c49b675b8fbee8552080e753799a5`、config 哈希与 base 相同），`extract.py` 0.3.0，`manifest.jsonl` sha256 `e1e4c9c5f8c205f48ca089e128c1bac037360c78b019517983cdd3987f125086`。合并由 `merge_units.py` 完成，旧 manifest 备份 `recovery/manifest_34units_3ba5c00a.jsonl`。
- base 34 单元重提取只新增上下文裁剪（schema 1→2）与 provenance 变化；合并新单元时再次核对旧 **56,479 个 `candidate_id`、`mask_sha256` 与 context 哈希均不变**（已核对），因此旧 34 单元的像素级审计结论仍成立。本节及 §1.2 的数字已用合并后清单重跑更新。
- 全部 59,578 个候选都有 `context_path` / `context_sha256` / `context_bbox` / `context_width` / `context_height`；产品导出 119,156 张 PNG（59,578 mask + 59,578 context）；审阅工作区也为新增 3,099 个候选生成了预览与上下文。

### 1.1 按来源（timesig 排除后为“有效”）

| source | total | excluded | effective | P | V | 抽样目检数字/正类纯度（非标签） |
|---|---:|---:|---:|---:|---:|---|
| tab | 20,803 | 0 | 20,803 | 15,866 | 4,937 | ≈90–95% 清晰数字/X |
| printed_measure | 11,660 | 1 | 11,659 | 9,398 | 2,261 | ≈70–75% 数字；其余符头/符干/小节线/升号/字母 |
| multi_rest_count | 205 | 0 | 205 | 162 | 43 | ≈85–90% 大号数字 |
| repeat_ending | 1,702 | 0 | 1,702 | 1,549 | 153 | ≈3–8% 数字；主要是符头/竖线/字母，含 X 形 |
| tuplet | 25,201 | 161 | 25,040 | 18,168 | 6,872 | 120 抽样中 0 个清晰数字；几乎全是碎片 |
| tempo | 7 | 0 | 7 | 7 | 0 | **7/7 清晰数字（9,0,1,1,7,9,0）**；此前“非数字”的说法不成立 |
| 合计 | 59,578 | 162 | 59,416 | 45,150 | 14,266 | — |

### 1.2 质量发现（穷举统计，来源：analysis 报告）

- **退化候选**：0 空 mask；**全墨 2,050 个（有效 2,020；tuplet 1,580 / printed_measure 256 / repeat_ending 184）**，106 种 canonical 形状（新增 2 个 V 单元贡献 400 个全墨、主要来自 `tuplet`），目检为实心竖条（小节线/符干）。只有全墨 + timesig + 空可作为安全自动预分类；tiny/low-ink/fragmented/aspect 等宽口径 flag（5,640；其中 degenerate union 4,019）只是人工复核队列，抽样里仍含真数字（2/3/4）。
- **mask 是紧贴 ink bbox 的裁剪**：所有 mask 都触四边，**不能用“触边”判断截断**；要判截断只能靠上下文或几何。
- **精确重复（按解码像素内容）**：59,416 → **45,234 种形状**，5,302 个重复组 / 19,484 个候选；理论标签节省 **23.9%**（tab 29.3%）。**没有跨 tab↔non_tab 的精确重复组**；non_tab 跨源组 44 组/230 候选，多为数字 1 或细竖条；同格重复 358 组但 bbox 全不同（无重复导出 bug）。重复只用于“同形只标一次”的效率优化，标签仍逐候选落盘，不能自动跨类传播。
- **多位数与分组**：1,508 个 truth 多位数音符（plan_b 692 等）；TAB 单格中位 7 个候选，**不是“一格一数字”**；同一 `(cell,string)` 组内 79.2% 有多个候选，相邻 ≤12px 的 1,729 个 gap 里既有两位数也有独立音符；对齐必须按顺序/几何，不能按候选数猜。

### 1.3 Truth 覆盖与对齐可行性（16 个有 truth 单元）

- truth 音符 12,757；期望字形 14,265（含连音；抑制 tied-in 为 13,693）；**X 598**（596 JSON dead + 2 tenshi GPIF Muted），与既有口径一致；多位数音符 1,508。
- 覆盖（名义）：tab 13,944/20,803（67.0%）；printed_measure 6,389/11,659（54.8%）；multi_rest 98/205（47.8%）；repeat_ending 659/1,702（38.7%）；tuplet 10,299/25,040（41.1%）；overall 31,392/59,416（52.8%）；truth 单元内 cell 覆盖 30,736/59,416（51.7%）。新增 2 个 V 单元无 truth，其 3,099 个候选全部未覆盖；truth 覆盖量 31,392 与旧 34 单元时相同。`old_man_and_sea` 仅覆盖 17/58 格（117/374 TAB）。
- **只有 4/16 单元有 truth layout**；6 个单元 cell 数不一致（aitsura 136→130、black_shout 162→163、go_go_maniac 254→248、tenkyuu 215→213、yuushinron 102→97、plan_b 232→230），其中 5 个含 X，**515/598 X（86.1%）落在 cell_index 不可靠单元**；0 个 X 在 layout-verified 单元。
- 连音是否印出会改变期望字形数 572（494 个 tied-in 音符），且不同单元最佳假设不同（tenkyuu/night/seiza 偏向印出，doukoukai/eternal/plan_b/tenshi 偏向抑制）→ **PREREG/标签指南必须先定 tie 口径**；plan_b（335 X、692 多位数、6 弦）单独作为吉他/X 人工批次。
- 结论：**现在不能按 cell_index/printed 自动预填 truth 标签**；truth 预标前必须先做逐单元网格审计并固定 tie/x 规则，禁止改 `expected/` 迎合当前产品。

### 1.4 建议清洗顺序（工作量与产出）

| 批次 | 范围 | 候选数 | 建议 |
|---|---|---:|---|
| B0 | timesig 162 + 全墨 2,020 | ~2.2k | timesig 自动排除（已预置）；全墨 2,020（106 种形状，实心竖条）中 repeat_ending/tuplet 的 1,764 已随批量归 other，回捞数字时可跳过；其余 256 个 printed_measure 全墨仍在待复核 |
| B1 | truth TAB 高置信 exact groups（layout-verified + heuristic-likely） | 5,923 | 先做；人工核对 tie/边界格；X 有 83 个在 likely 单元 |
| B4 | non_tab 正样本主力：printed_measure + multi_rest_count + tempo | 11,871 | 主要人工成本；≈9k 种形状；tempo 7 个别漏 |
| B3 | 无 truth 的 TAB | 6,859 | 高纯度，B1/B4 后人工标（含新增 2 个 V 单元的 1,251 个 TAB） |
| B2 | truth TAB 不可靠/残余 | ~8,021 | 需要几何辅助/人工，不能信 cell_index |
| B5 | repeat_ending | 1,702 | **已批量归 `other`**（owner 2026-12-30 决定）；后续人工从 other 回捞真数字；`4x` 的 x 拿不准放 uncertain |
| B6 | tuplet | 25,040 | **已批量归 `other`**（owner 2026-12-30 决定；此前 deferred 建议作废）；后续人工从 other 回捞真数字 |

2026-12-30 owner 决定：B5（repeat_ending 1,702）+ B6（tuplet 25,040）合组共 **26,742** 条全部先归 `other`，后续由人工回捞真数字；初版 kNN 初始建议 32,499 条 / 102 批；pending triage 后 3,091 条 / 16 批（原 5,170 中 2,079 条 d_pos>50 筛入 other）；**2026-12-30 非数字剔除后待复核 236 条 / 1 批**（`excluded_nondigit` 24,347 条：字母 o 11、待复核 1 不满足“小节线上方附近或 TAB 内”576、staff 五线内 tuplet 23,760）。全池精确重复可把表观工作量再降约 24%（tab 约 29%），但需要同形标签一致性 QA。

## 2. 审阅工作区（初始标签建议 → 同标签矩阵复核）

工具：`tools/training/printed_digits/review.py`（+ `review_ui.html` 矩阵页、`review_ui_classic.html` 逐张页）。工作区在 `build/tmp/training/printed_digits/review/`（git 忽略）。

**当前工作流（2026-12-30 改为矩阵复核）**：先用已确认的 0–9/X 标签做 16×24 字形 Hamming kNN 初始标签建议（`review prefill`，只写 `state/suggestions.jsonl`，不是标签），按初始标签分组、每 336 个（28 列 × 12 行）切静态批次；矩阵页每批展示同标签至多 336 个小图，用户点异常项改成正确标签，其余保持初始标签并点“通过本批”后才写入确认标签；批次位置按剩余批次显示，清空当前标签自动跳到下一个待复核标签。已确认标签页同样矩阵化，可继续审计。`/classic` 保留逐张模式（含直接拖文件夹）。矩阵页支持方向键移动选中框（↑/↓ 一行、←/→ 一列，Home/End 首尾）、`0–9`/`X`/`o`/`u`/`d` 直接归类选中项（不用先开大图；成功后选中框落到下一项）、`Enter`/空格打开大图（大图内方向键切换候选、PageUp/PageDown 翻页并保持大图）、`PageUp`/`PageDown` 或 `[`/`]` 翻页（已确认）/翻批次（待复核）、`Esc` 关闭大图；选中项蓝框高亮并在工具栏显示“选中 x/y”。点标签/批次/已确认按钮立即更新高亮；矩阵内改标只移除当前 tile、不重载整页（实测约 60ms/次）；overview 采用增量缓存（~20–60ms）；标签快照由后台防抖从内存快照落盘（~0.3–0.6s；不再重读 66MB manifest/重扫 59k 目录），“保存”也走内存快照，“刷新”才重扫目录（~1–2.5s）；批量通过一次写历史；目录扫描字符串化（59k 文件约 0.2s）；HTTP/1.1 keep-alive；图片/上下文响应带一天缓存。服务用 [start_review.cmd](../../tools/training/printed_digits/start_review.cmd) 以独立后台进程启动（避免被会话回收），停止时页面显示“服务未连接 + 重试”。

- 交接状态（2026-12-30 19:16）：已确认 **34,833** 条（正类 28,782 + `other` 5,927 + `uncertain` 124；首轮，未二审；16 个有 truth 单元的正类种子 161 个 0–9/X，LOO 1-NN 99.4% 仅说明同分布可行性）；待复核 **236** 条 / 单批 `1-b01`（全部 suggest=1：printed_measure 234 + multi_rest_count 2）；`excluded_timesig` **162**；非标签排除 `excluded_nondigit` **24,347**。`repeat_ending` + `tuplet` 26,742 条曾按 owner 决定合组批量归 `other`（新增 2 个 V 单元贡献 1,476 条）。**Pending triage（owner 2026-12-30，历史）**：5,170 用 16×24 Hamming 对 26,456 个正类模板匹配，`d_pos>50` 的 2,079 条筛入 `other`；保留 3,091 条按新 kNN 建议重排为 16 批，批次内按 `d_pos` 升序；`state/triage.jsonl` 只用于排序/展示，不是标签；`other` 页按 triage 排序（高 margin 短名单在前）。**非数字剔除（owner 2026-12-30 19:15 执行）**：字母 o/O 11（原误标 `0`；不当 0 也不当负样本）、待复核 1 中不满足“小节线上方附近（`|dx|<=60`）或 TAB 内”576、staff 五线内采样 23,760（全部 `tuplet`：23,758 原 other + 2 原 X；161 条拍号排除保持 `excluded_timesig`）→ `excluded_nondigit`（非标签；不计 0–9/X、`other`、未审阅）；待复核 1 保留 236 条中 79 条 `P/guitar/plan_b` 细条仍疑似非数字待过目。初始建议/归属不是标签，必须人工复核后才进入 `labels.jsonl`；未预标 0。报告 `recovery/nondigit_exclusion_report.md`、`recovery/triage_report.md`；清单 `review/state/nondigit_exclusions.json` + tracked `tools/training/printed_digits/nondigit_exclusions_20261230.jsonl`；批量动作 `review/state/bulk_actions.jsonl`。**`other` 现 5,927 条仍含 O 形/符号，不得整池当负样本**。

```text
review/
  0/ 1/ ... 9/ X/      # 训练标签（0–9 + X 正类）
  other/ digit_fragment/ # 非数字完整符号 / 数字残片（残缺数字字形）；不进正类
  deferred/            # 暂缓（不是标签）
  excluded_timesig/    # 拍号排除（自动预置，勿改）
  excluded_nondigit/   # 非数字排除（字母 o、五线内采样等；非标签、不进负样本）
  inbox/<source>/      # 待审阅：tab / printed_measure / multi_rest_count / repeat_ending / tuplet / tempo
  contexts/<同名>.png  # 只读上下文预览：红框=候选，含谱线与邻字；不随候选移动
  state/               # labels.jsonl / exclusions.jsonl / deferred.jsonl / summary.md / 历史
```

命令（研究仓根目录）：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review prepare
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review status
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review sync
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.review serve --port 8765
```

- **拖拽方式**：在资源管理器把 `inbox/<source>/` 的 PNG 拖到 `0`–`9`/`X`/`other`/`digit_fragment`/`deferred`；判断字形时看 `contexts/<同名>.png`。位置就是唯一事实来源，改标再拖即可；禁止复制（重复会被 sync 拦下）与审阅者自行删除（不要的放 deferred/excluded_nondigit；owner 统一清理后重绑 manifest）。
- **逐张页**（`/classic`，`serve` 默认 127.0.0.1:8765）：`0`–`9`、`x`、`o`、`f`(数字残片)、`d` 移动当前图片；`Backspace` 撤销；页面自动显示上下文图与来源提示；每 20 次操作自动写一次快照，服务端也会在每次移动后后台防抖同步。页面与资源管理器可混用（刷新按钮重扫文件夹）。
- **同步**：`sync` 扫描位置，写 `state/labels.jsonl`（label、source、source_group、unit_key、review_stage=first_pass、review_status=unverified_second_review、review_method=folder_location、recorded_at），并固定 `manifest_sha256` / `product_commit` / `product_exe_sha256` / `export_schema_version` / `mask_sha256`；excluded/deferred 分列。冲突、未知文件、缺失文件、拍号候选被改标都会 fail loud 且不写快照。
- **标签口径摘要**：0–9 = 单个清晰数字；X = 独立闷音 x/X；other = 形状完整且确定非 0–9/X（如 #、字母）——**例外：owner 2026-12-30 决定把 repeat_ending + tuplet 整组 26,742 条先批量归 other，后续人工回捞真数字**；**digit_fragment = 数字残片（2026-12-30 晚由 uncertain 更名）：被截断、缺笔、只剩一部分的数字字形；不进正类/主指标，也不进 other 负样本；不再设 uncertain 分区**；deferred 暂未使用（0 条）。口径按仓库 AGENTS.md；正式二审后再写入 tracked `labels/`。
- 由于 TAB `candidate_id` 是格内序号，**标签必须绑定 manifest 与产品版本**；合并新增 2 个 V 单元时已核对旧 56,479 个候选 ID、mask 与 context 哈希不变，175 条旧标签已重绑定到新 manifest `e1e4c9c5...` 并全部保留；当前所有已确认标签（含批量 other 26,742，owner 实时复核中条数持续增长）全部绑定该 manifest；未来产品候选逻辑变化时不得按同名复用旧标签。

## 3. 产品仓对 research 的缺口与本次修改

### 3.1 本次已修（产品 commit `3ba5c00a`）

**上下文裁剪导出**：`--dump-training-glyphs` 此前只导出紧贴 glyph 的二值 mask；`extract.py` 的 `--dump-level json` 又不写任何页面/裁片图，且 purified/skeleton 坐标不等于原图坐标，人工复核无法看到邻字、谱线、符头（`1` vs 符干、`X` vs `4x` 的 x 无法可靠区分）。本次为两类导出增加：

- TAB（`coord_space=tab_input`）：`contexts/c<cell>_g<k>.png`，从同一 `tab_input` 帧按 `context_bbox` 裁出（横向约 2.2×spacing、纵向约 1.2×spacing 余量，帧边界裁剪），1 通道灰度。
- non-TAB（`coord_space=skeleton_virtual_page`）：`contexts/<export_id>.png`，从 skeleton 工作灰度页按 `context_bbox` 裁出（约 2×deg / 1.5×deg 余量），保留谱线与邻近符头/文字。
- JSON 升 `schema_version=2`，新增 `context_path`、`context_bbox`（与 bbox 同坐标系、含候选框、`[x,y,x1,y1]`）、`context_width`、`context_height`；**不携带 truth/标签/产品预测值，不进入分类器输入**。
- 产品测试：measure 导出 558 assertions、skeleton 导出 240 assertions 全过；health 7/7；`check_layers --strict-submodules`、`check_px_thresholds --strict`、`check_calibration_registry --strict-evidence`、`check_units --strict`、`check_format`、`git diff --check` 均通过。研究仓 `extract.py` 0.3.0 校验 context bbox 覆盖候选、PNG 尺寸、SHA256 并写入 manifest。

### 3.2 仍未修（按对研究与清洗的影响排序）

1. **truth 网格与当前产品输出不一致**：6 个单元 expected/measure.json 与现提取格数不同（见 §1.3），5 个含 X，覆盖 513/598 X 位置；`printed` 多数读不出。这是后续 truth 预标/评测的首要阻塞；需要产品回归或显式对齐审计，不能用改 expected 掩盖。
2. **X（dead/Muted）真值丢失且未计分**：`expected/measure.json` 无 `dead` 键；`load_measure_truth_json`、`gp7_truth.py` 不传 `dead`/`Muted`；`measure_expected.py` 校验忽略；`measure_metrics.py`/`measure_eval.py` 只按 `(string, fret)` 计分，而实际 mute 输出 `fret=0`。390/598 个 X 原始 `fret>0`。研究仓离线对齐目前必须直接读原始 truth 的 dead/Muted；产品侧修复需改 6 个 Python 模块并重生成 9–16 个 expected（独立任务）。
3. **缺分组/ token ID**：TAB 导出在分组前，无 `block_id`/`glyph_boxes`；`printed_measure` 扁平化后丢失 token 关联。多位品数/小节号与候选的对应仍需研究仓几何/顺序匹配。
4. **candidate_id 非重提取安全**：TAB 为格内序号（`c<cell>_g<k>`）；non-TAB `export_id` 内是 1 起页标签而 JSON `page` 为 0 起。标签必须固定 manifest + 产品版本（审阅工作区已固定）；如需稳定 ID，产品侧应按几何编码。
5. **无归一化 parity / 两套归一化**：TAB 用自定义 area-average + 5-tap blur，skeleton printed 用 OpenCV `INTER_AREA` + Gaussian σ0.8，文档明确分开；统一 11 类模型训练前必须选定一套产品口径并做固定 mask golden；`multi_rest_count` B0 用灰度软模板但导出只有二值 mask；`band_mask` 复制 bbox 内全部未擦除墨迹（tempo/repeat/tuplet 可能含邻接墨迹）。
6. **工程卫生**：导出目录不清理（研究侧 extract 会清）；`cell_index=0` 语义重载；缺 non-TAB 导出文档与 CLI 接线测试；skeleton 测试只覆盖 page=0；provenance 里 commit 是 git HEAD，不等于构建来源证明（研究侧另记 exe sha）。
7. **不在本轮范围**：真正的 tuplet/tempo 检测器、原图坐标逆变换/去畸变、改写 expected 迎合当前输出、产品阈值调整。

## 4. 验证与复现

- 研究仓：`pytest`（extract 23 + review 11 = 34）、`ruff check tools tests` 通过；base 34/34 单元提取成功 + 新增 2/2 单元提取成功（合计 36/36），manifest 59,578 条、162 排除、59,578 contexts 全覆盖（119,156 张 PNG）；合并由 `merge_units.py` 完成并校验旧候选 ID/mask/context 不变、175 条标签保留；像素级审计与 truth 可行性脚本在合并后清单上重跑（输出 `recovery/mask_scan_36units.jsonl`、`mask_audit_36units.json`、`truth_feasibility_36units.json`、`manifest_stats_36units.json`）；`--from-existing` 曾在 base 34 单元阶段验证重建成功。
- 产品仓：见 §3.1；产品 commit `3ba5c00a` 独立提交；新增 2 个 V 单元为 `d7f4e20b`、`42209918`（仅 docs/assessment，exe 不变），工作树 clean。
- 审阅工作区：全量 59,578 个候选已物化（预览 + contexts，新增 3,099 个）；pilot 507 的 158 条人工标签已从存活审阅服务恢复并迁移到全量工作区（候选 ID 与 mask 哈希一致），后续人工新增至 175 条；2026-12-30 按 owner 决定把 repeat_ending + tuplet 的 26,742 条批量归 `other`，并用图像匹配做 pending triage（2,079 条筛入 `other`，保留 3,091 条重排 16 批）；此后按 owner 2026-12-30 指示执行非数字剔除（`excluded_nondigit` 24,347 条：字母 o 11、待复核 1 不满足“小节线上方附近或 TAB 内”576、staff 五线内采样 23,760 全为 tuplet；拍号排除 162 保持 `excluded_timesig`），当前 34,833 条已确认（正类 28,782 + other 5,927 + uncertain 124）、待复核 236 条 / 单批 1-b01（tracked 快照 22.9MB，实时见 `state/summary.md`）；`review prefill` 初版生成 32,499 条 kNN 初始建议 / 102 批；pending triage 后重建为 3,091 条 / 16 批，非数字剔除后重建为 236 条 / 1 批（仅建议）；矩阵复核页与逐张页均已验证，`serve` 运行在 8765（独立后台进程，[start_review.cmd](../../tools/training/printed_digits/start_review.cmd) 启动）；报告 `recovery/nondigit_exclusion_report.md`、`recovery/triage_report.md`。
- 未验证/限制：无人工二审签核；抽样纯度是目检估计；truth 对齐 feasibility 是分析结论不是标签；新增 2 个 V 单元无 truth（仅候选池 / 后续人工标注，不进入 truth 评测）；产品侧 X/truth 网格修复未做；本次未跑产品完整 ctest 全量（只跑导出相关测试 + health + strict 门禁）。


## 2026-12-30 22:xx 候选修复 v2 增量盘点（产品 `a19bbe7e` + `7f1b57a5`；基线 `printed_digits_ab_full_v2`）

- **背景**：v1 池 59,578 条中 `tuplet` 25,201 条有 23,760 条是五线内采样（`excluded_nondigit/inside_staff_five_lines`）；三连音数字、小节号、反复次数都印在五条线之外，五线内不该产候选。
- **产品修复**：① 号带左右边界切断的连通域横向恢复（`component_glyphs`，面积 ≤16×、宽高 ≤8×span、须留在带内 ±2px；纵向不恢复）；② 大号粘连两位数字只在候选侧拆分（`split_wide` 仅 `collect_number_training_glyphs` 打开）：整字高 > `glyph_max_height_deg+0.01`、整字 aspect 1.15–2.1、半字高 ≥0.70×、半字 aspect 0.12–1.0、半字模板分 ≥0.60、top1−次名 margin ≥0.10；③ 五线内候选不再导出（非 TAB 候选 bbox 中心落在 staff 五线带内或与带重叠 ≥ 半高即丢弃；`tuplet` 只扫谱线上方带）。
- **36 单元 v2 提取实测**（`build/tmp/training/printed_digits_ab_full_v2/`；product commit `7f1b57a592abcb22983cfaffaed624f23d0386c4`、exe sha256 `42dbf6cf2d4d73951d5d941120127ac8e4a2c8f9cb951d20fe7da3c31761ffa7`、config `621895eb…`、manifest sha256 `a3b57352379a4a1bca2c7ce2b0b611c313d5fe41369d603fa418d85d67a45869`）：**35,687** 条候选 = `tab` 20,790 + `non_tab` 14,897（`printed_measure` 11,780、`repeat_ending` 1,625、`tuplet` 1,271、`multi_rest_count` 214、`tempo` 7）；拍号排除 **1**（原 162，主要是五线内 tuplet）。
- **A/B（同 HEAD `4853b096` 基线 `printed_digits_ab_full_base`，59,595 条）**：`skeleton.json` / `measure.json` / `purify/systems.json` 36 单元 × 3 文件**逐字节一致（0 差异）**，meta/warnings 0 变化；候选 `+213 / −24,121`：新增 189 `printed_measure` + 24 `multi_rest_count`（恢复 53 完整字形 + 目标两位号拆分 154 半字），减少 23,990 `tuplet`、77 `repeat_ending`、39 `printed_measure`、15 `multi_rest_count`；H 类窄条噪声 0；`dups` 422 不变。
- **97 条宽形两位数字（`other` 中 `repeat_ending`）**：真两位号（44/40/84/60/64/06/00/04/09/46/66/99/94/48 等）拆成两个 `printed_measure` 单字候选（seiza 9 对 `+18/−9`、plan_b 仅 3 个恢复 “4” `+3/−3`）；非数字 B/田/副歌/带弧 8 不再拆；`tenkyuu` “64” 等前导 “1” 独立候选 + 后半拆分组成完整三位号。
- **u 组 124**：18 条恢复/并回（12 `printed_measure` + 5 `multi_rest_count` + 1 `tuplet→multi_rest_count`：plan_b “4”、aitsura 2、black_shout 3、ishizue 2、old_man 2、tenkyuu 2、haruhikage 1、kletka 5 个 “4x”），105 条不变（schubert 47 大号/太黑、tenshi 42 视频 page-cut 等），1 条旧 live 缺失（`V/bass/stay_with_me:pm_p3_x156_y62_w11_h21`）；对照图 `recovery/uncertain_changed_before_after.png`。
- **未做/限制**：`build/tmp/training/printed_digits/` 与 `review/` 仍是 v1 快照（59,578 候选 / 34,854 标签 / `excluded_nondigit` 24,347 / `excluded_timesig` 162），迁移到 v2 未执行；v2 的 `timesig_exclusions.json` 只有 1 条；五线内 tuplet 旧标签（23,760 条 `excluded_nondigit`）在 v2 无对应候选；产品 health 7/7 与全量 ctest 未重跑（跑了 skeleton 87 用例/92,314 断言、export 252 断言、format/px/layers/calibration --strict-evidence、git diff --check）。

## 2026-12-30 22:xx v1→v2 live 迁移（能继承尽量继承；已完成）

- **切换**：`build/tmp/training/printed_digits/` 现为 v2（35,687 候选，product `7f1b57a5`，manifest `a3b57352…`）；v1（59,578 候选）整体归档到 `build/tmp/training/printed_digits_v1/`（含旧 `review/`）；`recovery/` 移到新 live。审阅工作区重建 35,687 预览 + contexts（`review prepare`），重启服务 8765（<http://127.0.0.1:8765/>）。
- **迁移规则**：① 同 `candidate_id` 直接继承（标签/排除/待审）；② 旧候选 id 不在 v2 时按同 unit+page 几何映射：同源 IoU≥0.75、跨源同框 IoU≥0.85、同源被新完整字形包含（恢复）、弱重叠 IoU≥0.5，映射后继承原标签；③ 旧宽 `other` 父候选（77 个）拆成 154 个子候选，**不继承 `other`**（避免把真数字当负样本），全部进待复核；④ 五线内 tuplet 的 `excluded_nondigit`（23,760）与 `excluded_timesig` tuplet（161）随候选消失，不转移给恰好重叠的无关候选；⑤ 旧未审（212）保留在 inbox；新拆分/新增候选（166）进待复核。
- **迁移结果**（`review/state/summary.md`）：总 35,687；已标注 **34,721**（正类 28,755：0=2110、1=4797、2=2664、3=3488、4=2132、5=4599、6=2577、7=2638、8=1977、9=1158、X=615；other 5,845；uncertain 121）；`excluded_nondigit` **587**（字母 o 11 + pending1 576）；`excluded_timesig` **1**；待复核 **378**（printed_measure 375、multi_rest_count 2、repeat_ending 1）；kNN 初始建议 377 条 / 8 批（仅建议）。继承统计：labels 同 ID 34,670 + recovered 34 + near_same 8 + near_cross 10 + weak50 3 = 34,725 → 合并去重 4 → 34,721；nondigit 同 ID 587。
- **丢失旧标签 53 条**（旧 34,855 → 继承 34,721 + 待审拆分 77 − 合并 4 + 丢失 53 对账一致）：正类 40（39 数字 + 1 X）、other 11、uncertain 2；其中 45 条在 old-v1 有、HEAD 基线（`4853b096`）已不存在（v1 旧提取 `3ba5c00a`/`42209918` 与 HEAD 之间五降号调号修复改变 header/小节切分与 TAB 裁片原点，如 tenkyuu c124、doukoukai c88/c100 等 TAB 候选位移/少 13 个），8 条为 base 中存在但被 v2 移除的 `tuplet` 碎片（7 other + 1 uncertain；其对应合并/计数候选已由其他旧标签继承，**无正类丢失来自本次候选修复**）。
- **tracked**：`labels/first_pass_20261230_v2.jsonl`（34,721 条 / 22.9 MB）、`nondigit_exclusions_20261230_v2.jsonl`（587 条）；v1 清单保留为历史；`recovery/v2_migration_report.json` 记录 claims/丢失明细；脚本 `recovery/migrate_v1_to_v2.py`。
- **未做**：研究仓未 commit（仍为工作树改动）；未 push 产品；无二审；新增 378 条待复核 + 18 条恢复/并回仍为 uncertain（继承）未改标。


## 2026-12-31 01:01 最终清洗快照

- **数字残片**：原 `uncertain` 全部 97 条更名为 **`digit_fragment`（数字残片）**：被截断、缺笔、只剩一部分的数字字形；不进 11 类正类/主指标，也不进 `other` 负样本。不再设 uncertain 分区；审阅页显示“数字残片”，快捷键 `f`。
- **最终快照**：总 **35,598**；已标 **35,011** = 正类 **28,977**（0=2,156 1=4,825 2=2,667 3=3,491 4=2,203 5=4,600 6=2,616 7=2,638 8=1,994 9=1,172 X=615）+ `other` **5,937** + 数字残片 **97**（tab 14、printed_measure 76、repeat_ending 7）；`excluded_nondigit` 587、拍号排除 0；所有候选均已有确定归类。校验：35,011 + 587 = 35,598。
- **拍号误排除修正**：唯一 `excluded_timesig` 候选 `P/bass/ishizue_no_kakan:pm_p3_x3051_y4507_w11_h28` 经上下文核对是第 117 小节印刷号“117”的首个“1”（拍号事件框 `time_sig_events` 上缘盖到了小节号带），已移入 `1/` 并重跑 `review sync`；`extract.py` 的 `ts_event_center` 现在要求候选中心同时落在该事件所属谱表纵带内，最终拍号排除 0 条。
- **标识**：manifest sha256 **`b486a16c6ccff1102119701a824185e28109942987e79b0bf31f3348dadbb4f8`**；35,011 条标签绑定该哈希；`dataset_meta.json` / `dataset_summary.json/md` / `review/workspace.json` 已同步。
- **桶**：`0–9`、`X`、`other`（原始研究池）、`digit_fragment` 为标签；`excluded_nondigit` 为排除项，不是标签桶，也不进训练与评测；拍号自动排除规则保留，本轮 0 条。
- **tracked**：`labels/first_pass_20261230_v2.jsonl`（35,011 条）、`nondigit_exclusions_20261230_v2.jsonl`（587 条）。
- **历史记录**：v1 快照（34,833）、v2 迁移（34,721，含旧 `uncertain` 121）、旧 `excluded_nondigit` 24,347 等不改写；以本节与 `review/state/summary.md` 为准。
- **未做**：二审与 truth 对齐、`PREREG.md`（发布包已有 `split.json`）、训练 harness 与权重回流；研究仓已提交并推送（`AIAOMR-research`）；产品仓 `origin` 已 push、`hust` 仍落后。

## 2026-12-31 15:40 逐像素冲突修正与 dedup 视图

- **逐像素重复**：对 `clean` 的 16×24 归一化图像做 SHA-256，28,384 行对应 20,984 张唯一图；train 17,983 行 / 13,062 张、test 3,786 行 / 3,099 张、external 6,615 行 / 5,658 张。test 有 1,374 行（36.3%，835 张唯一图）与 train 逐像素相同；external 与 train 为 0。raw `mask_sha256` 与归一化像素哈希几乎等价（train 仅多 1 对碰撞）。
- **6 组同图不同标签**：train 内部 3 组、train/test 跨 split 3 组。逐张核对字形后，train 侧 6 条均与图像不符，已更正为：`P/bass/doukoukai:c100:g1` 5→7；`P/bass/doukoukai:c88:g4` 3→4；`P/bass/doukoukai:c88:g5` 3→5；`P/bass/staff_gallery:c46:g4` 1→5；`P/bass/tenkyuu:c124:g1` 3→5；`P/bass/tenkyuu:c124:g4` 5→0。3 组跨 split 冲突的 test 侧标签（`night_dancer:c20:g5`=5、`black_shout:c136:g6`=5、`black_shout:c103:g3`=0）与字形一致，未改。审阅预览 PNG 移到正确标签目录后重跑 `review sync`；其余标签的 `recorded_at` 保留。仍未二审（35,011 条全部 `unverified_second_review`）。
- **修正后计数**：总 35,598；标签 35,011；正类 28,977（0=2,157 1=4,824 2=2,667 3=3,488 4=2,204 5=4,601 6=2,616 7=2,639 8=1,994 9=1,172 X=615）+ `other` 5,937 + `digit_fragment` 97；`excluded_nondigit` 587；拍号排除 0。manifest sha256 仍为 `b486a16c…`；labels sha256 变为 `4005293811c65729cadbd1ed90119c0f100a74fdfaa5b4c4d328f5e5d83edc10`。clean train 逐类计数变为 0=1,417 1=3,269 2=1,533 3=2,019 4=1,126 5=3,089 6=1,510 7=1,611 8=1,227 9=712 X=470；test/external 不变。
- **dedup 视图**：新增 `dedup/` 与 `printed-digits-dedup.zip`。按归一化 16×24 像素哈希分组，每组保留一行；同一图跨 set 时按 train → test → external 优先，保留最早 set 中最小 `candidate_id`。train 13,062、test 2,264（只含 train 中没有的 P 留出图）、external 5,658，共 20,984 张唯一图；无精确重复图跨 set。丢弃：train 4,921、test 1,522、external 957；test 的 class 1 从 715 行降到 84 行，class 7 从 431 降到 181，X 从 126 降到 74。dedup 是未见字形评测与去重训练消融的次级视图，`clean/` 仍是自然分布主视图。
- **发布**：original / clean / combined 已按修正标签重建，并新增 dedup 包；四个 zip 与四个 `.sha256` 上传到 GitHub Release `dataset-2026-12-31`。发布说明记录 6 条标签修正与 1,374/835 的精确重合。
- **未做**：二审与 truth 对齐、`PREREG.md`、训练 harness 与权重回流；本轮只修标签、补 dedup 视图并重发数据。


## 2026-12-31 16:25 逐字灰度重提取与发布

- **动机**：二值 mask 归一化会抹掉页面灰度与抗锯齿，且印刷字形在不同歌间天然复用，导致大量逐像素重复；数据层应保留灰度，不再由产品当前二值分类器输入反推数据形态。
- **产品改动**：产品 commit `caf03306`（已推 `origin`）使 `--dump-training-glyphs` 在保留二值 mask/context 的同时，为 TAB 与非 TAB 每个候选追加同 bbox 的 `gray/*.png`（来自 `tab_input` / skeleton 工作灰度页；ink 暗、纸亮；原尺寸），JSON 增加 `gray_path`、`gray_polarity="ink_dark"`，两类导出升 `schema_version=3`。C++ measure/skeleton 全量单测通过（132 用例 / 4,929 断言；87 用例 / 92,356 断言）。研究仓 `extract.py` 0.4.0 兼容 v2/v3：v3 校验 `gray_path`、灰度 PNG 尺寸 = bbox、`gray_polarity`，并记录 `gray_sha256`。
- **重提取与候选池冻结**：36 单元全量重提取（产品 `caf03306`、exe `1a3091fd…`、extract 0.4.0、schema 3）得到 **35,687** 个未标候选；其中 35,598 个与已发布池 ID 完全一致，另有 89 个新增（88 个窄 `printed_measure` + 1 个 `repeat_ending`，主要来自 V 单元）不在此前标签/排除中。为不把未标候选塞进已冻结池，按旧池 35,598 个 candidate_id 冻结 manifest 并剪掉这 89 个的 raw 文件；这 89 个暂不纳入本快照，待单独审核。
- **标签迁移**：35,011 条标签值、逐类计数、`recorded_at` 不变，仅重绑 `manifest_sha256`、`product_commit`、`product_exe_sha256`、`mask_sha256`、`export_schema_version=3`；587 条排除清单不变。manifest sha256 `ad8e05e035e756bebffddb650e6bbe66dd6ded5cb8d0a5d1382da156c0075e5b`；labels sha256 `1f265f091718db36d40f8a15e1bc00be39b1709459578ab9604ba0cd13ba8fe1`。仍为首轮标签、未二审。
- **clean 改为灰度归一化**：`gray/` 先反相为 ink-bright（保留抗锯齿与页面灰度/噪声），再按原 16×24 area-average letterbox + 5-tap blur + uint8 量化；总 28,384、逐类计数与 split 不变。精确重复大幅减少：train 17,983 行 → 17,420 唯一图（重复 563 行）；test 3,786 行 → 3,778 唯一图，其中与 train 逐像素相同仅 **8 行 / 7 张唯一图**（V 0）；此前二值快照为 1,374 行 / 835 张。说明逐像素重复主要由二值化抹平差异造成，灰度显著降低但未完全消除。`clean` 是数据层灰度输入，不保证等于产品当前二值分类器输入。
- **dedup 视图（灰度）**：每张唯一归一化图一行；train 17,420、test 3,771（只含 train 中没有的 P 留出图）、external 6,615，共 **27,806**；丢弃 train 563、test 15、external 0；无精确重复图跨 set。`dedup/` 仍为未见字形评测与去重训练消融的次级视图。
- **发布**：original（120.1 MB，raw 含 `gray/`）、clean（10.5 MB）、dedup（10.5 MB）、combined（144.9 MB）重建并刷新 GitHub Release `dataset-2026-12-31`；发布说明更新 manifest/labels hash、产品 commit、灰度快照与精确重复新数字。
- **未做**：对 89 个新出现未标候选的审核/纳入；二审与 truth 对齐；`PREREG.md`、训练 harness 与权重回流。
