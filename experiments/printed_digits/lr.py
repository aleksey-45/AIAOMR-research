"""Linear baseline (softmax regression / 11-class LR): single Linear layer."""

import numpy as np
import torch.nn as nn

from experiments.printed_digits.common import N_CLASSES, l2_flat


def prep(x_u8: np.ndarray) -> np.ndarray:
    return l2_flat(x_u8)


def build(in_dim: int = 384) -> nn.Module:
    return nn.Linear(in_dim, N_CLASSES)
