from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

from pcb_common import SPLIT_DIR, label_index, read_csv, resolve_from_root


class ROIDataset(Dataset):
    def __init__(self, rows: list[dict[str, str]], augment: bool = False, seed: int = 42) -> None:
        if not rows:
            raise ValueError("empty ROI dataset")
        self.rows = rows
        self.augment = augment
        self.rng = np.random.default_rng(seed)

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, int]:
        row = self.rows[index]
        image = cv2.imread(str(resolve_from_root(row["image_path"])), cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise FileNotFoundError(row["image_path"])
        if image.shape != (32, 32):
            raise ValueError(f"expected 32x32 ROI, got {image.shape}: {row['image_path']}")
        if self.augment:
            image = augment_image(image, self.rng)
        tensor = torch.from_numpy(image).unsqueeze(0).to(torch.float32)
        return tensor, label_index(row["label"])


def augment_image(image: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    if rng.random() < 0.7:
        angle = float(rng.uniform(-5.0, 5.0))
        scale = float(rng.uniform(0.95, 1.05))
        tx = float(rng.uniform(-2.0, 2.0))
        ty = float(rng.uniform(-2.0, 2.0))
        matrix = cv2.getRotationMatrix2D((15.5, 15.5), angle, scale)
        matrix[0, 2] += tx
        matrix[1, 2] += ty
        image = cv2.warpAffine(
            image,
            matrix,
            (32, 32),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REFLECT_101,
        )
    contrast = float(rng.uniform(0.9, 1.1))
    brightness = float(rng.uniform(-12.0, 12.0))
    image = np.clip(image.astype(np.float32) * contrast + brightness, 0, 255).astype(np.uint8)
    return image


def load_split_rows(path: Path | str) -> list[dict[str, str]]:
    rows = read_csv(path)
    if not rows:
        raise ValueError(f"empty split: {path}")
    return rows


def make_loader(
    rows: list[dict[str, str]],
    batch_size: int,
    shuffle: bool,
    augment: bool = False,
    seed: int = 42,
    num_workers: int = 0,
) -> DataLoader:
    dataset = ROIDataset(rows, augment=augment, seed=seed)
    generator = torch.Generator()
    generator.manual_seed(seed)
    return DataLoader(
        dataset,
        batch_size=batch_size,
        shuffle=shuffle,
        num_workers=num_workers,
        pin_memory=torch.cuda.is_available(),
        generator=generator,
        drop_last=False,
    )


def load_test_rows(split: str = "test", splits_dir: Path | str = SPLIT_DIR) -> list[dict[str, str]]:
    return load_split_rows(Path(splits_dir) / f"{split}.csv")
