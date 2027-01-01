"""Freeze a dated label snapshot under explicit owner label-policy revisions.

Owner decisions on 2026-12-31:
1. The letter x in repeat counts such as 4x is labeled by glyph shape as X (class 10).
   Whether an X glyph becomes a musical mute note is decided by product context
   gates (TAB string / candidate group / mute gate), not by the glyph classifier.
2. Complete letter o/O candidates are neither 0 positives nor other negatives:
   they move from other into excluded_nondigit (reason letter_o_in_text) so they
   do not teach rejection of shape-similar 0.

This script never deletes candidates or images and never rewrites older snapshots
or release archives. It writes a new label JSONL, a new nondigit-exclusion JSONL,
and a JSON hash report.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

POSITIVE_LABELS = frozenset(list("0123456789") + ["X"])

# Confirmed complete letter o/O in "other" after checking glyph plus context
# ("Chorus", "Intro", "Out...", "Rose...", "no"). Four lookalikes (a D-shaped
# letter, an "e", and two sharp signs) were inspected and left in "other".
OTHER_LETTER_O_IDS_20261231: tuple[str, ...] = (
    "P/bass/aitsura_zenin_dousoukai:re_p1_x307_y3749_w27_h24",
    "P/bass/aitsura_zenin_dousoukai:re_p1_x422_y408_w27_h25",
    "P/bass/aitsura_zenin_dousoukai:re_p4_x298_y2214_w27_h24",
    "P/bass/aitsura_zenin_dousoukai:re_p6_x254_y4157_w35_h35",
    "P/bass/aitsura_zenin_dousoukai:re_p6_x366_y4167_w27_h25",
    "P/bass/go_go_maniac:re_p1_x829_y602_w27_h25",
    "P/bass/ishizue_no_kakan:re_p3_x3770_y73_w22_h23",
    "P/bass/ishizue_no_kakan:re_p5_x3770_y73_w22_h23",
    "P/clarinet/rosen_aus_dem_sueden:re_p1_x728_y480_w40_h37",
)

REPEAT_X_RULE = (
    "repeat_ending 中 4x 的 x 按视觉叉形字形归入 X（类别 10）；是否构成音乐闷音由产品上下文门决定。"
)
LETTER_O_RULE = (
    "完整字母 o/O 不进 0、也不留在 other 作拒认负样本，统一移入 excluded_nondigit "
    "(reason=letter_o_in_text)；字母残缺片段不在本规则范围内。"
)


def _check_unique_ids(rows: list[dict[str, Any]], kind: str) -> set[str]:
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("candidate_id"), str):
            raise ValueError(f"{kind} 行缺合法 candidate_id: {row!r}")
        cid = row["candidate_id"]
        if cid in seen:
            raise ValueError(f"{kind} 含重复 candidate_id: {cid}")
        seen.add(cid)
    return seen


def apply_o_exclusion_policy(
    labels: list[dict[str, Any]],
    exclusions: list[dict[str, Any]],
    o_ids: tuple[str, ...],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Move listed other IDs into exclusions without altering positive labels."""
    label_ids = _check_unique_ids(labels, "labels")
    exclusion_ids = _check_unique_ids(exclusions, "exclusions")
    overlap = label_ids & exclusion_ids
    if overlap:
        raise ValueError(f"labels 与 exclusions 存在重叠 candidate_id: {sorted(overlap)[:5]}")
    if len(set(o_ids)) != len(o_ids):
        raise ValueError("o_ids 内含重复 candidate_id")

    label_by_id = {row["candidate_id"]: row for row in labels}
    for cid in o_ids:
        row = label_by_id.get(cid)
        if row is None:
            raise ValueError(f"待排除的 candidate_id 不在 labels 中: {cid}")
        actual_label = row.get("label")
        if actual_label != "other":
            raise ValueError(
                f"只允许把 label=other 的项移入排除，拒绝改动 {actual_label!r}: {cid}"
            )

    o_set = set(o_ids)
    new_labels = [row for row in labels if row["candidate_id"] not in o_set]
    added_exclusions = [
        {
            "candidate_id": label_by_id[cid]["candidate_id"],
            "previous_label": "other",
            "previous_zone": "other",
            "reason": "letter_o_in_text",
            "source": label_by_id[cid]["source"],
            "unit_key": label_by_id[cid]["unit_key"],
        }
        for cid in sorted(o_ids)
    ]
    new_exclusions = sorted(
        [*exclusions, *added_exclusions], key=lambda row: row["candidate_id"]
    )

    before_counts = Counter(str(row["label"]) for row in labels)
    after_counts = Counter(str(row["label"]) for row in new_labels)
    positive_before = sum(before_counts[c] for c in POSITIVE_LABELS)
    positive_after = sum(after_counts[c] for c in POSITIVE_LABELS)
    if positive_before != positive_after:
        raise AssertionError("正类标签数量在排除 other 时发生了变化")

    summary: dict[str, Any] = {
        "labels_before": len(labels),
        "labels_after": len(new_labels),
        "positive_before": positive_before,
        "positive_after": positive_after,
        "x_count": after_counts["X"],
        "other_before": before_counts["other"],
        "other_after": after_counts["other"],
        "digit_fragment": after_counts["digit_fragment"],
        "exclusions_before": len(exclusions),
        "exclusions_after": len(new_exclusions),
        "moved_from_other_to_exclusion": len(o_ids),
        "positive_label_changes": 0,
    }
    return new_labels, new_exclusions, summary


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"{path} 第 {lineno} 行不是 JSON object")
            rows.append(row)
    if not rows:
        raise ValueError(f"{path} 为空")
    return rows


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    base = Path("tools/training/printed_digits")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--labels-in", type=Path, default=base / "labels/first_pass_20261230_v2.jsonl"
    )
    parser.add_argument(
        "--exclusions-in", type=Path, default=base / "nondigit_exclusions_20261230_v2.jsonl"
    )
    parser.add_argument("--out-labels", type=Path, default=base / "labels/reviewed_20261231.jsonl")
    parser.add_argument(
        "--out-exclusions", type=Path, default=base / "excluded_nondigit_20261231.jsonl"
    )
    parser.add_argument(
        "--out-report", type=Path, default=base / "labels/reviewed_20261231.report.json"
    )
    parser.add_argument(
        "--clean-examples",
        type=Path,
        default=None,
        help="可选：clean/examples.csv 路径，校验被排除项与 clean 视图零重合",
    )
    args = parser.parse_args(argv)

    labels = _read_jsonl(args.labels_in)
    exclusions = _read_jsonl(args.exclusions_in)
    new_labels, new_exclusions, summary = apply_o_exclusion_policy(
        labels, exclusions, OTHER_LETTER_O_IDS_20261231
    )

    clean_overlap = None
    if args.clean_examples is not None:
        with args.clean_examples.open("r", encoding="utf-8", newline="") as handle:
            clean_ids = {row["candidate_id"] for row in csv.DictReader(handle)}
        clean_overlap = len(clean_ids & set(OTHER_LETTER_O_IDS_20261231))
        if clean_overlap != 0:
            raise ValueError(f"被移出 other 的 ID 与 clean/examples.csv 有 {clean_overlap} 个重合")

    _write_jsonl(args.out_labels, new_labels)
    _write_jsonl(args.out_exclusions, new_exclusions)

    report = {
        "policy_date": "2026-12-31",
        "labeling_protocol": (
            "single-annotator first-pass human labels with kNN-assisted batch confirmation "
            "and owner rule revisions; not an independent two-annotator second review"
        ),
        "rules": {"repeat_4x_x": REPEAT_X_RULE, "letter_o": LETTER_O_RULE},
        "inputs": {
            "labels": {"path": str(args.labels_in), "sha256": _sha256(args.labels_in)},
            "exclusions": {
                "path": str(args.exclusions_in),
                "sha256": _sha256(args.exclusions_in),
            },
        },
        "outputs": {
            "labels": {"path": str(args.out_labels), "sha256": _sha256(args.out_labels)},
            "exclusions": {
                "path": str(args.out_exclusions),
                "sha256": _sha256(args.out_exclusions),
            },
        },
        "clean_examples_overlap_with_moved_ids": clean_overlap,
        "summary": summary,
        "moved_candidate_ids": list(OTHER_LETTER_O_IDS_20261231),
    }
    args.out_report.parent.mkdir(parents=True, exist_ok=True)
    args.out_report.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="",
    )
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    print("labels sha256:", report["outputs"]["labels"]["sha256"])
    print("exclusions sha256:", report["outputs"]["exclusions"]["sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
