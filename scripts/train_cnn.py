#!/usr/bin/env python3
from __future__ import annotations

import argparse
import copy
import json
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn as nn

from model_def import build_model, save_checkpoint
from pcb_common import (
    CANONICAL_METRIC_FIELDS,
    RESULTS_DIR,
    SPLIT_DIR,
    binary_metrics,
    confusion_matrix_text,
    format_metrics,
    seed_everything,
    upsert_metrics,
    utc_now,
    write_csv,
)
from roi_dataset import load_split_rows, make_loader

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
    parser = argparse.ArgumentParser(description="Train the tiny CNN in FP32")
    parser.add_argument("--splits-dir", type=Path, default=SPLIT_DIR)
    parser.add_argument("--out", type=Path, default=Path("models/model_fp32.pt"))
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=15)
    parser.add_argument("--conv1-channels", type=int, default=4)
    parser.add_argument("--conv2-channels", type=int, default=8)
    parser.add_argument("--class-weights", action="store_true")
    parser.add_argument("--num-workers", type=int, default=0)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    return parser.parse_args()


def select_device(choice: str) -> torch.device:
    if choice == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if choice == "cuda" and not torch.cuda.is_available():
        raise SystemExit("ERROR: CUDA requested but not available")
    return torch.device(choice)


def run_epoch(
    model: nn.Module,
    loader,
    criterion: nn.Module,
    device: torch.device,
    optimizer: torch.optim.Optimizer | None = None,
) -> tuple[float, list[int], list[int]]:
    training = optimizer is not None
    model.train(training)
    total_loss = 0.0
    labels: list[int] = []
    predictions: list[int] = []
    with torch.set_grad_enabled(training):
        for images, targets in loader:
            images = images.to(device)
            targets = targets.to(device)
            if training:
                optimizer.zero_grad(set_to_none=True)
            logits = model(images)
            loss = criterion(logits, targets)
            if training:
                loss.backward()
                optimizer.step()
            total_loss += float(loss.item()) * images.size(0)
            labels.extend(targets.detach().cpu().tolist())
            predictions.extend(logits.argmax(dim=1).detach().cpu().tolist())
    return total_loss / max(1, len(labels)), labels, predictions


def evaluate_split(model: nn.Module, loader, criterion: nn.Module, device: torch.device) -> dict:
    loss, labels, predictions = run_epoch(model, loader, criterion, device)
    metrics = binary_metrics(labels, predictions)
    metrics["loss"] = loss
    return metrics


def class_weight_tensor(rows: list[dict[str, str]], device: torch.device) -> torch.Tensor | None:
    counts = np.zeros(2, dtype=np.float64)
    for row in rows:
        counts[int(row["label_index"])] += 1
    if np.any(counts == 0):
        return None
    weights = counts.sum() / (2.0 * counts)
    return torch.tensor(weights, dtype=torch.float32, device=device)


def save_history_plot(history: list[dict[str, float]], path: Path) -> None:
    if not history:
        return
    epochs = [int(row["epoch"]) for row in history]
    figure, (left, right) = plt.subplots(1, 2, figsize=(10, 4))
    left.plot(epochs, [row["train_loss"] for row in history], label="train")
    left.plot(epochs, [row["val_loss"] for row in history], label="val")
    left.set_xlabel("epoch")
    left.set_ylabel("loss")
    left.legend()
    left.grid(True, alpha=0.3)
    right.plot(epochs, [row["val_balanced_accuracy"] for row in history], label="val balanced acc")
    right.plot(epochs, [row["val_accuracy"] for row in history], label="val accuracy")
    right.set_xlabel("epoch")
    right.set_ylabel("accuracy")
    right.set_ylim(0, 1.05)
    right.legend()
    right.grid(True, alpha=0.3)
    figure.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=140)
    plt.close(figure)


def main() -> int:
    args = parse_args()
    seed_everything(args.seed)
    torch.manual_seed(args.seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    device = select_device(args.device)
    train_rows = load_split_rows(args.splits_dir / "train.csv")
    val_rows = load_split_rows(args.splits_dir / "val.csv")
    test_rows = load_split_rows(args.splits_dir / "test.csv")
    train_loader = make_loader(
        train_rows, args.batch_size, shuffle=True, augment=True, seed=args.seed, num_workers=args.num_workers
    )
    val_loader = make_loader(
        val_rows, args.batch_size, shuffle=False, augment=False, seed=args.seed, num_workers=args.num_workers
    )
    test_loader = make_loader(
        test_rows, args.batch_size, shuffle=False, augment=False, seed=args.seed, num_workers=args.num_workers
    )
    model = build_model(args.conv1_channels, args.conv2_channels).to(device)
    weights = class_weight_tensor(train_rows, device) if args.class_weights else None
    criterion = nn.CrossEntropyLoss(weight=weights)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, args.epochs))
    best_balanced = -1.0
    best_epoch = 0
    best_state = copy.deepcopy(model.state_dict())
    history: list[dict[str, float]] = []
    stale_epochs = 0
    start = time.time()
    for epoch in range(1, args.epochs + 1):
        train_loss, train_labels, train_predictions = run_epoch(
            model, train_loader, criterion, device, optimizer
        )
        val_metrics = evaluate_split(model, val_loader, criterion, device)
        scheduler.step()
        row = {
            "epoch": epoch,
            "train_loss": train_loss,
            "train_balanced_accuracy": float(
                binary_metrics(train_labels, train_predictions)["balanced_accuracy"]
            ),
            "val_loss": float(val_metrics["loss"]),
            "val_accuracy": float(val_metrics["accuracy"]),
            "val_balanced_accuracy": float(val_metrics["balanced_accuracy"]),
            "lr": float(optimizer.param_groups[0]["lr"]),
        }
        history.append(row)
        print(
            f"epoch {epoch:03d} train_loss={train_loss:.4f} "
            f"val_loss={row['val_loss']:.4f} val_bal_acc={row['val_balanced_accuracy']:.4f}"
        )
        if float(val_metrics["balanced_accuracy"]) > best_balanced:
            best_balanced = float(val_metrics["balanced_accuracy"])
            best_epoch = epoch
            best_state = copy.deepcopy(model.state_dict())
            stale_epochs = 0
        else:
            stale_epochs += 1
            if stale_epochs >= args.patience:
                print(f"early stopping at epoch {epoch}; best epoch {best_epoch}")
                break
    model.load_state_dict(best_state)
    train_metrics = evaluate_split(model, train_loader, criterion, device)
    val_metrics = evaluate_split(model, val_loader, criterion, device)
    test_metrics = evaluate_split(model, test_loader, criterion, device)
    metrics_rows = []
    for split, metrics in (("train", train_metrics), ("val", val_metrics), ("test", test_metrics)):
        row = {"model": "tinycnn_fp32", "split": split}
        row.update({key: f"{value:.6f}" if isinstance(value, float) else value for key, value in metrics.items()})
        metrics_rows.append(row)
        print(f"{split}: {format_metrics(metrics)} loss={metrics['loss']:.4f}")
    args.results_dir.mkdir(parents=True, exist_ok=True)
    write_csv(args.results_dir / "train_history.csv", history)
    write_csv(args.results_dir / "train_metrics.csv", metrics_rows, METRIC_FIELDS)
    canonical = []
    for row in metrics_rows:
        canonical.append(
            {
                "model": "tinycnn_fp32",
                "split": row["split"],
                **{key: row[key] for key in CANONICAL_METRIC_FIELDS if key in row},
                "notes": f"best_epoch={best_epoch}",
            }
        )
    upsert_metrics(args.results_dir / "classification_metrics.csv", canonical)
    save_history_plot(history, args.results_dir / "train_curves.png")
    (args.results_dir / "fp32_confusion_test.txt").write_text(
        confusion_matrix_text(
            [int(row["label_index"]) for row in test_rows],
            model_predictions(model, test_loader, device),
        )
        + "\n",
        encoding="utf-8",
    )
    checkpoint_config = {
        "created_utc": utc_now(),
        "args": {key: str(value) if isinstance(value, Path) else value for key, value in vars(args).items()},
        "best_epoch": best_epoch,
        "best_val_balanced_accuracy": best_balanced,
        "train_seconds": time.time() - start,
        "device": str(device),
        "metrics": {row["split"]: {key: value for key, value in row.items()} for row in metrics_rows},
    }
    checkpoint_path = save_checkpoint(args.out, model, checkpoint_config, args.seed)
    config_path = checkpoint_path.with_name(checkpoint_path.stem + "_config.json")
    config_path.write_text(json.dumps(checkpoint_config, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"checkpoint: {checkpoint_path}")
    print(f"config: {config_path}")
    return 0


def model_predictions(model: nn.Module, loader, device: torch.device) -> list[int]:
    model.eval()
    predictions: list[int] = []
    with torch.no_grad():
        for images, _ in loader:
            logits = model(images.to(device))
            predictions.extend(logits.argmax(dim=1).cpu().tolist())
    return predictions


if __name__ == "__main__":
    raise SystemExit(main())
