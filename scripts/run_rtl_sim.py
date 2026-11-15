#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from pcb_common import REPO_ROOT

RTL_SOURCES = [
    "rtl/cnn_math_pkg.sv",
    "rtl/input_ram.sv",
    "rtl/feat_ram.sv",
    "rtl/mac_unit.sv",
    "rtl/weight_rom.sv",
    "rtl/conv_engine.sv",
    "rtl/pool_engine.sv",
    "rtl/gap_fc.sv",
    "rtl/cnn_top.sv",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build and run the Verilator CNN regression")
    parser.add_argument("--model-dir", type=Path, default=Path("models"))
    parser.add_argument("--vectors", type=Path, default=Path("tb/vectors"))
    parser.add_argument("--out-dir", type=Path, default=Path("results/rtl_sim"))
    parser.add_argument("--build-dir", type=Path, default=Path("build/rtl_sim"))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--verilator", default="verilator")
    return parser.parse_args()


def resolve(path: Path) -> Path:
    return path if path.is_absolute() else (REPO_ROOT / path).resolve()


def main() -> int:
    args = parse_args()
    verilator = shutil.which(args.verilator)
    if verilator is None:
        print(f"ERROR: verilator not found: {args.verilator}", file=sys.stderr)
        return 1
    model_dir = resolve(args.model_dir)
    vectors = resolve(args.vectors)
    out_dir = resolve(args.out_dir)
    build_dir = resolve(args.build_dir)
    params = model_dir / "model_int8_params.sv"
    if not params.exists():
        print(f"ERROR: missing {params}; run quantize_export.py first", file=sys.stderr)
        return 1
    for filename in ("conv1_w.mem", "conv1_b.mem", "conv2_w.mem", "conv2_b.mem", "fc_w.mem", "fc_b.mem"):
        if not (model_dir / filename).exists():
            print(f"ERROR: missing {model_dir / filename}", file=sys.stderr)
            return 1
    if not any(vectors.glob("roi_*.hex")):
        print(f"ERROR: no roi_*.hex in {vectors}", file=sys.stderr)
        return 1
    build_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    sources = [resolve(Path(path)) for path in RTL_SOURCES]
    command = [
        verilator,
        "--cc",
        "--exe",
        "--build",
        "--build-jobs",
        str(args.jobs),
        "-O2",
        "-Wno-fatal",
        "-Wno-WIDTHEXPAND",
        "-Wno-WIDTHTRUNC",
        "-Wno-UNUSEDSIGNAL",
        "-Wno-IMPORTSTAR",
        "-Wno-DECLFILENAME",
        f"-I{model_dir}",
        f'-DWEIGHT_DIR="{model_dir}"',
        "--top-module",
        "cnn_top",
        "--Mdir",
        str(build_dir / "obj_dir"),
        *[str(path) for path in sources],
        str(params),
        str(resolve(Path("tb/tb_cnn.cpp"))),
        "-o",
        "tb_cnn",
    ]
    print("building:", " ".join(command[:6]), "...")
    build = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)
    if build.returncode != 0:
        print(build.stdout[-4000:])
        print(build.stderr[-4000:], file=sys.stderr)
        print("ERROR: Verilator build failed", file=sys.stderr)
        return 1
    binary = build_dir / "obj_dir" / "tb_cnn"
    if not binary.exists():
        print(f"ERROR: build did not produce {binary}", file=sys.stderr)
        return 1
    run = subprocess.run([str(binary), str(vectors), str(out_dir)], capture_output=True, text=True)
    print(run.stdout)
    if run.returncode != 0:
        print(run.stderr, file=sys.stderr)
        print("ERROR: RTL simulation failed", file=sys.stderr)
        return 1
    print(f"RTL output: {out_dir / 'rtl_output.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
