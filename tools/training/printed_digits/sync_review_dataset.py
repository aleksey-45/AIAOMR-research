"""Apply review-workspace label edits into fixed current labels and gray clean/dedup views.

Workflow contract:
1. Reads live review state (labels.jsonl, exclusions.jsonl, deferred.jsonl) under
   data_root/review/state.
2. Never touches the published local release directory or GitHub Release; clean/dedup are rebuilt
   into a local directory under out_root (default build/tmp/.../release_reviewed/<tag>/).
3. Rebinds label provenance to the gray manifest (gray_quant_l2_v1 inputs) and strips the per-row
   ``manifest_sha256`` binding before calling export_release builders.
4. Default mode updates the fixed tracked files ``labels/current.jsonl`` and
   ``labels/exclusions.jsonl`` in place after backing the previous versions up under
   data_root/recovery/before_sync_<stamp>/.
   ``--archive-tag <tag>`` additionally writes dated snapshot files (owner milestones only).
5. Refuses to export while any candidate is deferred or unlabeled; preserves specific exclusion
   reasons (e.g. letter_o_in_text). Only logical label/exclusion changes count as diffs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from tools.training.printed_digits import export_release as er

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_ROOT = REPO_ROOT / "build/tmp/training/printed_digits"
DEFAULT_GRAY_DATA_ROOT = REPO_ROOT / "build/tmp/training/printed_digits_gray"
DEFAULT_LABELS_DIR = REPO_ROOT / "tools/training/printed_digits/labels"
DEFAULT_OUT_ROOT = REPO_ROOT / "build/tmp/training/printed_digits/release_reviewed"

POSITIVE_LABELS = tuple(list("0123456789") + ["X"])
POSITIVE_SET = frozenset(POSITIVE_LABELS)
SUMMARY_ZONES = list(POSITIVE_LABELS) + ["other", "digit_fragment", "excluded_nondigit"]
VALID_LABEL_VALUES = frozenset(SUMMARY_ZONES[:-1])
VALID_EXCLUSION_STATUS = frozenset({"excluded_nondigit", "excluded_timesig"})
BT = chr(96)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"缺少 JSONL 文件: {path}")
    rows: list[dict[str, Any]] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError(f"{path} 第 {lineno} 行不是 JSON object")
        rows.append(obj)
    return rows


def jsonl_bytes(rows: list[dict[str, Any]]) -> bytes:
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    return text.encode("utf-8")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(jsonl_bytes(rows))


def _by_id(rows: list[dict[str, Any]], kind: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        cid = row.get("candidate_id")
        if not isinstance(cid, str) or not cid:
            raise ValueError(f"{kind} 存在非法 candidate_id: {row!r}")
        if cid in out:
            raise ValueError(f"{kind} 存在重复 candidate_id: {cid}")
        out[cid] = row
    return out


def _effective_map(
    labels_by_id: dict[str, dict[str, Any]],
    excl_by_id: dict[str, dict[str, Any]],
) -> dict[str, str]:
    eff: dict[str, str] = {}
    for cid, row in labels_by_id.items():
        eff[cid] = str(row["label"])
    for cid, row in excl_by_id.items():
        eff[cid] = str(row.get("status") or "excluded_nondigit")
    return eff


def prepare_sync_payload(
    *,
    labels: list[dict[str, Any]],
    exclusions: list[dict[str, Any]],
    deferred: list[dict[str, Any]],
    manifest_rows: list[dict[str, Any]],
    prev_labels: list[dict[str, Any]],
    prev_exclusions: list[dict[str, Any]],
    splits: dict[str, list[str]],
    excluded_units: list[str],
) -> dict[str, Any]:
    """Pure validation + snapshot rebind + logical diff computation (no disk I/O)."""
    manifest_by_id = _by_id(manifest_rows, "manifest")
    manifest_ids = set(manifest_by_id)
    labels_by_id = _by_id(labels, "labels")
    excl_by_id = _by_id(exclusions, "exclusions")
    overlap = set(labels_by_id) & set(excl_by_id)
    if overlap:
        raise ValueError(f"同时出现在 labels 和 exclusions 的候选: {sorted(overlap)[:5]}")

    if deferred:
        ids = sorted(str(r.get("candidate_id")) for r in deferred)
        raise ValueError(
            f"仍有 {len(ids)} 个候选留在 deferred（暂缓），导出前必须在审核台给确定归宿"
            f"（改标 0-9/X/o/f，或按 e 移入非数字排除）。前 10 个: {ids[:10]}"
        )
    unfinished = sorted(manifest_ids - set(labels_by_id) - set(excl_by_id))
    if unfinished:
        raise ValueError(
            f"仍有 {len(unfinished)} 个候选未给确定标签/排除（可能留在 inbox 未确认）。"
            f"前 10 个: {unfinished[:10]}"
        )
    extra = sorted((set(labels_by_id) | set(excl_by_id)) - manifest_ids)
    if extra:
        raise ValueError(f"存在灰度 manifest 之外的标签/排除候选 ({len(extra)}): {extra[:5]}")
    for cid, row in labels_by_id.items():
        if row.get("label") not in VALID_LABEL_VALUES:
            raise ValueError(f"非法标签 {row.get('label')!r}: {cid}")
    for cid, row in excl_by_id.items():
        if row.get("status") not in VALID_EXCLUSION_STATUS:
            raise ValueError(f"非法排除状态 {row.get('status')!r}: {cid}")

    prev_l_by_id = _by_id(prev_labels, "prev_labels")
    prev_e_by_id = _by_id(prev_exclusions, "prev_exclusions")
    prev_eff = _effective_map(prev_l_by_id, prev_e_by_id)
    cur_eff = _effective_map(labels_by_id, excl_by_id)

    unit_to_split: dict[str, str] = {}
    for split_name, units in splits.items():
        for u in units:
            unit_to_split[u] = split_name
    for u in excluded_units:
        unit_to_split[u] = "aside"

    rebound_labels: list[dict[str, Any]] = []
    prov_keys = ("product_commit", "product_exe_sha256", "export_schema_version", "mask_sha256")
    for cid in sorted(labels_by_id):
        row = labels_by_id[cid]
        mrec = manifest_by_id[cid]
        out = dict(row)
        for k in prov_keys:
            if mrec.get(k) is not None:
                out[k] = mrec[k]
        out.pop("manifest_sha256", None)
        prev = prev_l_by_id.get(cid)
        if prev is not None and prev.get("label") == row["label"]:
            if prev.get("recorded_at") is not None:
                out["recorded_at"] = prev["recorded_at"]
            if prev.get("review_method") is not None:
                out["review_method"] = prev["review_method"]
        rebound_labels.append(out)

    state_exclusions: list[dict[str, Any]] = []
    tracked_exclusions: list[dict[str, Any]] = []
    for cid in sorted(excl_by_id):
        row = excl_by_id[cid]
        status = str(row["status"])
        mrec = manifest_by_id[cid]
        reason = str(row.get("reason") or "nondigit_exclusion")
        if status == "excluded_nondigit":
            prev_e = prev_e_by_id.get(cid)
            prev_reason = (prev_e or {}).get("reason")
            if prev_reason and prev_reason != "nondigit_exclusion":
                reason = str(prev_reason)
            elif prev_e is None:
                reason = "manual_nondigit_exclusion"
            if prev_e is not None and prev_e.get("previous_label") is not None:
                prev_label_val = prev_e.get("previous_label")
                prev_zone_val = prev_e.get("previous_zone", prev_label_val)
            elif cid in prev_l_by_id:
                prev_label_val = prev_l_by_id[cid].get("label")
                prev_zone_val = prev_label_val
            else:
                prev_label_val = None
                prev_zone_val = None
            tracked_exclusions.append(
                {
                    "candidate_id": cid,
                    "status": "excluded_nondigit",
                    "previous_label": prev_label_val,
                    "previous_zone": prev_zone_val,
                    "reason": reason,
                    "source": mrec.get("source", row.get("source")),
                    "unit_key": mrec.get("unit_key", row.get("unit_key")),
                }
            )
        else:
            reason = str(row.get("reason") or "timesig")
            tracked_exclusions.append(
                {
                    "candidate_id": cid,
                    "status": status,
                    "previous_label": None,
                    "previous_zone": None,
                    "reason": reason,
                    "source": mrec.get("source", row.get("source")),
                    "unit_key": mrec.get("unit_key", row.get("unit_key")),
                }
            )
        state_exclusions.append(
            {
                "candidate_id": cid,
                "status": status,
                "reason": reason,
                "source": mrec.get("source", row.get("source")),
                "source_group": mrec.get("source_group", row.get("source_group", "")),
                "unit_key": mrec.get("unit_key", row.get("unit_key")),
            }
        )

    all_ids = sorted(manifest_ids | set(prev_eff))
    changes: list[dict[str, Any]] = []
    for cid in all_ids:
        old_v = prev_eff.get(cid)
        new_v = cur_eff.get(cid)
        if old_v == new_v:
            continue
        mrec = manifest_by_id.get(cid) or prev_l_by_id.get(cid) or prev_e_by_id.get(cid) or {}
        unit_key = str(mrec.get("unit_key", ""))
        changes.append(
            {
                "candidate_id": cid,
                "old_label": old_v,
                "new_label": new_v,
                "unit_key": unit_key,
                "split": unit_to_split.get(unit_key, "unknown"),
            }
        )

    zone_after = Counter(cur_eff.values())
    zone_before = Counter(prev_eff.values())
    added_pos = sum(
        1 for c in changes if c["new_label"] in POSITIVE_SET and c["old_label"] not in POSITIVE_SET
    )
    removed_pos = sum(
        1 for c in changes if c["old_label"] in POSITIVE_SET and c["new_label"] not in POSITIVE_SET
    )
    changed_by_split = Counter(str(c["split"]) for c in changes)
    summary: dict[str, Any] = {
        "logical_changes": len(changes),
        "changed_by_split": {
            k: int(changed_by_split.get(k, 0)) for k in ("train", "test", "external", "aside")
        },
        "holdout_external_changes": int(
            changed_by_split.get("test", 0) + changed_by_split.get("external", 0)
        ),
        "added_positive": added_pos,
        "removed_positive": removed_pos,
        "positive_before": int(sum(zone_before[k] for k in POSITIVE_LABELS)),
        "positive_after": int(sum(zone_after[k] for k in POSITIVE_LABELS)),
        "zone_counts_before": {k: int(zone_before.get(k, 0)) for k in SUMMARY_ZONES},
        "zone_counts_after": {k: int(zone_after.get(k, 0)) for k in SUMMARY_ZONES},
        "class_deltas": {
            k: int(zone_after.get(k, 0) - zone_before.get(k, 0)) for k in SUMMARY_ZONES
        },
    }
    return {
        "rebound_labels": rebound_labels,
        "state_exclusions": state_exclusions,
        "tracked_exclusions": tracked_exclusions,
        "changes": changes,
        "summary": summary,
    }


def _validate_tag(tag: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", tag):
        raise ValueError(f"非法 tag（仅允许字母数字下划线连字符）: {tag!r}")
    return tag


def _check_out_root(
    out_root: Path,
    data_root: Path,
    gray_data_root: Path,
    *,
    allow_non_build_out: bool = False,
) -> Path:
    resolved = out_root.resolve()
    exact_forbidden = {REPO_ROOT.resolve(), data_root.resolve(), gray_data_root.resolve()}
    if resolved in exact_forbidden:
        raise ValueError(f"拒绝将数据集直接写到仓库根或数据根目录: {resolved}")
    protected_release_dirs = [
        (data_root / "release").resolve(),
        (gray_data_root / "release").resolve(),
        (DEFAULT_DATA_ROOT / "release").resolve(),
        (REPO_ROOT / "release").resolve(),
    ]
    for fr in protected_release_dirs:
        if resolved == fr or fr in resolved.parents:
            raise ValueError(
                f"拒绝在受保护的 release 目录内生成数据集（禁止覆盖已发布 release）: {resolved}"
            )
    build_root = (REPO_ROOT / "build").resolve()
    if not allow_non_build_out and build_root not in resolved.parents:
        raise ValueError(f"数据集输出目录必须位于仓库 build/ 下（不入 git）: {resolved}")
    return resolved


def _post_sync(server_url: str, timeout_s: float = 60.0) -> dict[str, Any]:
    req = urllib.request.Request(
        server_url.rstrip("/") + "/api/sync",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("ok"):
        raise RuntimeError(f"审阅服务 /api/sync 失败: {data}")
    return data["summary"]


def _pick_unique_tag(base_tag: str, labels_dir: Path, out_root: Path) -> str:
    candidate = base_tag
    n = 1
    while True:
        clash = (labels_dir / f"reviewed_{candidate}.jsonl").exists() or (
            out_root / candidate
        ).exists()
        if not clash:
            return candidate
        n += 1
        candidate = f"{base_tag}_v{n}"


def _prepend_revision_readme(
    pkg_dir: Path,
    *,
    tag: str,
    summary: dict[str, Any],
    clean_totals: dict[str, int],
    dedup_totals: dict[str, int],
    data_version: str,
    labels_sha256: str,
    updated_tracked: bool,
) -> None:
    tracked_line = (
        "- Tracked labels updated in place: labels/current.jsonl and labels/exclusions.jsonl."
        if updated_tracked
        else "- Tracked labels: archived dated snapshot requested via --archive-tag; "
        "labels/current.jsonl was NOT modified."
    )
    lines = [
        "## Local owner revision (NOT GitHub Release dataset-2026-12-31)",
        "",
        f"- Revision tag: {BT}{tag}{BT} (rebuilt locally from review workspace labels)",
        f"- Data version: {BT}{data_version}{BT} (labels sha256 {BT}{labels_sha256}{BT})",
        tracked_line,
        "- Input feature: per-glyph grayscale gray_quant_l2_v1 (ink bright 16x24), "
        "same normalization family as the published clean view; never silent binary fallback.",
        f"- Logical label changes vs previous tracked snapshot: {summary['logical_changes']} "
        f"(train={summary['changed_by_split']['train']}, "
        f"test={summary['changed_by_split']['test']}, "
        f"external={summary['changed_by_split']['external']}, "
        f"aside={summary['changed_by_split']['aside']})",
        f"- clean totals now: {clean_totals} (train/test/external)",
        f"- dedup totals now: {dedup_totals} (train/test/external)",
        "- If labels in test/external were edited, they must be human visual corrections only; "
        "see ../revision_report.json -> holdout_external_changes and ../label_changes.jsonl.",
        "- Raw mask/gray relative paths in examples.csv resolve under the gray data root's raw/ "
        "(not copied into this local view).",
        "- Full diff and provenance: ../revision_report.json and ../label_changes.jsonl.",
        "",
    ]
    readme_path = pkg_dir / "README.md"
    orig = readme_path.read_text(encoding="utf-8") if readme_path.is_file() else ""
    readme_path.write_text("\n".join(lines) + "\n" + orig, encoding="utf-8")


def run_sync(
    *,
    data_root: Path = DEFAULT_DATA_ROOT,
    gray_data_root: Path = DEFAULT_GRAY_DATA_ROOT,
    labels_dir: Path = DEFAULT_LABELS_DIR,
    out_root: Path = DEFAULT_OUT_ROOT,
    tag: str | None = None,
    archive_tag: str | None = None,
    allow_empty_diff: bool = False,
    allow_non_build_out: bool = False,
    prev_labels_path: Path | None = None,
    prev_exclusions_path: Path | None = None,
    sync_fn: Any | None = None,
) -> dict[str, Any]:
    """Flush review state, validate full coverage, update current labels and gray clean/dedup."""
    data_root = data_root.resolve()
    gray_data_root = gray_data_root.resolve()
    labels_dir = labels_dir.resolve()
    out_root = _check_out_root(
        out_root.resolve(), data_root, gray_data_root, allow_non_build_out=allow_non_build_out
    )

    if sync_fn is not None:
        sync_fn(data_root)

    review_state = data_root / "review/state"
    labels = read_jsonl(review_state / "labels.jsonl")
    exclusions = read_jsonl(review_state / "exclusions.jsonl")
    deferred_path = review_state / "deferred.jsonl"
    deferred = read_jsonl(deferred_path) if deferred_path.is_file() else []

    manifest_path = gray_data_root / "manifest.jsonl"
    manifest_rows = er.load_jsonl(manifest_path)
    gray_manifest_sha = er.sha256_file(manifest_path)

    prev_labels_path = (prev_labels_path or labels_dir / "current.jsonl").resolve()
    prev_exclusions_path = (prev_exclusions_path or labels_dir / "exclusions.jsonl").resolve()
    prev_labels = read_jsonl(prev_labels_path)
    prev_exclusions = (
        read_jsonl(prev_exclusions_path) if prev_exclusions_path.is_file() else []
    )

    units = sorted({str(r["unit_key"]) for r in manifest_rows})
    splits, excl_units = er.assign_splits(units)

    payload = prepare_sync_payload(
        labels=labels,
        exclusions=exclusions,
        deferred=deferred,
        manifest_rows=manifest_rows,
        prev_labels=prev_labels,
        prev_exclusions=prev_exclusions,
        splits=splits,
        excluded_units=excl_units,
    )
    summary = payload["summary"]
    if summary["logical_changes"] == 0 and not allow_empty_diff:
        return {
            "ok": True,
            "wrote_snapshot": False,
            "logical_changes": 0,
            "base_snapshot": str(prev_labels_path),
            "message": "相对当前标签没有任何逻辑标签/排除改动，未改写文件。",
            "summary": summary,
        }

    if archive_tag is not None:
        eff_tag = _pick_unique_tag(_validate_tag(archive_tag), labels_dir, out_root)
    else:
        eff_tag = _validate_tag(tag or "current")
        if eff_tag != "current":
            eff_tag = _pick_unique_tag(eff_tag, labels_dir, out_root)
    write_current = archive_tag is None

    # Backup previous tracked current labels and gray state (all inside build/, git-ignored).
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = data_root / "recovery" / f"before_sync_{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for src, name in (
        (prev_labels_path, "current.jsonl"),
        (prev_exclusions_path, "exclusions.jsonl"),
    ):
        if src.is_file():
            shutil.copy2(src, backup_dir / name)
    gray_backup = gray_data_root / "recovery" / f"before_sync_{eff_tag}_{stamp}"
    gray_backup.mkdir(parents=True, exist_ok=True)
    for name in ("labels.jsonl", "exclusions.jsonl"):
        src = gray_data_root / "review/state" / name
        if src.is_file():
            shutil.copy2(src, gray_backup / name)

    gray_labels_path = gray_data_root / "review/state/labels.jsonl"
    gray_excl_path = gray_data_root / "review/state/exclusions.jsonl"
    write_jsonl(gray_labels_path, payload["rebound_labels"])
    write_jsonl(gray_excl_path, payload["state_exclusions"])
    labels_sha = er.sha256_file(gray_labels_path)
    data_version = labels_sha[:12]

    out_root.mkdir(parents=True, exist_ok=True)
    staging = out_root / f".staging_{eff_tag}_{os.getpid()}"
    final_dir = out_root / eff_tag
    old_dir = out_root / f".old_{eff_tag}_{os.getpid()}"
    committed = False
    try:
        if staging.exists():
            shutil.rmtree(staging)
        pkg_dir = staging / "printed-digits"
        pkg_dir.mkdir(parents=True)
        er.copy_license(pkg_dir)

        manifest_m, labels_by_id, excl_rows, meta = er.load_snapshot(gray_data_root)
        clean_stats = er.build_clean(
            gray_data_root,
            pkg_dir / "clean",
            manifest_m,
            labels_by_id,
            splits,
            excl_units,
            meta,
        )
        dedup_stats = er.build_dedup(pkg_dir / "clean", pkg_dir / "dedup", meta, splits, excl_units)

        _prepend_revision_readme(
            pkg_dir,
            tag=eff_tag,
            summary=summary,
            clean_totals=clean_stats["totals"],
            dedup_totals=dedup_stats["totals"],
            data_version=data_version,
            labels_sha256=labels_sha,
            updated_tracked=write_current,
        )

        report = {
            "tag": eff_tag,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "data_version": data_version,
            "labeling_protocol": (
                "single-annotator first-pass human labels with kNN-assisted batch confirmation "
                "and owner manual review/revision; not an independent two-annotator review"
            ),
            "previous_snapshot": {
                "labels_path": str(prev_labels_path),
                "labels_sha256": er.sha256_file(prev_labels_path),
                "exclusions_path": str(prev_exclusions_path),
                "exclusions_sha256": (
                    er.sha256_file(prev_exclusions_path)
                    if prev_exclusions_path.is_file()
                    else None
                ),
            },
            "manifest_sha256_gray": gray_manifest_sha,
            "manifest_sha256_live_review": meta["manifest_sha256"],
            "note_live_vs_gray_manifest": (
                "Live review workspace uses binary manifest b486a16c; labels were rebound by "
                "candidate_id to gray manifest for gray clean/dedup building."
            ),
            "labels_sha256": labels_sha,
            "exclusions_sha256": er.sha256_file(gray_excl_path),
            "backup_of_previous_labels": str(backup_dir),
            "backup_of_previous_gray_state": str(gray_backup),
            "output_dataset_dir": str(final_dir / "printed-digits"),
            "clean_totals": clean_stats["totals"],
            "dedup_totals": dedup_stats["totals"],
            "summary": summary,
            "not_published": (
                "Local build artifact only. Published GitHub Release dataset-2026-12-31 and local "
                "release/printed-digits are untouched."
            ),
        }
        write_jsonl(staging / "label_changes.jsonl", payload["changes"])
        (staging / "revision_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        staged_tracked = staging / "tracked_snapshot"
        staged_tracked.mkdir(parents=True, exist_ok=True)
        if write_current:
            s_labels = staged_tracked / "current.jsonl"
            s_excl = staged_tracked / "exclusions.jsonl"
            s_report = staged_tracked / "revision_report.json"
        else:
            s_labels = staged_tracked / f"reviewed_{eff_tag}.jsonl"
            s_excl = staged_tracked / f"excluded_nondigit_{eff_tag}.jsonl"
            s_report = staged_tracked / f"reviewed_{eff_tag}.report.json"
        shutil.copy2(gray_labels_path, s_labels)
        write_jsonl(s_excl, payload["tracked_exclusions"])
        tracked_report = dict(report)
        tracked_report["tracked_labels_sha256"] = er.sha256_file(s_labels)
        tracked_report["tracked_exclusions_sha256"] = er.sha256_file(s_excl)
        s_report.write_text(
            json.dumps(tracked_report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        if final_dir.exists():
            if old_dir.exists():
                shutil.rmtree(old_dir)
            final_dir.rename(old_dir)
        staging.rename(final_dir)
        committed = True
        if old_dir.exists():
            shutil.rmtree(old_dir, ignore_errors=True)
    finally:
        if not committed and staging.exists() and staging.parent.resolve() == out_root.resolve():
            shutil.rmtree(staging, ignore_errors=True)

    tracked_copied = True
    copy_error = None
    staged_pairs: list[tuple[str, str]] = []
    if archive_tag is not None:
        dest_labels = labels_dir / f"reviewed_{eff_tag}.jsonl"
        dest_excl = labels_dir / f"excluded_nondigit_{eff_tag}.jsonl"
        dest_report = labels_dir / f"reviewed_{eff_tag}.report.json"
        pairs = [
            (final_dir / "tracked_snapshot" / dest_labels.name, dest_labels),
            (final_dir / "tracked_snapshot" / dest_excl.name, dest_excl),
            (final_dir / "tracked_snapshot" / dest_report.name, dest_report),
        ]
        staged_pairs = [(str(s), str(d)) for s, d in pairs]
        try:
            labels_dir.mkdir(parents=True, exist_ok=True)
            for src, dst in pairs:
                if dst.exists():
                    raise FileExistsError(f"拒绝覆盖已存在 tracked 文件: {dst}")
                shutil.copy2(src, dst)
        except OSError as exc:
            tracked_copied = False
            copy_error = str(exc)
    else:
        dest_labels = labels_dir / "current.jsonl"
        dest_excl = labels_dir / "exclusions.jsonl"
        src_labels = final_dir / "tracked_snapshot" / "current.jsonl"
        src_excl = final_dir / "tracked_snapshot" / "exclusions.jsonl"
        tmp_labels = labels_dir / ".current.jsonl.tmp"
        tmp_excl = labels_dir / ".exclusions.jsonl.tmp"
        staged_pairs = [(str(src_labels), str(dest_labels)),
                        (str(src_excl), str(dest_excl))]
        try:
            labels_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_labels, tmp_labels)
            shutil.copy2(src_excl, tmp_excl)
            os.replace(tmp_labels, dest_labels)
            os.replace(tmp_excl, dest_excl)
        except OSError as exc:
            for tmp in (tmp_labels, tmp_excl):
                if tmp.exists():
                    tmp.unlink()
            tracked_copied = False
            copy_error = str(exc)

    return {
        "ok": True,
        "wrote_snapshot": True,
        "mode": "archive" if archive_tag is not None else "in_place",
        "tag": eff_tag,
        "data_version": data_version,
        "labels_sha256": labels_sha,
        "exclusions_sha256": er.sha256_file(dest_excl) if dest_excl.is_file() else None,
        "tracked_copied": tracked_copied,
        "copy_error": copy_error,
        "staged_tracked_pairs": staged_pairs,
        "backup_dir": str(backup_dir),
        "dataset_dir": str(final_dir / "printed-digits"),
        "summary": summary,
        "clean_totals": clean_stats["totals"],
        "dedup_totals": dedup_stats["totals"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
    parser.add_argument("--gray-data-root", type=Path, default=DEFAULT_GRAY_DATA_ROOT)
    parser.add_argument("--labels-dir", type=Path, default=DEFAULT_LABELS_DIR)
    parser.add_argument(
        "--prev-labels",
        type=Path,
        default=None,
        help="作为改动对照的上一标签文件（默认 labels/current.jsonl）",
    )
    parser.add_argument(
        "--prev-exclusions",
        type=Path,
        default=None,
        help="作为改动对照的上一排除清单（默认 labels/exclusions.jsonl）",
    )
    parser.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)
    parser.add_argument(
        "--tag",
        type=str,
        default=None,
        help="本地视图输出目录名（默认 current，原地替换最新本地视图）",
    )
    parser.add_argument(
        "--archive-tag",
        type=str,
        default=None,
        help="仅在 owner 要求归档时使用：除更新 current 外另存 reviewed_<tag> 等日期快照",
    )
    parser.add_argument(
        "--allow-empty-diff",
        action="store_true",
        help="即使没有逻辑标签改动也重建视图（默认不生成重复视图）",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="不调用 HTTP /api/sync，改为直接扫描审阅工作区文件夹 sync（服务未运行时可用）",
    )
    parser.add_argument("--server-url", type=str, default="http://127.0.0.1:8765")
    parser.add_argument(
        "--no-sync",
        action="store_true",
        help="假定 state/ 已是最新（已手动保存或调过 /api/sync），不再触发同步",
    )
    args = parser.parse_args(argv)

    if args.no_sync:
        sync_fn = None
    elif args.offline:
        from tools.training.printed_digits import review

        def _offline_sync(data_root: Path) -> None:
            res = review.sync_workspace(data_root / "review")
            if not res.get("ok"):
                raise RuntimeError(f"离线 sync_workspace 失败: {res.get('errors', res)}")

        sync_fn = _offline_sync
    else:

        def _http_sync(_data_root: Path) -> None:
            _post_sync(args.server_url)

        sync_fn = _http_sync

    result = run_sync(
        data_root=args.data_root,
        gray_data_root=args.gray_data_root,
        labels_dir=args.labels_dir,
        prev_exclusions_path=args.prev_exclusions,
        out_root=args.out_root,
        tag=args.tag,
        archive_tag=args.archive_tag,
        allow_empty_diff=args.allow_empty_diff,
        prev_labels_path=args.prev_labels,
        sync_fn=sync_fn,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
