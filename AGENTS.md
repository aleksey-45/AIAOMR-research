# AGENTS.md

AIAOMR 的独立离线研究 / 训练仓（Python dev-only），与纯 C++20 产品仓 `../AIAOMR` 同级分离：本仓负责数据与标签处理、模型训练实验、评测和报告，产品运行链不依赖 Python。执行计划以 [20270102 计划](docs/plan/20270102_printed_digits_recognizer_plan.md) 为准，规范在 `docs/spec/`。

## 1. 双仓与目录边界

- **产品仓纪律**：未经授权不改产品仓代码；改动前必读产品仓 `AGENTS.md` 并跑其产品门禁。**禁止并发构建**，不自动 commit/push。
- **不搬候选几何**：候选分割与几何只在产品仓实现，Python 不重写候选几何；候选来自产品 `--dump-training-glyphs` 显式导出。
- **代码三层分工**：`tools/` 只放数据导出/标签审阅/发布工具；神经网络模型与训练基建放顶层 `experiments/`（如 `experiments/printed_digits/common.py` 公共训练循环，B0/MLP/CNN 各自独立 `b0.py`/`mlp.py`/`cnn.py`，配 pytest）；一次性实验驱动/画图脚本一律放 `build/tmp/experiments/`，**不入 git、不进 `tools/`**。
- **产物与入库**：特征、CV 预测、日志、图、中间模型只写 `build/tmp/`（已忽略）；内部 truth、原图、V 帧、受限权重不进 git。第三方论文 PDF 只放本地 `literature/papers/`（已忽略），书目记录在 `literature/README.md`。
- 提交用 Conventional Commits，提交前看 `git status --short`，不无脑 `git add -A`；未经 owner 同意不 push。

## 2. 数据、标签与防泄漏红线

- **标签唯一来源是人工**：标签来自人工复核（或经核验的 truth 对齐）；严禁把产品预测、`evidence.label`、`confidence`、模板分数当训练标签或输入特征。
- **统一 11 类**：`class_order = ["0","1","2","3","4","5","6","7","8","9","X"]`，`X` 下标 10 是真实正类，绝不进 `other`；`source`/`source_group` 不作特征。
- **标签规则（owner 定版，不再改）**：`4x` 的 `x` 按视觉叉形归 `X`（闷音音乐语义交给产品上下文门）；完整字母 `o`/`O` 进 `excluded_nondigit`（不当 `0` 也不当负样本）；拍号走 `excluded_timesig` 独立排除；`digit_fragment` 不进正类也不进 `other`；`other` 不作第 12 类；逻辑整数 `printed` 不是 glyph。
- **防泄漏**：按 `unit_key` 切分（同一 unit 的所有来源与 `other` 同侧）；特征统计、校准、超参、拒识阈值只在训练折拟合；`test` 冻结后只做终验，看过 `test` 后的改动标 `exploratory` 并如实披露。
- **改标签从简**：日常直接编辑 [labels/current.jsonl](tools/training/printed_digits/labels/current.jsonl)（排除集对应 `exclusions.jsonl`），训练直接以该文件标签为准；**历史交给 Git**，不留手工备份、不在工作树堆日期快照副本。已发布 GitHub Release `dataset-2026-12-31` 与本地冻结 `build/tmp/training/printed_digits/release/printed-digits/` 原样不改。
- **不碰产品与历史证据**：产品 `expected/`、`truth/`、`archive/` 只读不改；若做 X 的 truth 核对需读原始 `truth/*.json` 的 `dead` 或 GPIF `Muted`（`measure.json` 不透传闷音）。

## 3. 当前口径与环境

- **标签与视图**：`labels/` 当前 35,001 条标签 + 597 条排除（数据短标识 `a32e7674d0fc`；后续改动以文件实际哈希前 12 位为准，文档不手工追哈希）。本地灰度视图在 `build/tmp/training/printed_digits/release_reviewed/current/printed-digits/`。标签细则见 [labels/README.md](tools/training/printed_digits/labels/README.md)。
- **特征口径**：灰度特征 `gray_quant_l2_v1`（墨亮纸暗 16×24 uint8 → `float/255` → 逐行 L2 归一）。原灰度裁片统一从只读冻结 `original/` 的 `gray_path` 读取（本地 `raw/` 下已无 `gray/` 目录，禁止静默回退二值 mask）。`staff.json` 的 `box` 为 `[x,y,w,h]`，其他多为 `[x,y,x1,y1]`，用前核对 `coord_space`。
- **审阅台**：默认 <http://127.0.0.1:8765>（不常驻，需用时跑 `tools/training/printed_digits/start_review.ps1`）；`sync_review_dataset` 可同步审阅工作区，但它不是改 `current.jsonl` 的必经步骤。
- **环境**：本仓独立 `.venv`（Python 3.10，含 numpy/scipy/sklearn/Pillow/matplotlib/torch `2.9.1+cpu`（CPU 版）/pytest/ruff）；`requirements*.txt` 只写 ASCII；pip 用清华源加超时、torch 走 CPU 源，不往产品 `.venv` 装研究依赖。

## 4. 验证门禁

日常门禁（仓库根目录）：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest -q
.\.venv\Scripts\python.exe -X utf8 -m ruff check tools tests experiments
.\.venv\Scripts\python.exe -X utf8 -m tools.check_docs
git diff --check
```

- `tools.check_docs` 默认检查 6 份活文档（本文件、当前日期计划与 `docs/plan/README.md`、根 `README.md`、任务 README 与 `labels/README.md`）；代码围栏带语言标签、相对链接指向具体文件。
- 改了目录结构、命令或标签口径时同步本文件与相关 README；**不重复维护逐项计数、历史编年流水或需手抄的哈希串**（数据版本以代码计算文件哈希为准）。
