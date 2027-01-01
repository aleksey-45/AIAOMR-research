from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from tools.training.printed_digits import export_release as er
from tools.training.printed_digits import sync_review_dataset as srd


def _lrow(cid: str, label: str, recorded_at: str = "2026-12-31T00:00:00+08:00") -> dict:
    return {
        "candidate_id": cid,
        "label": label,
        "source": "tab",
        "source_group": "tab",
        "unit_key": cid.split(":")[0],
        "recorded_at": recorded_at,
        "review_method": "folder_location",
        "manifest_sha256": "old_manifest_sha",
    }


def _erow(cid: str, reason: str = "nondigit_exclusion") -> dict:
    return {
        "candidate_id": cid,
        "status": "excluded_nondigit",
        "reason": reason,
        "source": "tab",
        "source_group": "tab",
        "unit_key": cid.split(":")[0],
    }


def test_prepare_sync_payload_guards_reasons_and_timestamps() -> None:
    manifest = [
        {"candidate_id": cid, "unit_key": cid.split(":")[0]}
        for cid in (
            "P/bass/u_train:a",
            "P/bass/u_train:b",
            "P/bass/u_train:o",
            "P/bass/black_shout:t1",
        )
    ]
    prev_labels = [
        _lrow("P/bass/u_train:a", "3"),
        _lrow("P/bass/u_train:b", "other"),
        _lrow("P/bass/black_shout:t1", "5"),
    ]
    prev_excl = [
        {
            "candidate_id": "P/bass/u_train:o",
            "previous_label": "other",
            "previous_zone": "other",
            "reason": "letter_o_in_text",
        }
    ]
    labels = [
        _lrow("P/bass/u_train:a", "0", recorded_at="2027-01-01T12:00:00+08:00"),
        _lrow("P/bass/u_train:b", "8", recorded_at="2027-01-01T12:00:01+08:00"),
        _lrow("P/bass/black_shout:t1", "5", recorded_at="2027-01-01T12:00:02+08:00"),
    ]
    exclusions = [_erow("P/bass/u_train:o", "nondigit_exclusion")]
    splits = {
        "train": ["P/bass/u_train"],
        "test": ["P/bass/black_shout"],
        "external": ["V/bass/u_ext"],
    }
    excl_units = ["P/bass/gallery_without_tab"]

    with pytest.raises(ValueError, match="deferred"):
        srd.prepare_sync_payload(
            labels=labels,
            exclusions=exclusions,
            deferred=[{"candidate_id": "P/bass/u_train:missing"}],
            manifest_rows=manifest,
            prev_labels=prev_labels,
            prev_exclusions=prev_excl,
            splits=splits,
            excluded_units=excl_units,
        )

    with pytest.raises(ValueError, match="未给确定标签"):
        srd.prepare_sync_payload(
            labels=labels[:2],
            exclusions=exclusions,
            deferred=[],
            manifest_rows=manifest,
            prev_labels=prev_labels,
            prev_exclusions=prev_excl,
            splits=splits,
            excluded_units=excl_units,
        )

    payload = srd.prepare_sync_payload(
        labels=labels,
        exclusions=exclusions,
        deferred=[],
        manifest_rows=manifest,
        prev_labels=prev_labels,
        prev_exclusions=prev_excl,
        splits=splits,
        excluded_units=excl_units,
    )
    reb = {r["candidate_id"]: r for r in payload["rebound_labels"]}
    assert all("manifest_sha256" not in r for r in reb.values())
    assert reb["P/bass/u_train:a"]["recorded_at"] == "2027-01-01T12:00:00+08:00"
    assert reb["P/bass/u_train:b"]["recorded_at"] == "2027-01-01T12:00:01+08:00"
    excl_map = {r["candidate_id"]: r for r in payload["state_exclusions"]}
    assert excl_map["P/bass/u_train:o"]["reason"] == "letter_o_in_text"
    assert payload["tracked_exclusions"][0]["previous_label"] == "other"
    s = payload["summary"]
    assert s["logical_changes"] == 2  # a:3->0 and b:other->8; t1 label unchanged (5)
    assert s["changed_by_split"]["train"] == 2
    assert s["holdout_external_changes"] == 0
    assert s["added_positive"] == 1  # b: other -> 8
    assert s["removed_positive"] == 0  # a: 3 -> 0 is positive to positive

    # unchanged label rows keep their previous recorded_at even when sync refreshes it
    refreshed = [
        _lrow("P/bass/u_train:a", "3", recorded_at="2027-01-01T15:00:00+08:00"),
        _lrow("P/bass/u_train:b", "other", recorded_at="2027-01-01T15:00:00+08:00"),
        _lrow("P/bass/black_shout:t1", "5", recorded_at="2027-01-01T15:00:00+08:00"),
    ]
    payload2 = srd.prepare_sync_payload(
        labels=refreshed,
        exclusions=exclusions,
        deferred=[],
        manifest_rows=manifest,
        prev_labels=prev_labels,
        prev_exclusions=prev_excl,
        splits=splits,
        excluded_units=excl_units,
    )
    assert payload2["summary"]["logical_changes"] == 0
    reb2 = {r["candidate_id"]: r for r in payload2["rebound_labels"]}
    assert reb2["P/bass/u_train:a"]["recorded_at"] == "2026-12-31T00:00:00+08:00"

    # new manual exclusion from label gets reason and previous_label recorded
    moved_excl = [
        _erow("P/bass/u_train:o"),
        _erow("P/bass/u_train:a"),
    ]
    remaining_labels = [r for r in refreshed if r["candidate_id"] != "P/bass/u_train:a"]
    payload3 = srd.prepare_sync_payload(
        labels=remaining_labels,
        exclusions=moved_excl,
        deferred=[],
        manifest_rows=manifest,
        prev_labels=prev_labels,
        prev_exclusions=prev_excl,
        splits=splits,
        excluded_units=excl_units,
    )
    tex = {r["candidate_id"]: r for r in payload3["tracked_exclusions"]}
    assert tex["P/bass/u_train:o"]["reason"] == "letter_o_in_text"
    assert tex["P/bass/u_train:a"]["reason"] == "manual_nondigit_exclusion"
    assert tex["P/bass/u_train:a"]["previous_label"] == "3"
    assert payload3["summary"]["removed_positive"] == 1


def _write_gray_fixture(
    root: Path,
) -> tuple[Path, Path, Path, list[dict]]:
    data_root = root / "live_data"
    gray_root = root / "gray_data"
    labels_dir = root / "tracked_labels"
    for p in (data_root / "review/state", gray_root / "review/state", labels_dir):
        p.mkdir(parents=True, exist_ok=True)

    units_labels = [
        ("P/bass/u_train", "c1", "3"),
        ("P/bass/u_train", "c2", "other"),
        ("P/bass/black_shout", "h1", "7"),
        ("P/bass/go_go_maniac", "h2", "7"),
        ("P/bass/night_dancer", "h3", "7"),
        ("V/bass/u_ext", "v1", "2"),
        ("P/bass/gallery_without_tab", "a1", "other"),
        ("P/bass/slur_tie_slide_stress", "a2", "other"),
        ("P/piano/parade", "a3", "other"),
    ]
    manifest_rows: list[dict] = []
    for idx, (unit, local, _lb) in enumerate(units_labels):
        cid = f"{unit}:{local}"
        w, h = 8 + (idx % 3), 12
        rel_gray = f"raw/{unit}/export/gray/{local}.png"
        rel_mask = f"raw/{unit}/export/mask/{local}.png"
        gp = gray_root / rel_gray
        mp = gray_root / rel_mask
        gp.parent.mkdir(parents=True, exist_ok=True)
        mp.parent.mkdir(parents=True, exist_ok=True)
        im = Image.new("L", (w, h), 250)
        for yy in range(2, 2 + (idx % 4) + 2):
            for xx in range(2, min(w - 1, 3 + idx)):
                im.putpixel((xx, yy), 20)
        im.save(gp)
        im.point(lambda v: 0 if v < 128 else 255).save(mp)
        manifest_rows.append(
            {
                "candidate_id": cid,
                "unit_key": unit,
                "source": "tab",
                "source_group": "tab",
                "page": 0,
                "width": w,
                "height": h,
                "mask_path": rel_mask,
                "gray_path": rel_gray,
                "mask_sha256": er.sha256_file(mp),
                "gray_sha256": er.sha256_file(gp),
                "product_commit": "gcommit",
                "product_exe_sha256": "gexe",
                "export_schema_version": 3,
            }
        )

    manifest_bytes = "".join(json.dumps(r, sort_keys=True) + "\n" for r in manifest_rows).encode(
        "utf-8"
    )
    (gray_root / "manifest.jsonl").write_bytes(manifest_bytes)
    pub = data_root / "release/printed-digits"
    pub.mkdir(parents=True)
    (pub / "SENTINEL.txt").write_text("published-untouched", encoding="utf-8")
    return data_root, gray_root, labels_dir, manifest_rows


def test_run_sync_end_to_end_updates_current_in_place_and_guards(tmp_path: Path) -> None:
    data_root, gray_root, labels_dir, mrows = _write_gray_fixture(tmp_path)
    prev_labels = [
        _lrow(m["candidate_id"], lb)
        for m, lb in zip(mrows, ["3", "other", "7", "7", "7", "2", "other", "other", "other"],
                         strict=True)
    ]
    srd.write_jsonl(labels_dir / "current.jsonl", prev_labels)
    srd.write_jsonl(labels_dir / "exclusions.jsonl", [])

    cur_labels = [
        _lrow(m["candidate_id"], lb, recorded_at="2027-01-01T13:00:00+08:00")
        for m, lb in zip(mrows, ["other", "0", "7", "7", "7", "2", "other", "other", "other"],
                         strict=True)
    ]
    srd.write_jsonl(data_root / "review/state/labels.jsonl", cur_labels)
    srd.write_jsonl(data_root / "review/state/exclusions.jsonl", [])
    srd.write_jsonl(data_root / "review/state/deferred.jsonl", [])

    sync_calls: list[Path] = []
    out_root = tmp_path / "out_build"
    res = srd.run_sync(
        data_root=data_root,
        gray_data_root=gray_root,
        labels_dir=labels_dir,
        out_root=out_root,
        allow_non_build_out=True,
        sync_fn=lambda dr: sync_calls.append(dr),
    )
    assert sync_calls == [data_root.resolve()]
    assert res["ok"] and res["wrote_snapshot"] and res["tracked_copied"]
    assert res["mode"] == "in_place"
    assert res["summary"]["logical_changes"] == 2
    assert res["summary"]["changed_by_split"]["train"] == 2
    assert res["clean_totals"]["train"] == 1  # c1 removed from train, c2 added to train

    # previous current labels were backed up under build/ (data_root/recovery)
    backups = list((data_root / "recovery").glob("before_sync_*/current.jsonl"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == srd.jsonl_bytes(prev_labels)

    new_labels = {r["candidate_id"]: r for r in srd.read_jsonl(labels_dir / "current.jsonl")}
    assert new_labels["P/bass/u_train:c2"]["label"] == "0"
    assert new_labels["P/bass/u_train:c1"]["label"] == "other"
    assert all("manifest_sha256" not in r for r in new_labels.values())

    pkg = Path(res["dataset_dir"])
    assert not (pkg / "original").exists()
    assert not (pkg / "SHA256SUMS").exists()
    split_doc = json.loads((pkg / "clean/split.json").read_text(encoding="utf-8"))
    assert len(split_doc["data_version"]) == 12
    assert split_doc["labels_sha256"] == res["labels_sha256"]

    with (pkg / "clean/examples.csv").open(encoding="utf-8", newline="") as f:
        ex_csv = list(er.csv.DictReader(f))
    train_ex = [r for r in ex_csv if r["set"] == "train"]
    assert {r["candidate_id"] for r in train_ex} == {"P/bass/u_train:c2"}
    lb_idx = er.read_idx_labels(pkg / "clean/train-labels-idx1-ubyte.gz")
    assert len(lb_idx) == len(train_ex) and int(lb_idx[0]) == 0
    for r in ex_csv:
        assert (gray_root / r["gray_path"]).is_file(), r["gray_path"]

    assert (data_root / "release/printed-digits/SENTINEL.txt").read_text(encoding="utf-8") == (
        "published-untouched"
    )
    assert (out_root / "current/revision_report.json").is_file()

    # deferred blocks export before any current label file is rewritten
    srd.write_jsonl(
        data_root / "review/state/deferred.jsonl",
        [{"candidate_id": "P/bass/u_train:c1", "status": "deferred"}],
    )
    before = (labels_dir / "current.jsonl").read_bytes()
    with pytest.raises(ValueError, match="deferred"):
        srd.run_sync(
            data_root=data_root,
            gray_data_root=gray_root,
            labels_dir=labels_dir,
            out_root=out_root,
            allow_non_build_out=True,
            sync_fn=lambda dr: None,
        )
    assert (labels_dir / "current.jsonl").read_bytes() == before

    # published release path refused
    with pytest.raises(ValueError, match="拒绝"):
        srd.run_sync(
            data_root=data_root,
            gray_data_root=gray_root,
            labels_dir=labels_dir,
            out_root=data_root / "release/subdir",
            allow_non_build_out=True,
            sync_fn=lambda dr: None,
        )


def test_run_sync_archive_tag_keeps_current_untouched(tmp_path: Path) -> None:
    data_root, gray_root, labels_dir, mrows = _write_gray_fixture(tmp_path)
    prev_labels = [
        _lrow(m["candidate_id"], lb)
        for m, lb in zip(mrows, ["3", "other", "7", "7", "7", "2", "other", "other", "other"],
                         strict=True)
    ]
    srd.write_jsonl(labels_dir / "current.jsonl", prev_labels)
    srd.write_jsonl(labels_dir / "exclusions.jsonl", [])
    cur_labels = [
        _lrow(m["candidate_id"], lb, recorded_at="2027-01-01T13:00:00+08:00")
        for m, lb in zip(mrows, ["other", "0", "7", "7", "7", "2", "other", "other", "other"],
                         strict=True)
    ]
    srd.write_jsonl(data_root / "review/state/labels.jsonl", cur_labels)
    srd.write_jsonl(data_root / "review/state/exclusions.jsonl", [])
    srd.write_jsonl(data_root / "review/state/deferred.jsonl", [])

    out_root = tmp_path / "out_build"
    res = srd.run_sync(
        data_root=data_root,
        gray_data_root=gray_root,
        labels_dir=labels_dir,
        out_root=out_root,
        archive_tag="20270102",
        allow_non_build_out=True,
        sync_fn=lambda dr: None,
    )
    assert res["mode"] == "archive"
    assert res["tag"] == "20270102"
    assert (labels_dir / "reviewed_20270102.jsonl").is_file()
    assert (labels_dir / "excluded_nondigit_20270102.jsonl").is_file()
    assert (labels_dir / "current.jsonl").read_bytes() == srd.jsonl_bytes(prev_labels)
    pkg = Path(res["dataset_dir"])
    assert (pkg.parent / "tracked_snapshot/reviewed_20270102.jsonl").is_file()
