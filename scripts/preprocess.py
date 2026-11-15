#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from pcb_common import (
    CONFIG_PATH,
    METADATA_PATH,
    REPO_ROOT,
    ROI32_DIR,
    load_config,
    preprocess_path,
    read_metadata,
    relative_to_root,
    resolve_from_root,
    write_metadata,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Crop fixed ROI, convert to grayscale and resize to 32x32")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--metadata", type=Path, default=METADATA_PATH)
    parser.add_argument("--output-dir", type=Path, default=ROI32_DIR)
    parser.add_argument("--montage", type=Path, default=REPO_ROOT / "results" / "roi_montage.png")
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--skip-missing", action="store_true")
    return parser.parse_args()


def build_montage(rows: list[dict[str, str]], output: Path) -> None:
    if not rows:
        return
    tiles = []
    for row in rows[:64]:
        image = cv2.imread(str(resolve_from_root(row["roi_path"])), cv2.IMREAD_GRAYSCALE)
        if image is None:
            continue
        tile = cv2.resize(image, (128, 128), interpolation=cv2.INTER_NEAREST)
        cv2.putText(
            tile,
            f"{row['label'][0]} {row['session_id'][-6:]}",
            (3, 14),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (255,),
            1,
            cv2.LINE_AA,
        )
        tiles.append(tile)
    if not tiles:
        return
    columns = min(8, len(tiles))
    while len(tiles) % columns:
        tiles.append(np.zeros_like(tiles[0]))
    grid = np.vstack([np.hstack(tiles[i : i + columns]) for i in range(0, len(tiles), columns)])
    output.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output), grid)
    print(f"montage: {output}")


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    rows = read_metadata(args.metadata)
    if not rows:
        print(f"ERROR: no metadata rows in {args.metadata}", file=sys.stderr)
        return 1
    processed = 0
    skipped = 0
    labels: Counter[str] = Counter()
    for row in rows:
        raw_path = resolve_from_root(row.get("raw_path", ""))
        if not raw_path.exists():
            if args.skip_missing:
                print(f"skip missing raw frame: {raw_path}")
                skipped += 1
                continue
            print(f"ERROR: raw frame not found: {raw_path}", file=sys.stderr)
            return 1
        label = row.get("label", "").upper()
        if label not in {"PRESENT", "MISSING"}:
            print(f"ERROR: invalid label in metadata: {row.get('label')!r}", file=sys.stderr)
            return 1
        session_id = row.get("session_id") or "unknown"
        roi_id = row.get("roi_id", "")
        rois = config.get("rois")
        if rois is not None:
            if roi_id not in rois:
                print(f"ERROR: ROI {roi_id!r} from metadata is missing in {args.config}", file=sys.stderr)
                return 1
            row_config = {**config, "roi": rois[roi_id]}
            filename = f"{raw_path.stem}_{roi_id}.png"
        else:
            row_config = config
            filename = f"{raw_path.stem}.png"
        target = args.output_dir / label.lower() / session_id / filename
        if not args.skip_existing or not target.exists():
            roi = preprocess_path(raw_path, row_config)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not cv2.imwrite(str(target), roi):
                print(f"ERROR: failed to write {target}", file=sys.stderr)
                return 1
        row["roi_path"] = relative_to_root(target)
        labels[label] += 1
        processed += 1
    write_metadata(rows, args.metadata)
    print(f"processed={processed} skipped={skipped} PRESENT={labels['PRESENT']} MISSING={labels['MISSING']}")
    build_montage([row for row in rows if row.get("roi_path")], args.montage)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
