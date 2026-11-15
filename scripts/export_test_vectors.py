#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np

from golden_int8 import IntegerCNN, read_roi
from pcb_common import (
    LABEL_TO_INDEX,
    SPLIT_DIR,
    VECTORS_DIR,
    read_csv,
    utc_now,
    write_csv,
    write_hex,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export ROIs, golden scores and tensor checksums for RTL simulation")
    parser.add_argument("--config", type=Path, default=Path("models/model_int8_config.json"))
    parser.add_argument("--split", default="test")
    parser.add_argument("--splits-dir", type=Path, default=SPLIT_DIR)
    parser.add_argument("--out-dir", type=Path, default=VECTORS_DIR)
    parser.add_argument("--count", type=int, default=20, help="0 exports every ROI in the split")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--save-intermediates", action="store_true")
    return parser.parse_args()


def choose_rows(rows: list[dict[str, str]], count: int, seed: int) -> list[dict[str, str]]:
    if count <= 0 or count >= len(rows):
        return list(rows)
    rng = random.Random(seed)
    by_label: dict[str, list[dict[str, str]]] = {"PRESENT": [], "MISSING": []}
    for row in rows:
        by_label.setdefault(row["label"], []).append(row)
    for items in by_label.values():
        rng.shuffle(items)
    selected: list[dict[str, str]] = []
    labels = [label for label in ("PRESENT", "MISSING") if by_label.get(label)]
    while len(selected) < count and any(by_label[label] for label in labels):
        for label in labels:
            if len(selected) >= count:
                break
            if by_label[label]:
                selected.append(by_label[label].pop())
    return selected


def main() -> int:
    args = parse_args()
    model = IntegerCNN(args.config)
    rows = read_csv(args.splits_dir / f"{args.split}.csv")
    selected = choose_rows(rows, args.count, args.seed)
    if not selected:
        print("ERROR: no rows selected")
        return 1
    args.out_dir.mkdir(parents=True, exist_ok=True)
    expected = []
    for index, row in enumerate(selected):
        image_id = f"roi_{index:03d}"
        roi = read_roi(row["image_path"])
        result = model.predict(roi, keep_intermediates=True)
        checksums = model.checksums(result)
        hex_path = args.out_dir / f"{image_id}.hex"
        write_hex(roi.reshape(-1), hex_path, 8)
        record = {
            "image_id": image_id,
            "image_path": row["image_path"],
            "true_label": row["label"],
            "true_index": LABEL_TO_INDEX[row["label"]],
            "golden_label": result["label"],
            "golden_index": result["label_index"],
            "score_present": result["score_present"],
            "score_missing": result["score_missing"],
            "input_hex": hex_path.name,
            **checksums,
        }
        expected.append(record)
        if args.save_intermediates:
            np.savez_compressed(
                args.out_dir / f"{image_id}_intermediates.npz",
                roi=roi,
                conv1=result["conv1"],
                pool1=result["pool1"],
                conv2=result["conv2"],
                pool2=result["pool2"],
                gap=result["gap"],
                gap_sum=result["gap_sum"],
                scores=np.asarray([result["score_present"], result["score_missing"]], dtype=np.int64),
            )
    fields = [
        "image_id",
        "image_path",
        "true_label",
        "true_index",
        "golden_label",
        "golden_index",
        "score_present",
        "score_missing",
        "conv1_sum",
        "pool1_sum",
        "conv2_sum",
        "pool2_sum",
        "gap_sum",
        "input_hex",
    ]
    write_csv(args.out_dir / "expected.csv", expected, fields)
    manifest = {
        "created_utc": utc_now(),
        "config": str(args.config),
        "split": args.split,
        "count": len(expected),
        "seed": args.seed,
        "input_format": "1024 lines of 2-digit hex, raster row-major uint8",
        "label_map": dict(LABEL_TO_INDEX),
        "rtl_csv_columns": [
            "image_id",
            "label (or label_index)",
            "score_present (optional)",
            "score_missing (optional)",
            "conv1_sum,pool1_sum,conv2_sum,pool2_sum,gap_sum (optional)",
        ],
        "tensor_checksum": "signed sum of int8/int32 tensor elements in int64",
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"exported {len(expected)} vectors to {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
