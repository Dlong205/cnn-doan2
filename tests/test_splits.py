from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
FIELDS = [
    "timestamp_utc",
    "board_id",
    "session_id",
    "label",
    "roi_id",
    "raw_path",
    "width",
    "height",
    "camera_index",
    "camera_setting",
    "note",
    "roi_path",
]


def make_dataset(base: Path, sessions: int, per_label: int = 3) -> Path:
    metadata = base / "metadata.csv"
    rows = []
    rng = np.random.default_rng(11)
    for session in range(sessions):
        for label in ("PRESENT", "MISSING"):
            for index in range(per_label):
                image = rng.integers(0, 256, size=(32, 32), dtype=np.uint8)
                path = base / "roi32" / label.lower() / f"S{session}" / f"{label}_{session}_{index}.png"
                path.parent.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(path), image)
                rows.append(
                    {
                        "timestamp_utc": "2026-10-25T00:00:00+00:00",
                        "board_id": "B1",
                        "session_id": f"S{session}",
                        "label": label,
                        "roi_id": "R1",
                        "raw_path": str(path),
                        "width": 32,
                        "height": 32,
                        "camera_index": 0,
                        "camera_setting": "{}",
                        "note": "",
                        "roi_path": str(path),
                    }
                )
    with metadata.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return metadata


def run_splits(metadata: Path, base: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            PYTHON,
            str(ROOT / "scripts" / "create_splits.py"),
            "--metadata",
            str(metadata),
            "--output-dir",
            str(base / "roi"),
            "--splits-dir",
            str(base / "splits"),
            "--seed",
            "5",
            "--clean",
            *extra,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )


def read_split(path: Path) -> list[dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_session_disjoint_split(tmp_path: Path) -> None:
    metadata = make_dataset(tmp_path, sessions=5)
    result = run_splits(metadata, tmp_path)
    assert result.returncode == 0, result.stderr
    summary = json.loads((tmp_path / "splits" / "summary.json").read_text())
    assert summary["val_leak"] is False
    split_sessions = {}
    for split in ("train", "val", "test"):
        rows = read_split(tmp_path / "splits" / f"{split}.csv")
        assert {row["label"] for row in rows} == {"PRESENT", "MISSING"}
        split_sessions[split] = {row["session_id"] for row in rows}
    assert not (split_sessions["train"] & split_sessions["val"])
    assert not (split_sessions["train"] & split_sessions["test"])
    assert not (split_sessions["val"] & split_sessions["test"])
    all_rows = read_split(tmp_path / "splits" / "all.csv")
    assert len(all_rows) == 30
    assert len({row["image_path"] for row in all_rows}) == 30
    for row in all_rows:
        assert (ROOT / row["image_path"]).exists() or Path(row["image_path"]).exists()


def test_two_sessions_require_explicit_frame_val(tmp_path: Path) -> None:
    metadata = make_dataset(tmp_path, sessions=2)
    strict = run_splits(metadata, tmp_path)
    assert strict.returncode != 0
    allowed = run_splits(metadata, tmp_path, "--allow-frame-val")
    assert allowed.returncode == 0, allowed.stderr
    summary = json.loads((tmp_path / "splits" / "summary.json").read_text())
    assert summary["val_leak"] is True
    assert "WARNING" in allowed.stderr
