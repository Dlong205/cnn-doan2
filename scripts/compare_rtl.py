#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from pcb_common import (
    LABEL_TO_INDEX,
    RESULTS_DIR,
    VECTORS_DIR,
    read_csv,
    write_csv,
)

CHECKSUM_FIELDS = ("conv1_sum", "pool1_sum", "conv2_sum", "pool2_sum", "gap_sum")
SCORE_FIELDS = ("score_present", "score_missing")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare RTL simulation CSV against the integer golden vectors")
    parser.add_argument("--expected", type=Path, default=VECTORS_DIR / "expected.csv")
    parser.add_argument("--rtl", type=Path, default=RESULTS_DIR / "rtl_output.csv")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR / "rtl_regression.csv")
    parser.add_argument("--summary", type=Path, default=RESULTS_DIR / "rtl_regression_summary.json")
    parser.add_argument("--strict", action="store_true", help="require scores and all tensor checksums in RTL CSV")
    parser.add_argument("--tensor-dir", type=Path, default=None, help="compare full tensors dumped by the RTL testbench")
    return parser.parse_args()


TENSOR_MAP = ((1, "conv1"), (2, "pool1"), (3, "conv2"), (4, "pool2"), (5, "gap"))


def compare_tensors(image_id: str, expected_dir: Path, tensor_dir: Path) -> list[str]:
    npz_path = expected_dir / f"{image_id}_intermediates.npz"
    if not npz_path.exists():
        return [f"missing {npz_path.name}"]
    mismatches: list[str] = []
    with np.load(npz_path) as data:
        for tensor_id, key in TENSOR_MAP:
            csv_path = tensor_dir / f"tensor_{tensor_id}_{image_id}.csv"
            if not csv_path.exists():
                mismatches.append(f"missing {csv_path.name}")
                continue
            rtl_values = np.loadtxt(csv_path, dtype=np.int64, ndmin=1).reshape(-1)
            expected_values = np.asarray(data[key], dtype=np.int64).reshape(-1)
            if rtl_values.shape != expected_values.shape:
                mismatches.append(
                    f"{key} size expected={expected_values.size} rtl={rtl_values.size}"
                )
                continue
            diff = np.flatnonzero(rtl_values != expected_values)
            if diff.size:
                index = int(diff[0])
                mismatches.append(
                    f"{key}[{index}] expected={expected_values[index]} rtl={rtl_values[index]} "
                    f"({diff.size}/{expected_values.size} differ)"
                )
    return mismatches


def normalize_id(value: str) -> str:
    text = str(value).strip()
    try:
        return f"roi_{int(text):03d}"
    except ValueError:
        return text


def parse_label(row: dict[str, str]) -> int | None:
    if row.get("label_index") not in (None, ""):
        return int(row["label_index"])
    if row.get("label") not in (None, ""):
        label = str(row["label"]).strip().upper()
        if label in LABEL_TO_INDEX:
            return LABEL_TO_INDEX[label]
        if label.isdigit():
            return int(label)
    if row.get("golden_index") not in (None, ""):
        return int(row["golden_index"])
    return None


def main() -> int:
    args = parse_args()
    if not args.expected.exists():
        print(f"ERROR: missing expected vectors: {args.expected}", file=sys.stderr)
        return 1
    if not args.rtl.exists():
        print(f"ERROR: missing RTL output: {args.rtl}", file=sys.stderr)
        return 1
    expected_rows = {normalize_id(row["image_id"]): row for row in read_csv(args.expected)}
    rtl_rows = {normalize_id(row["image_id"]): row for row in read_csv(args.rtl)}
    results = []
    failed = 0
    missing = 0
    tensor_failed = 0
    tensor_dir = args.tensor_dir
    if tensor_dir is not None:
        tensor_dir = tensor_dir if tensor_dir.is_absolute() else (args.expected.parent / tensor_dir)
    for image_id, expected in expected_rows.items():
        rtl = rtl_rows.get(image_id)
        if rtl is None:
            missing += 1
            results.append({"image_id": image_id, "status": "MISSING", "mismatches": "no RTL row"})
            continue
        mismatches = []
        expected_index = int(expected["golden_index"])
        rtl_index = parse_label(rtl)
        if rtl_index is None or rtl_index != expected_index:
            mismatches.append(f"label expected={expected_index} rtl={rtl_index}")
        fields = SCORE_FIELDS + CHECKSUM_FIELDS
        if args.strict:
            for field in fields:
                if not rtl.get(field):
                    mismatches.append(f"{field} missing")
        for field in fields:
            if rtl.get(field) in (None, ""):
                continue
            if int(rtl[field]) != int(expected[field]):
                mismatches.append(f"{field} expected={expected[field]} rtl={rtl[field]}")
        tensor_mismatches: list[str] = []
        if tensor_dir is not None:
            tensor_mismatches = compare_tensors(image_id, args.expected.parent, tensor_dir)
            if tensor_mismatches:
                tensor_failed += 1
        status = "PASS" if not mismatches and not tensor_mismatches else "FAIL"
        if status == "FAIL":
            failed += 1
        results.append(
            {
                "image_id": image_id,
                "status": status,
                "expected_label": expected["golden_label"],
                "rtl_label": expected["golden_label"] if not mismatches else str(rtl.get("label", "")),
                "expected_score_present": expected["score_present"],
                "rtl_score_present": rtl.get("score_present", ""),
                "expected_score_missing": expected["score_missing"],
                "rtl_score_missing": rtl.get("score_missing", ""),
                "mismatches": "; ".join(mismatches + tensor_mismatches),
                "tensor_status": "SKIP" if tensor_dir is None else ("PASS" if not tensor_mismatches else "FAIL"),
            }
        )
    fields = [
        "image_id",
        "status",
        "expected_label",
        "rtl_label",
        "expected_score_present",
        "rtl_score_present",
        "expected_score_missing",
        "rtl_score_missing",
        "mismatches",
        "tensor_status",
    ]
    write_csv(args.out, results, fields)
    approved = sum(1 for row in results if row["status"] == "PASS")
    summary = {
        "expected": str(args.expected),
        "rtl": str(args.rtl),
        "total": len(results),
        "pass": approved,
        "fail": failed,
        "missing": missing,
        "bit_exact": failed == 0 and missing == 0,
        "strict": args.strict,
        "tensor_compare": tensor_dir is not None,
        "tensor_fail": tensor_failed,
    }
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["bit_exact"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
