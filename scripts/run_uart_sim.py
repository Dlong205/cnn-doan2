#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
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
    "rtl/uart_rx.sv",
    "rtl/uart_tx.sv",
    "rtl/packet_parser.sv",
    "rtl/top.sv",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="End-to-end UART + CNN simulation with Verilator")
    parser.add_argument("--model-dir", type=Path, default=Path("models"))
    parser.add_argument("--vectors", type=Path, default=Path("tb/vectors"))
    parser.add_argument("--image-id", default="roi_000")
    parser.add_argument("--out-dir", type=Path, default=Path("results/uart_sim"))
    parser.add_argument("--build-dir", type=Path, default=Path("build/uart_sim"))
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--verilator", default="verilator")
    return parser.parse_args()


def resolve(path: Path) -> Path:
    return path if path.is_absolute() else (REPO_ROOT / path).resolve()


def expected_label(vectors: Path, image_id: str) -> int:
    with (vectors / "expected.csv").open("r", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["image_id"] == image_id:
                return int(row["golden_index"])
    raise SystemExit(f"ERROR: image_id not found in expected.csv: {image_id}")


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
    image_id = args.image_id
    hex_path = vectors / f"{image_id}.hex"
    if not hex_path.exists():
        print(f"ERROR: missing {hex_path}", file=sys.stderr)
        return 1
    params = model_dir / "model_int8_params.sv"
    if not params.exists():
        print(f"ERROR: missing {params}", file=sys.stderr)
        return 1
    label = expected_label(vectors, image_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    build_dir.mkdir(parents=True, exist_ok=True)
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
        "-Wno-UNUSEDPARAM",
        f"-I{model_dir}",
        f'-DWEIGHT_DIR="{model_dir}"',
        "-GCLKS_PER_BIT=8",
        "--top-module",
        "top",
        "--Mdir",
        str(build_dir / "obj_dir"),
        *[str(path) for path in sources],
        str(params),
        str(resolve(Path("tb/tb_uart.cpp"))),
        "-o",
        "tb_uart",
    ]
    print("building UART simulation ...")
    build = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True)
    if build.returncode != 0:
        print(build.stdout[-4000:])
        print(build.stderr[-4000:], file=sys.stderr)
        print("ERROR: Verilator build failed", file=sys.stderr)
        return 1
    binary = build_dir / "obj_dir" / "tb_uart"
    output_csv = out_dir / f"uart_test_{image_id}.csv"
    run = subprocess.run([str(binary), str(hex_path), str(label), str(output_csv)], capture_output=True, text=True)
    print(run.stdout)
    if run.returncode != 0:
        print(run.stderr, file=sys.stderr)
        print("ERROR: UART/CNN simulation failed", file=sys.stderr)
        return 1
    print(f"result: {output_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
