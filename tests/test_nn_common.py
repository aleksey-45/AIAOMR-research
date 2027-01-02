"""Tests for shared training helpers and the three model implementations."""

from __future__ import annotations

import math

import numpy as np
import pytest
import torch
import torch.nn.functional as F

from experiments.printed_digits import b0, cnn, common, mlp


def test_unit_folds_disjoint_and_tamper_raises() -> None:
    units = [u for i in range(8) for u in [f"P/u{i}"] * 3]
    folds = np.array([hash(u) % 4 for u in units])
    common.assert_fold_disjoint(folds, units)
    bad = folds.copy()
    bad[1] = (bad[0] + 1) % 4
    bad_u = list(units)
    bad_u[1] = bad_u[0]
    with pytest.raises(ValueError):
        common.assert_fold_disjoint(bad, bad_u)


def test_soft_targets_and_uniform_loss_floor() -> None:
    t = common.soft_targets(np.array([4, -1, 10]))
    assert t.shape == (3, 11)
    assert torch.allclose(t.sum(dim=1), torch.ones(3))
    assert torch.allclose(t[1], torch.full((11,), 1.0 / 11.0))
    logits = torch.zeros((1, 11), dtype=torch.float64, requires_grad=True)
    loss = F.cross_entropy(logits, torch.full((1, 11), 1.0 / 11.0, dtype=torch.float64))
    assert abs(float(loss.detach()) - math.log(11)) < 1e-9
    loss.backward()
    assert torch.allclose(logits.grad, torch.zeros_like(logits.grad), atol=1e-12)


def test_models_overfit_and_deterministic_train() -> None:
    y = np.arange(32) % 4
    x_u8 = np.zeros((32, 24, 16), dtype=np.uint8)
    for i, c in enumerate(y):
        cy, cx = ((3, 3), (3, 11), (17, 3), (17, 11))[int(c)]
        x_u8[i, cy : cy + 6, cx : cx + 3] = 240
    pairs = ((mlp.build(32), mlp.prep(x_u8)), (cnn.build(), cnn.prep(x_u8)))
    for model, x in pairs:
        trained = common.train(model, x, y, epochs=40, batch_size=16, seed=0)
        pr1, _ = common.predict(trained, x)
        assert float((pr1 == y).mean()) >= 0.85
    torch.set_num_threads(1)
    xa = mlp.prep(x_u8)
    la = common.train(mlp.build(16), xa, y, epochs=20, batch_size=16, seed=7)
    lb = common.train(mlp.build(16), xa, y, epochs=20, batch_size=16, seed=7)
    assert torch.allclose(la(torch.from_numpy(xa)), lb(torch.from_numpy(xa)), atol=1e-5)


def test_b0_template_decode_and_predict() -> None:
    cpp = b0.TEMPLATE_CPP
    if not cpp.is_file():
        pytest.skip("product template cpp not present")
    x = np.zeros((3, 24, 16), dtype=np.uint8)
    x[:, 5:19, 6:10] = 220
    x[1, 5:19, 8:12] = 220
    x[2, 8:20, 5:11] = 200
    pred, conf = b0.predict(x)
    assert pred.shape == (3,) and np.all((pred >= 0) & (pred < 11))
    assert np.all((conf > 0) & (conf <= 1))

def test_proto_knn_learns_separable_clusters() -> None:
    from experiments.printed_digits.proto_knn import ProtoKNN
    x = np.zeros((40, 24, 16), dtype=np.uint8)
    y = np.array([0] * 20 + [1] * 20)
    x[:20, 4:20, 2:6] = 255
    x[20:, 4:20, 11:15] = 255
    model = ProtoKNN(per_class=1, seed=0).fit(x, y)
    assert model.centers.shape == (2, 384)
    pred, _ = model.predict(x)
    assert float((pred == y).mean()) == 1.0

def test_svm_predict_scores_on_separable_classes() -> None:
    from experiments.printed_digits import svm
    x = np.zeros((40, 24, 16), dtype=np.uint8)
    y = np.array([0] * 20 + [1] * 20)
    x[:20, 4:20, 2:6] = 255
    x[20:, 4:20, 11:15] = 255
    from experiments.printed_digits import common
    xh = common.l2_flat(x)
    for kind in ("linear", "rbf"):
        clf = svm.build(kind, seed=0).fit(xh, y)
        pred, conf = svm.predict_scores(clf, xh)
        assert pred.shape == (40,) and conf.shape == (40,)
        assert float((pred == y).mean()) == 1.0


def test_hog_orientation_semantics() -> None:
    from experiments.printed_digits import hog
    bar_v = np.zeros((24, 16), dtype=float)
    bar_v[:, 1:3] = 1.0
    bar_h = np.zeros((24, 16), dtype=float)
    bar_h[1:3, :] = 1.0
    vv = hog.hog_one(bar_v).reshape(15, 36)
    vh = hog.hog_one(bar_h).reshape(15, 36)
    # In block 0, cell 0 occupies bins 0..8 of first 9; vertical edges -> bin 0 (0 deg), horizontal edges -> bin 4 (80-100 deg)
    assert vv[0, 0] > vv[0, 4]
    assert vh[0, 4] > vh[0, 0]
    assert hog.prep(np.zeros((2, 24, 16), dtype=np.uint8)).shape == (2, 540)
    assert np.allclose(hog.prep(np.zeros((1, 24, 16), dtype=np.uint8)), 0.0)
