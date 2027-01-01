from __future__ import annotations

import pytest

from tools.training.printed_digits.freeze_labels import apply_o_exclusion_policy


def _label(cid: str, label: str) -> dict:
    return {
        "candidate_id": cid,
        "label": label,
        "source": "tab",
        "source_group": "tab",
        "unit_key": "P/bass/u1",
        "recorded_at": "2026-12-31T15:40:00+08:00",
    }


def _rows() -> tuple[list[dict], list[dict]]:
    labels = [
        _label("u:1", "0"),
        _label("u:2", "X"),
        _label("u:3", "other"),
        _label("u:4", "other"),
        _label("u:5", "other"),
        _label("u:6", "digit_fragment"),
    ]
    exclusions = [
        {
            "candidate_id": "u:ex1",
            "previous_label": None,
            "previous_zone": "inbox/printed_measure",
            "reason": "pending1_not_near_measure",
            "source": "printed_measure",
            "unit_key": "P/bass/u1",
        }
    ]
    return labels, exclusions


def test_moves_only_listed_other_ids_and_preserves_existing_fields() -> None:
    labels, exclusions = _rows()
    new_labels, new_exclusions, summary = apply_o_exclusion_policy(
        labels, exclusions, ("u:3", "u:5")
    )

    assert [r["candidate_id"] for r in new_labels] == ["u:1", "u:2", "u:4", "u:6"]
    assert new_labels[0] == labels[0]
    assert new_labels[1] == labels[1]
    assert new_labels[2] == labels[3]
    old_ex = next(r for r in new_exclusions if r["candidate_id"] == "u:ex1")
    assert old_ex == exclusions[0]
    added = [r for r in new_exclusions if r["candidate_id"] in {"u:3", "u:5"}]
    assert {r["candidate_id"] for r in added} == {"u:3", "u:5"}
    assert all(
        r["previous_label"] == "other" and r["reason"] == "letter_o_in_text" for r in added
    )
    assert summary["positive_before"] == summary["positive_after"] == 2
    assert summary["x_count"] == 1
    assert summary["other_before"] == 3 and summary["other_after"] == 1
    assert summary["exclusions_before"] == 1 and summary["exclusions_after"] == 3


def test_rejects_touching_positive_labels_and_unknown_ids() -> None:
    labels, exclusions = _rows()
    with pytest.raises(ValueError, match="只允许把 label=other"):
        apply_o_exclusion_policy(labels, exclusions, ("u:3", "u:2"))
    with pytest.raises(ValueError, match="不在 labels 中"):
        apply_o_exclusion_policy(labels, exclusions, ("u:missing",))


def test_rejects_duplicate_ids_and_is_deterministic() -> None:
    labels, exclusions = _rows()
    a = apply_o_exclusion_policy(labels, exclusions, ("u:4", "u:3"))
    b = apply_o_exclusion_policy(labels, exclusions, ("u:3", "u:4"))
    assert a == b

    dup_labels = [*labels, _label("u:1", "0")]
    with pytest.raises(ValueError, match="重复 candidate_id"):
        apply_o_exclusion_policy(dup_labels, exclusions, ("u:3",))
