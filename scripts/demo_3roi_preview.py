#!/usr/bin/env python3
"""Show live R1/R3/R5 recognition from the USB camera using the INT8 reference on PC."""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2

from capture import open_camera
from demo_3roi_fpga import SITES, draw
from golden_int8 import IntegerCNN
from pcb_common import load_config, preprocess_frame

WINDOW = "PC preview - R1 R3 R5 (Q=quit)"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/roi.local.json"))
    parser.add_argument("--model", type=Path, default=Path("models/preview_20261104_R1_R3_R5_int8/model_int8_config.json"))
    parser.add_argument("--camera", type=int)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--exposure", type=float)
    parser.add_argument("--focus", type=float)
    parser.add_argument("--autofocus", choices=("on", "off"))
    parser.add_argument("--every", type=int, default=10, help="infer every N captured frames")
    args = parser.parse_args()
    config = load_config(args.config)
    rois = config.get("rois", {})
    if any(site not in rois for site in SITES):
        raise SystemExit("ERROR: R1/R3/R5 missing from config")
    model = IntegerCNN(args.model)
    camera, _ = open_camera(config, args)
    results = None
    count = 0
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    try:
        while True:
            ok, frame = camera.read()
            if not ok or frame is None:
                raise RuntimeError("camera frame read failed")
            if count % max(1, args.every) == 0:
                results = {}
                for site in SITES:
                    roi = preprocess_frame(frame, {"roi": rois[site]})
                    prediction = model.predict(roi)
                    results[site] = {"label": prediction["label"]}
            count += 1
            cv2.imshow(WINDOW, draw(frame, rois, results))
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                break
    finally:
        camera.release()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
