#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

from pcb_common import (
    CANONICAL_METRIC_FIELDS,
    RESULTS_DIR,
    SPLIT_DIR,
    binary_metrics,
    confusion_matrix_text,
    format_metrics,
    label_index,
    read_csv,
    resolve_from_root,
    upsert_metrics,
    write_csv,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reference-template baseline for PRESENT/MISSING")
    parser.add_argument("--splits-dir", type=Path, default=SPLIT_DIR)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--prototype", choices=("median", "mean"), default="median")
    parser.add_argument("--save-prototype", action="store_true")
    return parser.parse_args()


def load_split(path: Path) -> tuple[np.ndarray, np.ndarray]:
    rows = read_csv(path)
    if not rows:
        raise SystemExit(f"ERROR: empty split file: {path}")
    images = []
    labels = []
    for row in rows:
        image = cv2.imread(str(resolve_from_root(row["image_path"])), cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise SystemExit(f"ERROR: cannot read {row['image_path']}")
        if image.shape != (32, 32):
            raise SystemExit(f"ERROR: expected 32x32 ROI, got {image.shape} for {row['image_path']}")
        images.append(image.astype(np.float32))
        labels.append(label_index(row["label"]))
    return np.stack(images), np.asarray(labels, dtype=np.int64)


def build_prototype(images: np.ndarray, labels: np.ndarray, mode: str) -> np.ndarray:
    present = images[labels == label_index("PRESENT")]
    if len(present) == 0:
        raise SystemExit("ERROR: no PRESENT images in train split")
    reducer = np.median if mode == "median" else np.mean
    prototype = reducer(present, axis=0)
    return np.clip(np.rint(prototype), 0, 255).astype(np.uint8)


def correlation_scores(images: np.ndarray, prototype: np.ndarray) -> np.ndarray:
    template = prototype.astype(np.float32)
    template_centered = template - template.mean()
    template_norm = float(np.sqrt(np.sum(template_centered**2)))
    scores = np.zeros(len(images), dtype=np.float32)
    for index, image in enumerate(images):
        image_centered = image - image.mean()
        image_norm = float(np.sqrt(np.sum(image_centered**2)))
        if image_norm < 1e-6 or template_norm < 1e-6:
            scores[index] = -1.0
            continue
        score = float(np.sum(image_centered * template_centered) / (image_norm * template_norm))
        scores[index] = max(-1.0, min(1.0, score))
    return scores


def choose_threshold(scores: np.ndarray, labels: np.ndarray) -> tuple[float, float]:
    order = np.argsort(scores)
    sorted_scores = scores[order]
    candidates = [float(sorted_scores[0] - 1e-4), float(sorted_scores[-1] + 1e-4)]
    for left, right in zip(sorted_scores[:-1], sorted_scores[1:]):
        candidates.append(float((left + right) / 2))
    best_threshold = float(np.median(sorted_scores))
    best_balanced = -1.0
    for threshold in candidates:
        predictions = (scores < threshold).astype(np.int64)
        balanced = float(binary_metrics(labels.tolist(), predictions.tolist())["balanced_accuracy"])
        if balanced > best_balanced:
            best_balanced = balanced
            best_threshold = threshold
    return best_threshold, best_balanced


def main() -> int:
    args = parse_args()
    train_images, train_labels = load_split(args.splits_dir / "train.csv")
    val_images, val_labels = load_split(args.splits_dir / "val.csv")
    test_images, test_labels = load_split(args.splits_dir / "test.csv")
    prototype = build_prototype(train_images, train_labels, args.prototype)
    val_scores = correlation_scores(val_images, prototype)
    threshold, _ = choose_threshold(val_scores, val_labels)
    test_scores = correlation_scores(test_images, prototype)
    rows = []
    for split, images, labels, scores in (
        ("val", val_images, val_labels, val_scores),
        ("test", test_images, test_labels, test_scores),
    ):
        predictions = (scores < threshold).astype(np.int64)
        metrics = binary_metrics(labels.tolist(), predictions.tolist())
        row = {"baseline": "template_ncc", "split": split, "threshold": f"{threshold:.6f}"}
        row.update({key: f"{value:.6f}" if isinstance(value, float) else value for key, value in metrics.items()})
        rows.append(row)
        print(f"{split}: {format_metrics(metrics)} threshold={threshold:.4f}")
        if split == "test":
            print(confusion_matrix_text(labels.tolist(), predictions.tolist()))
            args.results_dir.mkdir(parents=True, exist_ok=True)
            (args.results_dir / "baseline_confusion_test.txt").write_text(
                confusion_matrix_text(labels.tolist(), predictions.tolist()) + "\n", encoding="utf-8"
            )
    args.results_dir.mkdir(parents=True, exist_ok=True)
    fields = ["baseline", "split", "threshold"] + [
        "n",
        "tn",
        "fp",
        "fn",
        "tp",
        "accuracy",
        "balanced_accuracy",
        "precision_missing",
        "recall_missing",
        "recall_present",
        "f1_missing",
    ]
    write_csv(args.results_dir / "baseline_template.csv", rows, fields)
    canonical = []
    for row in rows:
        canonical.append(
            {
                "model": "template_ncc",
                "split": row["split"],
                **{key: row[key] for key in CANONICAL_METRIC_FIELDS if key in row},
                "notes": f"threshold={threshold:.6f}",
            }
        )
    upsert_metrics(args.results_dir / "classification_metrics.csv", canonical)
    if args.save_prototype:
        cv2.imwrite(str(args.results_dir / "template_present.png"), prototype)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
