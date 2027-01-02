"""SVM family on HOG features: classification SVMs and rejection SVM heads."""

import numpy as np
from sklearn.svm import SVC, LinearSVC, OneClassSVM

from experiments.printed_digits.common import N_CLASSES


def build(kind: str, seed: int = 0):
    """Return unfitted sklearn SVM estimator; training subset depends on experiment."""
    if kind == "linear":
        return LinearSVC(C=1.0, max_iter=2000, random_state=seed)
    if kind == "rbf":
        return SVC(C=10.0, gamma="scale", kernel="rbf", probability=False, cache_size=1000, random_state=seed)
    if kind == "oc_rbf":
        return OneClassSVM(kernel="rbf", gamma="scale", nu=0.05, cache_size=1000)
    if kind == "rej_linear":
        return LinearSVC(C=1.0, max_iter=2000, random_state=seed)
    if kind == "rej_rbf":
        return SVC(C=10.0, gamma="scale", kernel="rbf", probability=False, cache_size=1000, random_state=seed)
    raise ValueError(f"unknown svm kind: {kind}")


def predict_scores(clf, xh: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (pred_class, max decision score) over 11 classes (absent classes = -inf)."""
    df = clf.decision_function(xh)
    scores = np.full((df.shape[0], N_CLASSES), -np.inf, dtype=float)
    if df.ndim == 1:
        scores[:, int(clf.classes_[0])] = -df
        scores[:, int(clf.classes_[1])] = df
    else:
        for j, c in enumerate(clf.classes_):
            scores[:, int(c)] = df[:, j]
    return scores.argmax(axis=1), scores.max(axis=1)
