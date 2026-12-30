#!/usr/bin/env python3
r"""把一个独立 extract 输出目录（新增单元）合并进主数据集与现有审阅工作区。

用途：产品 assessment 新增单元后，先只提取这些单元到独立 --out（如 build/tmp/training/
printed_digits/new_units），再运行本脚本把 raw/、manifest、timesig_exclusions、summary 与
review 工作区合并；已有人工标签与预览保持不变，只为新候选生成预览/上下文，之后重跑 prefill。
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

from tools.training.printed_digits import extract, review

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_manifest(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def merge(main_out: Path, new_out: Path, review_root: Path, prefill: bool = True) -> dict[str, Any]:
    main_out = main_out.resolve()
    new_out = new_out.resolve()
    review_root = review_root.resolve()
    main_manifest_path = main_out / "manifest.jsonl"
    new_manifest_path = new_out / "manifest.jsonl"
    old_meta = json.loads((main_out / "dataset_meta.json").read_text(encoding="utf-8"))
    new_meta = json.loads((new_out / "dataset_meta.json").read_text(encoding="utf-8"))
    old_records = _load_manifest(main_manifest_path)
    new_records = _load_manifest(new_manifest_path)
    old_sha = review._sha256_file(main_manifest_path)
    if old_sha != old_meta["manifest_sha256"]:
        raise RuntimeError("主 manifest 与 dataset_meta.json 记录的 sha 不一致，拒绝合并")
    prov_old = old_meta["provenance"]
    prov_new = new_meta["provenance"]
    if prov_old["product_exe_sha256"] != prov_new["product_exe_sha256"]:
        raise RuntimeError("新旧提取的 product_exe_sha256 不一致，请先全量重提取")
    if prov_old["config_sha256"] != prov_new["config_sha256"]:
        raise RuntimeError("新旧提取的 config_sha256 不一致，请先全量重提取")
    old_ids = {r["candidate_id"] for r in old_records}
    new_ids = {r["candidate_id"] for r in new_records}
    overlap = old_ids & new_ids
    if overlap:
        raise RuntimeError(f"新旧候选 ID 重叠（{len(overlap)}），拒绝合并: {sorted(overlap)[:3]}")
    old_units = {r["unit_key"] for r in old_records}
    new_units = sorted({r["unit_key"] for r in new_records})
    if old_units & set(new_units):
        raise RuntimeError(f"单元已存在于主数据集: {sorted(old_units & set(new_units))}")
    ws_meta = json.loads((review_root / "workspace.json").read_text(encoding="utf-8"))
    if ws_meta["manifest_sha256"] != old_sha:
        raise RuntimeError("review 工作区绑定的 manifest 与当前主 manifest 不一致，拒绝合并")
    ws_old_ids = set(ws_meta["candidate_ids"])
    if not ws_old_ids.issubset(old_ids):
        raise RuntimeError("review 工作区 candidate_ids 不是旧 manifest 子集")

    recovery = main_out / "recovery"
    recovery.mkdir(parents=True, exist_ok=True)
    backup_manifest = recovery / "manifest_before_merge.jsonl"
    backup_excl = recovery / "timesig_exclusions_before_merge.json"
    backup_ws = recovery / "workspace_before_merge.json"
    shutil.copy2(main_manifest_path, backup_manifest)
    shutil.copy2(main_out / "timesig_exclusions.json", backup_excl)
    shutil.copy2(review_root / "workspace.json", backup_ws)

    # 1) 拷贝新单元 raw/
    copied_raw: list[str] = []
    for unit_key in new_units:
        src = new_out / "raw" / unit_key
        dst = main_out / "raw" / unit_key
        if not src.is_dir():
            raise RuntimeError(f"新增单元 raw 缺失: {src}")
        if dst.exists():
            raise RuntimeError(f"目标 raw 已存在，拒绝覆盖: {dst}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst)
        copied_raw.append(unit_key)

    # 2) 合并 manifest / 拍号排除 / summary / 抽样图
    merged = sorted(old_records + new_records, key=extract.record_sort_key)
    old_summary = json.loads((main_out / "dataset_summary.json").read_text(encoding="utf-8"))
    new_summary = json.loads((new_out / "dataset_summary.json").read_text(encoding="utf-8"))
    unit_rows = list(old_summary["units"]) + list(new_summary["units"])
    prov = dict(prov_new)
    prov["base_product_commit"] = prov_old["product_commit"]
    prov["added_product_commit"] = prov_new["product_commit"]
    prov["added_units"] = new_units
    extract.write_dataset_outputs(main_out, merged, unit_rows, [], prov, ("tab", "non_tab"))
    new_sha = review._sha256_file(main_manifest_path)
    meta = json.loads((main_out / "dataset_meta.json").read_text(encoding="utf-8"))
    meta["provenance"]["note"] = (
        f"base 34 units extracted at {prov_old['product_commit']}; added {new_units} at "
        f"{prov_new['product_commit']}; same exe sha/config"
    )
    meta["provenance"]["base_product_commit"] = prov_old["product_commit"]
    meta["provenance"]["added_units"] = new_units
    extract._write_json(main_out / "dataset_meta.json", meta)

    old_excl = json.loads((backup_excl).read_text(encoding="utf-8"))["excluded"]
    new_excl = json.loads((new_out / "timesig_exclusions.json").read_text(encoding="utf-8"))["excluded"]
    excl_ids = {r["candidate_id"] for r in old_excl}
    overlap_excl = excl_ids & {r["candidate_id"] for r in new_excl}
    if overlap_excl:
        raise RuntimeError(f"拍号排除清单重叠: {sorted(overlap_excl)[:3]}")
    extract.write_timesig_exclusions(main_out, old_excl + new_excl)
    extract.write_contact_sheet(main_out, merged, 240)
    extract.write_nontab_contact_sheet(main_out, merged, 240)

    # 3) 扩展审阅工作区（旧预览/标签不动；新候选生成预览+上下文）
    all_excl = review.load_timesig_exclusions(main_out / "timesig_exclusions.json")
    records_by_id = {r["candidate_id"]: r for r in merged}
    old_by_id = {r["candidate_id"]: r for r in old_records}
    for cid in ws_old_ids:
        a, b = old_by_id[cid], records_by_id.get(cid)
        if b is None or a.get("mask_sha256") != b.get("mask_sha256") or a.get("context_sha256") != b.get("context_sha256"):
            raise RuntimeError(f"旧候选在新 manifest 中变化，拒绝迁移: {cid}")
    sources = list(ws_meta["sources"])
    selected_ids = review._selection(merged, sources, ws_meta.get("limit_per_source"))
    if not ws_old_ids.issubset(set(selected_ids)):
        raise RuntimeError("旧工作区候选不在新选择集内")
    new_selected = [cid for cid in selected_ids if cid not in ws_old_ids]
    tasks: list[tuple[Any, tuple[Any, ...]]] = []
    generated = 0
    for cid in new_selected:
        rec = records_by_id[cid]
        fname = review.candidate_filename(rec)
        if any((review_root / d / fname).exists() for d in review.PLACEMENT_DIRS):
            continue
        zone = "excluded_timesig" if cid in all_excl else f"inbox/{rec['source']}"
        tasks.append((review._render_preview, (main_manifest_path.parent / rec["mask_path"], rec, review_root / zone / fname)))
        context_src, _cbox, _cw, _ch = review._context_source(main_manifest_path, rec)
        context_out = review_root / review.CONTEXT_DIR / fname
        if not context_out.is_file():
            tasks.append((review._render_context_preview, (context_src, rec, context_out)))
        generated += 1
    review._run_render_tasks(tasks)
    counts = {
        "total": len(selected_ids),
        "by_source": {
            s: sum(1 for cid in selected_ids if records_by_id[cid]["source"] == s) for s in sources
        },
        "excluded_timesig": sum(1 for cid in selected_ids if cid in all_excl),
    }
    ws_meta["manifest_sha256"] = new_sha
    ws_meta["exclusions_sha256"] = review._sha256_file(main_out / "timesig_exclusions.json")
    ws_meta["candidate_ids"] = selected_ids
    ws_meta["counts"] = counts
    ws_meta["extended_at"] = review._now_iso()
    ws_meta["extended_units"] = sorted(set(ws_meta.get("extended_units", [])) | set(new_units))
    review._write_json(review_root / "workspace.json", ws_meta)
    review._write_text_atomic(review_root / "README.md", review._review_guide(ws_meta))
    sync1 = review.sync_workspace(review_root)
    if not sync1.get("ok"):
        raise RuntimeError(f"扩展后 sync 失败: {sync1.get('errors')}")
    prefill_summary = None
    if prefill:
        prefill_summary = review.prefill_suggestions(review_root)
        sync2 = review.sync_workspace(review_root)
        if not sync2.get("ok"):
            raise RuntimeError(f"prefill 后 sync 失败: {sync2.get('errors')}")
    return {
        "added_units": new_units,
        "added_candidates": len(new_records),
        "new_total": len(merged),
        "new_manifest_sha256": new_sha,
        "new_exclusions": len(all_excl),
        "workspace_new_candidates": generated,
        "workspace_total": len(selected_ids),
        "labels_after": sync1.get("reviewed"),
        "prefill": prefill_summary,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="合并新增单元的提取结果到主数据集与审阅工作区")
    parser.add_argument("--main-out", type=Path, default=REPO_ROOT / "build/tmp/training/printed_digits")
    parser.add_argument("--new-out", type=Path, required=True)
    parser.add_argument("--review-root", type=Path, default=None)
    parser.add_argument("--no-prefill", action="store_true")
    args = parser.parse_args(argv)
    review_root = args.review_root or (args.main_out / "review")
    result = merge(args.main_out, args.new_out, review_root, prefill=not args.no_prefill)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
