'''Compute single-glyph B0 statistics for Printed Digits (pure numpy + Pillow).

Two families are kept strictly separate:
1. Closed-set 11-class baselines (argmax over 11 classes, comparable to LR/SVM/kNN/MLP):
   - train_prototype: class-mean cosine prototype fitted ONLY on train (OOF on train, then test/external).
   - prod_template_argmax: fixed product soft templates (no label fitting), max-of-templates cosine argmax.
2. Product GlyphClassifier single-candidate behavior (double gates, 5/6 and 6/8 overrides, and
   blocks.cpp mute_gate_accepts with single_mute_candidate=True).

Mirrors C++ read-only sources: tab_glyph_templates.cpp, glyph_template.cpp, tab_glyphs.cpp, blocks.cpp.
'''

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
import struct
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

CLASS_ORDER = [str(d) for d in range(10)] + ['X']
N_CLASSES = 11
CANVAS_W = 16
CANVAS_H = 24
BLUR_KERNEL = np.array([1.0, 4.0, 6.0, 4.0, 1.0], dtype=np.float32) / np.float32(16.0)


def read_idx_images(path: Path) -> np.ndarray:
    data = gzip.decompress(path.read_bytes())
    magic, n, rows, cols = struct.unpack('>IIII', data[:16])
    if magic != 2051 or len(data) != 16 + n * rows * cols:
        raise ValueError('bad IDX image file: ' + str(path))
    return np.frombuffer(data, dtype=np.uint8, offset=16).reshape(n, rows, cols)


def read_idx_labels(path: Path) -> np.ndarray:
    data = gzip.decompress(path.read_bytes())
    magic, n = struct.unpack('>II', data[:8])
    if magic != 2049 or len(data) != 8 + n:
        raise ValueError('bad IDX label file: ' + str(path))
    return np.frombuffer(data, dtype=np.uint8, offset=8).astype(np.int64)


def l2_normalize_rows(x: np.ndarray) -> np.ndarray:
    arr = np.asarray(x, dtype=np.float64)
    if arr.ndim != 2:
        raise ValueError(f'expected 2D array, got shape {arr.shape}')
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    out = np.zeros_like(arr)
    np.divide(arr, norms, out=out, where=norms > 0.0)
    return out


def decode_soft6bit(hex_str: str, width: int = CANVAS_W, height: int = CANVAS_H) -> np.ndarray:
    if len(hex_str) != width * height * 2 or not re.fullmatch('[0-9a-fA-F]*', hex_str):
        raise ValueError(f'invalid soft6bit hex length/alphabet: len={len(hex_str)}')
    values = [int(hex_str[2 * i : 2 * i + 2], 16) for i in range(width * height)]
    if any(v > 63 for v in values):
        raise ValueError('soft6bit value exceeds 63')
    return np.array(values, dtype=np.float32).reshape(height, width) / np.float32(63.0)


def parse_template_block(block_text: str, cpp_name: str) -> list[tuple[int, np.ndarray]]:
    q = chr(34)
    pattern = re.compile(
        r'[{][ ]*([0-9]+),[ ]*([0-9]+),[ ]*([0-9]+),[ ]*common::GlyphTemplateEncoding::kSoft6Bit,[ ]*'
        + re.escape(q) + r'([0-9a-fA-F]+)' + re.escape(q) + r'[ ]*[}]'
    )
    out: list[tuple[int, np.ndarray]] = []
    flat_text = ' '.join(block_text.split())
    for w_s, h_s, label_s, hx in pattern.findall(flat_text):
        out.append((int(label_s), decode_soft6bit(hx, int(w_s), int(h_s))))
    if not out:
        raise ValueError('no GlyphTemplate entries parsed from ' + cpp_name)
    return out


def load_product_templates(cpp_path: Path) -> dict[str, Any]:
    text = cpp_path.read_text(encoding='utf-8')
    s_start = text.index('kSoftDigitHex = {{')
    m_start = text.index('kMuteHex = {{')
    s_end = text.index('}};', s_start)
    m_end = text.index('}};', m_start)
    soft = parse_template_block(text[s_start:s_end], 'kSoftDigitHex')
    mute = parse_template_block(text[m_start:m_end], 'kMuteHex')
    per_class: dict[int, list[np.ndarray]] = {c: [] for c in range(N_CLASSES)}
    for label, canvas in soft + mute:
        if label not in per_class:
            raise ValueError(f'unexpected template label: {label}')
        per_class[label].append(canvas.reshape(-1))
    missing = [c for c, lst in per_class.items() if not lst]
    if missing:
        raise ValueError(f'missing template classes: {missing}')
    return {
        'per_class': per_class,
        'counts': {CLASS_ORDER[c]: len(per_class[c]) for c in range(N_CLASSES)},
        'total': len(soft) + len(mute),
        'source_sha256': hashlib.sha256(cpp_path.read_bytes()).hexdigest(),
        'source_path': str(cpp_path),
    }


_AREA_CACHE: dict[tuple[int, int], np.ndarray] = {}


def _area_weight_matrix(src_len: int, dst_len: int) -> np.ndarray:
    key = (src_len, dst_len)
    cached = _AREA_CACHE.get(key)
    if cached is not None:
        return cached
    mat = np.zeros((dst_len, src_len), dtype=np.float64)
    for out_idx in range(dst_len):
        start = out_idx * src_len / dst_len
        end = (out_idx + 1) * src_len / dst_len
        first = int(math.floor(start))
        last = min(src_len, int(math.ceil(end)))
        for src_index in range(first, last):
            overlap = min(src_index + 1.0, end) - max(float(src_index), start)
            if overlap > 0.0:
                mat[out_idx, src_index] = overlap / (end - start)
    _AREA_CACHE[key] = mat
    return mat


def blur5_float32(canvas: np.ndarray) -> np.ndarray:
    arr = np.asarray(canvas, dtype=np.float32)
    h, w = arr.shape
    tmp = np.zeros_like(arr, dtype=np.float32)
    for x in range(w):
        acc = np.zeros(h, dtype=np.float32)
        for d in range(-2, 3):
            src_x = min(max(x + d, 0), w - 1)
            acc = acc + BLUR_KERNEL[d + 2] * arr[:, src_x]
        tmp[:, x] = acc
    out = np.zeros_like(arr, dtype=np.float32)
    for y in range(h):
        acc = np.zeros(w, dtype=np.float32)
        for d in range(-2, 3):
            src_y = min(max(y + d, 0), h - 1)
            acc = acc + BLUR_KERNEL[d + 2] * tmp[src_y, :]
        out[y, :] = acc
    return out


def normalize_glyph_mask_float32(mask: np.ndarray, canvas_w: int = CANVAS_W, canvas_h: int = CANVAS_H) -> np.ndarray:
    '''Mirror C++ normalize_glyph_mask (returns blurred float32 canvas before cosine normalization).'''
    arr = np.asarray(mask)
    if arr.ndim != 2:
        raise ValueError(f'mask must be 2D, got {arr.shape}')
    mh, mw = arr.shape
    if mh <= 0 or mw <= 0:
        return np.zeros((canvas_h, canvas_w), dtype=np.float32)
    source = (arr != 0).astype(np.float64)
    scale = min(canvas_w / mw, canvas_h / mh)
    rw = min(max(int(math.floor(mw * scale + 0.5)), 1), canvas_w)
    rh = min(max(int(math.floor(mh * scale + 0.5)), 1), canvas_h)
    wy = _area_weight_matrix(mh, rh)
    wx = _area_weight_matrix(mw, rw)
    resized = (wy @ source @ wx.T).astype(np.float32)
    canvas = np.zeros((canvas_h, canvas_w), dtype=np.float32)
    ox = (canvas_w - rw) // 2
    oy = (canvas_h - rh) // 2
    canvas[oy : oy + rh, ox : ox + rw] = resized
    return blur5_float32(canvas)


def cosine_template_scores(x_canvas: np.ndarray, templates: list[np.ndarray]) -> np.ndarray:
    x = np.asarray(x_canvas, dtype=np.float64).reshape(-1)
    xn = float(np.linalg.norm(x))
    out = np.zeros(len(templates), dtype=np.float64)
    if xn <= 0.0:
        return out
    for i, t in enumerate(templates):
        tv = np.asarray(t, dtype=np.float64).reshape(-1)
        tn = float(np.linalg.norm(tv))
        out[i] = float(np.dot(x, tv) / (xn * tn)) if tn > 0.0 else 0.0
    return out


def build_signatures(per_class: dict[int, list[np.ndarray]]) -> dict[str, np.ndarray]:
    stacked = {c: np.max(np.stack(per_class[c]), axis=0) for c in (5, 6, 8)}
    s5 = np.where((stacked[5] >= 0.45) & (stacked[6] <= 0.10), 1.0, 0.0)
    s6 = np.where((stacked[6] >= 0.45) & (stacked[5] <= 0.10), 1.0, 0.0)
    s68 = np.where((stacked[6] >= 0.45) & (stacked[8] <= 0.10), 1.0, 0.0)
    s86 = np.where((stacked[8] >= 0.45) & (stacked[6] <= 0.10), 1.0, 0.0)
    return {'s5': s5, 's6': s6, 's68': s68, 's86': s86}


def signature_coverage(canvas_flat: np.ndarray, signature: np.ndarray) -> float:
    mask = signature > 0.0
    total = int(mask.sum())
    if total < 8:
        return -1.0
    return int((canvas_flat[mask] > 0.15).sum()) / total


def classify_template_one(
    canvas_flat: np.ndarray,
    per_class: dict[int, list[np.ndarray]],
    signatures: dict[str, np.ndarray],
    accept_min: float = 0.75,
    margin_min: float = 0.02,
    allow_mute: bool = True,
    enable_pair_overrides: bool = True,
) -> dict[str, float | int | bool]:
    classes = N_CLASSES if allow_mute else N_CLASSES - 1
    scores = np.zeros(N_CLASSES, dtype=np.float64)
    for d in range(classes):
        scores[d] = cosine_template_scores(canvas_flat, per_class[d]).max()
    best_score = -1.0
    second_score = -1.0
    second_digit = -1
    digit = -1
    for d in range(classes):
        sc = float(scores[d])
        if sc > best_score:
            second_score = best_score
            second_digit = digit
            best_score = sc
            digit = d
        elif sc > second_score:
            second_score = sc
            second_digit = d
    margin = best_score - second_score
    accepted = bool(digit >= 0 and best_score >= accept_min and margin >= margin_min)
    c_flat = np.asarray(canvas_flat, dtype=np.float64).reshape(-1)

    pair_56 = ((digit == 6 and second_digit == 5) or (digit == 5 and second_digit == 6))
    if (enable_pair_overrides and not accepted and best_score >= accept_min
            and margin_min <= 0.05 and pair_56):
        c5 = signature_coverage(c_flat, signatures['s5'])
        c6 = signature_coverage(c_flat, signatures['s6'])
        chosen = -1
        if c5 >= 0.0 and c6 >= 0.0 and abs(c5 - c6) >= 0.10:
            chosen = 5 if c5 > c6 else 6
        else:
            mat = c_flat.reshape(CANVAS_H, CANVAS_W)
            top_rows = max(1, (CANVAS_H * 2) // 5)
            top_bar = 0
            for y in range(top_rows):
                run = 0
                for x in range(CANVAS_W):
                    run = run + 1 if mat[y, x] > 0.1 else 0
                    top_bar = max(top_bar, run)
            if top_bar >= (CANVAS_W * 3) // 4:
                chosen = 5
            elif top_bar <= CANVAS_W // 2:
                chosen = 6
        if chosen >= 0:
            digit = chosen
            accepted = True
            margin = max(margin, margin_min)

    pair_68 = ((digit == 6 and second_digit == 8) or (digit == 8 and second_digit == 6))
    if (enable_pair_overrides and not accepted and best_score >= accept_min
            and margin_min <= 0.05 and pair_68):
        c6 = signature_coverage(c_flat, signatures['s68'])
        c8 = signature_coverage(c_flat, signatures['s86'])
        chosen = -1
        if c6 >= 0.0 and c8 >= 0.0 and abs(c6 - c8) >= 0.10:
            chosen = 6 if c6 > c8 else 8
        if chosen >= 0:
            digit = chosen
            accepted = True
            margin = max(margin, margin_min)

    return {'digit': int(digit), 'score': float(best_score), 'margin': float(margin), 'accepted': bool(accepted)}


def predict_product_single_candidate(
    canvases: np.ndarray, templates: dict[str, Any],
    accept_min: float = 0.75, margin_min: float = 0.02, mute_over_digit_margin: float = 0.10,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    '''Mirror blocks.cpp single_mute_candidate=True branch of GlyphClassifier.'''
    per_class = templates['per_class']
    signatures = build_signatures(per_class)
    n = len(canvases)
    preds = np.zeros(n, dtype=np.int64)
    accepted = np.zeros(n, dtype=bool)
    closed_any_digit = np.zeros(n, dtype=np.int64)
    for i in range(n):
        flat = canvases[i]
        dm = classify_template_one(flat, per_class, signatures, accept_min, margin_min, False)
        am = classify_template_one(flat, per_class, signatures, accept_min, margin_min, True)
        closed_any_digit[i] = int(am['digit'])
        mute_allowed = (bool(am['accepted']) and int(am['digit']) == 10
                        and (float(am['margin']) >= mute_over_digit_margin or not bool(dm['accepted'])))
        if mute_allowed:
            preds[i] = 10
            accepted[i] = True
        elif bool(dm['accepted']):
            preds[i] = int(dm['digit'])
            accepted[i] = True
        else:
            preds[i] = -1
            accepted[i] = False
    return preds, accepted, closed_any_digit


def predict_product_template_argmax_closed(
    canvases: np.ndarray, per_class: dict[int, list[np.ndarray]]
) -> np.ndarray:
    '''Pure closed-set 11-class cosine argmax (max of templates per class, no pair overrides).'''
    t_list: list[np.ndarray] = []
    for c in range(N_CLASSES):
        for t in per_class[c]:
            t_list.append(t)
    t_arr = np.stack(t_list).astype(np.float64)
    t_norms = np.linalg.norm(t_arr, axis=1)
    t_unit = t_arr / np.where(t_norms[:, None] > 0, t_norms[:, None], 1.0)
    preds = np.zeros(len(canvases), dtype=np.int64)
    for start in range(0, len(canvases), 2048):
        xb = np.asarray(canvases[start : start + 2048], dtype=np.float64).reshape(-1, CANVAS_W * CANVAS_H)
        x_unit = l2_normalize_rows(xb)
        sims = x_unit @ t_unit.T
        cls_best = np.full((xb.shape[0], N_CLASSES), -np.inf)
        col = 0
        for c in range(N_CLASSES):
            k = len(per_class[c])
            cls_best[:, c] = sims[:, col : col + k].max(axis=1)
            col += k
        preds[start : start + xb.shape[0]] = cls_best.argmax(axis=1)
    return preds


def fit_class_prototypes(x: np.ndarray, y: np.ndarray, n_classes: int = N_CLASSES) -> np.ndarray:
    x_flat = np.asarray(x, dtype=np.float64).reshape(len(x), -1)
    y_arr = np.asarray(y, dtype=np.int64)
    if len(x_flat) != len(y_arr):
        raise ValueError('X and y length mismatch in fit_class_prototypes')
    x_unit = l2_normalize_rows(x_flat)
    protos = np.zeros((n_classes, x_unit.shape[1]), dtype=np.float64)
    for c in range(n_classes):
        sel = y_arr == c
        if not np.any(sel):
            raise ValueError(f'no training samples for class {c} when fitting prototypes')
        protos[c] = x_unit[sel].mean(axis=0)
    return l2_normalize_rows(protos)


def predict_prototype_cosine(x: np.ndarray, protos: np.ndarray) -> np.ndarray:
    x_unit = l2_normalize_rows(np.asarray(x, dtype=np.float64).reshape(len(x), -1))
    return (x_unit @ protos.T).argmax(axis=1).astype(np.int64)


def confusion_matrix(y_true: np.ndarray, y_pred: np.ndarray, n_classes: int = N_CLASSES) -> np.ndarray:
    cm = np.zeros((n_classes, n_classes), dtype=np.int64)
    for t, p in zip(np.asarray(y_true, dtype=np.int64).tolist(), np.asarray(y_pred, dtype=np.int64).tolist(), strict=True):
        if 0 <= t < n_classes and 0 <= p < n_classes:
            cm[t, p] += 1
    return cm


def classification_stats(y_true: np.ndarray, y_pred: np.ndarray, n_classes: int = N_CLASSES) -> dict[str, Any]:
    cm = confusion_matrix(y_true, y_pred, n_classes)
    total = int(len(y_true))
    correct = int(sum(int(cm[i, i]) for i in range(n_classes)))
    per_class = []
    f1_all = []
    f1_present = []
    for c in range(n_classes):
        tp = int(cm[c, c])
        support = int(cm[c].sum())
        predicted = int(cm[:, c].sum())
        recall = tp / support if support > 0 else 0.0
        precision = tp / predicted if predicted > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        label = CLASS_ORDER[c] if n_classes == N_CLASSES else str(c)
        per_class.append({'label': label, 'support': support, 'predicted': predicted, 'tp': tp,
                          'recall': recall, 'precision': precision, 'f1': f1})
        f1_all.append(f1)
        if support > 0:
            f1_present.append(f1)
    xr = per_class[10]['recall'] if n_classes == N_CLASSES else None
    xp = per_class[10]['precision'] if n_classes == N_CLASSES else None
    return {
        'n': total, 'n_classes_present': len(f1_present),
        'accuracy': (correct / total) if total > 0 else 0.0,
        'macro_f1_all_labels': (sum(f1_all) / n_classes) if n_classes else 0.0,
        'macro_f1_present': (sum(f1_present) / len(f1_present)) if f1_present else 0.0,
        'x_recall': xr, 'x_precision': xp,
        'per_class': per_class, 'confusion_matrix': cm.tolist(),
    }


def gated_stats(y_true: np.ndarray, preds_with_minus1: np.ndarray, accepted: np.ndarray) -> dict[str, Any]:
    '''Abstain (-1 / not accepted) is a non-prediction: counts as FN for true class, never as FP.'''
    yt = np.asarray(y_true, dtype=np.int64)
    acc = np.asarray(accepted, dtype=bool)
    yp = np.where(acc, np.asarray(preds_with_minus1, dtype=np.int64), -1)
    n = len(yt)
    n_acc = int(acc.sum())
    correct_all = int(np.sum(acc & (yp == yt)))
    cm_ext = np.zeros((N_CLASSES, N_CLASSES + 1), dtype=np.int64)
    for t, p in zip(yt.tolist(), yp.tolist(), strict=True):
        col = N_CLASSES if p < 0 else int(p)
        cm_ext[int(t), col] += 1
    per_class = []
    f1s = []
    for c in range(N_CLASSES):
        tp = int(cm_ext[c, c])
        support = int(cm_ext[c].sum())
        pred_c = int(cm_ext[:, c].sum())
        rec = tp / support if support else 0.0
        prec = tp / pred_c if pred_c else 0.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
        f1s.append(f1)
        per_class.append({'label': CLASS_ORDER[c], 'support': support, 'predicted': pred_c,
                          'recall': rec, 'precision': prec, 'f1': f1})
    x = per_class[10]
    return {
        'n': int(n), 'accepted': n_acc, 'coverage': (n_acc / n) if n else 0.0,
        'accepted_precision': (correct_all / n_acc) if n_acc else 0.0,
        'selective_correct_rate_all': (correct_all / n) if n else 0.0,
        'gated_macro_f1_11': sum(f1s) / N_CLASSES,
        'x': {'support': x['support'], 'predicted': x['predicted'], 'recall': x['recall'],
              'precision': x['precision'], 'rejected_count': int(cm_ext[10, N_CLASSES])},
        'per_class': per_class, 'confusion_with_abstain_col': cm_ext.tolist(),
    }


def deterministic_unit_folds(units: list[str], n_splits: int = 4) -> dict[str, int]:
    uniq = sorted(set(units))
    if len(uniq) < n_splits:
        raise ValueError(f'need at least {n_splits} units, got {len(uniq)}')
    ordered = sorted(uniq, key=lambda u: hashlib.sha256(u.encode('utf-8')).hexdigest())
    return {u: i % n_splits for i, u in enumerate(ordered)}


def cluster_bootstrap_ci(y_true: np.ndarray, y_pred: np.ndarray, units: list[str], n_boot: int = 200, seed: int = 20270101) -> dict[str, Any]:
    uniq = sorted(set(units))
    if len(uniq) < 2 or len(y_true) == 0:
        return {}
    rng = np.random.default_rng(seed)
    u_arr = np.array(units)
    by_u = [np.where(u_arr == u)[0] for u in uniq]
    accs = []
    mf1s = []
    yt, yp = np.asarray(y_true), np.asarray(y_pred)
    for _ in range(n_boot):
        pick = rng.integers(0, len(uniq), size=len(uniq))
        idx = np.concatenate([by_u[j] for j in pick])
        st = classification_stats(yt[idx], yp[idx])
        accs.append(st['accuracy'])
        mf1s.append(st['macro_f1_all_labels'])
    return {
        'accuracy_ci95': [float(np.percentile(accs, 2.5)), float(np.percentile(accs, 97.5))],
        'macro_f1_ci95': [float(np.percentile(mf1s, 2.5)), float(np.percentile(mf1s, 97.5))],
        'n_clusters': len(uniq), 'n_boot': n_boot,
    }


def group_breakdowns(y_true: np.ndarray, y_pred: np.ndarray, groups: list[str]) -> dict[str, Any]:
    g_arr = np.array(groups)
    out: dict[str, Any] = {}
    for g in sorted(set(groups)):
        sel = g_arr == g
        st = classification_stats(np.asarray(y_true)[sel], np.asarray(y_pred)[sel])
        out[g] = {'n': st['n'], 'n_classes_present': st['n_classes_present'], 'accuracy': st['accuracy'],
                  'macro_f1_all_labels': st['macro_f1_all_labels'], 'macro_f1_present': st['macro_f1_present'],
                  'x_recall': st['x_recall'], 'x_precision': st['x_precision']}
    return out


def summarize_closed_split(yt: np.ndarray, yp: np.ndarray, ex_rows: list[dict[str, str]], with_ci: bool = True) -> dict[str, Any]:
    st = classification_stats(yt, yp)
    st['by_source_group'] = group_breakdowns(yt, yp, [r['source_group'] for r in ex_rows])
    st['by_source'] = group_breakdowns(yt, yp, [r['source'] for r in ex_rows])
    if with_ci:
        st['cluster_bootstrap'] = cluster_bootstrap_ci(yt, yp, [r['unit_key'] for r in ex_rows])
    st['by_unit'] = {}
    u_arr = np.array([r['unit_key'] for r in ex_rows])
    yt_arr, yp_arr = np.asarray(yt), np.asarray(yp)
    for u in sorted(set(u_arr.tolist())):
        sel = u_arr == u
        su = classification_stats(yt_arr[sel], yp_arr[sel])
        st['by_unit'][u] = {'n': su['n'], 'accuracy': su['accuracy'], 'macro_f1_present': su['macro_f1_present'],
                            'x_recall': su['x_recall'], 'x_precision': su['x_precision']}
    return st


def _load_one_mask(orig_root: Path, rel_path: str) -> tuple[str, np.ndarray]:
    with Image.open(orig_root / rel_path) as im:
        arr = np.asarray(im.convert('L'))
    return rel_path, normalize_glyph_mask_float32(arr)


def load_view_arrays(release_root: Path, view: str) -> dict[str, Any]:
    d = release_root / view
    data = {}
    for s in ('train', 'test', 'external'):
        xx = read_idx_images(d / f'{s}-images-idx3-ubyte.gz')
        yy = read_idx_labels(d / f'{s}-labels-idx1-ubyte.gz')
        data[s] = (xx, yy)
    with (d / 'examples.csv').open('r', encoding='utf-8', newline='') as f:
        ex_all = list(csv.DictReader(f))
    ex = {s: [r for r in ex_all if r['set'] == s] for s in ('train', 'test', 'external')}
    for s in ('train', 'test', 'external'):
        xx, yy = data[s]
        if len(xx) != len(yy) or len(ex[s]) != len(xx):
            raise ValueError(f'{view}/{s} length mismatch between IDX and examples.csv')
        for i in range(len(yy)):
            if int(ex[s][i]['class_index']) != int(yy[i]):
                raise ValueError(f'{view}/{s} row {i} class_index != IDX label')
    return {'images': data, 'ex': ex}


def draw_confusion_png(cm: np.ndarray, path: Path, title: str) -> None:
    cell, pad_l, pad_t = 50, 84, 96
    w, h = pad_l + N_CLASSES * cell + 20, pad_t + N_CLASSES * cell + 50
    im = Image.new('RGB', (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.text((10, 10), title, fill=(0, 0, 0))
    dr.text((10, 26), 'row = true, col = pred (0..9, X)', fill=(60, 60, 60))
    max_v = max(1, int(cm.max()))
    for r in range(N_CLASSES):
        dr.text((6, pad_t + r * cell + 18), 'true ' + CLASS_ORDER[r], fill=(0, 0, 0))
    for c in range(N_CLASSES):
        dr.text((pad_l + c * cell + 20, pad_t - 22), CLASS_ORDER[c], fill=(0, 0, 0))
    for r in range(N_CLASSES):
        for c in range(N_CLASSES):
            v = int(cm[r, c])
            shade = int(245 - (v / max_v) * 185)
            color = (max(50, shade - 20), max(80, shade), max(80, shade)) if r == c else (255, max(165, shade), max(165, shade))
            x0, y0 = pad_l + c * cell, pad_t + r * cell
            dr.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], fill=color, outline=(205, 205, 205))
            if v > 0:
                tc = (255, 255, 255) if r == c and v > max_v * 0.55 else (0, 0, 0)
                dr.text((x0 + 4, y0 + 18), str(v), fill=tc)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)


def draw_error_sheet(images: np.ndarray, y_true: np.ndarray, y_pred: np.ndarray, path: Path, title: str, k: int = 32, seed: int = 0) -> None:
    errs = np.where(np.asarray(y_true) != np.asarray(y_pred))[0]
    rng = np.random.default_rng(seed)
    chosen = errs if len(errs) <= k else rng.choice(errs, size=k, replace=False)
    cols, cw, ch = 8, 112, 128
    rows = max(1, (len(chosen) + cols - 1) // cols)
    im = Image.new('RGB', (cols * cw + 20, 44 + rows * ch + 10), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.text((8, 8), f'{title} (showing {len(chosen)} of {len(errs)} errors)', fill=(0, 0, 0))
    for idx, row_i in enumerate(chosen.tolist()):
        r, c = divmod(idx, cols)
        pil = Image.fromarray(np.asarray(images[row_i], dtype=np.uint8), mode='L').convert('RGB').resize((64, 96), Image.NEAREST)
        x0, y0 = 10 + c * cw, 40 + r * ch
        im.paste(pil, (x0 + 22, y0))
        t_l, p_l = CLASS_ORDER[int(y_true[row_i])], CLASS_ORDER[int(y_pred[row_i])]
        dr.text((x0 + 10, y0 + 100), f'{t_l}->{p_l}', fill=(160, 0, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-root', type=Path, default=Path('build/tmp/training/printed_digits/release/printed-digits'))
    parser.add_argument('--product-templates-cpp', type=Path, default=Path('../AIAOMR/src/measure/tab/tab_glyph_templates.cpp'))
    parser.add_argument('--out-dir', type=Path, default=Path('build/tmp/training/printed_digits/b0_stats'))
    parser.add_argument('--splits', type=int, default=4)
    args = parser.parse_args(argv)

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    rel: Path = args.release_root
    orig_root = rel / 'original'

    templates = load_product_templates(args.product_templates_cpp)
    views = {v: load_view_arrays(rel, v) for v in ('clean', 'dedup')}

    cid_to_mp: dict[str, str] = {}
    for vobj in views.values():
        for s in ('train', 'test', 'external'):
            for r in vobj['ex'][s]:
                cid_to_mp[r['candidate_id']] = r['mask_path']
    uniq_mps = sorted(set(cid_to_mp.values()))
    mask_cache: dict[str, np.ndarray] = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for rp, nc in pool.map(lambda rp: _load_one_mask(orig_root, rp), uniq_mps):
            mask_cache[rp] = nc
    cid_to_canvas = {cid: mask_cache[mp] for cid, mp in cid_to_mp.items()}

    report: dict[str, Any] = {
        'kind': 'b0_single_glyph_statistics',
        'date': '2027-01-01',
        'class_order': CLASS_ORDER,
        'templates': {k: v for k, v in templates.items() if k != 'per_class'},
        'thresholds': {'accept_min': 0.75, 'margin_min': 0.02, 'mute_over_digit_margin': 0.10},
        'notes': [
            'Labels in clean/dedup are first-pass human labels (revised o exclusions do not touch clean); X in clean train includes 5 4x x glyphs by owner rule.',
            'Single-glyph statistics do NOT simulate product block grouping, tie/paren stripping, candidate pre-filters, or non-TAB printed-chain logic.',
            'b0_prod_classifier_single_* models single_mute_candidate=True in blocks.cpp (unaccepted abstain has pred=-1); binary vs gray inputs reported separately.',
            'Python mirrors C++ formulas line-by-line but has not yet been cross-checked against a compiled C++ per-glyph harness (listed as unverified item).',
        ],
        'provenance': {
            'clean_split_json_sha256': hashlib.sha256((rel / 'clean/split.json').read_bytes()).hexdigest(),
            'dedup_split_json_sha256': hashlib.sha256((rel / 'dedup/split.json').read_bytes()).hexdigest(),
        },
        'views': {},
    }

    for view_name, vobj in views.items():
        imgs, ex = vobj['images'], vobj['ex']
        x_tr_gray = imgs['train'][0].reshape(len(imgs['train'][0]), -1)
        y_tr = imgs['train'][1]
        units_tr = [r['unit_key'] for r in ex['train']]
        fold_map = deterministic_unit_folds(units_tr, args.splits)
        fold_id = np.array([fold_map[u] for u in units_tr])
        oof_gray = np.zeros(len(y_tr), dtype=np.int64)
        for k in range(args.splits):
            va = fold_id == k
            tr = ~va
            u_tr = {units_tr[i] for i in np.where(tr)[0].tolist()}
            u_va = {units_tr[i] for i in np.where(va)[0].tolist()}
            if u_tr & u_va or (u_tr | u_va) != set(units_tr):
                raise AssertionError('unit fold leakage')
            pk = fit_class_prototypes(x_tr_gray[tr], y_tr[tr])
            oof_gray[va] = predict_prototype_cosine(x_tr_gray[va], pk)
        proto_full = fit_class_prototypes(x_tr_gray, y_tr)

        bin_tr = np.stack([cid_to_canvas[r['candidate_id']] for r in ex['train']])
        bin_te = np.stack([cid_to_canvas[r['candidate_id']] for r in ex['test']])
        bin_ex = np.stack([cid_to_canvas[r['candidate_id']] for r in ex['external']])
        bin_tr_flat = bin_tr.reshape(len(bin_tr), -1)
        oof_bin = np.zeros(len(y_tr), dtype=np.int64)
        for k in range(args.splits):
            va = fold_id == k
            tr = ~va
            pk = fit_class_prototypes(bin_tr_flat[tr], y_tr[tr])
            oof_bin[va] = predict_prototype_cosine(bin_tr_flat[va], pk)
        proto_bin_full = fit_class_prototypes(bin_tr_flat, y_tr)

        closed_preds: dict[str, dict[str, np.ndarray]] = {
            'b0_train_prototype_gray': {
                'train_oof': oof_gray,
                'test': predict_prototype_cosine(imgs['test'][0], proto_full),
                'external': predict_prototype_cosine(imgs['external'][0], proto_full),
            },
            'b0_train_prototype_binary': {
                'train_oof': oof_bin,
                'test': predict_prototype_cosine(bin_te.reshape(len(bin_te), -1), proto_bin_full),
                'external': predict_prototype_cosine(bin_ex.reshape(len(bin_ex), -1), proto_bin_full),
            },
            'b0_prod_template_argmax_gray': {
                'train_all': predict_product_template_argmax_closed(imgs['train'][0], templates['per_class']),
                'test': predict_product_template_argmax_closed(imgs['test'][0], templates['per_class']),
                'external': predict_product_template_argmax_closed(imgs['external'][0], templates['per_class']),
            },
            'b0_prod_template_argmax_binary': {
                'train_all': predict_product_template_argmax_closed(bin_tr, templates['per_class']),
                'test': predict_product_template_argmax_closed(bin_te, templates['per_class']),
                'external': predict_product_template_argmax_closed(bin_ex, templates['per_class']),
            },
        }

        models_out: dict[str, Any] = {}
        for mname, preds_d in closed_preds.items():
            m_out: dict[str, Any] = {}
            for sk, yp in preds_d.items():
                if sk in ('train_oof', 'train_all'):
                    m_out[sk] = summarize_closed_split(y_tr, yp, ex['train'])
                else:
                    m_out[sk] = summarize_closed_split(imgs[sk][1], yp, ex[sk])
            models_out[mname] = m_out
            for sk in ('test', 'external'):
                st = m_out[sk]
                acc_v = st['accuracy']
                mf1_v = st['macro_f1_all_labels']
                title = f'{mname} | {view_name} | {sk} (acc={acc_v:.4f}, mf1={mf1_v:.4f})'
                draw_confusion_png(np.array(st['confusion_matrix'], dtype=np.int64), out_dir / f'{mname}__{view_name}__{sk}__confusion.png', title)
                draw_error_sheet(imgs[sk][0], imgs[sk][1], preds_d[sk], out_dir / f'{mname}__{view_name}__{sk}__errors.png', mname)

        for mname, arr_map in (
            ('b0_prod_classifier_single_binary', {'test': bin_te, 'external': bin_ex}),
            ('b0_prod_classifier_single_gray', {'test': imgs['test'][0], 'external': imgs['external'][0]}),
        ):
            m_g = {}
            for s, arr in arr_map.items():
                preds, acc, _ = predict_product_single_candidate(arr, templates)
                yt = imgs[s][1]
                gs = gated_stats(yt, preds, acc)
                g_arr = np.array([r['source_group'] for r in ex[s]])
                by_sg = {}
                for grp in sorted(set(g_arr.tolist())):
                    sel = g_arr == grp
                    acc_sub = acc[sel]
                    yp_sub = preds[sel]
                    yt_sub = yt[sel]
                    by_sg[grp] = {
                        'n': int(sel.sum()),
                        'coverage': float(acc_sub.mean()),
                        'accepted_precision': float((yp_sub[acc_sub] == yt_sub[acc_sub]).mean()) if acc_sub.any() else 0.0,
                    }
                gs['by_source_group'] = by_sg
                m_g[s] = gs
            models_out[mname] = m_g

        report['views'][view_name] = {'splits': args.splits, 'fold_map': fold_map, 'models': models_out}
        print('[done] view ' + view_name, flush=True)

    report_path = out_dir / 'report.json'
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + chr(10), encoding='utf-8', newline='')
    print('report sha256: ' + hashlib.sha256(report_path.read_bytes()).hexdigest())

    for view_name in ('clean', 'dedup'):
        print('=== VIEW ' + view_name + ' ===')
        models = report['views'][view_name]['models']
        for mname in ('b0_train_prototype_gray', 'b0_train_prototype_binary', 'b0_prod_template_argmax_gray', 'b0_prod_template_argmax_binary'):
            parts = []
            for sk in ('train_oof', 'train_all', 'test', 'external'):
                if sk in models[mname]:
                    st = models[mname][sk]
                    parts.append('{}: acc={:.4f} mf1={:.4f} Xr={:.3f} Xp={:.3f}'.format(sk, st['accuracy'], st['macro_f1_all_labels'], st['x_recall'], st['x_precision']))
            print('  ' + mname + ' | ' + ' | '.join(parts))
        for mname in ('b0_prod_classifier_single_binary', 'b0_prod_classifier_single_gray'):
            parts = []
            for sk in ('test', 'external'):
                st = models[mname][sk]
                parts.append('{}: cov={:.3f} accPrec={:.4f} Xr={:.3f} Xp={:.3f} gmF1={:.4f}'.format(sk, st['coverage'], st['accepted_precision'], st['x']['recall'], st['x']['precision'], st['gated_macro_f1_11']))
            print('  ' + mname + ' | ' + ' | '.join(parts))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
