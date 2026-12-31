# Printed Digits 人工标签（首轮，尚未二审）

- **当前快照（2026-12-31 15:40）**：`first_pass_20261230_v2.jsonl`（从审阅工作区 `review/state/labels.jsonl` 复制，**35,011 条** / 23.0 MB；正类 28,977 + `other` 5,937 + `digit_fragment` 97；未二审；最新以 `review/state/summary.md` 为准）。快照 sha256 `4005293811c65729cadbd1ed90119c0f100a74fdfaa5b4c4d328f5e5d83edc10`。当前候选 **35,598** 条（manifest sha256 `b486a16c…`，product `7f1b57a5`）；所有候选均已有确定归类，`excluded_nondigit` 587；本次无拍号排除。
- **类别口径**：`0–9 + X` 为 11 类正类（`X` 索引 10，独立闷音，不进 `other`）；`other` 只作拒认/硬负样本的原始研究池，不作第 12 类，也不得整池当负样本；`digit_fragment`（数字残片，原 `uncertain`）为被截断、缺笔、只剩一部分的数字字形，不进 11 类正类/主指标，也不进 `other` 负样本；`excluded_nondigit`、`excluded_timesig` 是排除项，不是标签、不进训练与评测。
- **状态**：**人工确认 / first_pass / 未二审**。通过审阅工作区（文件夹位置 / 矩阵复核“通过本批” / 矩阵改标 / owner 指示的批量归组）产生；尚未经过 PREREG 规定的二审签核，不应直接当作最终训练标签。
- **2026-12-31 15:40 逐像素冲突修正**：6 组逐像素完全相同的图出现不同标签；逐张核对字形后修正 train 侧 6 条（`P/bass/doukoukai:c100:g1` 5→7、`doukoukai:c88:g4` 3→4、`doukoukai:c88:g5` 3→5、`P/bass/staff_gallery:c46:g4` 1→5、`P/bass/tenkyuu:c124:g1` 3→5、`P/bass/tenkyuu:c124:g4` 5→0），并把审阅预览移动到对应标签目录后重跑 `review sync`；正类总数不变，逐类变为 0=2,157 1=4,824 2=2,667 3=3,488 4=2,204 5=4,601 6=2,616 7=2,639 8=1,994 9=1,172 X=615。
- **字段**：`candidate_id`、`label`（`0`–`9` / `X` / `other` / `digit_fragment`）、`source`、`source_group`、`unit_key`、`review_stage=first_pass`、`review_status=unverified_second_review`、`review_method`、`recorded_at`，以及 `manifest_sha256`/`product_commit`/`product_exe_sha256`/`export_schema_version`/`mask_sha256`。**不含裁片图片**。
- **候选绑定**：35,011 条标签全部绑定 manifest sha256 `b486a16c6ccff1102119701a824185e28109942987e79b0bf31f3348dadbb4f8`（标签未改 manifest，故该哈希不变）；当前排除清单为 `excluded_nondigit` 587 条（tracked [../nondigit_exclusions_20261230_v2.jsonl](../nondigit_exclusions_20261230_v2.jsonl)）；本次无拍号排除。
- **历史归档**：v1 快照 `first_pass_20261230.jsonl`（34,833 条，含旧名 `uncertain`）与 `build/tmp/training/printed_digits_v1/` 保留作溯源；当前以本文件顶部快照与 `review/state/summary.md` 为准。
- **说明**：`review/state/suggestions.jsonl` 与 `state/triage.jsonl` 仅作初始建议与排序展示，不是标签；审阅工具保留批次分组与暂存功能，但当前快照所有候选均已有确定归类。
- 二审/最终入库：按 PREREG 口径二审后，再决定最终标签文件与拆分；不要在本文件上边洗边改规则。
