#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from pcb_common import (
    CONFIG_PATH,
    LABELS,
    METADATA_FIELDS,
    RAW_DIR,
    append_csv_row,
    get_roi_pixels,
    load_config,
    relative_to_root,
    save_config,
    utc_now,
)

WINDOW = "PCB capture"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Capture raw PCB frames with a fixed ROI")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--camera", type=int, default=None)
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--board-id", default=None)
    parser.add_argument("--session-id", default=None)
    parser.add_argument("--note", default="")
    parser.add_argument("--output-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--burst", type=int, default=1, help="frames saved per key press")
    parser.add_argument("--burst-delay", type=float, default=0.15)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--exposure", type=float, default=None)
    parser.add_argument("--focus", type=float, default=None)
    parser.add_argument("--autofocus", choices=("on", "off"), default=None)
    parser.add_argument("--select-roi", action="store_true")
    parser.add_argument("--check", action="store_true", help="report camera settings and exit")
    return parser.parse_args()


def open_camera(config: dict, args: argparse.Namespace) -> tuple[cv2.VideoCapture, dict]:
    camera_cfg = config.get("camera", {})
    index = args.camera if args.camera is not None else int(camera_cfg.get("index", 0))
    width = args.width if args.width is not None else int(camera_cfg.get("width", 1280))
    height = args.height if args.height is not None else int(camera_cfg.get("height", 720))
    capture = cv2.VideoCapture(index)
    if not capture.isOpened():
        raise RuntimeError(f"cannot open camera index {index}")
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    exposure = args.exposure if args.exposure is not None else camera_cfg.get("exposure")
    focus = args.focus if args.focus is not None else camera_cfg.get("focus")
    autofocus = args.autofocus if args.autofocus is not None else camera_cfg.get("autofocus")
    if autofocus is not None:
        value = 1 if str(autofocus).lower() in {"on", "1", "true"} else 0
        capture.set(cv2.CAP_PROP_AUTOFOCUS, value)
    if focus is not None:
        capture.set(cv2.CAP_PROP_FOCUS, float(focus))
    if exposure is not None:
        capture.set(cv2.CAP_PROP_EXPOSURE, float(exposure))
    actual = {
        "index": index,
        "requested_width": width,
        "requested_height": height,
        "width": int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
        "height": int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        "fps": float(capture.get(cv2.CAP_PROP_FPS)),
        "exposure": float(capture.get(cv2.CAP_PROP_EXPOSURE)),
        "focus": float(capture.get(cv2.CAP_PROP_FOCUS)),
        "autofocus": float(capture.get(cv2.CAP_PROP_AUTOFOCUS)),
    }
    return capture, actual


def select_roi(config: dict, frame: np.ndarray, config_path: Path) -> dict:
    height, width = frame.shape[:2]
    x, y, w, h = get_roi_pixels(config, width, height)
    box = cv2.selectROI(WINDOW, frame, showCrosshair=True, fromCenter=False)
    cv2.destroyWindow(WINDOW)
    if box[2] <= 0 or box[3] <= 0:
        x, y, w, h = get_roi_pixels(config, width, height)
        print("ROI selection cancelled; keeping the current ROI")
        return config
    x, y, w, h = (int(value) for value in box)
    config["roi"] = {
        "mode": "normalized",
        "x": x / width,
        "y": y / height,
        "w": w / width,
        "h": h / height,
    }
    save_config(config, config_path)
    print(f"ROI saved to {config_path}: x={x} y={y} w={w} h={h} ({width}x{height})")
    return config


def draw_overlay(frame: np.ndarray, config: dict, label_counts: dict[str, int], session_id: str) -> np.ndarray:
    out = frame.copy()
    height, width = out.shape[:2]
    x, y, w, h = get_roi_pixels(config, width, height)
    cv2.rectangle(out, (x, y), (x + w, y + h), (0, 255, 0), 2)
    lines = [
        f"session={session_id}",
        f"PRESENT={label_counts['PRESENT']} MISSING={label_counts['MISSING']}",
        "p=present  m=missing  q=quit",
    ]
    for index, text in enumerate(lines):
        cv2.putText(out, text, (10, 25 + index * 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(out, text, (10, 25 + index * 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
    return out


def save_frame(
    frame: np.ndarray,
    label: str,
    session_id: str,
    config: dict,
    args: argparse.Namespace,
    camera_info: dict,
    counter: int,
) -> Path:
    label = label.upper()
    if label not in LABELS:
        raise ValueError(f"invalid label: {label}")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    board_id = args.board_id or config.get("board", {}).get("board_id", "B1")
    roi_id = config.get("board", {}).get("roi_id", "R1")
    target_dir = args.output_dir / label.lower() / session_id
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{board_id}_{session_id}_{label}_{timestamp}_{counter:04d}.png"
    if not cv2.imwrite(str(path), frame):
        raise RuntimeError(f"failed to write {path}")
    height, width = frame.shape[:2]
    row = {
        "timestamp_utc": utc_now(),
        "board_id": board_id,
        "session_id": session_id,
        "label": label,
        "roi_id": roi_id,
        "raw_path": relative_to_root(path),
        "width": width,
        "height": height,
        "camera_index": camera_info["index"],
        "camera_setting": json.dumps(camera_info, sort_keys=True),
        "note": args.note,
        "roi_path": "",
    }
    append_csv_row(args.output_dir.parent / "metadata.csv", row, METADATA_FIELDS)
    return path


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    session_id = args.session_id or f"S{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    board_id = args.board_id or config.get("board", {}).get("board_id", "B1")
    args.board_id = board_id
    try:
        capture, camera_info = open_camera(config, args)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print("camera:", json.dumps(camera_info, sort_keys=True))
    try:
        for _ in range(max(0, args.warmup)):
            capture.read()
        ok, frame = capture.read()
        if not ok or frame is None:
            print("ERROR: camera returned no frame", file=sys.stderr)
            return 1
        if args.check:
            print(f"frame shape: {frame.shape}")
            return 0
        if args.select_roi:
            config = select_roi(config, frame, args.config)
        label_counts = {label: 0 for label in LABELS}
        counter = 0
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        while True:
            ok, frame = capture.read()
            if not ok or frame is None:
                print("ERROR: camera frame read failed", file=sys.stderr)
                return 1
            cv2.imshow(WINDOW, draw_overlay(frame, config, label_counts, session_id))
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key not in (ord("p"), ord("m")):
                continue
            label = "PRESENT" if key == ord("p") else "MISSING"
            for burst_index in range(max(1, args.burst)):
                if burst_index:
                    time.sleep(max(0.0, args.burst_delay))
                    ok, frame = capture.read()
                    if not ok or frame is None:
                        print("ERROR: camera frame read failed during burst", file=sys.stderr)
                        return 1
                counter += 1
                path = save_frame(frame, label, session_id, config, args, camera_info, counter)
                label_counts[label] += 1
                print(f"saved {label}: {path}")
    finally:
        capture.release()
        cv2.destroyAllWindows()
    print(f"session {session_id} finished: PRESENT={label_counts['PRESENT']} MISSING={label_counts['MISSING']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
