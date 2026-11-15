from __future__ import annotations

from pathlib import Path
from typing import Any

import torch
import torch.nn as nn
import torch.nn.functional as F

from pcb_common import LABEL_TO_INDEX, ROI_SIZE


class TinyCNN(nn.Module):
    def __init__(self, conv1_channels: int = 4, conv2_channels: int = 8, num_classes: int = 2) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(1, conv1_channels, kernel_size=3, stride=1, padding=0, bias=True)
        self.conv2 = nn.Conv2d(conv1_channels, conv2_channels, kernel_size=3, stride=1, padding=0, bias=True)
        self.fc = nn.Linear(conv2_channels, num_classes, bias=True)

    def forward_features(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        if x.dtype != torch.float32:
            x = x.float()
        x = x / 255.0
        conv1 = F.relu(self.conv1(x))
        pool1 = F.max_pool2d(conv1, kernel_size=2, stride=2)
        conv2 = F.relu(self.conv2(pool1))
        pool2 = F.max_pool2d(conv2, kernel_size=2, stride=2)
        gap = pool2.mean(dim=(2, 3))
        logits = self.fc(gap)
        return {
            "input": x,
            "conv1": conv1,
            "pool1": pool1,
            "conv2": conv2,
            "pool2": pool2,
            "gap": gap,
            "logits": logits,
        }

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.forward_features(x)["logits"]


def build_model(conv1_channels: int = 4, conv2_channels: int = 8, num_classes: int = 2) -> TinyCNN:
    return TinyCNN(conv1_channels=conv1_channels, conv2_channels=conv2_channels, num_classes=num_classes)


def save_checkpoint(
    path: Path | str,
    model: nn.Module,
    config: dict[str, Any],
    seed: int,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "state_dict": {key: value.detach().cpu() for key, value in model.state_dict().items()},
        "arch": {
            "conv1_channels": model.conv1.out_channels,
            "conv2_channels": model.conv2.out_channels,
            "num_classes": model.fc.out_features,
            "input_size": ROI_SIZE,
            "normalization": "uint8_div_255",
        },
        "label_map": dict(LABEL_TO_INDEX),
        "config": config,
        "seed": seed,
    }
    torch.save(payload, path)
    return path


def load_checkpoint(path: Path | str, device: torch.device | str = "cpu") -> tuple[TinyCNN, dict[str, Any]]:
    payload = torch.load(Path(path), map_location=device, weights_only=False)
    arch = payload.get("arch", {})
    model = build_model(
        conv1_channels=int(arch.get("conv1_channels", 4)),
        conv2_channels=int(arch.get("conv2_channels", 8)),
        num_classes=int(arch.get("num_classes", 2)),
    )
    model.load_state_dict(payload["state_dict"])
    model.to(device)
    model.eval()
    return model, payload
