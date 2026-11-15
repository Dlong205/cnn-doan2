#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np
import torch

from model_def import load_checkpoint
from pcb_common import (
    CANONICAL_METRIC_FIELDS,
    INDEX_TO_LABEL,
    RESULTS_DIR,
    SPLIT_DIR,
    binary_metrics,
    confusion_matrix_text,
    format_metrics,
    resolve_from_root,
    upsert_metrics,
    write_csv,
)
from roi_dataset import load_split_rows

METRIC_FIELDS = [
    "model",
    "split",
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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate a trained FP32 checkpoint on a session split")
    parser.add_argument("--model", type=Path, default=Path("models/model_fp32.pt"))
    parser.add_argument("--split", choices=("train", "val", "test", "all"), default="test")
    parser.add_argument("--splits-dir", type=Path, default=SPLIT_DIR)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--name", default="tinycnn_fp32")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    return parser.parse_args()


def select_device(choice: str) -> torch.device:
    if choice == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    return torch.device(choice)


def evaluate(model, rows, device: torch.device, batch_size: int = 64) -> tuple[dict, list[dict]]:
    predictions: list[dict] = []
    for start in range(0, len(rows), batch_size):
        batch_rows = rows[start : start + batch_size]
        images = []
        for row in batch_rows:
            image = cv2.imread(str(resolve_from_root(row["image_path"])), cv2.IMREAD_GRAYSCALE)
            if image is None:
                raise FileNotFoundError(row["image_path"])
            images.append(image)
        tensor = torch.from_numpy(np.stack(images)).float().unsqueeze(1).to(device)
        with torch.no_grad():
            logits = model(tensor).cpu()
        probabilities = torch.softmax(logits, dim=1)
        for row, logit_row, probability_row in zip(batch_rows, logits, probabilities):
            label = int(row["label_index"])
            predicted = int(torch.argmax(logit_row).item())
            predictions.append(
                {
                    "image_path": row["image_path"],
                    "session_id": row["session_id"],
                    "label": row["label"],
                    "label_index": label,
                    "pred_index": predicted,
                    "pred_label": INDEX_TO_LABEL[predicted],
                    "correct": int(predicted == label),
                    "score_present": float(logit_row[0]),
                    "score_missing": float(logit_row[1]),
                    "prob_present": float(probability_row[0]),
                    "prob_missing": float(probability_row[1]),
                }
            )
    metrics = binary_metrics(
        [row["label_index"] for row in predictions],
        [row["pred_index"] for row in predictions],
    )
    return metrics, predictions


def main() -> int:
    args = parse_args()
    device = select_device(args.device)
    model, payload = load_checkpoint(args.model, device)
    splits = ("train", "val", "test") if args.split == "all" else (args.split,)
    metric_rows = []
    for split in splits:
        rows = load_split_rows(args.splits_dir / f"{split}.csv")
        metrics, predictions = evaluate(model, rows, device)
        label_list = [int(row["label_index"]) for row in predictions]
        pred_list = [int(row["pred_index"]) for row in predictions]
        print(f"{split}: {format_metrics(metrics)}")
        print(confusion_matrix_text(label_list, pred_list))
        row = {"model": args.name, "split": split}
        row.update({key: f"{value:.6f}" if isinstance(value, float) else value for key, value in metrics.items()})
        metric_rows.append(row)
        write_csv(
            args.results_dir / f"predictions_{split}.csv",
            predictions,
            list(predictions[0].keys()) if predictions else None,
        )
        (args.results_dir / f"confusion_{split}.txt").write_text(
            confusion_matrix_text(label_list, pred_list) + "\n", encoding="utf-8"
        )
    args.results_dir.mkdir(parents=True, exist_ok=True)
    write_csv(args.results_dir / "evaluation.csv", metric_rows, METRIC_FIELDS)
    canonical = []
    for row in metric_rows:
        canonical.append(
            {
                "model": args.name,
                "split": row["split"],
                **{key: row[key] for key in CANONICAL_METRIC_FIELDS if key in row},
                "notes": "checkpoint evaluation",
            }
        )
    upsert_metrics(args.results_dir / "classification_metrics.csv", canonical)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
