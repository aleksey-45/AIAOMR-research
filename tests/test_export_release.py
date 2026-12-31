from __future__ import annotations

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

