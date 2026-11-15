#!/usr/bin/env python3
"""Send R1/R3/R5 from the USB camera to cnn_axi on the Zynq board."""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import serial

from capture import open_camera
from cnn_axi_board import ensure_login, read_until, transfer
from pcb_common import get_roi_pixels, load_config, preprocess_frame

SITES = ("R1", "R3", "R5")
WINDOW = "FPGA PCB recognition (SPACE=check, Q=quit)"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/roi.local.json"))
    parser.add_argument("--camera", type=int)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--exposure", type=float)
    parser.add_argument("--focus", type=float)
    parser.add_argument("--autofocus", choices=("on", "off"))
    parser.add_argument("--frame", type=Path, help="use an existing image instead of the camera")
    parser.add_argument("--once", action="store_true", help="capture and infer one frame, then exit")
    parser.add_argument("--port", default="/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0")
    parser.add_argument("--elf", type=Path, default=Path("sw/ps_app/cnn_infer.elf"))
    parser.add_argument("--out-dir", type=Path, default=Path("results/preview_20261104/live_fpga"))
    return parser.parse_args()


def draw(frame: np.ndarray, rois: dict, results: dict | None) -> np.ndarray:
    out = frame.copy()
    height, width = out.shape[:2]
    for site in SITES:
        x, y, w, h = get_roi_pixels({"roi": rois[site]}, width, height)
        result = results.get(site) if results else None
        color = (0, 0, 255) if result and result["label"] == "MISSING" else (0, 255, 0)
        caption = f"{site}: {result['label']}" if result else f"{site}: waiting"
        cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)
        cv2.putText(out, caption, (x, max(y - 8, 18)), cv2.FONT_HERSHEY_SIMPLEX, .48, (0, 0, 0), 3)
        cv2.putText(out, caption, (x, max(y - 8, 18)), cv2.FONT_HERSHEY_SIMPLEX, .48, color, 1)
    return out


def infer_frame(link: serial.Serial, frame: np.ndarray, rois: dict) -> dict:
    tensor = b"".join(preprocess_frame(frame, {"roi": rois[site]}).tobytes() for site in SITES)
    with tempfile.NamedTemporaryFile(prefix="pcb_3roi_", suffix=".raw", delete=False) as handle:
        path = Path(handle.name)
        handle.write(tensor)
    try:
        transfer(link, path, "/tmp/pcb_3roi.raw")
    finally:
        path.unlink(missing_ok=True)
    commands = []
    for index, site in enumerate(SITES):
        commands.append(
            f"printf '__ROI_{site}__\\n'; "
            f"dd if=/tmp/pcb_3roi.raw of=/tmp/pcb_{site}.raw bs=1024 skip={index} count=1 2>/dev/null; "
            f"/tmp/cnn_infer /tmp/pcb_{site}.raw"
        )
    link.reset_input_buffer()
    link.write(("; ".join(commands) + "; printf '__ALL_DONE__\\n'\n").encode())
    output = read_until(link, b"__ALL_DONE__", 40).decode(errors="replace")
    results = {}
    for site in SITES:
        match = re.search(
            rf"__ROI_{site}__.*?LABEL=(\d+) SCORE0=(-?\d+) SCORE1=(-?\d+)",
            output, re.DOTALL,
        )
        if not match:
            raise RuntimeError(f"missing FPGA result for {site}: {output[-1200:]!r}")
        label, score0, score1 = map(int, match.groups())
        if label not in (0, 1):
            raise RuntimeError(f"invalid FPGA label for {site}: {label}")
        results[site] = {"label": "MISSING" if label else "PRESENT", "score_present": score0, "score_missing": score1}
    return results


def save_result(frame: np.ndarray, rois: dict, results: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"fpga_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.jpg"
    if not cv2.imwrite(str(path), draw(frame, rois, results)):
        raise RuntimeError(f"cannot save {path}")
    return path


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    rois = config.get("rois", {})
    if any(site not in rois for site in SITES):
        raise ValueError(f"config must contain {', '.join(SITES)}")
    if not args.elf.is_file():
        raise FileNotFoundError(args.elf)
    capture = None
    if args.frame:
        frame = cv2.imread(str(args.frame))
        if frame is None:
            raise FileNotFoundError(args.frame)
    else:
        capture, _ = open_camera(config, args)
        for _ in range(10):
            capture.read()
    try:
        with serial.Serial(args.port, 115200, timeout=.2, write_timeout=10) as link:
            ensure_login(link)
            transfer(link, args.elf, "/tmp/cnn_infer")
            link.write(b"chmod +x /tmp/cnn_infer\n")
            read_until(link, b"#", 5)
            if args.frame or args.once:
                if capture:
                    ok, frame = capture.read()
                    if not ok or frame is None:
                        raise RuntimeError("camera returned no frame")
                results = infer_frame(link, frame, rois)
                path = save_result(frame, rois, results, args.out_dir)
                print(" ".join(f"{site}={results[site]['label']} ({results[site]['score_present']},{results[site]['score_missing']})" for site in SITES))
                print(f"saved {path}")
                return 0
            cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
            ok, frame = capture.read()
            if not ok or frame is None:
                raise RuntimeError("camera returned no frame")
            results = infer_frame(link, frame, rois)
            path = save_result(frame, rois, results, args.out_dir)
            print(" ".join(f"{site}={results[site]['label']}" for site in SITES) + f" saved={path}", flush=True)
            while True:
                ok, frame = capture.read()
                if not ok or frame is None:
                    raise RuntimeError("camera returned no frame")
                cv2.imshow(WINDOW, draw(frame, rois, results))
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):
                    break
                if key == 32:
                    results = infer_frame(link, frame, rois)
                    path = save_result(frame, rois, results, args.out_dir)
                    print(" ".join(f"{site}={results[site]['label']}" for site in SITES) + f" saved={path}", flush=True)
            return 0
    finally:
        if capture:
            capture.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError, FileNotFoundError, serial.SerialException) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
