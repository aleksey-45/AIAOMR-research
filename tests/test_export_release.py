from __future__ import annotations

import json

import numpy as np
import pytest

from tools.training.printed_digits import export_release


def _row(set_name: str, row: int, candidate_id: str, label: str, unit: str) -> dict:
    return {
        "set": set_name,
        "row": row,
        "candidate_id": candidate_id,
        "label": label,
        "class_index": export_release.CLASS_INDEX[label],
        "unit_key": unit,
        "source": "tab",
        "source_group": "tab",
        "page": 0,
        "width": 20,
        "height": 30,
        "mask_sha256": candidate_id,
        "mask_path": f"{candidate_id}.png",
    }


def test_dedup_plan_prefers_train_then_lowest_candidate_against() -> None:
    rows = [
        _row("train", 0, "P/a:c2:g0", "1", "P/a"),
        _row("train", 1, "P/a:c1:g0", "1", "P/a"),
        _row("test", 0, "P/b:c1:g0", "1", "P/b"),
        _row("test", 1, "P/b:c2:g0", "2", "P/b"),
        _row("external", 0, "V/c:c1:g0", "2", "V/c"),
    ]
    hashes = ["h-shared", "h-shared", "h-shared", "h-test-only", "h-ext"]
    kept, stats = export_release.deduplicate_pixel_rows(rows, hashes)

    assert [(r["set"], r["candidate_id"]) for r in kept] == [
        ("train", "P/a:c1:g0"),
        ("test", "P/b:c2:g0"),
        ("external", "V/c:c1:g0"),
    ]
    shared = next(r for r in kept if r["candidate_id"] == "P/a:c1:g0")
    assert shared["dedup_group_size"] == 3
    assert shared["dedup_group_sets"] == "train+test"
    assert stats["rows_in_clean"] == {"train": 2, "test": 2, "external": 1}
    assert stats["kept"] == {"train": 1, "test": 1, "external": 1}
    assert stats["dropped"] == {"train": 1, "test": 1, "external": 0}
    assert stats["pairs"]["train_test"] == {"groups": 1, "train_rows": 2, "test_rows": 1}
    assert stats["pairs"]["train_external"] == {"groups": 0, "train_rows": 0, "external_rows": 0}


def test_dedup_plan_rejects_identical_pixels_with_different_labels() -> None:
    rows = [
        _row("train", 0, "P/a:c1:g0", "5", "P/a"),
        _row("test", 0, "P/b:c1:g0", "7", "P/b"),
    ]
    with pytest.raises(ValueError, match="conflicting labels"):
        export_release.deduplicate_pixel_rows(rows, ["same", "same"])


def test_pixel_label_guard_accepts_consistent_labels() -> None:
    export_release.assert_pixel_labels_consistent([("h", "1", "a"), ("h", "1", "b")])
    with pytest.raises(ValueError, match="conflicting labels"):
        export_release.assert_pixel_labels_consistent([("h", "1", "a"), ("h", "2", "b")])


def test_pixel_hash_is_stable_and_sensitive_to_pixels() -> None:
    first = np.zeros((24, 16), dtype=np.uint8)
    second = first.copy()
    second[0, 0] = 1
    assert export_release.pixel_hash(first) == export_release.pixel_hash(first.copy())
    assert export_release.pixel_hash(first) != export_release.pixel_hash(second)

def test_normalize_gray_inverts_page_polarity_and_keeps_soft_edges(tmp_path) -> None:
    from PIL import Image

    path = tmp_path / "gray.png"
    image = Image.new("L", (16, 24), 250)
    for y in range(8, 16):
        for x in range(6, 10):
            image.putpixel((x, y), 5)
    image.save(path)
    canvas = export_release.normalize_gray(path, 16, 24)
    assert canvas.shape == (24, 16)
    assert int(canvas[12, 8]) > 180
    assert int(canvas[0, 0]) < 40


def test_normalize_gray_rejects_size_mismatch(tmp_path) -> None:
    from PIL import Image

    path = tmp_path / "gray.png"
    Image.new("L", (10, 10), 255).save(path)
    with pytest.raises(ValueError, match="!= manifest"):
        export_release.normalize_gray(path, 16, 24)


def _write_snapshot_root(root, label_rows: list[dict]) -> None:
    manifest = [
        {"candidate_id": "u:1", "unit_key": "P/bass/u"},
        {"candidate_id": "u:2", "unit_key": "P/bass/u"},
    ]
    state = root / "review/state"
    state.mkdir(parents=True, exist_ok=True)
    (root / "manifest.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in manifest), encoding="utf-8"
    )
    (state / "labels.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in label_rows), encoding="utf-8"
    )
    (state / "exclusions.jsonl").write_text("", encoding="utf-8")


def test_load_snapshot_accepts_labels_without_manifest_binding(tmp_path) -> None:
    root = tmp_path / "snap"
    _write_snapshot_root(
        root,
        [
            {"candidate_id": "u:1", "label": "0"},
            {"candidate_id": "u:2", "label": "X", "manifest_sha256": None},
        ],
    )
    _, labels_by_id, exclusions, meta = export_release.load_snapshot(root)
    assert set(labels_by_id) == {"u:1", "u:2"}
    assert exclusions == []
    assert len(meta["data_version"]) == 12
    assert meta["data_version"] == meta["labels_sha256"][:12]

    # legacy snapshot rows with a matching manifest_sha256 still validate
    manifest_sha = export_release.sha256_file(root / "manifest.jsonl")
    _write_snapshot_root(
        root,
        [
            {"candidate_id": "u:1", "label": "0", "manifest_sha256": manifest_sha},
            {"candidate_id": "u:2", "label": "X", "manifest_sha256": manifest_sha},
        ],
    )
    _, labels_by_id, _, _ = export_release.load_snapshot(root)
    assert set(labels_by_id) == {"u:1", "u:2"}

    # mismatching legacy binding still fails loud
    _write_snapshot_root(
        root,
        [
            {"candidate_id": "u:1", "label": "0", "manifest_sha256": "stale"},
            {"candidate_id": "u:2", "label": "X", "manifest_sha256": manifest_sha},
        ],
    )
    with pytest.raises(ValueError, match="bound to stale"):
        export_release.load_snapshot(root)

    # missing candidate coverage still fails loud
    _write_snapshot_root(root, [{"candidate_id": "u:1", "label": "0"}])
    with pytest.raises(ValueError, match="neither label nor exclusion"):
        export_release.load_snapshot(root)

    # labeled and excluded overlap still fails loud
    _write_snapshot_root(
        root,
        [{"candidate_id": "u:1", "label": "0"}, {"candidate_id": "u:2", "label": "X"}],
    )
    (root / "review/state/exclusions.jsonl").write_text(
        json.dumps({"candidate_id": "u:1", "status": "excluded_nondigit"}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="both labeled and excluded"):
        export_release.load_snapshot(root)
