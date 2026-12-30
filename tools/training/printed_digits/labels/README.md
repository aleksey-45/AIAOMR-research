# Printed Digits 人工标签（首轮，尚未二审）

- **当前快照（2026-12-31 00:06）**：`first_pass_20261230_v2.jsonl`（从审阅工作区 `review/state/labels.jsonl` 复制，**35,010 条** / 23.0 MB；正类 28,976 + `other` 5,937 + `digit_fragment` 97；未二审；最新以 `review/state/summary.md` 为准）。当前候选 **35,598** 条（manifest sha256 `b486a16c…`，product `7f1b57a5`）；所有候选均已有确定归类，`excluded_nondigit` 587、`excluded_timesig` 1。
- **类别口径**：`0–9 + X` 为 11 类正类（`X` 索引 10，独立闷音，不进 `other`）；`other` 只作拒认/硬负样本的原始研究池，不作第 12 类，也不得整池当负样本；`digit_fragment`（数字残片，原 `uncertain`）为被截断、缺笔、只剩一部分的数字字形，不进 11 类正类/主指标，也不进 `other` 负样本；`excluded_nondigit`、`excluded_timesig` 是排除项，不是标签、不进训练与评测。
- **状态**：**人工确认 / first_pass / 未二审**。通过审阅工作区（文件夹位置 / 矩阵复核“通过本批” / 矩阵改标 / owner 指示的批量归组）产生；尚未经过 PREREG 规定的二审签核，不应直接当作最终训练标签。
- **字段**：`candidate_id`、`label`（`0`–`9` / `X` / `other` / `digit_fragment`）、`source`、`source_group`、`unit_key`、`review_stage=first_pass`、`review_status=unverified_second_review`、`review_method`、`recorded_at`，以及 `manifest_sha256`/`product_commit`/`product_exe_sha256`/`export_schema_version`/`mask_sha256`。**不含裁片图片**。
- **候选绑定**：35,010 条标签全部绑定 manifest sha256 `b486a16c6ccff1102119701a824185e28109942987e79b0bf31f3348dadbb4f8`；当前排除清单为 `excluded_nondigit` 587 条（tracked [../nondigit_exclusions_20261230_v2.jsonl](../nondigit_exclusions_20261230_v2.jsonl)）与 `excluded_timesig` 1 条。
- **历史归档**：v1 快照 `first_pass_20261230.jsonl`（34,833 条，含旧名 `uncertain`）与 `build/tmp/training/printed_digits_v1/` 保留作溯源；当前以本文件顶部快照与 `review/state/summary.md` 为准。
- **说明**：`review/state/suggestions.jsonl` 与 `state/triage.jsonl` 仅作初始建议与排序展示，不是标签；审阅工具保留批次分组与暂存功能，但当前快照所有候选均已有确定归类。
- 二审/最终入库：按 PREREG 口径二审后，再决定最终标签文件与拆分；不要在本文件上边洗边改规则。
