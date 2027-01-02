"""Prototype kNN: M k-means prototypes per class, per-class max cosine scoring."""

from __future__ import annotations

import numpy as np
from sklearn.cluster import KMeans

from experiments.printed_digits.common import N_CLASSES, l2_flat


class ProtoKNN:
    def __init__(self, per_class: int = 5, seed: int = 0) -> None:
        self.per_class = per_class
        self.seed = seed
        self.centers = np.zeros((0, 384), dtype=np.float64)
        self.labels = np.zeros(0, dtype=np.int64)

    def fit(self, x_u8: np.ndarray, y: np.ndarray) -> ProtoKNN:
        x = l2_flat(x_u8).astype(np.float64)
        pos = y >= 0
        cs, labs = [], []
        for c in sorted(int(v) for v in np.unique(y[pos])):
            xc = x[pos & (y == c)]
            km = KMeans(n_clusters=self.per_class, n_init=4, random_state=self.seed)
            km.fit(xc)
            for center in km.cluster_centers_:
                n = float(np.linalg.norm(center))
                cs.append(center / max(n, 1e-12))
                labs.append(c)
        self.centers = np.array(cs)
        self.labels = np.array(labs)
        return self

    def predict(self, x_u8: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        cos = l2_flat(x_u8).astype(np.float64) @ self.centers.T
        scores = np.full((cos.shape[0], N_CLASSES), -np.inf)
        for c in np.unique(self.labels):
            scores[:, int(c)] = cos[:, self.labels == c].max(axis=1)
        return scores.argmax(axis=1), scores.max(axis=1)
