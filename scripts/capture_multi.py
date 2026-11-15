#!/usr/bin/env python3
"""Capture one PCB frame with independent labels for several component ROIs."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import cv2

from capture import open_camera
from pcb_common import (
    METADATA_FIELDS,
    RAW_DIR,
    append_csv_row,
    get_roi_pixels,
    load_config,
    relative_to_root,
    save_config,
    utc_now,
)

WINDOW = "PCB multi ROI capture"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Capture several component sites per PCB frame")
    parser.add_argument("--config", type=Path, default=Path("config/roi.local.json"))
    parser.add_argument("--camera", type=int)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--exposure", type=float)
    parser.add_argument("--focus", type=float)
    parser.add_argument("--autofocus", choices=("on", "off"))
    parser.add_argument("--count", type=int, default=2, help="number of component sites on first setup")
    parser.add_argument("--select-rois", action="store_true", help="draw component boxes again")
    parser.add_argument("--board-id")
    parser.add_argument("--session-id")
    parser.add_argument("--note", default="")
    parser.add_argument("--output-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--warmup", type=int, default=10)
    return parser.parse_args()


def choose_rois(config: dict, frame, count: int, config_path: Path) -> dict:
    if not 1 <= count <= 9:
        raise ValueError("--count must be between 1 and 9")
    height, width = frame.shape[:2]
    rois = {}
    for index in range(1, count + 1):
        preview = frame.copy()
        for roi_id, roi in rois.items():
            x, y, w, h = get_roi_pixels({"roi": roi}, width, height)
            cv2.rectangle(preview, (x, y), (x + w, y + h), (0, 255, 0), 2)
            cv2.putText(preview, roi_id, (x, max(y - 5, 15)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
        title = f"Select component R{index}; ENTER to confirm"
        x, y, w, h = map(int, cv2.selectROI(title, preview, showCrosshair=True, fromCenter=False))
        cv2.destroyWindow(title)
        if w <= 0 or h <= 0:
            raise ValueError(f"selection for R{index} was cancelled")
        rois[f"R{index}"] = {"mode": "normalized", "x": x / width, "y": y / height, "w": w / width, "h": h / height}
    config["rois"] = rois
    config["roi"] = rois["R1"]  # retain compatibility with single-ROI tools
    save_config(config, config_path)
    print(f"saved {len(rois)} component boxes in {config_path}")
    return config


def draw_overlay(frame, rois: dict, states: dict, counts: dict, session_id: str):
    out = frame.copy()
    height, width = out.shape[:2]
    for roi_id, roi in rois.items():
        x, y, w, h = get_roi_pixels({"roi": roi}, width, height)
        missing = states[roi_id] == "MISSING"
        color = (0, 0, 255) if missing else (0, 255, 0)
        cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)
        name = f"{roi_id}: {'M' if missing else 'P'}"
        cv2.putText(out, name, (x, max(y - 5, 15)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3)
        cv2.putText(out, name, (x, max(y - 5, 15)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
    lines = [f"session={session_id} frames={counts['frames']}", "1-9=toggle site  SPACE/C=save  R=all present  Q=quit"]
    for index, line in enumerate(lines):
        y = 24 + index * 22
        cv2.putText(out, line, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 0, 0), 3)
        cv2.putText(out, line, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 1)
    return out


def save_frame(frame, rois: dict, states: dict, args: argparse.Namespace, camera_info: dict, session_id: str, counter: int, board_id: str) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    directory = args.output_dir / "multi" / session_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{board_id}_{session_id}_{timestamp}_{counter:04d}.png"
    if not cv2.imwrite(str(path), frame):
        raise RuntimeError(f"failed to write {path}")
    height, width = frame.shape[:2]
    for roi_id in rois:
        row = {
            "timestamp_utc": utc_now(), "board_id": board_id, "session_id": session_id,
            "label": states[roi_id], "roi_id": roi_id, "raw_path": relative_to_root(path),
            "width": width, "height": height, "camera_index": camera_info["index"],
            "camera_setting": json.dumps(camera_info, sort_keys=True), "note": args.note, "roi_path": "",
        }
        append_csv_row(args.output_dir.parent / "metadata.csv", row, METADATA_FIELDS)
    return path


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    session_id = args.session_id or f"S{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    board_id = args.board_id or config.get("board", {}).get("board_id", "B1")
    capture, camera_info = open_camera(config, args)
    print("camera:", json.dumps(camera_info, sort_keys=True))
    try:
        for _ in range(max(0, args.warmup)):
            capture.read()
        ok, frame = capture.read()
        if not ok or frame is None:
            raise RuntimeError("camera returned no frame")
        if args.select_rois or not config.get("rois"):
            config = choose_rois(config, frame, args.count, args.config)
        rois = config["rois"]
        if not rois or len(rois) > 9:
            raise ValueError("config.rois must contain 1-9 component boxes")
        states = {roi_id: "PRESENT" for roi_id in rois}
        counts = Counter(frames=0)
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        while True:
            ok, frame = capture.read()
            if not ok or frame is None:
                raise RuntimeError("camera frame read failed")
            cv2.imshow(WINDOW, draw_overlay(frame, rois, states, counts, session_id))
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord("r"):
                states = {roi_id: "PRESENT" for roi_id in rois}
            elif ord("1") <= key <= ord("9"):
                roi_id = f"R{chr(key)}"
                if roi_id in states:
                    states[roi_id] = "MISSING" if states[roi_id] == "PRESENT" else "PRESENT"
            elif key in (ord("c"), 32):
                counts["frames"] += 1
                path = save_frame(frame, rois, states, args, camera_info, session_id, counts["frames"], board_id)
                print(f"saved {path}: " + ", ".join(f"{rid}={states[rid]}" for rid in rois), flush=True)
        print(f"session {session_id}: {counts['frames']} frames, {len(rois)} sites per frame")
        return 0
    finally:
        capture.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
