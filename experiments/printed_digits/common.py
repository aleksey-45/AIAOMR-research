"""Shared data, soft-target training and prediction helpers for model experiments."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from scipy.ndimage import rotate
from scipy.ndimage import shift as ndshift

from tools.training.printed_digits import b0_stats, export_release

REPO_ROOT = Path(__file__).resolve().parents[2]
LABELS_PATH = REPO_ROOT / "tools/training/printed_digits/labels/current.jsonl"
ORIG_ROOT = REPO_ROOT / "build/tmp/training/printed_digits/release/printed-digits/original"
CLEAN_ROOT = REPO_ROOT / "build/tmp/training/printed_digits/release_reviewed/current/printed-digits/clean"
CACHE_PATH = REPO_ROOT / "build/tmp/training/printed_digits/experiment_data.npz"

CLASS_ORDER = [str(i) for i in range(10)] + ["X"]
N_CLASSES = 11


def assert_fold_disjoint(folds: np.ndarray, units: list[str]) -> None:
    for i, u in enumerate(units):
        for j in range(i + 1, len(units)):
            if units[j] == u and int(folds[i]) != int(folds[j]):
                raise ValueError(f"unit {u} split across folds")


def load_data(n_folds: int = 4) -> dict[str, np.ndarray]:
    """Inner train 21 units only: uint8 gray (N,24,16), labels (-1 other, -2 fragment), folds."""
    sha = hashlib.sha256(LABELS_PATH.read_bytes()).hexdigest()
    if CACHE_PATH.is_file():
        z = np.load(CACHE_PATH, allow_pickle=False)
        if str(z["sha"].item()) == sha and int(z["n_folds"]) == n_folds:
            return {k: z[k] for k in ("x_u8", "y", "folds", "units")}

    label_map: dict[str, str] = {}
    for line in LABELS_PATH.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            label_map[r["candidate_id"]] = r["label"]
    split = json.loads((CLEAN_ROOT / "split.json").read_text(encoding="utf-8"))
    train_units = sorted(split["sets"]["train"]["units"])
    fold_map = b0_stats.deterministic_unit_folds(train_units, n_splits=n_folds)
    train_set = set(train_units)
    manifest = {
        r["candidate_id"]: r
        for r in (json.loads(line) for line in (ORIG_ROOT / "manifest.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
    }
    import csv
    row_of = {}
    with (CLEAN_ROOT / "examples.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["set"] == "train":
                row_of[r["candidate_id"]] = int(r["row"])
    clean_x = b0_stats.read_idx_images(CLEAN_ROOT / "train-images-idx3-ubyte.gz")

    cids = sorted(c for c, r in manifest.items() if r["unit_key"] in train_set and c in label_map)
    x_u8 = np.zeros((len(cids), 24, 16), dtype=np.uint8)
    y = np.zeros(len(cids), dtype=np.int64)
    units = []
    for i, cid in enumerate(cids):
        lab = label_map[cid]
        y[i] = -1 if lab == "other" else (-2 if lab == "digit_fragment" else CLASS_ORDER.index(lab))
        units.append(manifest[cid]["unit_key"])
        if y[i] >= 0:
            x_u8[i] = clean_x[row_of[cid]]
        else:
            r = manifest[cid]
            x_u8[i] = export_release.normalize_gray(ORIG_ROOT / r["gray_path"], int(r["width"]), int(r["height"]))
    folds = np.array([fold_map[u] for u in units], dtype=np.int64)
    assert_fold_disjoint(folds, units)
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(CACHE_PATH, x_u8=x_u8, y=y, folds=folds, units=np.array(units), sha=sha, n_folds=n_folds)
    return {"x_u8": x_u8, "y": y, "folds": folds, "units": np.array(units)}


def l2_flat(x_u8: np.ndarray) -> np.ndarray:
    x = x_u8.reshape(len(x_u8), -1).astype(np.float64)
    return (x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)).astype(np.float32)


def soft_targets(y: np.ndarray) -> torch.Tensor:
    """One-hot for y>=0; uniform 1/11 for abstain rows (y == -1)."""
    y = np.asarray(y, dtype=np.int64)
    t = torch.zeros((len(y), N_CLASSES), dtype=torch.float32)
    pos = y >= 0
    t[torch.from_numpy(np.where(pos)[0]), torch.from_numpy(y[pos])] = 1.0
    t[y == -1] = 1.0 / N_CLASSES
    return t


def train(
    model: nn.Module,
    x: np.ndarray,
    y: np.ndarray,
    epochs: int = 40,
    lr: float = 1e-3,
    weight_decay: float = 1e-4,
    batch_size: int = 128,
    seed: int = 0,
) -> nn.Module:
    torch.manual_seed(seed)
    for m in model.modules():
        if hasattr(m, "reset_parameters"):
            m.reset_parameters()
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    x_t = torch.as_tensor(np.asarray(x), dtype=torch.float32)
    t_t = soft_targets(y)
    gen = torch.Generator().manual_seed(seed)
    model.train()
    for _ in range(epochs):
        perm = torch.randperm(len(x_t), generator=gen)
        for i in range(0, len(x_t), batch_size):
            idx = perm[i : i + batch_size]
            loss = F.cross_entropy(model(x_t[idx]), t_t[idx])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
    model.eval()
    return model

def perturb_u8(
    x_u8: np.ndarray,
    rng: np.random.Generator,
    max_shift: int = 1,
    max_rot: float = 5.0,
) -> np.ndarray:
    """Apply per-sample random small translation and rotation on uint8 24x16 canvases."""

    imgs = x_u8.astype(np.float32)
    out = np.zeros_like(imgs)
    n = len(imgs)
    dxs = rng.integers(-max_shift, max_shift + 1, size=n)
    dys = rng.integers(-max_shift, max_shift + 1, size=n)
    angs = rng.uniform(-max_rot, max_rot, size=n)
    for i in range(n):
        a = rotate(imgs[i], float(angs[i]), reshape=False, order=1, mode="constant", cval=0.0)
        out[i] = ndshift(a, shift=(float(dys[i]), float(dxs[i])), order=1, mode="constant", cval=0.0)
    return np.clip(out, 0, 255).astype(np.uint8)


@torch.no_grad()
def predict(model: nn.Module, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    x_t = torch.as_tensor(np.asarray(x), dtype=torch.float32)
    logits = np.concatenate([model(x_t[i : i + 1024]).numpy() for i in range(0, len(x_t), 1024)])
    probs = torch.softmax(torch.from_numpy(logits), dim=1).numpy()
    return logits.argmax(axis=1), probs.max(axis=1)
