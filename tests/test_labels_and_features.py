"""Tests for real label files and grayscale feature polarity."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from experiments.printed_digits import common
from tools.training.printed_digits import export_release


def test_normalize_gray_polarity_and_shape(tmp_path: Path) -> None:
    canvas = np.full((20, 10), 255, dtype=np.uint8)
    canvas[4:16, 3:7] = 0
    p = tmp_path / "g.png"
    Image.fromarray(canvas, mode="L").save(p)
    out = export_release.normalize_gray(p, 10, 20)
    assert out.shape == (24, 16) and out.dtype == np.uint8
    assert out[12, 8] > out[0, 0]


def test_real_label_files_valid_and_disjoint() -> None:
    labels_dir = common.LABELS_PATH.parent
    cur = [json.loads(line) for line in (labels_dir / "current.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    excl = [json.loads(line) for line in (labels_dir / "exclusions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    cur_ids = {r["candidate_id"] for r in cur}
    excl_ids = {r["candidate_id"] for r in excl}
    assert len(cur_ids) == len(cur) and len(excl_ids) == len(excl)
    assert cur_ids.isdisjoint(excl_ids)
    allowed = set(common.CLASS_ORDER) | {"other", "digit_fragment"}
    assert all(r["label"] in allowed for r in cur)
