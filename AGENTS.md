# AGENTS.md

AIAOMR 的独立研究 / 离线训练仓库，与产品仓 `AIAOMR` 同级（本机默认 `../AIAOMR`，远端 <https://github.com/aleksey-45/AIAOMR>）。本仓用 Python（dev-only）做数据盘点、truth 对齐与人工复核、特征与模型实验、校准/拒认、评测和论文；产品运行链是纯 C++20（`recognition → purify → skeleton → measure → assemble → writers`），不依赖 Python、sklearn 或运行时外部模型文件。

**本文件只留操作摘要与已核实的陷阱，细节以 `docs/` 和任务 README 为准。** 动手前必读：[README.md](README.md)、[training_spec.md](docs/spec/training_spec.md)、[product-research.md](docs/contracts/product-research.md)、[tools/training/README.md](tools/training/README.md)；若改动产品侧导出或 C++ 推理，先读产品仓 `AGENTS.md`（`../AIAOMR/AGENTS.md`）及其 `docs/architecture/` 规范。

## 1. 双仓边界（强制）

- **本仓负责**：训练规范与契约（`docs/spec/`、`docs/contracts/`）、研究计划 / outline / 文献笔记（`docs/research/`）、训练/导出后处理/标签对齐/评测脚本（`tools/training/`）、文献清单（[literature/README.md](literature/README.md)）、实验产物与论文材料。
- **产品仓负责**：C++ 六层运行链与测试、`assessment/`（原图、`expected/`、`truth/`）、`--dump` 与显式 glyph 导出、产品侧基准与案例证据（`omr_benchmark`、`omr_case_studies`、`figures/blsme` 等）、最终选中模型的 C++ 推理与嵌入权重（`<model>_weights.inc`）、阈值 calibration registry 与 health 门禁。
- **本仓不重写候选/几何**：不在 Python 里重实现 TAB 弦带/数字块分割、连通域候选生成、skeleton 印刷号链或 staff 候选检测。候选必须来自产品层内同一条代码路径的显式导出。
- **共享单一事实源**：归一化/画布、类别顺序、dump schema、模型 manifest 版本、特征/推理 parity。训练侧 Python 特征只是产品 C++ 的镜像，必须用固定 mask → 期望画布/输出的 golden 测试锁住，不能各写一套。
- **产品侧最小侵入**：产品仓里只允许与导出契约、最终模型 C++ 推理/嵌入直接相关的改动，单独成 commit，不夹带研究实验代码或大 JSON。

## 2. 数据、标签、许可红线（强制）

- **禁止用模型预测当标签**：dump 里的 `evidence.label`（如 `"A:12"`、`"X"`）、`confidence`、`printed`、`count_digit`、`multi_rest_count`、模板分数都是产品当前输出/判定。它们最多作 B0 基线对照或隔离的调试字段，**绝不能作为训练标签或默认特征**。标签只能来自产品 `expected/`、`truth/`（只读）的空间对齐 + 人工复核。
- **导出物不携带 truth**：产品 → 研究的导出默认关闭、显式开启（不用环境变量暗门）、只读（不改产品判定/阈值/正式输出），只写受控目录。记录字段至少含 `schema_version`、`product_commit`、`product_exe_sha256`、`dump_schema_version`、`feature_version`、`unit`、`page`、来源、单字 bbox 与坐标系、mask/crop 引用。truth、split、标签、hard-negative 规则都在研究仓离线产生。
- **内部语料与原图默认不入库、不公开；printed-digits 已获 owner 例外**：产品 `assessment/P` 属 `internal-only`、`assessment/V` 仅本地；`truth`、V 帧、未裁剪的整页原件、内部模型权重等仍不进 git。2026-12-31 owner 批准 printed-digits 发布单字 mask 与 page context，按 MNIST 式发布并使用 CC BY-SA 3.0；发布包在 `build/tmp/training/printed_digits/release/`，已上传 GitHub Release `dataset-2026-12-31`。其他任务的图像公开仍需单独确认。
- **产物目录与入库纪律**：训练特征、CV 预测、日志、图、中间模型只写 `build/tmp/training/<task>/`（已忽略）；内部权重放 `models/internal/`（已忽略）；人工复核标签（candidate_id → label、复核人/规则、日期）可放 `tools/training/<task>/labels/` 入库，**但不放裁片图片**。
- **公开/合成数据单独标源**：TMNIST、Chars74K EnglishFnt、OFL 字体渲染等记录来源、许可、SHA256，下载到 `data/public/` 或 `build/tmp/`；**字体二进制不入库**，公开集只作补充训练（标明来源）或外部验证，不与内部主表混报。
- **`.gitignore` 已补齐但仍须审查暂存区**：已忽略 `data/internal/`、`models/internal/`、`data/public/`、`build/`、`.venv/`、`*.log`、`literature/papers/*.pdf`、字体二进制（`*.ttf`/`*.otf`/`*.ttc`/`*.otc`）和模型/缓存扩展名（`*.pkl`/`*.joblib`/`*.pt`/`*.pth`/`*.ckpt`/`*.onnx`/`*.npz`）。即便如此，每次提交前仍看 `git status --short` 与 `git ls-files`，不无脑 `git add -A`（尤其 `.png` 裁片、`labels/` 之外的内部数据不会自动被扩展名规则挡住）。
- **权重可发布性单独确认**：用内部受限语料训练的权重默认不可公开。公开权重优先只用公开/合成数据训练，发布前确认数据/字体许可链；代码许可为 Apache-2.0（[LICENSE](LICENSE)），第三方论文/字体/外部系统（Audiveris AGPLv3、homr AGPL-3.0 + CC BY-SA 4.0 权重等）遵守各自许可。
- **不改历史证据**：不改产品 `archive/`、原图、`expected/`、`truth/`、产品判定；本仓历史报告/已归档正文不为迎合新结论而改写，新结论另起带日期的报告并写清基线。

## 3. 已对照代码核实的口径陷阱（必读）

### 3.1 候选、逻辑值与坐标

- **逻辑 `printed` 不是实际 glyph**：`expected/measure.json` 的每个 cell 都有 `printed`（逻辑小节号整数，如 1..65），`expected/skeleton.json` 的 `systems[].printed` 是该系统覆盖的小节号列表（如 `[1, 2]`）——它们都不是谱面上实际印出的小节号字形。`display_model`（如 `none`、`compressed_all`）只描述显示/压缩方式。计划里 P 的 1,954 逻辑 printed cell / 4,560 逻辑数字**不能当样本**。
- **TAB 单字训练候选从 `--dump-training-glyphs` 取，不用旧块框**：旧 `<dump>/measure/measure.json` 的 `evidence` 只给整块 `TabBlock.box`（两位品数 `12` 共用一个框）和产品预测字符串 `label`（如 `A:12`）——既不是单字框，也绝不可当训练标签。产品 commit `d0a1d169`（已推 `hust`/`origin`）已实现显式只读开关 `--dump-training-glyphs <dir>`：直接导出进入分类管线的**每个非括号 `Candidate` 自身的精确框和单字二值 mask PNG**（即 `GlyphClassifier` 的真实输入域），并在 `schema_version=3`（2026-12-31 起）追加同框的 `gray/*.png` 灰度字形（来自 `tab_input` 灰度页，ink 暗纸亮，保留抗锯齿），按 `(line, x, y)` 排序编号。禁止把块框等分或在 Python 里投影切字冒充正式单字。
- **非 TAB 宽版候选已从 skeleton 单字导出落盘（不再只有 `BoxPrinted` 整数）**：产品 `94217ca0` + `dcf1db72` 已实现 `--dump-training-glyphs <dir>` 的非 TAB 部分（写 `<dir>/nontab_items/*.json`、`<dir>/nontab_masks/*.png` 与（`schema_version=3` 起）`<dir>/gray/*.png`，`source_group="non_tab"`）。其中 `printed_measure` 取自 `number_tokens` 的 `Token.glyphs`（含未读出单字）、`multi_rest_count` 在 `has_multirest_bar` 粗条门内取宽候选（优先级在 `printed_measure` 之前，避免计数字被通用号带吸走）、`tempo` 取 `marks.tempo_text`（`bpm>0`）区域连通域、`repeat_ending` 取 `marks` 同源 `text_band` 小文字带、`tuplet` 取谱线上方带（`staff_top−2.6..−0.35deg`）宽邻域候选（`7f1b57a5` 起不再扫谱表内腔；产品无专用三连音数字检测器，碎片预期较多）。逻辑 `printed` 整数绝不进候选。详见 [product-research.md](docs/contracts/product-research.md) §2.2。
- **训练候选导出覆盖未判读难例，不带产品预测标签**：`blocks.cpp` 会把没通过 `mute_gate` 的 `x_like` 候选直接丢掉（`continue`，不进 `blocks`/`evidence`）。`--dump-training-glyphs` 在分组与分类之前（共享 `prepare_tab_candidates`）导出全部非括号候选，因此未判读难例和候选 `x` 都会进数据集；导出 JSON **不含产品 `label`/`value`/置信度**。
- **Rect 与坐标系约定**：产品多数 dump 的 `bbox` 是 `[x, y, x1, y1]`，但 `measure/staff.json` 的 `box` 历史上是 `[x, y, width, height]`（见 `include/aiaomr/common/api.hpp` 的 `rect_to_json` / `rect_size_to_json`）。且坐标可能是 purified page、原图 page 或 cell crop 局部坐标。**新导出格式必须显式带 `coord_space` 和源图标识/尺寸**，每个 bbox 解析函数按 schema 明确区分两种矩形，禁止混用；`--dump-level json` / `eval` 不一定写出对应 PNG（见下条）。
- **dump 目录与层级**：在产品仓根目录运行 `aiaomr run ...`（`--config` 相对产品仓根解析）。`--dump` 在 CLI11 中是 `expected(0, 1)` 的选项：裸 `--dump` 用默认 `<out>/dump`，训练导出**必须显式传路径**（如 `--dump build/tmp/dump/<run>`），并加 `--no-review`、按需 `--provider stub --stub-path ...`（禁止真实网络/API 密钥）。落盘位置：`<dump>/skeleton/skeleton.json`（cell 的 `printed`/`multi_rest_count`/`box`）、`<dump>/measure/measure.json`（TAB `evidence`）、`<dump>/measure/staff.json`（符头等，注意矩形约定不同）、`<dump>/purify/annotations.json`；`--dump-level` 默认 `full`，`json`/`eval` 只保留部分 JSON、不产全部图。
- **不破坏既有 JSON 契约**：`skeleton.json` 与 assemble 模型 JSON 等是对外稳定契约（产品 `src/skeleton/api/json.cpp`、`include/aiaomr/assemble/api.hpp` 有逐字节稳定要求）。新增训练导出优先写**独立导出目录/文件**（如 `--dump-training-glyphs <dir>` 下的 `cells/` 与 `glyphs/`，`schema_version=1`），不往既有 JSON 里随手塞字段导致旧 hash / golden 测试漂移。
- **分层与可访问性**：`Glyph`/`Token` 在 `src/skeleton/system/printed/`（skeleton 内部），`TabBlock.glyph_boxes` 在 `src/measure/tab/`（measure 内部）。导出逻辑写在**各层自己的实现/dump 代码**里，通过层 public API 的可选导出结果或独立导出函数暴露；禁止跨层 include 内部头（产品 `check_layers --strict-submodules` 会拦），禁止在 `cli/` 里写检测/几何业务逻辑。

### 3.2 归一化、特征、类别与获取链

- **分辨率是否够用的诊断探针（2026-12-30，无标签只读探针，非 PREREG 正式主结果）**：① 导出的 `glyphs/*.png` 与 `nontab_masks/*.png` 保存的是**原始分辨率单字二值 mask**（未预缩到 16×24），后续任何分辨率/HOG 消融都能在 Python 离线现算，**无需重跑 C++ 提取**。实测原始字高中位数：`tab` **34px**（85% 原高 >24px，确实在下采样）、`printed_measure` **29px**、`tuplet` **23px**（多在 24 以下属上采样）。② 23 个 Windows 字体跨字体留一模板余弦测试（`0–9`+`X` 合并大小写）：`16×24 blur` macro-F1 **98.64%**（X recall 95.65%），`24×32 noblur` **99.31%**（X recall 97.83%），`32×48` 约 **98.92%**——干净字体跨域下 16×24 并不严重欠分辨率。③ 真实语料抗形变探针（±1px 位移/±6% 缩放/±粗细扰动，1500 个不同真标本库检索自身原标本）：逐像素向量 `16×24 blur`→`32×48 noblur` 在 P TAB 上 self-top1 几乎不变（**27.7%→26.9%**）、V TAB 为 **27.7%→33.9%**；而整体 L2 归一的 **HOG(32×48, cell 4)** self-top1 达 **P 57.9% / V 53.5%**——说明真实谱面判别瓶颈更多在**逐像素对齐对粗细/小位移/模糊敏感**，而不是像素网格本身；HOG 类方向特征值得作为预设特征消融行。`B` 被余弦误收为 `8` 在各分辨率（16/24/32）下都存在，主因是模板库无 `other` 负类原型且 `B`/`8` 墨团重合度高，**不是靠提分辨率解决的，要靠监督判别边界/拒认门**。
- **当前产品归一化是 16×24，不是 32×48**：TAB（`src/measure/tab/tab_glyphs.cpp`、`tab_glyphs.hpp`）与 skeleton printed（`src/skeleton/system/printed/chain.hpp`）默认画布均为 **16×24**。TAB 管线：二值墨迹 mask（墨=1、纸=0）→ 保长宽比 area-average letterbox 到 16×24 居中（pad 0）→ 5 抽头可分离高斯模糊（系数 `1/16, 4/16, 6/16, 4/16, 1/16`，边缘复制，σ≈0.8）→ L2 归一。契约里 `32x48` 只是示例；`16×24`/`24×32`/`32×48` 与 HOG 是实验特征对照，须与 B0 产品路径区分，冻结时写死 `feature_version`。
- **统一任务 = `0–9 + X` 共 11 类，一起算一起训练**（owner 2026-12-30 拍板）：`class_order = ["0","1","2","3","4","5","6","7","8","9","X"]`，索引 `0..9` 对应数字、`10` 对应 `X`（与产品 `kMuteLabel=10` 对齐）。主指标在 11 类标签空间上一起算（如 11 类 macro-F1），同时报 `X` 的 per-class recall/precision 作分层观察。`X` 是真实正类，**绝不进 `other`**；拍号排除（走独立 `timesig_digits` 路径，产品 `tools/font_timesig_digits.py` 是 BLSME 拍号模板研究、不是本任务数据源）。
  - **拍号排除的精确口径与离线屏蔽（已落地）**：拍号**既不标 `0–9/X`，也绝不标 `other`**（拍号的 `4/3/6` 字形本身就是真数字，当 `other` 会教模型拒认真数字；也不是“看不清”，审计中单列 **`excluded_timesig`** 排除统计）。原始 `manifest.jsonl` 保持只读候选全集不预删；[extract.py](tools/training/printed_digits/extract.py) 每次运行同时产出独立的 **`timesig_exclusions.json`**（`compute_timesig_exclusions` / `write_timesig_exclusions`）：**只读产品 `skeleton.json` 现成的拍号框**（`meta.signature_glyphs` 中 `kind="time"`、`meta.time_sig_events`、以及 staff row 自身 `lines` 上下界内 `[clef_key_right, time_right]` 首部拍号区——用 `time_right` 不用 `header_right`，避免误伤紧跟的音符），不自己重写拍号检测几何。坐标纪律：`tab_input` 局部 bbox 必须加 `tab_box` 偏移换算成 `skeleton_virtual_page` 再比较（直接拿局部 y 比页面 y 会误伤真数字，已有测试守住），`skeleton.json` 的 `page`（1 起）转 0 起与清单对齐。当前结果：v1 命中 **162 个**（`tuplet` 161 + `printed_measure` 1）；v2 候选修复后提取时命中 **1 个** `printed_measure`，但核对后它实际是 `P/bass/ishizue_no_kakan` 第 117 小节的印刷号“1”（`time_sig_events` 的框盖到了拍号上方的小节号带），已纠正为标签 `1`；`ts_event_center` 现在额外要求候选中心落在该事件所属谱表纵带内。最终拍号排除 **0** 条。`tab` 为 0（产品首格已用 `tab_clef_cut_x` 裁掉左侧 TAB 谱号/首部区；`mr`/`re`/`tp` 为 0；新增 `V/bass/nan_hai` 贡献 8 个 tuplet 命中，`tokyo_flash` 0 个）。
  - **来源分组口径（owner 2026-12-30 拍板：`source_group` 二分）**：`source_group` 只分 `tab` 与 `non_tab` 两组，**仅用于分层统计、样本权重对照与分层评估**；细 `source`（`tab`/`multi_rest_count`/`printed_measure`/`tempo`/`repeat_ending`/`tuplet`）只作追溯元数据。**二者均不作为模型输入特征**（防“非 TAB 不输出 X”捷径）。训练是**一个模型 11 类一起训**，train/holdout **按 unit 切分**（绝不按 `source_group` 切分，同一 unit 所有来源进同一 split）。
  - **来源相似性与池化的统计配套**：主指标 11 类 macro-F1（报 `tab`/`non_tab` 分层附表与 `n`）；用 unit 级 CV 的 **Domain AUC**（`tab` vs `non_tab` 域判别器）检验“两组字形高度相似”假设；做**自然池化 vs 组平衡 `sample_weight`** 消融（权重只在训练折内算，测试集保持自然分布）；CI 用**按 unit 聚类 bootstrap**（不按单字 bootstrap，防字体/页面相关导致区间虚窄）；极小样本格用 Wilson 区间或只报描述统计，标探索性。
  - **X 漏检根因与修复（更正早前“弦线未断”的错误猜测）**：谱面上的 `x` **也是独立连通域，弦线在 `x` 处正常断开**（放大裁片已目视确认）。旧代码漏 X 的真实原因是 `is_mute_candidate` 尺寸下限 `0.55×0.65` 弦距只按粗体 `X` 设定，漏掉 alphaTab 细体小 `x`（`~0.49×0.56` 弦距），且 `filter_slide_candidates` 未豁免 `x_like`（`w/h≈0.9` 易撞 `slide_width_ratio=0.90`）。产品 commit `d0a1d169` 已把候选包络改为宽 `0.42–1.05`、高 `0.48–1.05` 弦距、双向宽高比 ≤1.35、面积 ≥`0.06` 弦距²，并豁免 `x_like` 滑音剔除；A/B 实测 `tab_mute`：`plan_b` 0→335（真值 335）、`yuushinron` 0→17（真值 17）、`go_go_maniac` 0→112（真值 117），`kletka`/`night_dancer`/`hanabi` 的 `.gp` 逐字节不变。
  - **后续贴标签时的 truth 陷阱（2026-12-30 审计更新）**：`expected/measure.json` 丢失 `dead`/`Muted`（把 X 写成普通 `fret`，`fret=0` 206 个、`fret>0` 390 个），`truth/<id>.gp` 只是无音符结构 stub；`load_measure_truth_json`/`gp7_truth.py` 也不传 dead/Muted，评分只按 `(string, fret)`。**此外 truth 网格与当前产品输出不一致**：6 个单元 expected 格数 ≠ 现提取 cell 数（aitsura 136→130、black_shout 162→163、go_go_maniac 254→248、tenkyuu 215→213、yuushinron 102→97、plan_b 232→230），其中 5 个含 X，**515/598 个 X 位置落在 cell_index 不可靠单元**；`printed` 多为 0。只有 4/16 单元有 truth layout；`old_man_and_sea` truth 仅 17/58 格；连音是否印出改变 572 个期望字形且各单元最佳假设不同。**truth 预标前必须先做逐单元网格审计并冻结 tie / repeat-ending x 口径，禁止改 `expected/` 迎合当前产品**；X 真值必须直接读 `truth/<id>.json` 的 `notes[].dead` 或 GPIF Muted，不能拿 expected 的 fret 当数字标签。
- **`other`、数字残片 `digit_fragment` 与负样本**：
  - `other` 只收 truth 覆盖内、实际进入分类器、形状上可分且不匹配任何真符号的候选；上下文/几何（原尺寸、位置、并块、弦线）可拒的不塞给 `other`。
  - 拍号、休止、符头、括号、符干、真实 X 都不是数字负样本；括号在 TAB 已由产品剥离。误检的真数字是 hard positive，绝不能标负。
  - `digit_fragment`（数字残片，原 `uncertain`，2026-12-30 晚 owner 指示更名）：被截断、缺笔、只剩一部分的数字字形；不进 11 类正类训练/主指标，也不进 `other` 负样本。**不再设 `uncertain` 分区**；人类复核给每个候选确定标签（暂放 `deferred` 可以，但最终要定）。
  - hard-negative mining 只用**训练折**的 false accepts；测试负样本独立标注、不参与 mining。
- **划分与防泄漏**：外层按 unit/page 分组（printed digits：P 上 unit LOO 或 grouped CV + 预锁 2–3 个 P holdout，V 整体外部测试单独报；staff：5 个干净 truth 单元 leave-one-unit-out，见 §5）。同一 unit 的所有来源与 C0–C4 版本只出现在同一个 split。标准化、校准（Platt/isotonic）、超参、阈值、类别权重只在训练折/内层 CV fit。test 只在选择完成后跑一次；看过 test 后的任何改动标 `exploratory`。禁止随机按字形 50/50 切分。
- **获取链 C0–C4 与 `transform.py` 陷阱**：产品 `tools/assessment/protocols/transform.py` 是**页面级**扰动，其中 `scale_070`（0.70x）、`rotate_p2deg` 等 `geometry_preserving=False`，像素坐标已经改变，不能直接拿原 truth bbox 裁字。本研究 C1–C4 要求 truth 坐标可映射（推荐 C1 降采样后再放大回原画布尺寸以保持坐标系、C2 重压缩、C3 模糊+低对比/噪声、C4 谱线/笔画粗细变化），必须保持坐标映射可验证、固定 seed（按 `seed + unit + page + condition` 派生），pilot 后把参数冻结进 `PREREG.md`。旧 mild photometric（亮度/对比度 ±10%）实测 head recall 100%、无 headroom，不能拿它冒充退化有效。受控条件与自然 P/V、`tenshi` 压力集分开报，不合并成一个平均分。
- **两篇论文的模型名册不同，别混**：
  - staff（[staff_omr_plan.md](docs/research/staff_omr_plan.md)）固定 **8 个** candidate-level 模型：B0、LR、Linear SVM、RBF SVM、kNN、RF、HistGBDT、MLP（1 hidden）。Core 5 人重点审（B0、LR、RBF SVM、HistGBDT、MLP），AI-owned 3 同 harness 跑 + 抽检（Linear SVM、kNN、RF）。CNN 默认不做（若做单独列组）。
  - printed digits（[printed_digits_plan.md](docs/research/printed_digits_plan.md)）名册表格编号 **1–9 共 9 行（含 B0）**：B0、LR、Linear SVM、RBF SVM、kNN、DT、RF、HistGBDT、MLP——比 staff 的 8 行多了 **Decision Tree**（计划正文简称的“经典 9”指这 9 行含 B0，不是 B0 之外再有 9 个）；另加 **CNN 单列**（LeNet-5 / 轻量 CNN / VGG16 或 ResNet-18）。
  - 共同纪律：同候选、同特征表、同划分、同调参预算、3 seeds；每个模型都调参，RF/MLP/CNN 不当稻草人；不因结果差删模型。
- **速度、成本与文献证据口径**：
  - candidate-level Pareto 只在同一 runtime 内比延迟（Python/sklearn/ONNX 彼此比）；B0 C++ 延迟单列或同 harness 复算后入图；`labels`（标签预算）成本轴与延迟成本轴不混。
  - 系统级耗时必须同硬件实测 `page → .gp` 端到端（含 decode/purify/skeleton/staff/measure/write），报冷/热启动与 p50/p95；不能把 purify-only 等单层耗时（如 kletka 389→246ms）与外部系统整页耗时放一张表。
  - [llm_omr/README.md](docs/research/llm_omr/README.md) 已核实：Cecilia 论文的 `27.73` 是 token 长度比**不是速度**，文中明确无 GPT API 延迟/成本数据；kletka 的“约快 76×”是朋友外部单次测量（约 2 分钟含启动）对本仓 3 次 wall（1.62/1.50/1.59 s）的粗对照，不是受控 benchmark。引用时必须带这些限定。

## 4. 当前真实状态与环境（2026-12-30 核实）

- **最新清洗状态（2026-12-31 15:40）**：最终候选 **35,598**；首轮标签 **35,011**（正类 28,977 + `other` 5,937 + **数字残片 `digit_fragment` 97**）；`excluded_nondigit` 587；拍号排除 0（唯一误命中已纠正为标签 `1`）；所有候选均已有确定归类。2026-12-31 15:40 修正 6 条逐像素重复冲突的 train 标签（`doukoukai` 3 条、`staff_gallery` 1 条、`tenkyuu` 2 条），正类总数不变，逐类变为 0=2,157 1=4,824 2=2,667 3=3,488 4=2,204 5=4,601 6=2,616 7=2,639 8=1,994 9=1,172 X=615；labels sha256 `1f265f09…`。原 `uncertain` 全部 97 条迁入 `digit_fragment`，不再设 uncertain 分区；`digit_fragment` 不进 11 类正类/主指标，也不进 other 负样本。**2026-12-31 16:25 灰度快照**：产品 `caf03306` 导出逐字灰度（schema 3），重提取并按已发布 35,598 候选 ID 集合冻结（新 exe 另产出 89 个未标候选未纳入）；manifest sha256 `ad8e05e0…`；标签按新 provenance 重绑，labels sha256 `1f265f09…`，标签值与逐类计数不变；`clean`/`dedup` 改由 `gray/` 归一化，精确重复大幅减少（`clean` test/train 重合 8 行 / 7 张唯一图；dedup train 17,420 / test 3,771 / external 6,615 共 27,806）。快照 `labels/first_pass_20261230_v2.jsonl`（35,011 条，含 6 条冲突修正）。历史记录中的 `uncertain`、34,721/34,833 等为旧状态。
- **发布包（2026-12-31，MNIST 式，已发布）**：`original/`（全量首轮池 35,598）、`clean/`（11 类正类 28,384：train 17,983 / test 3,786 / external 6,615）与 `dedup/`（每张唯一归一化 16×24 图像一行：train 17,420 / test 3,771 / external 6,615，共 27,806；无精确重复图跨 set）已生成于 `build/tmp/training/printed_digits/release/printed-digits/`，压缩包在 `release/dist/`（4 个 zip + 4 个 `.sha256`）；数据/标签协议与 MNIST 相同，采用 **CC BY-SA 3.0**；图像可公开，发布包含单字 mask 与 page context，不含产品 `dump/`、truth、V 帧或整页原件。已修复 6 条逐像素冲突标签，并以逐字灰度导出重建 release；`clean` 中 P 留出与训练 P 仅 8 行 / 7 张精确重复图（灰度保留了页面噪声与抗锯齿），`gray_sha256`/`mask_sha256` 保留用于双口径报告；`dedup` 是未见字形评测与训练消融的次级视图。重建：`python -m tools.training.printed_digits.export_release`。发布格式见 [release plan](docs/research/printed_digits_release_and_training_plan.md) §5.1；数据包在 [GitHub Release](https://github.com/aleksey-45/AIAOMR-research/releases/tag/dataset-2026-12-31)。

- **仓库状态**：研究仓已建 GitHub 公开仓库 `origin = git@github.com:aleksey-45/AIAOMR-research.git`（<https://github.com/aleksey-45/AIAOMR-research>），`master` 已推送；产品仓 remote 为 `origin = git@github.com:aleksey-45/AIAOMR.git`、`hust`，`origin` 已推送、`hust` 仍落后。引用产品侧证据优先用 GitHub 固定链接（如 `https://github.com/aleksey-45/AIAOMR/blob/master/...`）。
- **代码与脚本现状（2026-12-30 清洗阶段）**：已有 [extract.py](tools/training/printed_digits/extract.py)（全量 `tab` + 宽版 `non_tab` 候选提取、context 校验与清单构建）、[merge_units.py](tools/training/printed_digits/merge_units.py)（只提取新增单元并合并进主清单/现有审阅工作区，保留旧候选与人工标签）、[review.py](tools/training/printed_digits/review.py)（审阅工作区：`prepare/status/sync/serve/prefill`；矩阵复核页按初始标签分组、每批 336（28 列 × 12 行），点异常改标 + “通过本批”才确认；`contexts/` 红框上下文；`/classic` 逐张页；资源管理器拖拽仍有效）、[test_extract.py](tests/test_extract.py)（23 项）、[test_review.py](tests/test_review.py)（11 项）、[test_export_release.py](tests/test_export_release.py)（4 项：dedup 规划与逐像素标签一致性）、`pyproject.toml`、`requirements*.txt`；本仓独立 `.venv` 内 `ruff` 与 `pytest`（**38 passed**）通过。审计报告见 [printed_digits_dataset_audit.md](docs/research/printed_digits_dataset_audit.md)。v1 快照（2026-12-30 19:16；live 已于 22:xx 切到 v2，见下）：已确认 **34,833** 条（正类 28,782 + `other` 5,927 + `uncertain` 124；tracked 快照 `tools/training/printed_digits/labels/first_pass_20261230.jsonl` 34,833 条 / 22.9MB；未二审；实时以 `review/state/summary.md` 为准）；待复核 **236** 条（单批 `1-b01`，全部 suggest=1：printed_measure 234 + multi_rest_count 2）；`excluded_timesig` **162**；非标签排除 `excluded_nondigit` **24,347**。**2026-12-30 pending triage**（历史）：5,170 用 16×24 Hamming 对 26,456 个正类模板匹配，`d_pos>50` 的 2,079 条移到 `other`；保留 3,091 条按新最近邻建议重排为 16 批，批次内按 `d_pos` 升序。`state/triage.jsonl` 只用于排序/展示，不是标签；`other` 页按 triage 排序（高 margin 短名单在前，modal 显示匹配建议）。报告 `recovery/triage_report.md`。**2026-12-30 非数字剔除（owner 指示）**：新增非标签目录 `excluded_nondigit/`（不计 0–9/X、不计 `other`、不计未审阅）；剔除 24,347 条 = 英文字母 o/O 11（原误标 0；不当 0 也不当负样本）+ 待复核 1 中不满足“小节线上方附近或 TAB 内”者 576 + staff 五线内采样 23,760（全部是 tuplet：23,758 原 other + 2 原 X；161 条拍号排除保持 `excluded_timesig`）；待复核 1 保留规则 `tab 或 (above 且 |dx|<=60)`（`dx`=bbox 中心 x−最近小节起点，`above`=bbox 底边 ≤系统顶线+1），保留 236 条中 79 条 `P/guitar/plan_b` 细条仍疑似非数字、待 owner 过目。清单 `state/nondigit_exclusions.json` + tracked `tools/training/printed_digits/nondigit_exclusions_20261230.jsonl`；备份 `recovery/before_nondigit_exclusions/`；报告 `recovery/nondigit_exclusion_report.md`。**`other` 现 5,927 条仍含大量 O 形/符号，不得整池当负样本**。`state/suggestions.jsonl` 的 kNN 初始建议（当前 236 条 / 1 批）**不是标签**，须矩阵复核通过后才进 `labels.jsonl`；未预标 0。审阅台性能：overview 缓存 + 矩阵改标增量更新（实测 ~60ms/次）；后台同步与“保存”走内存快照（~0.3–0.6s）而非重读 manifest/重扫目录；批量通过不逐条写历史；目录扫描用字符串路径（59k 文件 ~0.2s）；HTTP/1.1 keep-alive。矩阵页键盘：方向键移动选中框、`0–9`/`X`/`o`/`u`/`d` 直接归类选中项、`Enter` 大图、`PageUp`/`PageDown`（或 `[`/`]`）翻页/翻批次。**尚未创建**（后续）：`tools/training/common/`、`train.py`、`export.py`、`split.json`、`PREREG.md`、正式二审标签与二审工具。
- **产品侧导出进展**：统一开关 **`--dump-training-glyphs <dir>` 已同时实现 TAB 与宽版非 TAB 单字候选只读导出**（产品 `d0a1d169` 实现 TAB 与 X 候选包络修复，`94217ca0` 增加 `non_tab` 五细源，`dcf1db72` 将 `nontab` 的 `page` 字段对齐为与 `skeleton.json` 一致的 **0 起**（`system`/`system_index` 为 1 起），`3ba5c00a` 为两类导出增加 `contexts/*.png` + `context_bbox` 并升 `schema_version=2`，`caf03306`（2026-12-31，已推 `origin`）追加逐字灰度 `gray/*.png` + `gray_path`/`gray_polarity=ink_dark` 并升 `schema_version=3`；二值 mask 与 context 保留；`hust` 镜像落后 9 个提交）。`--dump` 既有 `skeleton.json`/`measure.json` schema 未改；关导出开关时输出与改动前逐字节一致。产品可执行文件本机位于 `../AIAOMR/build/ninja/src/cli/aiaomr.exe`（提取脚本会自动重算并记录 sha256 与 commit）。
- **有 measure/skeleton truth 的单元（2026-12-30 在产品 `assessment/` 实地核实）**：同时含 `expected/measure.json` 与 `expected/skeleton.json` 文件的单元恰为 **16 个 = P 14 + V 2**（使用前脚本仍应校验非空与解析成功）：
  - P 14：`P/bass/` 下 `aitsura_zenin_dousoukai`、`black_shout`、`doukoukai`、`eternal_flame`、`go_go_maniac`、`kletka`、`moujiki_natsu`、`night_dancer`、`old_man_and_sea`、`parade_yorushika`、`seiza_ni_naretara`、`tenkyuu`、`yuushinron`（13 个），加 `P/guitar/plan_b`（1 个吉他，字体/分布注意区分）；
  - V 2：`V/bass/hanabi`、`V/bass/tenshi_ni_fureta_yo`。**跨任务注意**：`tenshi_ni_fureta_yo` 在 staff 符头线因 staff truth 噪声只作 stress，但它有 measure/TAB truth，在印刷数字线属于 V 外部测试单元——两个任务的 truth 来源不同，不要混用规则。
  - 单元枚举口径（已更正早前递归误计）：按规范深度 `assessment/<P|V>/<inst>/<unit>/manifest.json` 统计，共 **37 个目录带 `manifest.json`**（`_template` 1 个 + 正式 P/V 单元 **36 个 = P 27 + V 9**；2026-12-30 新增 `V/bass/nan_hai`、`V/bass/tokyo_flash` 两个 `dev-only` 无 truth 单元）。36 个中 9 个是钢琴/单簧管/纯 staff 无 TAB 单元，另有 `P/bass/gallery_without_tab` 也是无 TAB 单元——实测有 TAB 候选的共 **27 个单元**（新增 2 个 V/bass 都有 TAB）、无 TAB 候选的 9 个单元。递归 `Get-ChildItem -Recurse` 会多捞子目录里的 `expected/manifest.json`（造成 `V 9` 假象），因此扫描必须锚定三层目录 `cls/inst/unit/manifest.json` 并排除 `_` 开头目录。**本任务候选提取覆盖全部 36 个正式单元，不要求 truth**。
- **本轮宽版全量提取实测结果（2026-12-30 实跑，未标注候选；36 单元）**：base 34 单元在 `3ba5c00a4587bdb8bbad42d5a9aa98ef30f11667` 提取（含 context 导出；`product_dirty=False`），新增 `V/bass/nan_hai`（932 候选）与 `V/bass/tokyo_flash`（2,167 候选）在 `42209918e5cb40086bfb37dacf503a875fb1a8dc` 提取（仅 docs/assessment 变化），两者 exe sha256 相同 `0ff67f3c...`、config 哈希相同；新增单元用 [merge_units.py](tools/training/printed_digits/merge_units.py) 合并，旧 34 单元候选 ID 与 mask/context 哈希逐一不变。合计 **36/36 单元成功（失败 0）**，共 **59,578 个未标注候选**（`tab` 20,803 + `non_tab` 38,775；细源 `tuplet` 25,201、`printed_measure` 11,660、`repeat_ending` 1,702、`multi_rest_count` 205、`tempo` 7），全部带 `contexts/`；`manifest.jsonl` sha256 = `e1e4c9c5f8c205f48ca089e128c1bac037360c78b019517983cdd3987f125086`，有效池 59,416（排除 162）。旧 manifest 备份在 `build/tmp/training/printed_digits/recovery/`。首轮纯 TAB 历史基线（`d0a1d169`）为 19,552 个 TAB 候选（sha256 `9e4e8431...`）。
- **印刷号候选修复与 v2 全量提取（2026-12-30 22:xx）**：产品 `a19bbe7e`（号带左右边界连通域横向恢复 + 大号粘连两位数字仅候选拆分：`split_wide` 只在 `collect_number_training_glyphs` 打开；整字高 > `glyph_max_height_deg+0.01`、整字 aspect 1.15–2.1、半字高 ≥0.70×、半字 aspect 0.12–1.0、半字模板分 ≥0.60、首名-次名 margin ≥0.10）与 `7f1b57a5`（五线内候选不再导出：非 TAB 候选 bbox 中心落在任一 staff 五线带内或与带重叠 ≥ 半高即丢弃，`tuplet` 只扫谱线上方带 `staff_top−2.6..−0.35deg`，不再扫谱表内腔）。全量 36 单元 A/B：`skeleton.json`/`measure.json`/`purify/systems.json` 与 HEAD **逐字节一致（0 差异）**；候选 59,595（HEAD）→ **35,687**（`tab` 20,790、`printed_measure` 11,780、`repeat_ending` 1,625、`tuplet` 1,271、`multi_rest_count` 214、`tempo` 7）；相对 HEAD `+213/−24,121`（新增 189 `printed_measure` + 24 `multi_rest_count`：恢复 53 完整字形 + 目标两位号拆 154 半字；减少 23,990 `tuplet`（五线内/失效）、77 `repeat_ending`、39 `printed_measure`、15 `multi_rest_count`），H 类噪声 0；u 组 124 条：18 条恢复/并回、105 条不变、1 条旧 live 缺失。v2 产物 `build/tmp/training/printed_digits_ab_full_v2/`（product commit `7f1b57a5`、exe `42dbf6cf…`、manifest `a3b57352…`、拍号排除 **1**）。**2026-12-30 22:xx v1→v2 live 迁移已完成**：`build/tmp/training/printed_digits/` 现为 v2（35,687 候选；v1 归档 `build/tmp/training/printed_digits_v1/`）；`review/` 重建（35,687 预览 + contexts、`timesig_exclusions.json` 1 条），服务重启（8765）。继承标签 **34,721**（正类 28,755 + other 5,845 + uncertain 121；同 ID 34,670 + 恢复/近邻/同框跨源 55、合并去重 4）、`excluded_nondigit` **587**（`nondigit_exclusions_20261230_v2.jsonl`；字母 o 11 + pending1 576；原 23,760 五线内 tuplet 随候选消失）、`excluded_timesig` 1；待复核 **378**（旧未审 212 + 拆分/新增 166；77 个旧宽 `other` 父候选 → 154 子候选留审、不继承 other；已 prefill 377 条建议 / 8 批）。丢失旧标签 **53**（正类 40=39 数字+1 X、other 11、uncertain 2）：其中 45 条为 v1 旧提取与 HEAD 基线漂移（旧候选在 HEAD 基线不存在），8 条为 tuplet 碎片（7 other + 1 uncertain，对应计数/合并候选已由其他标签继承），**无正类因本次候选修复丢失**。tracked 快照 `tools/training/printed_digits/labels/first_pass_20261230_v2.jsonl`（34,721 条）；明细 `build/tmp/training/printed_digits/recovery/v2_migration_report.json`；报告 `build/tmp/training/printed_digits/recovery/printed_candidate_fix_report.md`。
- **宽版 `non_tab` 各细源目检纯度（2026-12-30 审计更新；120/源确定性抽样，非精确标签）**：`printed_measure` 约 70–75% 数字（其余符头带谱线/符干、小节线、升号、字母；单簧管/钢琴扫描单元污染较多），`multi_rest_count` 约 85–90% 大号数字，`repeat_ending` 仅约 3–8% 数字（主为符头/符干、竖线、字母，含 X 形），`tuplet` 120 抽样 **0 个清晰数字**（几乎全是被擦线截断的符头/符干/梁端碎片；此前 <2–3% 只是上界），`tempo` 全库 7 个**全部是清晰数字**（9,0,1,1,7,9,0，此前“非数字/忽略”判断错误）。**洗数据边界（2026-12-30 owner 决定更新）**：`repeat_ending` + `tuplet` 已合组批量归 `other`（26,742 条；此前“`tuplet` 整源 deferred / 不进 `other`”的建议作废），后续由人工从 `other` 回捞真数字（改标到 0–9/X）；`tempo` 7 个逐个标；首轮 `non_tab` 正样本优先洗 `printed_measure` + `multi_rest_count` + `tempo`；全墨 2,020（106 种形状）已在 `other` 中，回捞时可先跳过。全量清单保留全部细源，按 `source` 选子集无需重跑。数据审计、重复/全墨/truth 覆盖/分批建议详见 [printed_digits_dataset_audit.md](docs/research/printed_digits_dataset_audit.md)。
- **X 与数字上界实测更正（2026-12-30，仅 16 个有 truth 单元真值口径）**：计划里的“TAB 上界 P 13,227 / V 1,166”是按 `len(str(fret))` 对 `expected/measure.json` 直接求和（已精确复现），但里面把 `dead`（闷音 X）也当成了 `fret` 数字字符！16 个单元真实的 `dead`/`Muted` 来源（`truth/<id>.json` 的 `dead` 字段、`tenshi` `.gp` 的 `<Property name="Muted"><Enable/>`，已交叉核对 `source/*.gp` 对应轨 `Muted` 数与 JSON `dead` 完全一致）：合计 **598 个 X 位置**（去重 `(onset, string)` 后无多声部重叠），其中 `P/guitar/plan_b` 占 **335**（吉他，56%），13 个 `P/bass` 合计仅 **261**（只在 7 个单元非零：`go_go_maniac` 117、`seiza` 50、`doukoukai` 32、`aitsura` 29、`yuushinron` 17、`black_shout` 15、`eternal_flame` 1；其余 6 个 P bass 为 0），V 仅 **2 个**（全在 `tenshi`，`hanabi` 为 0）。`PalmMuted` 在这 16 个单元全为 0（且 P.M. 本来也不等于 `x`）。扣掉 X 后真实数字字形上界为 **P 12,503、V 1,164**（V 的 `0` 实为 **18** 而非 20，`7`=5、`9`=12）。596 个 JSON `dead` 中 `fret=0` 有 206 个、`fret>0` 有 390 个——这些在 `expected/measure.json` 里都表现成普通 `fret` 音（`gp7_truth.py` 与 `load_measure_truth_json` 均未传 `mute`/`dead`），且 `truth/<id>.gp` 只是无音符的结构 stub，X 真值必须直接读 `truth/<id>.json` 或 `source/*.gp`。注：以上 598 是 16 个有 truth 单元里的真值参考量，用于后续标签核对与上界说明；当前已落地的全量候选提取覆盖全部 36 个正式单元（共 **20,803 个未标注 TAB 候选**，见 §4 提取实测结果；新增 2 个 V 单元无 truth），最终各类训练样本量以标签与二审完成后的实测为准。
- **证据文件入库核查**：`docs/research/llm_omr/kletka_aiaomr_timing/` 的 `run1.log`–`run3.log` 被 `.gitignore` 的 `*.log` 规则忽略，**未入库**（入库的是 `timing.json`、`kletka.gp`、`kletka.musicxml`）；`literature/papers/*.pdf` 3 篇在本地、按规则不入库；`docs/research/llm_omr/*.pdf`（CC BY 4.0）已入库。引用或声称某证据已归档前，用 `git ls-files <path>` 核实，不要只看本地存在。
- **Python 环境与依赖**：
  - 本机系统 `python` 与产品 `.venv` 均为 **Python 3.10.11**。
  - 产品 `../AIAOMR/.venv` 已装 `numpy`、`scipy`、`opencv-python-headless`、`pillow`、`matplotlib`、`pytest`、`ruff`，**没有 `scikit-learn`、没有 `black`、没有 `torch`**。不要往产品 `.venv` 里安装研究依赖污染环境。
  - 正式开发在**本仓根目录独立 `.venv`**（已建好，已忽略）：当前阶段 `requirements.txt` 只放轻量依赖（`pillow`、`pytest`、`ruff`，已实装 `pillow 12.3.0`、`pytest 9.2.0`、`ruff 0.17.8`）；训练阶段依赖在 `requirements-train.txt`（`numpy`/`scipy`/`scikit-learn`/`opencv-python-headless`/`matplotlib`，当前提取阶段**不需要**），到训练阶段再装；CNN 的 `torch` 到 M3 按需装 CPU 版。
  - **pip 避坑（已实测踩过）**：① 本机直连默认 PyPI 的 wheel CDN 和部分镜像的大 wheel 下载会卡死，轻量包用清华源 `https://pypi.tuna.tsinghua.edu.cn/simple` 安装很快；② `requirements*.txt` **只写 ASCII 字符**（中文注释会让旧版 pip 在 GBK locale 下报 `UnicodeDecodeError`），并加 `-X utf8`。
  - 代码风格：Python 3.10 语法、4 空格缩进、行宽 100、`snake_case`、公共函数类型标注；配置入库后跑 `ruff` / `black`（与产品一致 `line-length = 100`、`target-version = "py310"`），不批量格式化无关文件。

## 5. 工作路线：怎样展开（先最小闭环，再扩名册）

**总策略**：以 printed digits 为首个端到端样板，统一模型目标锁定 **`0–9 + X`（11 类）一起算一起训练**。路线为“全量候选提取（当前阶段，仅提取，不依赖 truth、不做二审）→ 标签对齐与二审（下一阶段）→ 分组 split/PREREG → 统一 CV/校准 harness → B0 + 少量模型 pilot → 9 行名册（含 B0）+ CNN”，沉淀 `tools/training/common/`；staff 复用公共 harness 与 C0–C4 协议跟进。

### 阶段 0：基建与口径锁定（先于任何训练）

1. **补齐仓库护栏（已完成）**：已建 `pyproject.toml`（pytest/ruff/black 配置）、`requirements.txt`（当前阶段轻量依赖）与 `requirements-train.txt`（训练阶段依赖），本仓 `.venv` 已建好并通过 `pytest`/`ruff`；`.gitignore` 已补 `data/public/`、字体二进制和中间模型/特征缓存扩展名。
2. **任务口径已锁定（owner 2026-12-30）**：统一模型为 `0–9 + X` 共 11 类一起算一起训练（`class_order` 见 §3.2，X 下标 10），拍号排除，X 不进 `other`；`feature_version` 首版锁产品 16×24 归一化（B0 同口径），其它画布/HOG 只作后续消融。
3. **契约 v0.5 已同步**：[product-research.md](docs/contracts/product-research.md) 记录已落地的 `--dump-training-glyphs` 的 TAB（§2.1）与宽版非 TAB 五细源（§2.2）导出格式（`schema_version=3`，含 `contexts/` 上下文与 `gray/` 逐字灰度裁剪；`extract.py` 兼容 v2/v3）、研究仓汇总清单格式（§2.3）与审阅工作区（§2.4）。`tools/training/<task>/` 完整结构按 `training_spec.md` 规划（`README.md`、`extract.py`、`labels/`、`split.json`、`train.py`、`export.py`、`model_manifest.json`），其中后四类当前阶段未建。

### 阶段 1（当前阶段，仅候选提取，不做二审）：全来源（tab + 宽版 non_tab）候选数据集

- **产品侧已实现**（commit `d0a1d169` + `94217ca0` + `dcf1db72` + `caf03306`；`caf03306` 已推 `origin`）：`--dump-training-glyphs <dir>` 默认关闭、显式路径、只读；同时写 TAB 的 `glyphs/*.png`、`gray/*.png` 与 `cells/cell_<index>.json`（`coord_space="tab_input"`，候选含 `source="tab"`/`source_group="tab"`）和非 TAB 的 `nontab_masks/*.png`、`gray/*.png` 与 `nontab_items/<export_id>.json`（`coord_space="skeleton_virtual_page"`、`source_group="non_tab"`、细 `source` 五类、`page` 0 起、`system_index` 1 起）；导出 `schema_version=3`（灰度裁剪 + `gray_path`/`gray_polarity=ink_dark`），不含 truth、标签或产品预测值；重跑字节一致。
- **研究仓提取入口** [extract.py](tools/training/printed_digits/extract.py)：枚举全部 **36 个正式 P/V 单元**（不依赖 truth），按 `manifest.images` 顺序逐帧调用产品 CLI（透传 `stitch_domain`/`instruments`/`rows`），汇总 TAB（`source_group="tab"`）与宽版非 TAB（`source_group="non_tab"`）候选为 `build/tmp/training/printed_digits/manifest.jsonl`，生成 `dataset_meta.json`、`dataset_summary.json/md`（含 `source_group` 与细 `source` 分布）、全池抽样 `contact_sheet_sample.png` 和按细源分层轮转的 `contact_sheet_nontab.png`（全部在 `build/` 忽略目录下）。支持 `--source-groups` 过滤（默认两组都纳入）与 `--from-existing`（同 provenance 重建）。
- **验收门槛**：所有单元 CLI exit 0（任何失败进 `failed_units` 并使脚本非零退出，不静默跳过）；清单只含候选与 provenance、无 `label` 字段；`source_group` 仅含 `tab`/`non_tab`，`page` 与 `skeleton.json` 同为 0 起、`system` 为 1 起且交叉核验一致；同 provenance 重建字节一致；全池与 `non_tab` contact sheet 均生成并目视检查；`pytest` 与 `ruff` 通过。
- **本阶段明确不做**：二审/贴标签、`split.json`/`PREREG.md`、训练脚本；产品侧 TAB 与非 TAB（含小节号、计数、tempo、反复/房号文字带、tuplet 邻域）单字候选只读导出**均已实现**，当前覆盖的就是完整宽版候选池。

### 阶段 2（下一阶段：标签对齐与二审，当前未开始）

- **标签产生与二审（后续阶段）**：在已提取的全量候选集上打标签——有 truth 的单元先做离线对齐预标，无 truth 单元与歧义/未匹配候选进入人工标注与**二审复核**；只有复核通过的标签写入 `tools/training/printed_digits/labels/`（只存 `candidate_id`、标签、来源、复核状态与日期，不存裁片图）。标签空间覆盖 `0–9`、`X`（正类，进统一模型第 11 类）以及 `other` / `digit_fragment`（数字残片）非目标标签（两者不进 11 类正类训练主标签；`digit_fragment` 也不进 `other` 负样本，规则在 PREREG 写死）。
- **truth 对齐（全部在研究仓做）**：
  - TAB 品数与 X 分离：**先读原始真值里的 `dead`**（JSON truth 的 `notes[].dead`；`.gp` 真值则直接读 GPIF 的 `<Property name="Muted"><Enable/>` 或 `source/*.gp` 对应轨，并核对 tick/string 与非 `multi_rest` 格一致），把这些音符位置标为 `X`（正类），其余非 dead 音符再按 `string`、`fret`（多位逐字拆）、`tie_in`/`tie_out` 与候选对齐，括号不产样本。禁止直接拿 `expected/measure.json` 的 `fret` 给全部音符拆位（那会把 X 混进数字标签）。
  - 非 TAB（`non_tab`：小节号 / 计数 / tempo / 反复与房号 / 三连音邻域）：只标谱面**实际印出**的字形与 truth 对应数字一致时才标正类（逻辑 `printed` 不是 glyph 真值）；`multi_rest_count > 1` 只是计数候选线索，计数标签以实际对齐 glyph 为准；tempo/三连音/repeat_ending/tuplet 无现成真值坐标的候选须人工复核；`repeat_ending` 文字带里 `4x` 的 `x` 与闷音 `X` 的视觉/语义归属必须在标签指南里预先写死统一规则（不得边标边改）；残缺数字字形标 `digit_fragment`，完整非数字标 `other`；不再设 `uncertain`。
  - 匹配不上、truth 未覆盖、一对多/多对一、粘连或半字的标 `digit_fragment`（数字残片）或按规则归 `other`；不再设 `uncertain`；人工复核与二审记录进 `labels/`（只存 ID、标签与复核状态）。
- **M-1 标签阶段验收门槛**：在复核通过标签上输出 source × unit × P/V × class（0–9、X）× condition 计数表，并与未标注候选集覆盖情况对照；证明逻辑 `printed` 零混入、X 零混入 `other`、X 作为正类进入统一 11 类训练；抽各类样本生成 contact sheet（写 `build/tmp/`）供人工签收。若小节号/计数实测过少（如 <100–200 glyph/来源），按计划作分层/辅助报告，不单独声称其泛化。

### 阶段 3（M0）：冻结 split、PREREG 与基线（不冻结不训练）

- 建并提交 `split.json`：外层 unit 级 fold + 固定 2–3 个 P holdout + V 外部；写清 `split_version`、unit 清单哈希；测试断言任何同一 unit 跨来源/条件都不跨 train/test。
- 写 `PREREG.md`（建议放 `docs/research/prereg/` 或任务目录，选定后在 README 链接唯一位置）：主端点（在 clean holdout macro-F1 与 accepted precision@目标 coverage 中选定 1 个）、C0–C4 参数、完整模型名册、调参搜索空间与预算、3 seeds、校准与阈值选择规则、hard-negative 抽样规则、排除规则、停止规则、`source_group`（`tab`/`non_tab`）分层报告与 Domain AUC / 组平衡加权消融 / 按 unit cluster bootstrap 规则，以及负控制（随机标签、打乱特征、仅 source 特征）。
- 冻结 B0 / B1 基线：记录产品 commit、exe sha256、config/阈值快照、dump schema、特征版本；工作树有未提交改动时不算冻结（先提交或记录精确 diff 哈希）。产品阈值改动走产品 calibration registry 流程，不在研究脚本里偷改产品阈值。

### 阶段 4（M1–M4）：pilot → 经典 → CNN/拒认 → 端到端与回流

- **M1 pilot（先小后全）**：先实现 `tools/training/common/` 最小 harness（读**已贴标签的** manifest 子集/split → 训练折 fit 预处理 → 内层 CV 选参/校准/阈值 → 保存 `predictions`（candidate_id、fold、seed、model_id、配置哈希、score/proba）→ 汇总 PR-AUC/macro-F1/per-class recall/混淆矩阵/拒认曲线）。只先跑 **B0 + LR + Linear SVM（或 RBF SVM）** 在 C0–C4 上验证是否产生 headroom；条件太轻就调强后重新冻结 PREREG 参数，正式主实验再标清 pre/post-prereg。
- **M2 经典模型**：9 行名册（含 B0 与 DT）+ 画布/HOG 消融 + 自然池化（默认，所有样本等权一起训）vs `source_group` 组平衡加权（训练折内计算 `tab`/`non_tab` 两组 `sample_weight` 调平）vs 分源对照 + 学习曲线（25/50/100% units）；3 seeds、按 unit cluster bootstrap 方差/CI；输出 accuracy–cost Pareto（主成本轴 labels 或同 runtime 延迟二选一，pilot 后在 PREREG 定）。若池化伤害某一 `source_group`，报告加权/校准消融，不静默删来源。
- **M3 CNN / 拒认 / hard negatives**：CNN 单列组用 raw-pixel 画布、同 split 与可比调参预算，记录设备/轮数/耗时（输入同为统一 11 类标签空间，含 X）；评估 `other`、校准/abstain、hard-negative taxonomy（人工复核 150–300 个并记录抽样规则与一致率）；可选 P→V 与公开字体外部验证单独成表。跑负控制确认无泄漏。
- **M4 端到端、回流与论文**：验证候选/字形增益转化为端到端 note/小节/印刷号收益（保留旧路径做 A/B）。只把**最终选中的模型**带回产品仓：
  - 权重位置按消费者数量定（≥2 层消费放产品 `include/aiaomr/common/glyph_match/` 与 `src/common/glyph_match/`，单层专用放该层），权重编译进 `<model>_weights.inc`（勿手改，文件头写 model/feature 版本与来源），产品运行时不读外部模型文件；
  - `export.py` 生成权重 + `model_manifest.json`（模型/特征版本、输入规格、`class_order`、超参与校准、split/truth/manifest 哈希、分来源指标、软件版本、权重 SHA256），支持 `--check` 校验提交权重与 manifest 一致；
  - 产品侧过 C++ 推理/拒认单测、固定 mask→画布/分数 parity golden、端到端 A/B、阈值入 calibration registry、health 7/7 与文件行数登记；通过后按规范清理被替代的旧路径并更新文档（归档历史不改写正文）。
  - 论文先按 [printed_digits_outline.md](docs/research/printed_digits_outline.md) 独立成稿（6–8 页），用实测数字替换占位符，负结果与局限如实写；只有结果支持共同 RQ 才考虑与 staff 合并 umbrella paper。

### Staff 线怎样接入（不与 printed digits 抢跑两套框架）

- staff 候选级研究的事实口径：5 个干净 truth 单元（`night_dancer`、`kletka`、`old_man_and_sea`（truth 仅覆盖 17/58 小节）、`staff_gallery` P + `hanabi` V，共 1,894 匹配符头 / 49 hollow / 8,133 verified 候选）做外层 LOO；`tenshi_ni_fureta_yo`（V）**只作 stress**，不进干净训练/调参；其余无 staff truth 的单元不作主准确率评测。具体数字冻结前重算核实。
- 输入是产品导出的**全量 verified 候选与 `HeadObservation` 特征**（现有 `head_decision_trace.json` 只记部分规则，不是完整特征表；`staff.json` 矩形是 `[x, y, w, h]`）。
- staff 自己的 M-1 前置是 hollow 环模板 / `kHollowNccMin = 0.55` 审计与 B0/B1 冻结（只用 dev-only 数据调 B1，最多两轮，达不到就冻结并如实写弱族限制）；机械调优不在 paper truth test 单元上做。
- 代码落点：在 `tools/training/staff_verifier/`（开工前先在 [tools/training/README.md](tools/training/README.md) 登记任务名）建任务 README、导出对齐与 `split.json`，**直接复用 `tools/training/common/`** 的 CV/校准/指标/审计代码；外部系统（Audiveris/homr/oemer）wrapper 也放本仓，只在 shared staff-only 子集上比准确率、as-shipped 单列速度。

## 6. 验证门禁与测试纪律

### 6.1 本仓（研究/训练仓）现在就能跑的检查

在 PowerShell 中、本仓根目录执行：

```powershell
# 空白、行尾与冲突标记检查
git diff --check

# 查看忽略项与未跟踪文件，确认没有把内部数据、字体、模型、大 JSON 加进来
git status --short --ignored
git ls-files

# 确认 Python 语法可编译（不依赖第三方包；排除 .venv 与 build）
python -c "import pathlib; [compile(p.read_text(encoding='utf-8'), str(p), 'exec') for d in ('tools',) for p in pathlib.Path(d).rglob('*.py')]; print('syntax ok')"
```

本仓 `.venv`、`pyproject.toml`、`pytest` 已建好并实跑通过（当前 `pytest` 43 passed、`ruff` All checks passed），标准命令为：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
.\.venv\Scripts\python.exe -X utf8 -m ruff check tools tests

# 全量提取全部 P/V 单元候选（默认含 tab 与 non_tab；输出默认在 build/tmp/training/printed_digits/，已忽略）
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.extract --workers 4

# 不重新跑 C++，仅从已有且 provenance 一致的导出重建 manifest（已实测 sha256 完全一致）
.\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.extract --from-existing
```

- **Markdown 检查注意**：代码围栏必须标语言（`text`/`powershell`/`python`/`json` 等）且配平；相对链接链到**具体文件**而不是目录（本环境 docs-writer 的 `check_md_links.py` 用 `isfile` 判断，目录链接会被误报死链），该脚本还会把 outline 惯用的结果占位标记当残留 token——研究计划/outline 里的方括号占位符是刻意保留的“未填结果、不预填数字”约定，**不要为通过脚本去乱删占位符或预填数字**；检查新文档时可只跑代码块检查并人工核对新增相对链接。

### 6.2 产品仓门禁（仅在 `../AIAOMR` 改了 C++ / 导出 / 权重时跑）

在产品仓根目录（先读产品 `AGENTS.md`）执行，**不在本仓目录跑产品脚本**：

```powershell
# 构建（VS 2022 Developer PowerShell 环境；不并发构建，增删测试后重配）
cmake --preset dev-ninja
cmake --build --preset dev-cli

# Python 测试（产品 .venv，PYTHONPATH 指向产品 python/）
$env:PYTHONPATH = 'python'
.\.venv\Scripts\python.exe -m pytest python\aiaomr_assess\tests -q

# health 7/7（ctest 标签 health，工作目录自动为产品仓根）与全量 C++ 测试
ctest --test-dir build/ninja -L health --output-on-failure
ctest --test-dir build/ninja --output-on-failure

# 产品 AGENTS.md §3.7 要求的更严准入门禁（health 内部分项默认不带这些 strict 参数）
.\.venv\Scripts\python.exe tools\check_layers.py --strict-submodules
.\.venv\Scripts\python.exe tools\check_px_thresholds.py --strict
.\.venv\Scripts\python.exe tools\check_calibration_registry.py --strict-evidence
.\.venv\Scripts\python.exe tools\assessment\check_units.py --strict
git diff --check
```

- `ctest --test-dir build/ninja` 跑 C++ 测试套件（也可直接跑 `build/ninja/src/{common,cli,measure,skeleton,assemble,writers,purify,recognition}/*_tests.exe`），按产品 `AGENTS.md` 要求设置 `AIAOMR_STAFF_FIXTURE_DIR=build\tmp\staff_fixtures`、`TMP`/`TEMP` 指向产品 `build\tmp\temp`、PATH 含 `build/ninja/src/cli`；`health_format` 检查相对 HEAD 的改动行及未跟踪 C++ 文件的 clang-format（需 PATH 有 clang-format）。truth 期望文件一致性检查用 `.\.venv\Scripts\python.exe tools\assessment\make_expected.py --check`（详见产品 `docs/build.md` §9）。
- 新 `.cpp` 与独立 `.hpp` 必须在产品 `tools/file_size_tiers.py` 登记档位（S/M/L/X = 300/500/1000/无上限）；`check_layers --strict-submodules` 守护跨层 include。

### 6.3 测试与质量红线

- **测试只守护真实行为与不变量**，不写常量表、字符串字面量、help 文案、trivial helper 自检。本仓重点写这些回归测试：
  - 同一 unit/page 的所有来源和 acquisition 版本不跨 split；holdout 不进训练折；
  - `X` 不进 `other`；逻辑 `printed` 不产生 glyph 标签；`evidence.label` 变更不影响 truth 标签生成（防模型预测泄漏）；
  - `[x, y, x1, y1]` 与 `[x, y, w, h]` 解析不混，`coord_space` 不匹配时报错而不是硬裁；
  - 归一化 golden（固定 mask → 期望 16×24 画布 hash/容差，与产品 C++ parity）；
  - 固定 seed 下导出/manifest/切分确定性；`export.py --check` 能检出权重或 manifest 篡改。
- **边界 fail loud，内部不堆防御**：读取 dump JSON、manifest、路径、哈希、坐标越界等外部输入要显式校验，出错抛带文件/字段/candidate_id 的异常；**严禁 `try/except: continue` 静默跳过坏样本**（会悄悄扭曲标签与类别分布）。内部已建立的不变量不重复校验，不加第二套 fallback 或单实现抽象。

## 7. 报告、提交与协作纪律

- **小步闭环**：一次只做一件可验证的事；先跑通最小端到端路径，再扩模型/条件/来源。过程中冒出的新想法记 backlog，不顺手改无关文件、不扩范围。
- **Conventional Commits**：本仓用 `feat(training): ...`、`fix(extract): ...`、`test: ...`、`docs(research): ...`、`chore: ...`，一次一事；产品仓改动独立 commit。提交前跑对应门禁并审查 `git diff`。
- **实验可追溯**：每次正式实验保存配置、seed、库版本、数据/manifest/split/truth 哈希、产品 commit 与 exe sha256、预测明细与指标；报告写真实跑过的命令和结果，明确列出**未验证项**、数据限制与失败实验。
- **AI 与人的分工**（承接研究计划）：AI 负责实现、运行、整理表格/图与一页审计摘要；人负责标签协议 sign-off、抽样复核标签/负样本、最终主端点与 claim 判断、权重是否可公开的许可决定。AI 不替人签核未复核的标签。
- **文档同步**：改了目录结构、任务状态、命令、契约字段或模型口径，同步根 [README.md](README.md)、对应任务 README 与本文件的状态节；写真实更新日期。计划里的结果占位符在实测前不填预测数字；论文 claim 不超出对应章节“可写 / 不写”边界。
