#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

from pcb_common import (
    LABELS,
    METADATA_PATH,
    ROI_SPLIT_DIR,
    SPLIT_DIR,
    label_index,
    read_metadata,
    relative_to_root,
    resolve_from_root,
    write_csv,
)

SPLIT_FIELDS = [
    "split",
    "label",
    "label_index",
    "session_id",
    "board_id",
    "image_path",
    "source_roi_path",
    "val_leak",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create session-disjoint train/val/test splits")
    parser.add_argument("--metadata", type=Path, default=METADATA_PATH)
    parser.add_argument("--output-dir", type=Path, default=ROI_SPLIT_DIR)
    parser.add_argument("--splits-dir", type=Path, default=SPLIT_DIR)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--val-ratio", type=float, default=0.2)
    parser.add_argument("--test-ratio", type=float, default=0.2)
    parser.add_argument("--allow-frame-val", action="store_true")
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def session_key(row: dict[str, str]) -> tuple[str, str]:
    return row.get("board_id") or "B1", row.get("session_id") or "unknown"


def session_has_both_labels(rows: list[dict[str, str]]) -> bool:
    labels = {row["label"] for row in rows}
    return all(label in labels for label in LABELS)


def pick_sessions(groups: dict[tuple[str, str], list[dict[str, str]]], count: int, rng: random.Random) -> list[tuple[str, str]]:
    keys = list(groups.keys())
    rng.shuffle(keys)
    complete = [key for key in keys if session_has_both_labels(groups[key])]
    incomplete = [key for key in keys if key not in complete]
    ordered = complete + incomplete
    return ordered[:count]


def frame_level_val(
    train_rows: list[dict[str, str]], ratio: float, rng: random.Random
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    by_label: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in train_rows:
        by_label[row["label"]].append(row)
    val_rows: list[dict[str, str]] = []
    remaining: list[dict[str, str]] = []
    for label in LABELS:
        items = by_label[label][:]
        rng.shuffle(items)
        if len(items) < 2:
            raise SystemExit(
                f"ERROR: need at least 2 training frames for {label} to carve a frame-level val split"
            )
        count = max(1, min(len(items) - 1, int(round(len(items) * ratio))))
        val_rows.extend(items[:count])
        remaining.extend(items[count:])
    return remaining, val_rows


def copy_rows(
    rows: list[dict[str, str]],
    split: str,
    output_dir: Path,
    val_leak: bool,
    dry_run: bool,
) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    for row in sorted(rows, key=lambda item: (item["label"], item["session_id"], item["roi_path"])):
        source = resolve_from_root(row["roi_path"])
        if not source.exists():
            raise SystemExit(f"ERROR: ROI image not found: {source}")
        name = f"{row.get('board_id', 'B1')}_{row['session_id']}_{source.stem}.png"
        target = output_dir / split / row["label"].lower() / name
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        records.append(
            {
                "split": split,
                "label": row["label"],
                "label_index": label_index(row["label"]),
                "session_id": row["session_id"],
                "board_id": row.get("board_id", "B1"),
                "image_path": relative_to_root(target),
                "source_roi_path": row["roi_path"],
                "val_leak": "1" if val_leak else "0",
            }
        )
    return records


def main() -> int:
    args = parse_args()
    if not 0 < args.val_ratio < 1 or not 0 < args.test_ratio < 1:
        print("ERROR: ratios must be in (0, 1)", file=sys.stderr)
        return 1
    rows = [row for row in read_metadata(args.metadata) if row.get("roi_path")]
    if not rows:
        print(f"ERROR: no preprocessed rows in {args.metadata}; run preprocess.py first", file=sys.stderr)
        return 1
    groups: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if row["label"] not in LABELS:
            print(f"ERROR: invalid label: {row['label']!r}", file=sys.stderr)
            return 1
        groups[session_key(row)].append(row)
    rng = random.Random(args.seed)
    keys = list(groups.keys())
    rng.shuffle(keys)
    if len(keys) < 2:
        print("ERROR: need at least 2 independent capture sessions", file=sys.stderr)
        return 1
    test_count = max(1, int(round(len(keys) * args.test_ratio)))
    test_count = min(test_count, len(keys) - 1)
    test_keys = pick_sessions(groups, test_count, rng)
    remaining_keys = [key for key in keys if key not in test_keys]
    test_rows = [row for key in test_keys for row in groups[key]]
    train_rows = [row for key in remaining_keys for row in groups[key]]
    val_leak = False
    if len(remaining_keys) >= 2:
        val_count = max(1, int(round(len(remaining_keys) * args.val_ratio)))
        val_count = min(val_count, len(remaining_keys) - 1)
        val_groups = {key: groups[key] for key in remaining_keys}
        val_keys = pick_sessions(val_groups, val_count, rng)
        val_rows = [row for key in val_keys for row in groups[key]]
        train_rows = [row for key in remaining_keys if key not in val_keys for row in groups[key]]
    else:
        if not args.allow_frame_val:
            print(
                "ERROR: only 2 sessions available; val cannot be session-disjoint. "
                "Capture a third session or pass --allow-frame-val (val frames leak from train session).",
                file=sys.stderr,
            )
            return 1
        train_rows, val_rows = frame_level_val(train_rows, args.val_ratio, rng)
        val_leak = True
        print("WARNING: validation split is frame-level and shares a session with train", file=sys.stderr)
    summary: dict[str, object] = {
        "seed": args.seed,
        "val_ratio": args.val_ratio,
        "test_ratio": args.test_ratio,
        "val_leak": val_leak,
        "test_sessions": [f"{board}/{session}" for board, session in test_keys],
        "val_sessions": sorted({f"{row.get('board_id', 'B1')}/{row['session_id']}" for row in val_rows}),
        "train_sessions": sorted({f"{row.get('board_id', 'B1')}/{row['session_id']}" for row in train_rows}),
        "counts": {},
    }
    if args.clean and not args.dry_run:
        for split in ("train", "val", "test"):
            shutil.rmtree(args.output_dir / split, ignore_errors=True)
    all_records: list[dict[str, str]] = []
    for split, split_rows, leak in (
        ("train", train_rows, False),
        ("val", val_rows, val_leak),
        ("test", test_rows, False),
    ):
        counts = Counter(row["label"] for row in split_rows)
        summary["counts"][split] = dict(counts)
        if not split_rows:
            print(f"ERROR: empty {split} split", file=sys.stderr)
            return 1
        for label in LABELS:
            if label not in counts and split != "test":
                print(f"ERROR: {split} split is missing {label}", file=sys.stderr)
                return 1
            if label not in counts:
                print(f"WARNING: test split is missing {label}", file=sys.stderr)
        records = copy_rows(split_rows, split, args.output_dir, leak, args.dry_run)
        all_records.extend(records)
        if not args.dry_run:
            write_csv(args.splits_dir / f"{split}.csv", records, SPLIT_FIELDS)
    if not args.dry_run:
        write_csv(args.splits_dir / "all.csv", all_records, SPLIT_FIELDS)
        (args.splits_dir / "summary.json").parent.mkdir(parents=True, exist_ok=True)
        (args.splits_dir / "summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
