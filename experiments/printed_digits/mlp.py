"""MLP model: one hidden layer Linear-ReLU-Linear."""

import numpy as np
import torch.nn as nn

from experiments.printed_digits.common import N_CLASSES, l2_flat


def prep(x_u8: np.ndarray) -> np.ndarray:
    return l2_flat(x_u8)


def build(hidden: int = 64) -> nn.Module:
    return nn.Sequential(nn.Linear(384, hidden), nn.ReLU(), nn.Linear(hidden, N_CLASSES))


def build2(hidden1: int = 64, hidden2: int = 32) -> nn.Module:
    return nn.Sequential(
        nn.Linear(384, hidden1), nn.ReLU(),
        nn.Linear(hidden1, hidden2), nn.ReLU(),
        nn.Linear(hidden2, N_CLASSES),
    )
