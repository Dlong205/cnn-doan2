#!/usr/bin/env python3
from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2

from fpga_link import ProtocolError, open_serial, send_frame
from pcb_common import (
    CONFIG_PATH,
    ROI_SIZE,
    load_config,
    preprocess_frame,
    read_csv,
    resolve_from_root,
    to_grayscale,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Send one or more 32x32 ROIs to the FPGA over UART")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--port", default=None)
    parser.add_argument("--baud", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=None)
    parser.add_argument("--retries", type=int, default=None)
    parser.add_argument("--image", type=Path, nargs="*", default=None, help="ROI PNG or full frame")
    parser.add_argument("--split", default=None, help="send frames from data/splits/<split>.csv")
    parser.add_argument("--splits-dir", type=Path, default=Path("data/splits"))
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--start-frame-id", type=int, default=0)
    return parser.parse_args()


def load_roi(path: Path, config: dict):
    image = cv2.imread(str(resolve_from_root(path)), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise FileNotFoundError(path)
    if image.shape[:2] == (ROI_SIZE, ROI_SIZE):
        return to_grayscale(image)
    return preprocess_frame(image, config)


def collect_images(args: argparse.Namespace, config: dict) -> list[tuple[str, object]]:
    images: list[tuple[str, object]] = []
    if args.image:
        for path in args.image:
            images.append((str(path), load_roi(path, config)))
        return images
    if args.split:
        rows = read_csv(args.splits_dir / f"{args.split}.csv")
        if not rows:
            raise SystemExit(f"ERROR: empty split file for {args.split}")
        for row in rows[: max(1, args.count)]:
            images.append((row["image_path"], load_roi(Path(row["image_path"]), config)))
        return images
    raise SystemExit("ERROR: pass --image or --split")


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    serial_cfg = config.get("serial", {})
    port = args.port or serial_cfg.get("port", "/dev/ttyUSB0")
    baud = args.baud or int(serial_cfg.get("baud", 115200))
    timeout = args.timeout if args.timeout is not None else float(serial_cfg.get("timeout_s", 2.0))
    retries = args.retries if args.retries is not None else int(serial_cfg.get("retries", 2))
    images = collect_images(args, config)
    handle = open_serial(port, baud, timeout)
    try:
        for index, (name, roi) in enumerate(images):
            frame_id = (args.start_frame_id + index) & 0xFF
            start = time.perf_counter()
            try:
                result = send_frame(handle, frame_id, roi, timeout=timeout, retries=retries)
            except ProtocolError as exc:
                print(f"FAIL {name}: {exc}")
                return 1
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            print(
                f"{name}: frame_id={frame_id} label={result.label} status={result.status_text} "
                f"attempts={result.attempts} elapsed_ms={elapsed_ms:.1f}"
            )
            if result.status != 0:
                return 1
        return 0
    finally:
        handle.close()


if __name__ == "__main__":
    raise SystemExit(main())
