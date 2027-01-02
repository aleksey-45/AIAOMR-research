"""B0 baseline: fixed product soft templates, cosine scores (no training)."""

import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from experiments.printed_digits.common import N_CLASSES, REPO_ROOT, l2_flat

TEMPLATE_CPP = REPO_ROOT.parent / "AIAOMR/src/common/glyph_match/digit_templates.cpp"


@lru_cache(maxsize=4)
def _template_bank(cpp_str: str) -> tuple[np.ndarray, np.ndarray]:
    text = Path(cpp_str).read_text(encoding="utf-8")
    vecs: list[np.ndarray] = []
    labels: list[int] = []
    for block_name in ("kSoftDigitHex", "kMuteHex"):
        s = text.index(block_name + " = {{")
        block = text[s : text.index("}};", s)]
        labels += [int(v) for v in re.findall(r"\{16,\s*24,\s*(\d+),", block)]
        vecs += [np.frombuffer(bytes.fromhex(h), dtype=np.uint8).astype(np.float64) / 63.0 for h in re.findall("[0-9a-fA-F]{768}", block)]
    if not vecs or len(vecs) != len(labels):
        raise RuntimeError(f"template parse mismatch: {len(vecs)} vecs vs {len(labels)} labels")
    t = np.array(vecs)
    tn = t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-12)
    return tn, np.array(labels)


def predict(x_u8: np.ndarray, cpp_path: Path = TEMPLATE_CPP) -> tuple[np.ndarray, np.ndarray]:
    tn, labs = _template_bank(str(cpp_path))
    cos = l2_flat(x_u8).astype(np.float64) @ tn.T
    scores = np.column_stack([cos[:, labs == c].max(axis=1) for c in range(N_CLASSES)])
    return scores.argmax(axis=1), scores.max(axis=1)
