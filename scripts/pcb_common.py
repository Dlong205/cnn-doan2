from __future__ import annotations

import csv
import json
import os
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

import cv2
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "config" / "roi.json"
DATA_DIR = REPO_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
ROI32_DIR = DATA_DIR / "roi_32"
ROI_SPLIT_DIR = DATA_DIR / "roi"
SPLIT_DIR = DATA_DIR / "splits"
METADATA_PATH = DATA_DIR / "metadata.csv"
RESULTS_DIR = REPO_ROOT / "results"
MODELS_DIR = REPO_ROOT / "models"
VECTORS_DIR = REPO_ROOT / "tb" / "vectors"

ROI_SIZE = 32
LABELS = ("PRESENT", "MISSING")
LABEL_TO_INDEX = {"PRESENT": 0, "MISSING": 1}
INDEX_TO_LABEL = {index: label for label, index in LABEL_TO_INDEX.items()}
POSITIVE_LABEL = "MISSING"

CANONICAL_METRIC_FIELDS = [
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
    "notes",
]

METADATA_FIELDS = [
    "timestamp_utc",
    "board_id",
    "session_id",
    "label",
    "roi_id",
    "raw_path",
    "width",
    "height",
    "camera_index",
    "camera_setting",
    "note",
    "roi_path",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    config_path = Path(path) if path is not None else CONFIG_PATH
    with config_path.open("r", encoding="utf-8") as handle:
        config = json.load(handle)
    validate_config(config)
    return config


def validate_config(config: dict[str, Any]) -> None:
    roi = config.get("roi")
    if not isinstance(roi, dict):
        raise ValueError("config.roi is required")
    mode = roi.get("mode", "normalized")
    if mode not in {"normalized", "pixel"}:
        raise ValueError("roi.mode must be 'normalized' or 'pixel'")
    for key in ("x", "y", "w", "h"):
        if key not in roi:
            raise ValueError(f"roi.{key} is required")
        if float(roi[key]) < 0:
            raise ValueError(f"roi.{key} must be non-negative")
    if float(roi["w"]) <= 0 or float(roi["h"]) <= 0:
        raise ValueError("roi.w and roi.h must be positive")
    if mode == "normalized":
        for key in ("x", "y", "w", "h"):
            if float(roi[key]) > 1:
                raise ValueError(f"normalized roi.{key} must be <= 1")
        if float(roi["x"]) + float(roi["w"]) > 1.000001:
            raise ValueError("normalized roi.x + roi.w must be <= 1")
        if float(roi["y"]) + float(roi["h"]) > 1.000001:
            raise ValueError("normalized roi.y + roi.h must be <= 1")
    camera = config.get("camera", {})
    if int(camera.get("width", 0)) <= 0 or int(camera.get("height", 0)) <= 0:
        raise ValueError("camera.width and camera.height must be positive")


def save_config(config: dict[str, Any], path: Path | str | None = None) -> Path:
    config_path = Path(path) if path is not None else CONFIG_PATH
    config_path.parent.mkdir(parents=True, exist_ok=True)
    with config_path.open("w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return config_path


def get_roi_pixels(config: dict[str, Any], width: int, height: int) -> tuple[int, int, int, int]:
    roi = config["roi"]
    if roi.get("mode", "normalized") == "normalized":
        x = int(round(float(roi["x"]) * width))
        y = int(round(float(roi["y"]) * height))
        w = int(round(float(roi["w"]) * width))
        h = int(round(float(roi["h"]) * height))
    else:
        x = int(round(float(roi["x"])))
        y = int(round(float(roi["y"])))
        w = int(round(float(roi["w"])))
        h = int(round(float(roi["h"])))
    if w <= 0 or h <= 0:
        raise ValueError("ROI has zero area")
    x = max(0, min(x, width - 1))
    y = max(0, min(y, height - 1))
    w = min(w, width - x)
    h = min(h, height - y)
    if w <= 0 or h <= 0:
        raise ValueError("ROI falls outside the frame")
    return x, y, w, h


def crop_roi(frame: np.ndarray, config: dict[str, Any]) -> np.ndarray:
    if frame is None or frame.size == 0:
        raise ValueError("empty frame")
    height, width = frame.shape[:2]
    x, y, w, h = get_roi_pixels(config, width, height)
    return frame[y : y + h, x : x + w].copy()


def to_grayscale(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return image
    if image.shape[2] == 1:
        return image[:, :, 0]
    if image.shape[2] == 3:
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    if image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
    raise ValueError(f"unsupported channel count: {image.shape[2]}")


def preprocess_frame(frame: np.ndarray, config: dict[str, Any]) -> np.ndarray:
    roi = crop_roi(frame, config)
    gray = to_grayscale(roi)
    resized = cv2.resize(gray, (ROI_SIZE, ROI_SIZE), interpolation=cv2.INTER_AREA)
    if resized.dtype != np.uint8:
        resized = np.clip(np.rint(resized), 0, 255).astype(np.uint8)
    return resized


def preprocess_path(path: Path | str, config: dict[str, Any]) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(f"cannot read image: {path}")
    return preprocess_frame(image, config)


def roi_to_bytes(roi: np.ndarray) -> bytes:
    if roi.shape != (ROI_SIZE, ROI_SIZE) or roi.dtype != np.uint8:
        raise ValueError("ROI must be a uint8 32x32 image")
    return roi.reshape(-1).tobytes(order="C")


def roi_from_bytes(payload: bytes) -> np.ndarray:
    if len(payload) != ROI_SIZE * ROI_SIZE:
        raise ValueError(f"expected 1024 bytes, got {len(payload)}")
    return np.frombuffer(payload, dtype=np.uint8).reshape(ROI_SIZE, ROI_SIZE).copy()


def write_hex(values: Iterable[int], path: Path | str, width: int) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mask = (1 << width) - 1
    with path.open("w", encoding="ascii") as handle:
        for value in values:
            handle.write(f"{int(value) & mask:0{width // 4}x}\n")


def read_hex(path: Path | str, width: int, count: int | None = None) -> np.ndarray:
    values: list[int] = []
    with Path(path).open("r", encoding="ascii") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            value = int(line, 16)
            if width == 8 and value > 127:
                value -= 256
            elif width == 32 and value > 0x7FFFFFFF:
                value -= 1 << 32
            values.append(value)
    if count is not None and len(values) != count:
        raise ValueError(f"{path}: expected {count} values, got {len(values)}")
    return np.asarray(values, dtype=np.int64)


def read_csv(path: Path | str) -> list[dict[str, str]]:
    with Path(path).open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path | str, rows: Sequence[dict[str, Any]], fields: Sequence[str] | None = None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fields is None:
        fields = list(rows[0].keys()) if rows else []
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def append_csv_row(path: Path | str, row: dict[str, Any], fields: Sequence[str] | None = None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(fields) if fields is not None else list(row.keys())
    exists = path.exists() and path.stat().st_size > 0
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        writer.writerow(row)


def upsert_metrics(path: Path | str, rows: Sequence[dict[str, Any]], key_fields: Sequence[str] = ("model", "split")) -> Path:
    path = Path(path)
    new_rows = [dict(row) for row in rows]
    new_keys = {tuple(str(row.get(key, "")) for key in key_fields) for row in new_rows}
    existing: list[dict[str, Any]] = []
    if path.exists() and path.stat().st_size > 0:
        existing = [
            row
            for row in read_csv(path)
            if tuple(str(row.get(key, "")) for key in key_fields) not in new_keys
        ]
    write_csv(path, existing + new_rows, CANONICAL_METRIC_FIELDS)
    return path


def read_metadata(path: Path | str | None = None) -> list[dict[str, str]]:
    metadata_path = Path(path) if path is not None else METADATA_PATH
    if not metadata_path.exists():
        return []
    rows = read_csv(metadata_path)
    for row in rows:
        if "roi_path" not in row or row.get("roi_path") is None:
            row["roi_path"] = ""
    return rows


def write_metadata(rows: Sequence[dict[str, Any]], path: Path | str | None = None) -> Path:
    metadata_path = Path(path) if path is not None else METADATA_PATH
    write_csv(metadata_path, rows, METADATA_FIELDS)
    return metadata_path


def label_index(label: str) -> int:
    try:
        return LABEL_TO_INDEX[label.upper()]
    except KeyError as exc:
        raise ValueError(f"unknown label: {label}") from exc


def relative_to_root(path: Path | str) -> str:
    candidate = Path(path)
    try:
        return candidate.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return candidate.resolve().as_posix()


def resolve_from_root(path: Path | str) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else REPO_ROOT / candidate


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)


def binary_metrics(y_true: Sequence[int], y_pred: Sequence[int]) -> dict[str, float | int]:
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must have the same length")
    if not y_true:
        raise ValueError("empty predictions")
    tn = fp = fn = tp = 0
    for truth, pred in zip(y_true, y_pred):
        truth = int(truth)
        pred = int(pred)
        if truth == 0 and pred == 0:
            tn += 1
        elif truth == 0 and pred == 1:
            fp += 1
        elif truth == 1 and pred == 0:
            fn += 1
        elif truth == 1 and pred == 1:
            tp += 1
        else:
            raise ValueError("labels must be 0 or 1")
    total = tn + fp + fn + tp
    present_recall = tn / (tn + fp) if (tn + fp) else 0.0
    missing_recall = tp / (tp + fn) if (tp + fn) else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    f1 = 2 * precision * missing_recall / (precision + missing_recall) if (precision + missing_recall) else 0.0
    accuracy = (tp + tn) / total
    balanced = (present_recall + missing_recall) / 2
    return {
        "n": total,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
        "accuracy": accuracy,
        "balanced_accuracy": balanced,
        "precision_missing": precision,
        "recall_missing": missing_recall,
        "recall_present": present_recall,
        "f1_missing": f1,
    }


def format_metrics(metrics: dict[str, Any]) -> str:
    keys = (
        "n",
        "accuracy",
        "balanced_accuracy",
        "precision_missing",
        "recall_missing",
        "recall_present",
        "f1_missing",
    )
    parts = []
    for key in keys:
        value = metrics[key]
        if isinstance(value, float):
            parts.append(f"{key}={value:.4f}")
        else:
            parts.append(f"{key}={value}")
    return " ".join(parts)


def confusion_matrix_text(y_true: Sequence[int], y_pred: Sequence[int]) -> str:
    metrics = binary_metrics(y_true, y_pred)
    lines = [
        "truth\\pred,PRESENT,MISSING",
        f"PRESENT,{metrics['tn']},{metrics['fp']}",
        f"MISSING,{metrics['fn']},{metrics['tp']}",
    ]
    return "\n".join(lines)
