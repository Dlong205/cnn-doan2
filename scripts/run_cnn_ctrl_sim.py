#!/usr/bin/env python3
"""Build and simulate cnn_ctrl (PS<->PL CNN bridge) with a mock BRAM."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "build" / "pl_smoke_fixture"
SOURCES = [
    "rtl/cnn_math_pkg.sv",
    "rtl/input_ram.sv",
    "rtl/feat_ram.sv",
    "rtl/mac_unit.sv",
    "rtl/weight_rom.sv",
    "rtl/conv_engine.sv",
    "rtl/pool_engine.sv",
    "rtl/gap_fc.sv",
    "rtl/cnn_top.sv",
    "rtl/cnn_ctrl.sv",
]


def main() -> int:
    fixture = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "generate_pl_smoke_fixture.py")], cwd=ROOT
    )
    if fixture.returncode:
        return fixture.returncode
    sim_dir = ROOT / "build" / "cnn_ctrl_sim" / "obj_dir"
    sim_dir.mkdir(parents=True, exist_ok=True)
    command = [
        "verilator",
        "--cc",
        "--exe",
        "--build",
        "--build-jobs",
        "2",
        "-O2",
        "-Wno-fatal",
        "-Wno-WIDTHEXPAND",
        "-Wno-WIDTHTRUNC",
        f"-I{FIXTURE}",
        f'-DWEIGHT_DIR="{FIXTURE}"',
        "--top-module",
        "cnn_ctrl",
        "--Mdir",
        str(sim_dir),
        *[str(ROOT / path) for path in SOURCES],
        str(FIXTURE / "model_int8_params.sv"),
        str(ROOT / "tb" / "tb_cnn_ctrl.cpp"),
        "-o",
        "tb_cnn_ctrl",
    ]
    build = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    if build.returncode:
        print(build.stdout[-3000:])
        print(build.stderr[-3000:], file=sys.stderr)
        return build.returncode
    binary = sim_dir / "tb_cnn_ctrl"
    run = subprocess.run([str(binary), str(FIXTURE)], cwd=ROOT, capture_output=True, text=True)
    print(run.stdout)
    if run.returncode:
        print(run.stderr, file=sys.stderr)
    return run.returncode


if __name__ == "__main__":
    raise SystemExit(main())
