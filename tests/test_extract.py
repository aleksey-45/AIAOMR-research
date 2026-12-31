from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from tools.training.printed_digits import extract


def _make_png(path: Path, w: int, h: int, fill: int = 255) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("L", (w, h), fill).save(path)


def _write_unit(
    root: Path,
    key: str,
    images: list[str],
    extra: dict[str, Any] | None = None,
) -> Path:
    udir = root / key
    udir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {"class": key.split("/")[0], "images": images}
    if extra:
        manifest.update(extra)
    (udir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for rel in images:
        p = udir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_bytes(b"png")
    return udir


def test_discover_units_excludes_template_and_nested_manifest_and_keeps_frame_order(
    tmp_path: Path,
) -> None:
    ass = tmp_path / "assessment"
    _write_unit(ass, "P/bass/unit_a", ["images/b.png", "images/a.png"])
    _write_unit(ass, "_template", ["page.png"])
    _write_unit(ass, "P/_hidden/secret", ["page.png"])
    # 嵌套 expected/manifest.json 不得被当成独立单元
    _write_unit(ass, "P/bass/unit_a/expected", ["not_real.png"])

    units = extract.discover_units(ass)
    assert [u.unit_key for u in units] == ["P/bass/unit_a"]
    assert [p.name for p in units[0].images] == ["b.png", "a.png"]


def test_discover_units_fails_loud_on_missing_or_empty_images(tmp_path: Path) -> None:
    ass = tmp_path / "assessment"
    _write_unit(ass, "P/bass/missing", ["images/ok.png", "images/absent.png"])
    (ass / "P/bass/missing/images/absent.png").unlink()
    with pytest.raises(FileNotFoundError):
        extract.discover_units(ass)

    ass2 = tmp_path / "assessment_empty"
    _write_unit(ass2, "P/bass/empty", [])
    with pytest.raises(ValueError):
        extract.discover_units(ass2)


def test_command_and_manifest_layout_match_product_assessment_rules(tmp_path: Path) -> None:
    ass = tmp_path / "assessment"
    _write_unit(
        ass,
        "V/piano/p1",
        ["v2.png", "v1.png"],
        {"instruments": "piano:staff,staff*", "rows": ["staff"], "stitch_domain": "video_row"},
    )
    unit = extract.discover_units(ass)[0]
    assert extract.manifest_layout_args(unit) == [
        "--stitch-domain", "video_row", "--instruments", "piano:staff,staff*"
    ]
    cmd = extract.build_command(tmp_path / "exe.exe", unit, tmp_path / "o", tmp_path / "d", tmp_path / "e")
    assert cmd[cmd.index("--input") + 1 : cmd.index("--out")] == [
        str(p) for p in unit.images
    ]
    assert "--no-review" in cmd and "--until" in cmd
    assert cmd[cmd.index("--class") + 1] == "V"

    bad_unit = extract.UnitSpec(
        **{**unit.__dict__, "manifest": {"images": ["a"], "stitch_domain": "bad_domain"}}
    )
    with pytest.raises(ValueError):
        extract.manifest_layout_args(bad_unit)


def _fake_export_out(root: Path) -> tuple[extract.UnitSpec, dict[str, Any]]:
    udir = _write_unit(root / "product/assessment", "P/bass/u1", ["p1.png"])
    unit = extract.UnitSpec(
        unit_key="P/bass/u1",
        cls="P",
        instrument="bass",
        unit_id="u1",
        unit_dir=udir,
        images=((udir / "p1.png").resolve(),),
        manifest={"images": ["p1.png"]},
    )
    export_dir = root / "raw/P/bass/u1/export"
    sk_dir = root / "raw/P/bass/u1/dump/skeleton"
    sk_dir.mkdir(parents=True, exist_ok=True)
    (sk_dir / "skeleton.json").write_text(
        json.dumps({"measures": [{"index": 1, "page": 1, "system": 0}, {"index": 2, "page": 2, "system": 1}]}),
        encoding="utf-8",
    )

    def cell_payload(cell_idx: int, glyphs: list[tuple[int, int, int]]) -> dict[str, Any]:
        items = []
        for k, (w, h, fill) in enumerate(glyphs):
            rel = f"glyphs/c{cell_idx}_g{k}.png"
            _make_png(export_dir / rel, w, h, fill)
            bbox = [10 + 30 * k, 20, 10 + 30 * k + w, 20 + h]
            cbox = [max(0, bbox[0] - 5), max(0, bbox[1] - 5), bbox[2] + 5, bbox[3] + 5]
            rel_context = f"contexts/c{cell_idx}_g{k}.png"
            _make_png(export_dir / rel_context, cbox[2] - cbox[0], cbox[3] - cbox[1], 180)
            rel_gray = f"gray/c{cell_idx}_g{k}.png"
            _make_png(export_dir / rel_gray, w, h, 90)
            items.append(
                {
                    "candidate_id": f"c{cell_idx}_g{k}",
                    "glyph_index": k,
                    "bbox": bbox,
                    "width": w,
                    "height": h,
                    "tab_line_index": 0,
                    "string": 4,
                    "mask_path": rel,
                    "gray_path": rel_gray,
                    "context_path": rel_context,
                    "context_bbox": cbox,
                    "context_width": cbox[2] - cbox[0],
                    "context_height": cbox[3] - cbox[1],
                }
            )
        return {
            "schema_version": 3,
            "kind": "tab_glyph_training_export",
            "gray_polarity": "ink_dark",
            "cell_index": cell_idx,
            "coord_space": "tab_input",
            "bbox_format": "[x, y, x1, y1]",
            "spacing": 43.0,
            "candidate_count": len(items),
            "candidates": items,
        }

    (export_dir / "cells").mkdir(parents=True, exist_ok=True)
    # 逆序写文件，验证 manifest 按 cell_index 排序而非创建顺序
    (export_dir / "cells/cell_2.json").write_text(json.dumps(cell_payload(2, [(22, 24, 255)])), encoding="utf-8")
    (export_dir / "cells/cell_1.json").write_text(
        json.dumps(cell_payload(1, [(13, 33, 200), (21, 24, 180)])), encoding="utf-8"
    )
    run_info = {
        "provenance": {
            "product_commit": "abc123",
            "product_dirty": False,
            "product_exe_sha256": "deadbeef",
            "config_sha256": "cafe",
            "extract_version": "0.1.0",
        },
        "export_dir_rel": "raw/P/bass/u1/export",
        "dump_dir_rel": "raw/P/bass/u1/dump",
    }
    return unit, run_info


def test_build_manifest_and_outputs_are_deterministic_and_label_free(tmp_path: Path) -> None:
    out_a = tmp_path / "a"
    unit, run_info = _fake_export_out(out_a)
    recs_a, rows_a = extract.build_manifest(out_a, unit, run_info)
    assert [r["cell_index"] for r in recs_a] == [1, 1, 2]
    assert [r["page"] for r in recs_a] == [1, 1, 2]
    for r in recs_a:
        assert "label" not in r and "value" not in r and "fret" not in r
        assert r["mask_sha256"] == extract.sha256_file(out_a / r["mask_path"])
        assert r["gray_sha256"] == extract.sha256_file(out_a / r["gray_path"])
        assert r["context_sha256"] == extract.sha256_file(out_a / r["context_path"])
        assert r["context_bbox"][0] <= r["bbox"][0]
        assert r["context_bbox"][1] <= r["bbox"][1]
        assert r["context_bbox"][2] >= r["bbox"][2]
        assert r["context_bbox"][3] >= r["bbox"][3]
        assert r["context_width"] == r["context_bbox"][2] - r["context_bbox"][0]
        assert r["context_height"] == r["context_bbox"][3] - r["context_bbox"][1]
        assert r["product_commit"] == "abc123" and r["product_exe_sha256"] == "deadbeef"

    extract.write_dataset_outputs(out_a, recs_a, [rows_a], [], run_info["provenance"])
    meta_a = json.loads((out_a / "dataset_meta.json").read_text(encoding="utf-8"))
    assert meta_a["label_status"] == "unlabeled_candidates_only"
    assert meta_a["class_order"][-1] == "X" and len(meta_a["class_order"]) == 11

    out_b = tmp_path / "b"
    shutil.copytree(out_a, out_b)
    for f in ("manifest.jsonl", "dataset_meta.json", "dataset_summary.json"):
        (out_b / f).unlink()
    unit_b = unit
    recs_b, rows_b = extract.build_manifest(out_b, unit_b, run_info)
    extract.write_dataset_outputs(out_b, recs_b, [rows_b], [], run_info["provenance"])
    assert (out_a / "manifest.jsonl").read_bytes() == (out_b / "manifest.jsonl").read_bytes()
    assert (out_a / "dataset_meta.json").read_bytes() == (out_b / "dataset_meta.json").read_bytes()


@pytest.mark.parametrize(
    "corruption",
    [
        "missing_mask",
        "missing_gray",
        "bad_gray_size",
        "missing_context",
        "bad_context_bbox",
        "bad_bbox",
        "bad_schema",
        "orphan_cell",
    ],
)
def test_build_manifest_fails_loud_on_corrupt_export(tmp_path: Path, corruption: str) -> None:
    out = tmp_path / corruption
    unit, run_info = _fake_export_out(out)
    exp = out / "raw/P/bass/u1/export"
    c1_path = exp / "cells/cell_1.json"
    c1 = json.loads(c1_path.read_text(encoding="utf-8"))
    if corruption == "missing_mask":
        (exp / c1["candidates"][0]["mask_path"]).unlink()
        with pytest.raises(FileNotFoundError):
            extract.build_manifest(out, unit, run_info)
        return
    if corruption == "missing_gray":
        (exp / c1["candidates"][0]["gray_path"]).unlink()
        with pytest.raises(FileNotFoundError):
            extract.build_manifest(out, unit, run_info)
        return
    if corruption == "bad_gray_size":
        c1["candidates"][0]["gray_path"] = "gray/wrong_size.png"
        _make_png(exp / "gray/wrong_size.png", 3, 3, 90)
        c1_path.write_text(json.dumps(c1), encoding="utf-8")
        with pytest.raises(ValueError, match="gray PNG 尺寸"):
            extract.build_manifest(out, unit, run_info)
        return
    if corruption == "missing_context":
        (exp / c1["candidates"][0]["context_path"]).unlink()
        with pytest.raises(FileNotFoundError):
            extract.build_manifest(out, unit, run_info)
        return
    if corruption == "bad_context_bbox":
        c1["candidates"][0]["context_bbox"][2] = c1["candidates"][0]["bbox"][0] + 1
        c1["candidates"][0]["context_width"] = (
            c1["candidates"][0]["context_bbox"][2] - c1["candidates"][0]["context_bbox"][0]
        )
        c1_path.write_text(json.dumps(c1), encoding="utf-8")
        with pytest.raises(ValueError, match="未覆盖候选 bbox"):
            extract.build_manifest(out, unit, run_info)
        return
    if corruption == "bad_bbox":
        c1["candidates"][0]["width"] += 1
    elif corruption == "bad_schema":
        c1["schema_version"] = 99
    elif corruption == "orphan_cell":
        c1["cell_index"] = 999
    c1_path.write_text(json.dumps(c1), encoding="utf-8")
    with pytest.raises(ValueError):
        extract.build_manifest(out, unit, run_info)


def test_v2_exports_without_gray_remain_readable(tmp_path: Path) -> None:
    out = tmp_path / "v2"
    unit, run_info = _fake_export_out(out)
    exp = out / "raw/P/bass/u1/export"
    for cell_path in sorted((exp / "cells").glob("cell_*.json")):
        cell = json.loads(cell_path.read_text(encoding="utf-8"))
        cell["schema_version"] = 2
        cell.pop("gray_polarity", None)
        for item in cell["candidates"]:
            item.pop("gray_path", None)
        cell_path.write_text(json.dumps(cell), encoding="utf-8")
    recs, _ = extract.build_manifest(out, unit, run_info)
    assert recs and all(r["export_schema_version"] == 2 for r in recs)
    assert all("gray_path" not in r and "gray_sha256" not in r for r in recs)


def test_outputs_reject_duplicate_candidate_ids_without_silent_dedupe(tmp_path: Path) -> None:
    r = {"candidate_id": "dup"}
    with pytest.raises(ValueError, match="重复 candidate_id"):
        extract.write_dataset_outputs(tmp_path, [r, dict(r)], [], [], {})


def test_clean_unit_raw_dir_refuses_uncontrolled_paths(tmp_path: Path) -> None:
    out = tmp_path / "out"
    good = out / "raw/P/bass/u1"
    good.mkdir(parents=True)
    with pytest.raises(ValueError):
        extract.clean_unit_raw_dir(out / "labels", out)
    with pytest.raises(ValueError):
        extract.clean_unit_raw_dir(tmp_path, out)
    assert good.exists()
    extract.clean_unit_raw_dir(good, out)
    assert not good.exists()


def _write_nontab_item(
    export_dir: Path,
    export_id: str,
    source: str,
    bbox: list[int],
    page: int,
    system_index: int,
    cell_index: int,
) -> Path:
    x0, y0, x1, y1 = bbox
    w, h = x1 - x0, y1 - y0
    rel_mask = f"nontab_masks/{export_id}.png"
    _make_png(export_dir / rel_mask, w, h, 255)
    cbox = [max(0, x0 - 5), max(0, y0 - 5), x1 + 5, y1 + 5]
    rel_context = f"contexts/{export_id}.png"
    _make_png(export_dir / rel_context, cbox[2] - cbox[0], cbox[3] - cbox[1], 180)
    rel_gray = f"gray/{export_id}.png"
    _make_png(export_dir / rel_gray, w, h, 90)
    payload = {
        "schema_version": 3,
        "kind": "nontab_glyph_training_item",
        "export_id": export_id,
        "source": source,
        "source_group": "non_tab",
        "coord_space": "skeleton_virtual_page",
        "bbox_format": "[x, y, x1, y1]",
        "bbox": bbox,
        "width": w,
        "height": h,
        "page": page,
        "system_index": system_index,
        "cell_index": cell_index,
        "mask_path": rel_mask,
        "gray_path": rel_gray,
        "context_path": rel_context,
        "context_bbox": cbox,
        "context_width": cbox[2] - cbox[0],
        "context_height": cbox[3] - cbox[1],
        "mask_ink_value": 255,
        "gray_polarity": "ink_dark",
    }
    path = export_dir / "nontab_items" / f"{export_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _fake_mixed_export_out(root: Path) -> tuple[extract.UnitSpec, dict[str, Any]]:
    unit, run_info = _fake_export_out(root)
    sk_path = root / "raw/P/bass/u1/dump/skeleton/skeleton.json"
    sk_path.write_text(
        json.dumps(
            {
                "measures": [
                    {"index": 1, "page": 0, "system": 1},
                    {"index": 2, "page": 1, "system": 2},
                ],
                "systems": [
                    {"index": 1, "page": 0},
                    {"index": 2, "page": 1},
                ],
            }
        ),
        encoding="utf-8",
    )
    exp = root / "raw/P/bass/u1/export"
    for idx in (1, 2):
        cell_path = exp / f"cells/cell_{idx}.json"
        cell = json.loads(cell_path.read_text(encoding="utf-8"))
        for item in cell["candidates"]:
            item["source"] = "tab"
            item["source_group"] = "tab"
        cell_path.write_text(json.dumps(cell), encoding="utf-8")
    _write_nontab_item(exp, "pm_p1_x10_y10_w8_h12", "printed_measure", [10, 10, 18, 22], 0, 1, 1)
    _write_nontab_item(exp, "tp_p1_x50_y4_w9_h13", "tempo", [50, 4, 59, 17], 0, 1, 0)
    _write_nontab_item(exp, "tu_p2_x30_y50_w10_h12", "tuplet", [30, 50, 40, 62], 1, 2, 2)
    _write_nontab_item(exp, "mr_p2_x80_y20_w22_h30", "multi_rest_count", [80, 20, 102, 50], 1, 2, 0)
    return unit, run_info


def test_wide_manifest_combines_tab_and_nontab_groups_and_metadata(tmp_path: Path) -> None:
    out = tmp_path / "mixed"
    unit, run_info = _fake_mixed_export_out(out)
    recs, row = extract.build_manifest(out, unit, run_info)
    assert len(recs) == 3 + 4
    assert row["tab_candidates"] == 3 and row["non_tab_candidates"] == 4
    assert recs == sorted(recs, key=extract.record_sort_key)
    assert [r["source_group"] for r in recs][:3] == ["tab"] * 3

    nontab = [r for r in recs if r["source_group"] == "non_tab"]
    assert {r["source"] for r in nontab} == {"printed_measure", "tempo", "tuplet", "multi_rest_count"}
    for r in recs:
        for forbidden in ("label", "value", "fret", "bpm", "count", "pass", "digits"):
            assert forbidden not in r
        assert r["mask_sha256"] == extract.sha256_file(out / r["mask_path"])
        assert r["gray_sha256"] == extract.sha256_file(out / r["gray_path"])
        assert r["context_sha256"] == extract.sha256_file(out / r["context_path"])
    for r in nontab:
        assert r["coord_space"] == "skeleton_virtual_page"
        assert r["tab_line_index"] == -1 and r["string"] == 0
        assert r["page"] in (0, 1)
    zero_cell = sorted(
        (r for r in nontab if r["cell_index"] == 0), key=lambda r: (r["page"], r["source"])
    )
    assert [(r["page"], r["system"]) for r in zero_cell] == [(0, 1), (1, 2)]

    stats = extract.summarize_records(recs)
    assert stats["by_source_group"] == {"tab": 3, "non_tab": 4}
    assert stats["by_source"]["tab"] == 3 and stats["by_source"]["tuplet"] == 1

    sheet_path = extract.write_nontab_contact_sheet(out, recs, 16)
    assert sheet_path is not None and sheet_path.is_file()
    with Image.open(sheet_path) as im:
        assert im.size[0] == 16 * 84


def test_source_groups_filter_and_cli_validation(tmp_path: Path) -> None:
    out = tmp_path / "filter"
    unit, run_info = _fake_mixed_export_out(out)
    only_nt, row_nt = extract.build_manifest(out, unit, run_info, ("non_tab",))
    assert len(only_nt) == 4 and all(r["source_group"] == "non_tab" for r in only_nt)
    assert row_nt["tab_candidates"] == 0 and row_nt["non_tab_candidates"] == 4

    only_tab, row_tab = extract.build_manifest(out, unit, run_info, ("tab",))
    assert len(only_tab) == 3 and all(r["source_group"] == "tab" for r in only_tab)
    assert row_tab["tab_candidates"] == 3 and row_tab["non_tab_candidates"] == 0

    with pytest.raises(ValueError):
        extract.build_manifest(out, unit, run_info, ("timesig",))

    extract.write_dataset_outputs(
        out, only_nt, [row_nt], [], run_info["provenance"], ("non_tab",)
    )
    meta = json.loads((out / "dataset_meta.json").read_text(encoding="utf-8"))
    assert meta["source_groups"] == ["non_tab"]
    summary = json.loads((out / "dataset_summary.json").read_text(encoding="utf-8"))
    assert summary["stats"]["by_source_group"] == {"tab": 0, "non_tab": 4}


@pytest.mark.parametrize(
    "corruption",
    [
        "missing_mask",
        "missing_context",
        "bad_context_bbox",
        "bad_bbox",
        "bad_schema",
        "unknown_source",
        "page_mismatch",
        "bad_json",
    ],
)
def test_nontab_corrupt_items_fail_loud(tmp_path: Path, corruption: str) -> None:
    out = tmp_path / f"nt_bad_{corruption}"
    unit, run_info = _fake_mixed_export_out(out)
    exp = out / "raw/P/bass/u1/export"
    target = exp / "nontab_items/pm_p1_x10_y10_w8_h12.json"
    if corruption == "bad_json":
        target.write_text("{not valid json", encoding="utf-8")
        with pytest.raises(ValueError):
            extract.build_manifest(out, unit, run_info)
        return
    item = json.loads(target.read_text(encoding="utf-8"))
    if corruption == "missing_mask":
        (exp / item["mask_path"]).unlink()
        with pytest.raises(FileNotFoundError):
            extract.build_manifest(out, unit, run_info)
        return
    if corruption == "missing_context":
        (exp / item["context_path"]).unlink()
        with pytest.raises(FileNotFoundError):
            extract.build_manifest(out, unit, run_info)
        return
    if corruption == "bad_context_bbox":
        item["context_bbox"][2] = item["bbox"][0] + 1
        item["context_width"] = item["context_bbox"][2] - item["context_bbox"][0]
        target.write_text(json.dumps(item), encoding="utf-8")
        with pytest.raises(ValueError, match="未覆盖候选 bbox"):
            extract.build_manifest(out, unit, run_info)
        return
    if corruption == "bad_bbox":
        item["bbox"] = [10, 10, 99, 22]
    elif corruption == "bad_schema":
        item["coord_space"] = "page_original"
    elif corruption == "unknown_source":
        item["source"] = "timesig"
    elif corruption == "page_mismatch":
        item["page"] = 1
    target.write_text(json.dumps(item), encoding="utf-8")
    with pytest.raises(ValueError):
        extract.build_manifest(out, unit, run_info)


def test_timesig_exclusions_use_product_boxes_and_respect_coord_space(tmp_path: Path) -> None:
    out = tmp_path / "ts_mask"
    unit, run_info = _fake_mixed_export_out(out)
    sk_path = out / "raw/P/bass/u1/dump/skeleton/skeleton.json"
    sk = json.loads(sk_path.read_text(encoding="utf-8"))
    sk["meta"] = {
        "signature_glyphs": [
            {"kind": "time", "page": 1, "measure": 1, "box": [500, 100, 520, 140]},
            {"kind": "clef", "page": 1, "measure": 1, "box": [460, 100, 495, 150]},
        ],
        "time_sig_events": [
            {"page": 2, "system": 2, "measure": 2, "row_index": 0, "box": [800, 260, 830, 380]}
        ],
    }
    sk["systems"] = [
        {
            "index": 1,
            "page": 0,
            "rows": [
                {"kind": "staff", "clef_key_right": 600, "time_right": 640, "header_right": 700, "lines": [150, 165, 180, 195, 210]}
            ],
        },
        {
            "index": 2,
            "page": 1,
            "rows": [
                {"kind": "staff", "clef_key_right": 800, "time_right": 840, "header_right": 900, "lines": [300, 315, 330, 345, 360]}
            ],
        },
    ]
    sk["measures"][0]["box"] = [50, 500, 400, 700]
    sk["measures"][0]["tab_box"] = [50, 560, 400, 720]
    sk["measures"][1]["tab_box"] = [50, 1000, 400, 1160]
    sk_path.write_text(json.dumps(sk), encoding="utf-8")

    exp = out / "raw/P/bass/u1/export"
    _write_nontab_item(exp, "tu_hit_sg", "tuplet", [504, 105, 516, 135], 0, 1, 1)
    _write_nontab_item(exp, "tu_not_clef", "tuplet", [466, 110, 486, 135], 0, 1, 1)
    _write_nontab_item(exp, "tu_not_nearby_note", "tuplet", [645, 155, 660, 175], 0, 1, 1)
    _write_nontab_item(exp, "tu_hit_zone", "tuplet", [615, 160, 625, 185], 0, 1, 1)
    _write_nontab_item(exp, "tu_hit_ev", "tuplet", [810, 320, 820, 340], 1, 2, 2)
    _write_nontab_item(exp, "tu_measure_number", "printed_measure", [810, 275, 820, 295], 1, 2, 2)

    c1 = json.loads((exp / "cells/cell_1.json").read_text(encoding="utf-8"))
    c1["candidates"][0]["bbox"] = [505, 105, 515, 125]
    c1["candidates"][0]["width"] = 10
    c1["candidates"][0]["height"] = 20
    c1["candidates"][0]["context_bbox"] = [500, 100, 520, 130]
    c1["candidates"][0]["context_width"] = 20
    c1["candidates"][0]["context_height"] = 30
    _make_png(exp / c1["candidates"][0]["context_path"], 20, 30, 180)
    _make_png(exp / c1["candidates"][0]["gray_path"], 10, 20, 90)
    (exp / "cells/cell_1.json").write_text(json.dumps(c1), encoding="utf-8")

    recs, _ = extract.build_manifest(out, unit, run_info)
    emap = extract.compute_timesig_exclusions(out, unit, run_info, recs)
    cid_to_eid = {r["candidate_id"]: r["export_id"] for r in recs}
    by_export_id = {cid_to_eid[cid]: reason for cid, reason in emap.items()}

    assert by_export_id == {
        "tu_hit_sg": "sg_time",
        "tu_hit_zone": "header_time_zone",
        "tu_hit_ev": "ts_event_center",
    }
    assert "tu_not_clef" not in by_export_id
    assert "tu_not_nearby_note" not in by_export_id
    assert "tu_measure_number" not in by_export_id
    tab_cids = [r["candidate_id"] for r in recs if r["source_group"] == "tab"]
    assert tab_cids and all(cid not in emap for cid in tab_cids)

    rows = [{"candidate_id": cid, "unit_key": unit.unit_key, "source": "tuplet", "source_group": "non_tab", "reason": rsn} for cid, rsn in emap.items()]
    p = extract.write_timesig_exclusions(out, rows)
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert doc["count"] == 3 and doc["kind"] == "printed_digits_timesig_exclusions"

