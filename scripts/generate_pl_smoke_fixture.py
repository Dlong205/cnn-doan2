#!/usr/bin/env python3
"""Generate deterministic synthetic weights and ROIs for PL bring-up only."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from pcb_common import write_hex
from golden_int8 import IntegerCNN


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path("build/pl_smoke_fixture"))
    args = parser.parse_args()
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)

    conv1 = np.zeros((4, 1, 3, 3), dtype=np.int8)
    conv1[0, 0, 1, 1] = 1
    conv2 = np.zeros((8, 4, 3, 3), dtype=np.int8)
    conv2[0, 0, 1, 1] = 1
    fc = np.zeros((2, 8), dtype=np.int8)
    fc[0, 0] = 1
    write_hex(conv1.flat, out / "conv1_w.mem", 8)
    write_hex(np.zeros(4, dtype=np.int32), out / "conv1_b.mem", 32)
    write_hex(conv2.flat, out / "conv2_w.mem", 8)
    write_hex(np.zeros(8, dtype=np.int32), out / "conv2_b.mem", 32)
    write_hex(fc.flat, out / "fc_w.mem", 8)
    write_hex(np.array([-15, 0], dtype=np.int32), out / "fc_b.mem", 32)

    params = """package cnn_params_pkg;
  localparam logic signed [31:0] CONV1_M = 1;
  localparam int unsigned CONV1_S = 1;
  localparam logic signed [31:0] CONV2_M = 1;
  localparam int unsigned CONV2_S = 0;
  localparam logic signed [31:0] GAP_M = 1;
  localparam int unsigned GAP_S = 6;
  localparam logic signed [31:0] FC_BIAS0 = 32'shfffffff1;
  localparam logic signed [31:0] FC_BIAS1 = 32'sh00000000;
endpackage
"""
    (out / "model_int8_params.sv").write_text(params, encoding="ascii")
    config = {
        "format": "pcb-tinycnn-int8",
        "input": {"shape": [1, 32, 32]},
        "layers": [
            {
                "name": "conv1",
                "weight": {"file": "conv1_w.mem", "shape": [4, 1, 3, 3]},
                "bias": {"file": "conv1_b.mem", "shape": [4]},
                "requant": {"multiplier": 1, "shift": 1},
            },
            {
                "name": "conv2",
                "weight": {"file": "conv2_w.mem", "shape": [8, 4, 3, 3]},
                "bias": {"file": "conv2_b.mem", "shape": [8]},
                "requant": {"multiplier": 1, "shift": 0},
            },
            {"name": "gap", "requant": {"multiplier": 1, "shift": 6}},
            {
                "name": "fc",
                "weight": {"file": "fc_w.mem", "shape": [2, 8]},
                "bias": {"file": "fc_b.mem", "shape": [2]},
            },
        ],
    }
    (out / "model_int8_config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    model = IntegerCNN(out / "model_int8_config.json")
    expected = {}
    for name, level in (("present", 100), ("missing", 20)):
        roi = np.full((32, 32), level, dtype=np.uint8)
        write_hex(roi.flat, out / f"roi_{name}.hex", 8)
        result = model.predict(roi)
        expected[name] = {
            "label_index": result["label_index"],
            "score_present": result["score_present"],
            "score_missing": result["score_missing"],
        }
    if expected["present"]["label_index"] != 0 or expected["missing"]["label_index"] != 1:
        print(f"ERROR: synthetic fixture did not separate the two ROIs: {expected}", file=sys.stderr)
        return 1
    (out / "expected.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")
    (out / "smoke_expected.svh").write_text(
        "\n".join(
            f"localparam logic signed [31:0] EXPECT_{name.upper()}_{field.upper()} = "
            f"{'-' if values[field] < 0 else ''}32'sd{abs(values[field])};"
            for name, values in expected.items()
            for field in ("score_present", "score_missing")
        )
        + "\n"
        + "\n".join(
            f"localparam logic [7:0] EXPECT_{name.upper()}_LABEL = 8'd{values['label_index']};"
            for name, values in expected.items()
        )
        + "\n",
        encoding="ascii",
    )
    print(f"Synthetic PL smoke fixture: {out}")
    print(json.dumps(expected, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
