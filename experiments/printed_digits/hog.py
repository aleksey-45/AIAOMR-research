"""HOG features: 4x4 cells, 9 unsigned bins (0-180 deg), 2x2 blocks -> 540 dims."""

from __future__ import annotations

import math

import numpy as np


def hog_one(img: np.ndarray) -> np.ndarray:
    """img: 24x16 float ink-bright -> 540-d HOG vector (per-block L2 normalized)."""
    h, w = img.shape
    hist = np.zeros((h // 4, w // 4, 9), dtype=float)
    for y in range(h):
        for x in range(w):
            if y == 0 or y == h - 1 or x == 0 or x == w - 1:
                continue
            gx = float(img[y, x + 1] - img[y, x - 1])
            gy = float(img[y + 1, x] - img[y - 1, x])
            mag = math.sqrt(gx * gx + gy * gy)
            deg = math.degrees(math.atan2(gy, gx)) % 180.0
            b = int(deg // 20.0) % 9
            hist[y // 4, x // 4, b] += mag
    out = np.zeros(540, dtype=float)
    pos = 0
    for by in range(h // 4 - 1):
        for bx in range(w // 4 - 1):
            vec = hist[by : by + 2, bx : bx + 2, :].reshape(-1)
            norm = math.sqrt(float(np.sum(vec * vec)) + 1e-6)
            out[pos : pos + 36] = vec / norm
            pos += 36
    return out


def prep(x_u8: np.ndarray) -> np.ndarray:
    """Batch uint8 (N,24,16) -> unit-norm (N,540) float32 HOG features."""
    rows = [hog_one(x_u8[i].astype(np.float64) / 255.0) for i in range(len(x_u8))]
    m = np.array(rows)
    return (m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-12)).astype(np.float32)
