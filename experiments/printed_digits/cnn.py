"""Small CNN model: two 3x3 conv-pool blocks + global 2x2 pooling + linear head."""

import numpy as np
import torch
import torch.nn as nn

from experiments.printed_digits.common import N_CLASSES


def prep(x_u8: np.ndarray) -> np.ndarray:
    return (x_u8.astype("float32") / 255.0).reshape(-1, 1, 24, 16)


class CNN(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.trunk = nn.Sequential(
            nn.Conv2d(1, 16, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
            nn.Conv2d(16, 32, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
            nn.AdaptiveAvgPool2d((2, 2)),
        )
        self.head = nn.Linear(128, N_CLASSES)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.head(torch.flatten(self.trunk(x), 1))


def build() -> nn.Module:
    return CNN()


class CNNM(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.trunk = nn.Sequential(
            nn.Conv2d(1, 16, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
            nn.Conv2d(16, 32, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
        )
        self.head = nn.Sequential(
            nn.Linear(32 * 6 * 4, 64), nn.ReLU(), nn.Dropout(0.2), nn.Linear(64, N_CLASSES),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.head(torch.flatten(self.trunk(x), 1))


def build_m() -> nn.Module:
    return CNNM()
