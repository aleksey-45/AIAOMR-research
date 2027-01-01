# Printed Digits 人工标签

## 当前固定标签文件（2027-01-01）

- **标签**：[current.jsonl](current.jsonl)，**35,001** 条（正类 `0–9 + X` **28,976**，其中 `X` **616**；`other` **5,927**；`digit_fragment` **98**）；sha256 `9536c60f73558a550faaa6ef379a30982ccfeab4ecc2399503f03d1371d64bc4`（数据版本短标识 `9536c60f7355`）。
- **非数字排除**：[exclusions.jsonl](exclusions.jsonl)，**597** 条（`letter_o_in_text` 20、`pending1_not_near_measure` 576、`manual_nondigit_exclusion` 1）；sha256 `face4afab57471183a3179b1a2dfbbd7d76745e6ca39bd7515cc5a47d6f7b207`。
- 35,001 + 597 = 35,598，恰好无重叠全覆盖候选池；拍号排除 0、`deferred`/未标注 0。
- 逐类计数（35,001 条）：0=2,155、1=4,825、2=2,667、3=3,483、4=2,203、5=4,600、6=2,617、7=2,639、8=1,998、9=1,173、X=616、`other`=5,927、`digit_fragment`=98。
- 标签行不再写逐行 `manifest_sha256`（旧日期快照仍带该字段，向后兼容）。历史交给 Git，不再手工堆日期文件。

## 标签规则（owner 定版，不得再改）

1. **`4x` 的 `x` 按视觉叉形字形归 `X`**（类别 10）：分类器只看单字图、不看上下文；是否构成音乐闷音由产品上下文门决定。
2. **完整字母 `o`/`O` 进 `excluded_nondigit`**（`reason=letter_o_in_text`）：不当 `0` 也不留 `other` 作负样本；残缺字母片段不在此规则内。
3. **`X` 是真实正类**（下标 10），进入统一 11 类训练与主指标，绝不进 `other`；`other` 不作第 12 类、不整池当负样本。
4. **转写/形状不可靠的数字残片进 `digit_fragment`**（不进 11 类正类/主指标，也不进 `other` 负样本）；**拍号**既不标 `0–9/X` 也不标 `other`，单列 `excluded_timesig` 排除。
5. 标注口径如实声明：单人首轮人工标签（含 kNN 建议的矩阵整批确认与 owner 规则修订）+ owner 人工复核，**不是独立双标注者二审**；用于论文/benchmark 时按此披露。

## 改标 → 同步当前标签

1. 在审阅台 <http://127.0.0.1:8765/> 改标并保存（或直接编辑审阅工作区文件夹后重扫）。
2. 运行同步：

   ```powershell
   .\.venv\Scripts\python.exe -X utf8 -m tools.training.printed_digits.sync_review_dataset
   ```

   [../sync_review_dataset.py](../sync_review_dataset.py) 默认原地更新 [current.jsonl](current.jsonl) 与 [exclusions.jsonl](exclusions.jsonl)：先把上一版备份到 `build/tmp/training/printed_digits/recovery/before_sync_<时间戳>/`（入 git 忽略），再按当前审阅状态重写；同时重建本地灰度 `clean/` 与 `dedup/` 到 `build/tmp/training/printed_digits/release_reviewed/<tag>/printed-digits/`（默认 `<tag>=current`，当前视图在 `release_reviewed/current/printed-digits/`，数据版本 `9536c60f7355`，只写 `clean`/`dedup` 与顶部报告；不复制 `original/`、不建 `raw` 联接、不生成 `SHA256SUMS`；绝不写已发布 `release/`）。无逻辑改动时不改写文件。
3. 同步前会 fail-loud 拒绝 `deferred`/未标注残留、与排除清单重叠、非法标签；服务未运行时加 `--offline`，刚手动保存过可加 `--no-sync`。
4. 仅在 owner 明确要求归档时加 `--archive-tag <YYYYMMDD>` 另存 `reviewed_<tag>.jsonl` / `excluded_nondigit_<tag>.jsonl` / `reviewed_<tag>.report.json`。

## 历史快照（冻结保留，不改不删）

- `first_pass_20261230.jsonl`、`first_pass_20261230_v2.jsonl`（首轮两版）
- `reviewed_20261231.jsonl` 与 `reviewed_20261231.report.json`（规则修订）
- `reviewed_20270101.jsonl`、`reviewed_20270101.report.json`、`reviewed_20270101.changes.jsonl`（owner 首轮复核）
- `reviewed_20270101_v2.jsonl`、`reviewed_20270101_v2.report.json`、`reviewed_20270101_v2.changes.jsonl`（owner 二轮复核；`current.jsonl` 首版即由此复制，仅去掉 `manifest_sha256`）
- `excluded_nondigit_20270101.jsonl`、`excluded_nondigit_20270101_v2.jsonl`（及 [../excluded_nondigit_20261231.jsonl](../excluded_nondigit_20261231.jsonl)、[../nondigit_exclusions_20261230_v2.jsonl](../nondigit_exclusions_20261230_v2.jsonl) 等首轮排除清单）
- 已发布 GitHub Release `dataset-2026-12-31` 与本地 `build/tmp/training/printed_digits/release/printed-digits/` 原样冻结（`SHA256SUMS` 32/32 一致），不重发、不改写。
- 首轮数据审计与迁移背景见 [../../../../docs/research/printed_digits_dataset_audit.md](../../../../docs/research/printed_digits_dataset_audit.md)。
