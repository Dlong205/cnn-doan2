#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from pcb_common import (
    CANONICAL_METRIC_FIELDS,
    INDEX_TO_LABEL,
    LABEL_TO_INDEX,
    RESULTS_DIR,
    SPLIT_DIR,
    binary_metrics,
    format_metrics,
    read_csv,
    read_hex,
    resolve_from_root,
    upsert_metrics,
    write_csv,
)


def round_half_up(values: np.ndarray | float) -> np.ndarray:
    return np.floor(np.asarray(values, dtype=np.float64) + 0.5)


def round_shift(values: np.ndarray, shift: int) -> np.ndarray:
    values = np.asarray(values, dtype=np.int64)
    if shift <= 0:
        return values
    return (values + (1 << (int(shift) - 1))) >> int(shift)


def requantize(acc: np.ndarray, multiplier: int, shift: int) -> np.ndarray:
    scaled = round_shift(np.asarray(acc, dtype=np.int64) * int(multiplier), int(shift))
    return np.clip(scaled, -128, 127).astype(np.int8)


def conv2d_int8(
    x: np.ndarray,
    weights: np.ndarray,
    bias: np.ndarray,
    multiplier: int,
    shift: int,
) -> np.ndarray:
    x64 = np.asarray(x, dtype=np.int64)
    w64 = np.asarray(weights, dtype=np.int64)
    out_channels, in_channels, kernel_h, kernel_w = w64.shape
    if x64.ndim != 3 or x64.shape[0] != in_channels:
        raise ValueError(f"conv input shape {x64.shape} does not match weights {w64.shape}")
    windows = np.lib.stride_tricks.sliding_window_view(x64, (kernel_h, kernel_w), axis=(1, 2))
    acc = np.tensordot(w64, windows, axes=([1, 2, 3], [0, 3, 4]))
    acc = acc + np.asarray(bias, dtype=np.int64).reshape(out_channels, 1, 1)
    return requantize(acc, multiplier, shift)


def maxpool2x2(x: np.ndarray) -> np.ndarray:
    if x.ndim != 3:
        raise ValueError("maxpool expects CxHxW")
    windows = np.lib.stride_tricks.sliding_window_view(x, (2, 2), axis=(1, 2))[:, ::2, ::2]
    return windows.max(axis=(3, 4))


def relu_int8(x: np.ndarray) -> np.ndarray:
    return np.maximum(x, 0).astype(np.int8)


class IntegerCNN:
    def __init__(self, config_path: Path | str) -> None:
        self.config_path = Path(config_path)
        with self.config_path.open("r", encoding="utf-8") as handle:
            self.config = json.load(handle)
        if self.config.get("format") != "pcb-tinycnn-int8":
            raise ValueError("unsupported quantization config format")
        shape = self.config["input"]["shape"]
        if shape != [1, 32, 32]:
            raise ValueError(f"unsupported input shape: {shape}")
        self.base_dir = self.config_path.parent
        layers = {layer["name"]: layer for layer in self.config["layers"]}
        self.conv1 = layers["conv1"]
        self.conv2 = layers["conv2"]
        self.gap = layers["gap"]
        self.fc = layers["fc"]
        self.conv1_w = self._load_weights(self.conv1)
        self.conv1_b = self._load_bias(self.conv1)
        self.conv2_w = self._load_weights(self.conv2)
        self.conv2_b = self._load_bias(self.conv2)
        self.fc_w = self._load_weights(self.fc)
        self.fc_b = self._load_bias(self.fc)
        self._validate_shapes()

    def _resolve(self, filename: str) -> Path:
        path = Path(filename)
        return path if path.is_absolute() else self.base_dir / path

    def _load_weights(self, layer: dict[str, Any]) -> np.ndarray:
        shape = tuple(int(value) for value in layer["weight"]["shape"])
        count = int(np.prod(shape))
        values = read_hex(self._resolve(layer["weight"]["file"]), 8, count)
        return values.astype(np.int8).reshape(shape)

    def _load_bias(self, layer: dict[str, Any]) -> np.ndarray:
        shape = tuple(int(value) for value in layer["bias"]["shape"])
        count = int(np.prod(shape))
        values = read_hex(self._resolve(layer["bias"]["file"]), 32, count)
        return values.astype(np.int64).reshape(shape)

    def _validate_shapes(self) -> None:
        if self.conv1_w.shape != (4, 1, 3, 3) or self.conv1_b.shape != (4,):
            raise ValueError("conv1 weights/bias shape mismatch")
        if self.conv2_w.shape != (8, 4, 3, 3) or self.conv2_b.shape != (8,):
            raise ValueError("conv2 weights/bias shape mismatch")
        if self.fc_w.shape != (2, 8) or self.fc_b.shape != (2,):
            raise ValueError("fc weights/bias shape mismatch")

    def predict(self, roi: np.ndarray, keep_intermediates: bool = False) -> dict[str, Any]:
        if roi.shape != (32, 32) or roi.dtype != np.uint8:
            raise ValueError(f"expected uint8 32x32 ROI, got {roi.shape} {roi.dtype}")
        x = roi.astype(np.int64).reshape(1, 32, 32)
        conv1 = relu_int8(
            conv2d_int8(
                x,
                self.conv1_w,
                self.conv1_b,
                self.conv1["requant"]["multiplier"],
                self.conv1["requant"]["shift"],
            )
        )
        pool1 = maxpool2x2(conv1)
        conv2 = relu_int8(
            conv2d_int8(
                pool1,
                self.conv2_w,
                self.conv2_b,
                self.conv2["requant"]["multiplier"],
                self.conv2["requant"]["shift"],
            )
        )
        pool2 = maxpool2x2(conv2)
        gap_sum = pool2.astype(np.int64).sum(axis=(1, 2))
        gap = requantize(
            gap_sum,
            self.gap["requant"]["multiplier"],
            self.gap["requant"]["shift"],
        )
        scores = self.fc_w.astype(np.int64) @ gap.astype(np.int64) + self.fc_b
        label_index = 1 if int(scores[1]) > int(scores[0]) else 0
        result: dict[str, Any] = {
            "label_index": label_index,
            "label": INDEX_TO_LABEL[label_index],
            "score_present": int(scores[0]),
            "score_missing": int(scores[1]),
        }
        if keep_intermediates:
            result.update(
                {
                    "conv1": conv1,
                    "pool1": pool1,
                    "conv2": conv2,
                    "pool2": pool2,
                    "gap": gap,
                    "gap_sum": gap_sum,
                }
            )
        return result

    def checksums(self, result: dict[str, Any]) -> dict[str, int]:
        return {
            "conv1_sum": int(np.asarray(result["conv1"], dtype=np.int64).sum()),
            "pool1_sum": int(np.asarray(result["pool1"], dtype=np.int64).sum()),
            "conv2_sum": int(np.asarray(result["conv2"], dtype=np.int64).sum()),
            "pool2_sum": int(np.asarray(result["pool2"], dtype=np.int64).sum()),
            "gap_sum": int(np.asarray(result["gap"], dtype=np.int64).sum()),
        }


def read_roi(path: Path | str) -> np.ndarray:
    image = cv2.imread(str(resolve_from_root(path)), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise FileNotFoundError(path)
    if image.shape != (32, 32):
        raise ValueError(f"expected 32x32 ROI image, got {image.shape}: {path}")
    return image


def predict_rows(model: IntegerCNN, rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    predictions = []
    for row in rows:
        roi = read_roi(row["image_path"])
        result = model.predict(roi)
        truth = row["label"].upper()
        predictions.append(
            {
                "image_path": row["image_path"],
                "session_id": row["session_id"],
                "true_label": truth,
                "label_index": LABEL_TO_INDEX[truth],
                "pred_index": result["label_index"],
                "pred_label": result["label"],
                "correct": int(LABEL_TO_INDEX[truth] == result["label_index"]),
                "score_present": result["score_present"],
                "score_missing": result["score_missing"],
            }
        )
    return predictions


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Gold integer-only inference for the tiny CNN")
    parser.add_argument("--config", type=Path, default=Path("models/model_int8_config.json"))
    parser.add_argument("--image", type=Path, nargs="*", default=None)
    parser.add_argument("--split", choices=("train", "val", "test"), default=None)
    parser.add_argument("--splits-dir", type=Path, default=SPLIT_DIR)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--dump-npz", type=Path, default=None)
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    model = IntegerCNN(args.config)
    if args.image:
        for path in args.image:
            roi = read_roi(path)
            result = model.predict(roi, keep_intermediates=args.dump_npz is not None)
            print(
                json.dumps(
                    {
                        "image": str(path),
                        "label": result["label"],
                        "label_index": result["label_index"],
                        "score_present": result["score_present"],
                        "score_missing": result["score_missing"],
                    }
                )
            )
            if args.dump_npz is not None:
                arrays = {
                    key: value
                    for key, value in result.items()
                    if isinstance(value, np.ndarray)
                }
                args.dump_npz.parent.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(args.dump_npz, **arrays)
        return 0
    if args.split is None:
        print("ERROR: pass --image or --split", flush=True)
        return 1
    rows = read_csv(args.splits_dir / f"{args.split}.csv")
    predictions = predict_rows(model, rows)
    args.results_dir.mkdir(parents=True, exist_ok=True)
    write_csv(
        args.results_dir / f"golden_predictions_{args.split}.csv",
        predictions,
        list(predictions[0].keys()) if predictions else None,
    )
    metrics = binary_metrics(
        [row["label_index"] for row in predictions],
        [row["pred_index"] for row in predictions],
    )
    metric_row = {
        "model": "tinycnn_int8_golden",
        "split": args.split,
        **{key: f"{value:.6f}" if isinstance(value, float) else value for key, value in metrics.items()},
        "notes": "",
    }
    write_csv(args.results_dir / f"golden_metrics_{args.split}.csv", [metric_row], CANONICAL_METRIC_FIELDS)
    upsert_metrics(args.results_dir / "classification_metrics.csv", [metric_row])
    if not args.quiet:
        print(f"{args.split}: {format_metrics(metrics)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
