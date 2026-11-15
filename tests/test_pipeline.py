from __future__ import annotations

import csv
import json
import shutil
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


def run(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([PYTHON, *args], cwd=cwd, capture_output=True, text=True)


def create_synthetic(base: Path) -> tuple[Path, Path]:
    rng = np.random.default_rng(17)
    config = {
        "schema_version": 1,
        "camera": {"index": 0, "width": 128, "height": 128},
        "board": {"board_id": "B1", "roi_id": "R1"},
        "roi": {"mode": "pixel", "x": 32, "y": 32, "w": 64, "h": 64},
        "split": {"seed": 7, "val_ratio": 0.2, "test_ratio": 0.2},
        "serial": {"port": "/dev/ttyUSB0", "baud": 115200, "timeout_s": 2.0, "retries": 2},
    }
    config_path = base / "config.json"
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    rows = []
    for session in range(6):
        for label in ("PRESENT", "MISSING"):
            for index in range(4):
                frame = rng.integers(25, 40, size=(128, 128, 3), dtype=np.uint8)
                if label == "PRESENT":
                    cv2.rectangle(frame, (45, 45), (83, 83), (190, 190, 190), -1)
                    cv2.circle(frame, (64, 64), 10, (90, 90, 90), -1)
                    cv2.line(frame, (48, 80), (80, 48), (230, 230, 230), 2)
                else:
                    cv2.rectangle(frame, (45, 45), (83, 83), (55, 55, 55), -1)
                    cv2.line(frame, (48, 80), (80, 48), (70, 70, 70), 1)
                frame = np.clip(
                    frame.astype(np.int16) + rng.integers(-5, 6, size=frame.shape), 0, 255
                ).astype(np.uint8)
                raw = base / "raw" / label.lower() / f"S{session}" / f"{label}_{session}_{index}.png"
                raw.parent.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(raw), frame)
                rows.append(
                    {
                        "timestamp_utc": "2026-10-25T00:00:00+00:00",
                        "board_id": "B1",
                        "session_id": f"S{session}",
                        "label": label,
                        "roi_id": "R1",
                        "raw_path": str(raw),
                        "width": 128,
                        "height": 128,
                        "camera_index": 0,
                        "camera_setting": "{}",
                        "note": "",
                        "roi_path": "",
                    }
                )
    metadata = base / "metadata.csv"
    with metadata.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return config_path, metadata


def test_full_week1_to_week2_pipeline(tmp_path: Path) -> None:
    config, metadata = create_synthetic(tmp_path)
    steps = [
        [
            str(ROOT / "scripts" / "preprocess.py"),
            "--config",
            str(config),
            "--metadata",
            str(metadata),
            "--output-dir",
            str(tmp_path / "roi32"),
            "--montage",
            str(tmp_path / "montage.png"),
        ],
        [
            str(ROOT / "scripts" / "create_splits.py"),
            "--metadata",
            str(metadata),
            "--output-dir",
            str(tmp_path / "roi"),
            "--splits-dir",
            str(tmp_path / "splits"),
            "--seed",
            "7",
            "--clean",
        ],
        [
            str(ROOT / "scripts" / "baseline_template.py"),
            "--splits-dir",
            str(tmp_path / "splits"),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        [
            str(ROOT / "scripts" / "train_cnn.py"),
            "--splits-dir",
            str(tmp_path / "splits"),
            "--out",
            str(tmp_path / "models" / "model_fp32.pt"),
            "--results-dir",
            str(tmp_path / "results"),
            "--epochs",
            "40",
            "--batch-size",
            "8",
            "--patience",
            "15",
            "--seed",
            "7",
        ],
        [
            str(ROOT / "scripts" / "quantize_export.py"),
            "--model",
            str(tmp_path / "models" / "model_fp32.pt"),
            "--splits-dir",
            str(tmp_path / "splits"),
            "--out-dir",
            str(tmp_path / "models"),
            "--results-dir",
            str(tmp_path / "results"),
            "--seed",
            "7",
        ],
        [
            str(ROOT / "scripts" / "golden_int8.py"),
            "--config",
            str(tmp_path / "models" / "model_int8_config.json"),
            "--split",
            "test",
            "--splits-dir",
            str(tmp_path / "splits"),
            "--results-dir",
            str(tmp_path / "results"),
        ],
        [
            str(ROOT / "scripts" / "export_test_vectors.py"),
            "--config",
            str(tmp_path / "models" / "model_int8_config.json"),
            "--split",
            "test",
            "--splits-dir",
            str(tmp_path / "splits"),
            "--out-dir",
            str(tmp_path / "vectors"),
            "--count",
            "8",
            "--save-intermediates",
        ],
    ]
    for step in steps:
        result = run(step, ROOT)
        assert result.returncode == 0, f"{step[0]}\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    summary = json.loads((tmp_path / "results" / "quantization_summary.json").read_text())
    assert summary["int8_golden_test"]["balanced_accuracy"] >= 0.875
    assert summary["fp32_int8_label_agreement"] >= 0.875
    assert (tmp_path / "models" / "conv1_w.mem").exists()
    assert (tmp_path / "models" / "conv1_w.mem").read_text().count("\n") == 36
    params_text = (tmp_path / "models" / "model_int8_params.sv").read_text()
    fc_bias_words = (tmp_path / "models" / "fc_b.mem").read_text().splitlines()
    assert f"FC_BIAS0 = 32'sh{fc_bias_words[0]}" in params_text
    assert f"FC_BIAS1 = 32'sh{fc_bias_words[1]}" in params_text
    expected = list(csv.DictReader((tmp_path / "vectors" / "expected.csv").open()))
    assert len(expected) == 8
    assert {row["golden_label"] for row in expected} == {"PRESENT", "MISSING"}
    rtl_fields = [
        "image_id",
        "label",
        "score_present",
        "score_missing",
        "conv1_sum",
        "pool1_sum",
        "conv2_sum",
        "pool2_sum",
        "gap_sum",
    ]
    rtl_path = tmp_path / "results" / "rtl_output.csv"
    with rtl_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rtl_fields)
        writer.writeheader()
        for row in expected:
            record = {"image_id": row["image_id"], "label": row["golden_label"]}
            for field in rtl_fields[2:]:
                record[field] = row[field]
            writer.writerow(record)
    compare = run(
        [
            str(ROOT / "scripts" / "compare_rtl.py"),
            "--expected",
            str(tmp_path / "vectors" / "expected.csv"),
            "--rtl",
            str(rtl_path),
            "--out",
            str(tmp_path / "results" / "rtl_regression.csv"),
            "--summary",
            str(tmp_path / "results" / "rtl_regression_summary.json"),
            "--strict",
        ],
        ROOT,
    )
    assert compare.returncode == 0, compare.stdout + compare.stderr
    regression = json.loads((tmp_path / "results" / "rtl_regression_summary.json").read_text())
    assert regression["bit_exact"] is True
    if shutil.which("verilator"):
        rtl = run(
            [
                str(ROOT / "scripts" / "run_rtl_sim.py"),
                "--model-dir",
                str(tmp_path / "models"),
                "--vectors",
                str(tmp_path / "vectors"),
                "--out-dir",
                str(tmp_path / "rtl_results"),
                "--build-dir",
                str(tmp_path / "rtl_build"),
                "--jobs",
                "2",
            ],
            ROOT,
        )
        assert rtl.returncode == 0, rtl.stdout + rtl.stderr
        hw_compare = run(
            [
                str(ROOT / "scripts" / "compare_rtl.py"),
                "--expected",
                str(tmp_path / "vectors" / "expected.csv"),
                "--rtl",
                str(tmp_path / "rtl_results" / "rtl_output.csv"),
                "--tensor-dir",
                str(tmp_path / "rtl_results"),
                "--out",
                str(tmp_path / "results" / "rtl_hw_regression.csv"),
                "--summary",
                str(tmp_path / "results" / "rtl_hw_regression_summary.json"),
                "--strict",
            ],
            ROOT,
        )
        assert hw_compare.returncode == 0, hw_compare.stdout + hw_compare.stderr
        hw_summary = json.loads((tmp_path / "results" / "rtl_hw_regression_summary.json").read_text())
        assert hw_summary["bit_exact"] is True
        assert hw_summary["tensor_fail"] == 0
        selected = {}
        for row in expected:
            selected.setdefault(row["golden_label"], row["image_id"])
        for image_id in selected.values():
            uart = run(
                [
                    str(ROOT / "scripts" / "run_uart_sim.py"),
                    "--model-dir",
                    str(tmp_path / "models"),
                    "--vectors",
                    str(tmp_path / "vectors"),
                    "--image-id",
                    image_id,
                    "--out-dir",
                    str(tmp_path / "uart_results"),
                    "--build-dir",
                    str(tmp_path / "uart_build"),
                    "--jobs",
                    "2",
                ],
                ROOT,
            )
            assert uart.returncode == 0, uart.stdout + uart.stderr
            uart_rows = list(
                csv.DictReader((tmp_path / "uart_results" / f"uart_test_{image_id}.csv").open())
            )
            assert len(uart_rows) == 4
            assert all(row["pass"] == "1" for row in uart_rows)
