from __future__ import annotations

import numpy as np
import pytest

from tools.training.printed_digits import b0_stats


def test_decode_and_parse_templates_exact_synthetic() -> None:
    hx = '00' * (16 * 24 - 1) + '3f'
    block = '{16, 24, 7, common::GlyphTemplateEncoding::kSoft6Bit, ' + chr(34) + hx + chr(34) + '}'
    rows = b0_stats.parse_template_block(block, 'synthetic')
    assert len(rows) == 1 and rows[0][0] == 7
    canvas = rows[0][1]
    assert canvas.shape == (24, 16)
    assert float(canvas.min()) == 0.0 and float(canvas.max()) == pytest.approx(1.0)
    with pytest.raises(ValueError, match='hex length'):
        b0_stats.decode_soft6bit('00')


def test_normalize_mask_deterministic_and_cosine_bounds() -> None:
    m = np.zeros((30, 20), dtype=np.uint8)
    m[5:25, 4:16] = 255
    a = b0_stats.normalize_glyph_mask_float32(m)
    b = b0_stats.normalize_glyph_mask_float32(m)
    assert a.dtype == np.float32 and a.shape == (24, 16)
    assert np.array_equal(a, b)
    assert np.all(np.isfinite(a)) and float(a.max()) > 0.0
    t = a.reshape(-1)
    assert b0_stats.cosine_template_scores(a, [t])[0] == pytest.approx(1.0, abs=1e-9)
    assert b0_stats.cosine_template_scores(np.zeros_like(a), [t])[0] == 0.0


def test_prototype_fit_and_predict_basic_and_deterministic() -> None:
    x_pad = np.eye(11, dtype=np.float64)
    y_pad = np.arange(11)
    x_tr = np.vstack([x_pad, np.array([[0.9, 0.1] + [0.0] * 9])])
    y_tr = np.concatenate([y_pad, np.array([0])])
    p1 = b0_stats.fit_class_prototypes(x_tr, y_tr)
    p2 = b0_stats.fit_class_prototypes(x_tr, y_tr)
    assert np.allclose(p1, p2)
    assert np.allclose(np.linalg.norm(p1, axis=1), 1.0)
    pred_a = b0_stats.predict_prototype_cosine(np.array([[0.95, 0.05] + [0.0] * 9]), p1)
    pred_b = b0_stats.predict_prototype_cosine(np.array([[0.0] * 10 + [1.0]]), p1)
    assert int(pred_a[0]) == 0 and int(pred_b[0]) == 10
    with pytest.raises(ValueError, match='no training samples'):
        b0_stats.fit_class_prototypes(x_pad[:2], y_pad[:2])


def test_classification_and_gated_stats_exact_toy_counts() -> None:
    y_true = np.array([0] * 11 + [10, 1], dtype=np.int64)
    y_pred = y_true.copy()
    y_pred[0] = 1
    st = b0_stats.classification_stats(y_true, y_pred)
    assert st['n'] == 13
    assert st['per_class'][0]['support'] == 11 and st['per_class'][0]['tp'] == 10
    assert st['per_class'][0]['recall'] == pytest.approx(10 / 11)
    assert st['x_recall'] == 1.0

    preds = np.array([0, 1, -1, -1])
    acc = np.array([True, True, False, False])
    yt = np.array([0, 2, 2, 3])
    gs = b0_stats.gated_stats(yt, preds, acc)
    assert gs['coverage'] == pytest.approx(0.5)
    assert gs['accepted_precision'] == pytest.approx(0.5)
    assert gs['selective_correct_rate_all'] == pytest.approx(0.25)


def test_deterministic_unit_folds_disjoint_and_cover_all() -> None:
    units = ['u' + str(i) for i in range(12)]
    fm = b0_stats.deterministic_unit_folds(units, n_splits=4)
    assert fm == b0_stats.deterministic_unit_folds(list(reversed(units)), n_splits=4)
    sets = [{u for u, f in fm.items() if f == k} for k in range(4)]
    for i in range(4):
        for j in range(i + 1, 4):
            assert not (sets[i] & sets[j])
    assert set().union(*sets) == set(units)


def test_product_single_candidate_mute_gate_rules(monkeypatch) -> None:
    seq = [
        {'digit': 4, 'score': 0.9, 'margin': 0.2, 'accepted': True},
        {'digit': 10, 'score': 0.92, 'margin': 0.05, 'accepted': True},
        {'digit': 4, 'score': 0.7, 'margin': 0.01, 'accepted': False},
        {'digit': 10, 'score': 0.85, 'margin': 0.05, 'accepted': True},
        {'digit': 3, 'score': 0.4, 'margin': 0.0, 'accepted': False},
        {'digit': 10, 'score': 0.5, 'margin': 0.0, 'accepted': False},
    ]
    it = iter(seq)
    monkeypatch.setattr(b0_stats, 'classify_template_one', lambda *a, **k: next(it))
    monkeypatch.setattr(b0_stats, 'build_signatures', lambda per_class: {})
    fake_tpl = {'per_class': {c: [] for c in range(11)}}
    canvases = np.zeros((3, 24, 16), dtype=np.float32)
    preds, acc, _ = b0_stats.predict_product_single_candidate(canvases, fake_tpl)
    assert preds.tolist() == [4, 10, -1]
    assert acc.tolist() == [True, True, False]
