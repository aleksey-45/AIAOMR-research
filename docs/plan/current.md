# 当前执行计划：Printed Digits 识别层（Track A 识别层先行）

> 更新原则：只写当前有效决策，不写时间排期与耗时预算；变更直接覆盖本文件，历史看 Git。
> 历史背景文档（不再作为日常执行入口）：[旧研究计划](../research/printed_digits_plan.md)、[标签说明](../../tools/training/printed_digits/labels/README.md)。

## 1. 战略定位（owner 已定）

- **上下游是 AIAOMR 的既有优势，不重复研究**：上游精确候选导出（`--dump-training-glyphs`）与下游谱面/号链组装默认沿用，实验不把裁切前、识别后的层混进识别指标。
- **问题抽成纯识别层**：输入为单字图像像素，输出为 11 类（`0–9` + `X`，`X` 下标 10）分数向量。不看 `source`/`source_group`、弦号、位置、邻居或块大小。类别 `X` 按视觉叉形判定，音乐闷音语义交给产品上下文门。
- **B0 只当基线，不专门研究 B0 本身**：识别对比里放产品现有模板打分核作参照线即可，精力投入在候选识别方法本身。

## 2. 当前工程任务：含义 A 统一产品单字识别代码（进行中）

- 目标：把分散在 `measure`（TAB `GlyphClassifier`）与 `skeleton`（小节号 `match_digit`、多休止计数 `match_count_glyph`）的三处单字识别实现收进 `common/glyph_match`，共用一个公共头与统一 `GlyphMatch`（含原始 11 维 `scores`）。
- 边界：**纯重构、识别数值与行为零变化**；旧双闸、5/6 与 6/8 特判保留；块上下文门 `mute_gate` 留在 `measure`；阈值以裸标量由调用方传入。
- 意义：统一后识别层只认这一套公共 C++ 代码与接口，消除 Python 重写镜像与双套维护；未来若换学习模型，也在同一公共接口下替换/对照。
- 纪律：保护产品仓其它会话的未提交改动（`assemble`/`writers`/`cli` 等 37 个文件），不并发构建，不自动 commit。

## 3. 下一步识别层实验主线（含义 A 收口后启动）

1. **特征与数据**：标签以当前固定标签 `tools/training/printed_digits/labels/current.jsonl`（35,001 条标签 + 597 条排除，与历史 `reviewed_20270101_v2.jsonl` 的 ID→label 映射逐条一致）为准，本地灰度视图 `build/tmp/training/printed_digits/release_reviewed/current/printed-digits/`（数据版本 `9536c60f7355`）；主线特征 `gray_quant_l2_v1`（16×24 灰度墨亮纸暗 uint8 → float/255 → 按行 L2 归一，CNN 直接用 24×16 单通道张量）。
   - 训练 harness **直接读标签 + 原图归一化（或按 `candidate_id` + 特征版本缓存 `.npy`）**，不强依赖每次重建 MNIST IDX 发布包；IDX 导出只留到正式发布时用。
2. **首批模型与基线**：B0（产品模板核基线）+ kNN + LR（线性参照）+ MLP + 轻量 CNN。全部同一 `unit_key` 分组内层 CV 选参（`groups` 显式传入并断言折间 unit 不相交）；`test`（P 留出 3 单元，标签 0 改动）只在超参冻结后终验一次，`external`（含 8 处 owner 人工标签修正）单独报告并披露。
3. **主看点（避开 clean 闭集 ~99.7% 饱和陷阱）**：
   - 单字识别层退化鲁棒性曲线（模糊、对比度衰减、笔画粗细、小位移、JPEG，固定配对扰动）；
   - 非数字误收（只用干净确认的负样本子集，`other` 与 `pending1` 排除项不整池充当负样本）；
   - 指标：11 类 macro-F1 + `X` recall/precision（必附 TP/FP/FN 绝对个数），不确定性按 unit 聚类 bootstrap。
4. **装车判定（识别层过关后才做）**：在统一后的公共入口接入候选模型，用产品端到端 truth（`dead`/`Muted` 独立真值）与同硬件 `page→.gp` A/B 决定是否合入；这是应用验收，不反混为识别层指标。

## 4. 流程与哈希精简约定（已生效）

- **历史交给 Git，不手工堆日期文件名**：日常标签固定为 `labels/current.jsonl` 与 `labels/exclusions.jsonl`，改标直接覆盖更新（git diff 即改动明细；上一版备份在 `build/tmp/training/printed_digits/recovery/before_sync_<时间戳>/`）；`--archive-tag` 只在 owner 要求里程碑时另存日期快照。已发布的 `reviewed_20261231`、`reviewed_20270101`、`20270101_v2` 与 GitHub Release `dataset-2026-12-31` 原样冻结保留。
- **哈希只留三处真防错的**：
  1. 对外发布的 zip 包 sha256（供下载校验）；
  2. 嵌入 C++ 产品模型权重的 sha256（防错版本/损坏加载）；
  3. 每份实验记录一行“数据版本 ID（短哈希前 12 位或 commit）+ 特征版本”。
- **砍掉的过度校验**：标签逐行 `manifest_sha256` 绑定与强制重绑（`load_snapshot` 仅在旧行带非空 `manifest_sha256` 时校验，新行不写该字段；改为校验 candidate_id 集合对齐 + 顶层 `data_version` 短哈希）；本地开发中间目录的全量 SHA256SUMS 重打包校验（同步只重建 `clean/` 与 `dedup/`）；训练前的 IDX 全包重建仪式。
- **最小门禁**：研究仓提交前只跑 `pytest -q`、`ruff check tools tests`、`python -m tools.check_docs`、`git diff --check`（Markdown 检查用固定脚本 `tools/check_docs.py`，不每次现写）；产品仓静态门禁统一走 `ctest --test-dir build/ninja -L health` 一条命令 + 受影响层测试 target。
- **文档收敛**：活文档只留本文件、精简后的 `AGENTS.md`（红线+命令）、`labels/README.md`（规则+改法）；不再为一次规则调整同步改五六份长计划里的计数。

## 5. 待 owner 拍板

（无。原先待拍板的“启用 `current.jsonl` 覆盖模式”与“`AGENTS.md`/各 README 历史编年计数一次性瘦身”均已按第 4 节落地生效。）
