#!/usr/bin/env python3
from __future__ import annotations

import argparse
import time
from pathlib import Path

import cv2
import numpy as np

from fpga_link import ProtocolError, open_serial, send_frame
from golden_int8 import IntegerCNN
from pcb_common import (
    CONFIG_PATH,
    RESULTS_DIR,
    append_csv_row,
    get_roi_pixels,
    load_config,
    preprocess_frame,
    relative_to_root,
    utc_now,
)

WINDOW = "PCB inspector"
RESULT_FIELDS = [
    "timestamp_utc",
    "mode",
    "label",
    "status",
    "frame_id",
    "latency_ms",
    "preprocess_ms",
    "roi_path",
    "port",
    "score_present",
    "score_missing",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="OpenCV dashboard for PRESENT/MISSING inspection")
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--mode", choices=("fpga", "golden"), default="fpga")
    parser.add_argument("--model", type=Path, default=Path("models/model_int8_config.json"))
    parser.add_argument("--camera", type=int, default=None)
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--port", default=None)
    parser.add_argument("--baud", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=None)
    parser.add_argument("--retries", type=int, default=None)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    return parser.parse_args()


def open_camera(config: dict, args: argparse.Namespace) -> cv2.VideoCapture:
    camera = config.get("camera", {})
    index = args.camera if args.camera is not None else int(camera.get("index", 0))
    width = args.width if args.width is not None else int(camera.get("width", 1280))
    height = args.height if args.height is not None else int(camera.get("height", 720))
    capture = cv2.VideoCapture(index)
    if not capture.isOpened():
        raise RuntimeError(f"cannot open camera index {index}")
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    if camera.get("autofocus") is not None:
        capture.set(cv2.CAP_PROP_AUTOFOCUS, 1 if str(camera["autofocus"]).lower() in {"on", "1", "true"} else 0)
    if camera.get("focus") is not None:
        capture.set(cv2.CAP_PROP_FOCUS, float(camera["focus"]))
    if camera.get("exposure") is not None:
        capture.set(cv2.CAP_PROP_EXPOSURE, float(camera["exposure"]))
    for _ in range(10):
        capture.read()
    return capture


def draw_button(frame: np.ndarray, state: dict) -> None:
    height, width = frame.shape[:2]
    left, top = 10, height - 56
    right, bottom = 190, height - 10
    state["button"] = (left, top, right, bottom)
    color = (40, 160, 40) if state.get("hover") else (40, 120, 40)
    cv2.rectangle(frame, (left, top), (right, bottom), color, -1)
    cv2.rectangle(frame, (left, top), (right, bottom), (220, 220, 220), 1)
    cv2.putText(frame, "CHECK (c)", (left + 22, top + 31), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA)


def draw_overlay(
    frame: np.ndarray,
    config: dict,
    state: dict,
    roi: np.ndarray | None,
    fps: float,
) -> np.ndarray:
    out = frame.copy()
    height, width = out.shape[:2]
    x, y, w, h = get_roi_pixels(config, width, height)
    cv2.rectangle(out, (x, y), (x + w, y + h), (0, 220, 0), 2)
    mode_text = "FPGA UART" if state["mode"] == "fpga" else "GOLDEN INT8 (PC) - not FPGA"
    cv2.putText(out, mode_text, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(out, mode_text, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(out, f"fps={fps:4.1f}  roi={x},{y},{w},{h}", (10, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(out, f"fps={fps:4.1f}  roi={x},{y},{w},{h}", (10, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    if roi is not None:
        preview = cv2.resize(roi, (128, 128), interpolation=cv2.INTER_NEAREST)
        preview = cv2.cvtColor(preview, cv2.COLOR_GRAY2BGR)
        out[10:138, max(0, width - 138) : width - 10] = preview
        cv2.rectangle(out, (width - 138, 10), (width - 10, 138), (180, 180, 180), 1)
    result = state.get("result")
    if result is not None:
        color = (40, 180, 40) if result["label"] == "PRESENT" else (40, 40, 200)
        cv2.rectangle(out, (10, 64), (360, 148), (0, 0, 0), -1)
        cv2.putText(out, result["label"], (22, 104), cv2.FONT_HERSHEY_SIMPLEX, 1.2, color, 3, cv2.LINE_AA)
        detail = f"{result['latency_ms']:.1f} ms  {result['status']}"
        cv2.putText(out, detail, (22, 134), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (230, 230, 230), 1, cv2.LINE_AA)
    draw_button(out, state)
    return out


def mouse_callback(event, x, y, flags, state) -> None:
    button = state.get("button")
    if button is not None:
        left, top, right, bottom = button
        state["hover"] = left <= x <= right and top <= y <= bottom
    if event == cv2.EVENT_LBUTTONDOWN and state.get("hover"):
        state["check"] = True


def main() -> int:
    args = parse_args()
    config = load_config(args.config)
    serial_cfg = config.get("serial", {})
    port = args.port or serial_cfg.get("port", "/dev/ttyUSB0")
    baud = args.baud or int(serial_cfg.get("baud", 115200))
    timeout = args.timeout if args.timeout is not None else float(serial_cfg.get("timeout_s", 2.0))
    retries = args.retries if args.retries is not None else int(serial_cfg.get("retries", 2))
    golden_model = IntegerCNN(args.model) if args.mode == "golden" else None
    handle = None
    if args.mode == "fpga":
        try:
            handle = open_serial(port, baud, timeout)
        except Exception as exc:
            print(f"ERROR: cannot open serial port {port}: {exc}")
            return 1
    try:
        capture = open_camera(config, args)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        if handle is not None:
            handle.close()
        return 1
    state: dict = {"mode": args.mode, "result": None, "check": False, "button": None, "hover": False}
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.setMouseCallback(WINDOW, mouse_callback, state)
    frame_id = 0
    roi = None
    last_time = time.perf_counter()
    fps = 0.0
    results_path = args.results_dir / "results.csv"
    roi_path = args.results_dir / "last_roi.png"
    try:
        while True:
            ok, frame = capture.read()
            if not ok or frame is None:
                print("ERROR: camera frame read failed")
                return 1
            now = time.perf_counter()
            delta = now - last_time
            last_time = now
            if delta > 0:
                fps = 0.9 * fps + 0.1 * (1.0 / delta)
            cv2.imshow(WINDOW, draw_overlay(frame, config, state, roi, fps))
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            requested = state.pop("check", False) or key in (ord("c"), 32)
            if not requested:
                continue
            start = time.perf_counter()
            if handle is not None:
                ok, frame = capture.read()
                if not ok or frame is None:
                    print("ERROR: camera frame read failed")
                    return 1
            roi = preprocess_frame(frame, config)
            preprocess_ms = (time.perf_counter() - start) * 1000.0
            args.results_dir.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(roi_path), roi)
            status = "OK"
            label = None
            scores = (None, None)
            try:
                if args.mode == "fpga":
                    result = send_frame(handle, frame_id, roi, timeout=timeout, retries=retries)
                    label = result.label
                    status = result.status_text
                    if result.status != 0:
                        label = None
                else:
                    assert golden_model is not None
                    prediction = golden_model.predict(roi)
                    label = prediction["label"]
                    scores = (prediction["score_present"], prediction["score_missing"])
            except ProtocolError as exc:
                status = f"PROTOCOL_ERROR: {exc}"
            latency_ms = (time.perf_counter() - start) * 1000.0
            state["result"] = {
                "label": label or "ERROR",
                "latency_ms": latency_ms,
                "status": status,
            }
            append_csv_row(
                results_path,
                {
                    "timestamp_utc": utc_now(),
                    "mode": args.mode,
                    "label": label or "",
                    "status": status,
                    "frame_id": frame_id,
                    "latency_ms": f"{latency_ms:.3f}",
                    "preprocess_ms": f"{preprocess_ms:.3f}",
                    "roi_path": relative_to_root(roi_path),
                    "port": port if args.mode == "fpga" else "",
                    "score_present": "" if scores[0] is None else scores[0],
                    "score_missing": "" if scores[1] is None else scores[1],
                },
                RESULT_FIELDS,
            )
            print(f"frame_id={frame_id} label={label} status={status} latency_ms={latency_ms:.1f}")
            frame_id = (frame_id + 1) & 0xFF
    finally:
        capture.release()
        cv2.destroyAllWindows()
        if handle is not None:
            handle.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
