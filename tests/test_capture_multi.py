from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def test_preprocess_uses_each_component_box(tmp_path: Path) -> None:
    raw = tmp_path / "frame.png"
    frame = np.zeros((64, 128, 3), dtype=np.uint8)
    frame[:, :64] = 40
    frame[:, 64:] = 210
    assert cv2.imwrite(str(raw), frame)
    config = {
        "camera": {"index": 0, "width": 128, "height": 64},
        "roi": {"mode": "pixel", "x": 0, "y": 0, "w": 64, "h": 64},
        "rois": {
            "R1": {"mode": "pixel", "x": 0, "y": 0, "w": 64, "h": 64},
            "R2": {"mode": "pixel", "x": 64, "y": 0, "w": 64, "h": 64},
        },
    }
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    rows = [
        {"raw_path": str(raw), "roi_id": "R1", "label": "PRESENT", "session_id": "S1"},
        {"raw_path": str(raw), "roi_id": "R2", "label": "MISSING", "session_id": "S1"},
    ]
    metadata = tmp_path / "metadata.csv"
    with metadata.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/preprocess.py"), "--config", str(config_path),
         "--metadata", str(metadata), "--output-dir", str(tmp_path / "roi32"),
         "--montage", str(tmp_path / "montage.png")],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    with metadata.open(newline="", encoding="utf-8") as handle:
        processed = list(csv.DictReader(handle))
    left = cv2.imread(processed[0]["roi_path"], cv2.IMREAD_GRAYSCALE)
    right = cv2.imread(processed[1]["roi_path"], cv2.IMREAD_GRAYSCALE)
    assert left is not None and right is not None
    assert left.shape == right.shape == (32, 32)
    assert np.all(left == 40)
    assert np.all(right == 210)
    assert processed[0]["roi_path"] != processed[1]["roi_path"]
