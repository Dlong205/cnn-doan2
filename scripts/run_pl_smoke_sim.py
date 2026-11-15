#!/usr/bin/env python3
"""Build and simulate the standalone PL CNN smoke design."""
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
    "fpga/vivado/pl_smoke/pl_smoke_top.sv",
]


def main() -> int:
    fixture = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "generate_pl_smoke_fixture.py")], cwd=ROOT
    )
    if fixture.returncode:
        return fixture.returncode
    sim_dir = ROOT / "build" / "pl_smoke_sim" / "obj_dir"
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
        f'-DSMOKE_DIR="{FIXTURE}"',
        "--top-module",
        "pl_smoke_top",
        "--Mdir",
        str(sim_dir),
        *[str(ROOT / path) for path in SOURCES],
        str(FIXTURE / "model_int8_params.sv"),
        str(ROOT / "tb" / "tb_pl_smoke.cpp"),
        "-o",
        "tb_pl_smoke",
    ]
    build = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    if build.returncode:
        print(build.stdout[-3000:])
        print(build.stderr[-3000:], file=sys.stderr)
        return build.returncode
    binary = sim_dir / "tb_pl_smoke"
    return subprocess.run([str(binary)], cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
