#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np
import torch

from evaluate import evaluate as evaluate_fp32
from golden_int8 import IntegerCNN, predict_rows, round_half_up
from model_def import load_checkpoint
from pcb_common import (
    CANONICAL_METRIC_FIELDS,
    LABEL_TO_INDEX,
    MODELS_DIR,
    RESULTS_DIR,
    SPLIT_DIR,
    binary_metrics,
    format_metrics,
    relative_to_root,
    resolve_from_root,
    seed_everything,
    upsert_metrics,
    utc_now,
    write_csv,
    write_hex,
)
from roi_dataset import load_split_rows

FORMAT = "pcb-tinycnn-int8"
INT32_MAX = (1 << 31) - 1
INT32_MIN = -(1 << 31)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Post-training INT8 quantization and .mem export")
    parser.add_argument("--model", type=Path, default=Path("models/model_fp32.pt"))
    parser.add_argument("--splits-dir", type=Path, default=SPLIT_DIR)
    parser.add_argument("--calibration-split", choices=("train", "val"), default="train")
    parser.add_argument("--test-split", default="test")
    parser.add_argument("--out-dir", type=Path, default=MODELS_DIR)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--config-name", default="model_int8_config.json")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def select_device(choice: str) -> torch.device:
    if choice == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    return torch.device(choice)


def load_images(rows: list[dict[str, str]]) -> np.ndarray:
    images = []
    for row in rows:
        image = cv2.imread(str(resolve_from_root(row["image_path"])), cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise FileNotFoundError(row["image_path"])
        if image.shape != (32, 32):
            raise ValueError(f"expected 32x32 ROI, got {image.shape}: {row['image_path']}")
        images.append(image)
    return np.stack(images)


def collect_activation_max(model, rows, device: torch.device, batch_size: int) -> dict[str, np.ndarray]:
    maxima = {
        "conv1": np.zeros(4, dtype=np.float64),
        "conv2": np.zeros(8, dtype=np.float64),
        "gap": np.zeros(8, dtype=np.float64),
    }
    model.eval()
    for start in range(0, len(rows), batch_size):
        batch = load_images(rows[start : start + batch_size])
        tensor = torch.from_numpy(batch).float().unsqueeze(1).to(device)
        with torch.no_grad():
            features = model.forward_features(tensor)
        for name in ("conv1", "conv2", "gap"):
            values = features[name].detach().abs()
            if values.ndim == 4:
                values = values.amax(dim=(0, 2, 3))
            else:
                values = values.amax(dim=0)
            maxima[name] = np.maximum(maxima[name], values.cpu().numpy().astype(np.float64))
    return maxima


def quantize_symmetric(weights: np.ndarray) -> tuple[np.ndarray, float, float]:
    weights = np.asarray(weights, dtype=np.float64)
    max_abs = float(np.max(np.abs(weights))) if weights.size else 0.0
    scale = max_abs / 127.0 if max_abs > 0 else 1.0
    quantized = np.clip(round_half_up(weights / scale), -127, 127).astype(np.int8)
    dequantized = quantized.astype(np.float64) * scale
    max_error = float(np.max(np.abs(dequantized - weights))) if weights.size else 0.0
    return quantized, scale, max_error


def choose_requant(ratio: float, acc_bound: int, max_multiplier: int = 1 << 20) -> dict[str, float | int]:
    if ratio <= 0:
        raise ValueError("requant ratio must be positive")
    if acc_bound <= 0:
        acc_bound = 1
    best: dict[str, float | int] | None = None
    for shift in range(0, 32):
        rounding = (1 << (shift - 1)) if shift > 0 else 0
        limit = min(max_multiplier, (INT32_MAX - rounding) // max(1, acc_bound))
        if limit < 1:
            continue
        exact = ratio * (1 << shift)
        base = int(math.floor(exact))
        for multiplier in {base - 1, base, base + 1}:
            if multiplier < 1 or multiplier > limit:
                continue
            approximate = multiplier / float(1 << shift)
            error = abs(approximate - ratio) / ratio
            candidate = {
                "multiplier": int(multiplier),
                "shift": int(shift),
                "ratio_exact": float(ratio),
                "ratio_approx": float(approximate),
                "relative_error": float(error),
                "acc_max_abs": int(acc_bound),
            }
            if best is None or (error, shift, multiplier) < (
                float(best["relative_error"]),
                int(best["shift"]),
                int(best["multiplier"]),
            ):
                best = candidate
    if best is None:
        raise ValueError(f"cannot approximate requant ratio {ratio}")
    if int(best["multiplier"]) * acc_bound > INT32_MAX:
        raise ValueError("requant product exceeds signed int32")
    return best


def conv_acc_bound(in_max: int, weights: np.ndarray, bias: np.ndarray) -> int:
    sums = np.abs(weights.astype(np.int64)).sum(axis=(1, 2, 3))
    bound = int(np.max(in_max * sums + np.abs(bias.astype(np.int64))))
    return max(bound, 1)


def activation_scale(maximum: float) -> tuple[float, float]:
    scale = max(maximum / 127.0, 1e-8)
    return scale, scale * 127.0


def build_layer(
    name: str,
    layer_type: str,
    weights_q: np.ndarray,
    weight_scale: float,
    bias_q: np.ndarray,
    in_scale: float,
    out_scale: float,
    requant: dict | None,
    acc_bound: int,
    weight_file: str,
    bias_file: str,
    input_dtype: str,
) -> dict:
    layer: dict = {
        "name": name,
        "type": layer_type,
        "weight": {
            "file": weight_file,
            "shape": list(weights_q.shape),
            "dtype": "int8",
            "scale": float(weight_scale),
            "zero_point": 0,
            "order": "OC,IC,KH,KW" if weights_q.ndim == 4 else "OC,IC",
        },
        "bias": {
            "file": bias_file,
            "shape": list(bias_q.shape),
            "dtype": "int32",
        },
        "input_scale": float(in_scale),
        "output_scale": float(out_scale),
        "accumulator": {"dtype": "int32", "max_abs_bound": int(acc_bound)},
    }
    if input_dtype == "uint8":
        layer["input"] = {"dtype": "uint8", "shape": [1, 32, 32], "scale": float(in_scale), "zero_point": 0}
    if requant is not None:
        layer["requant"] = {
            "multiplier": int(requant["multiplier"]),
            "shift": int(requant["shift"]),
            "ratio_approx": float(requant["ratio_approx"]),
            "relative_error": float(requant["relative_error"]),
            "formula": "clamp((acc * multiplier + 2^(shift-1)) >> shift, -128, 127)",
        }
    return layer


def main() -> int:
    args = parse_args()
    seed_everything(args.seed)
    device = select_device(args.device)
    model, payload = load_checkpoint(args.model, device)
    calibration_rows = load_split_rows(args.splits_dir / f"{args.calibration_split}.csv")
    test_rows = load_split_rows(args.splits_dir / f"{args.test_split}.csv")
    maxima = collect_activation_max(model, calibration_rows, device, args.batch_size)
    input_scale = 1.0 / 255.0
    weights = {name: param.detach().cpu().numpy().astype(np.float64) for name, param in model.named_parameters()}
    conv1_w, conv1_w_scale, conv1_w_err = quantize_symmetric(weights["conv1.weight"])
    conv2_w, conv2_w_scale, conv2_w_err = quantize_symmetric(weights["conv2.weight"])
    fc_w, fc_w_scale, fc_w_err = quantize_symmetric(weights["fc.weight"])
    a1_scale, a1_range = activation_scale(float(np.max(maxima["conv1"])))
    a2_scale, a2_range = activation_scale(float(np.max(maxima["conv2"])))
    gap_scale, gap_range = activation_scale(float(np.max(maxima["gap"])))
    conv1_bias_q = round_half_up(weights["conv1.bias"] / (input_scale * conv1_w_scale)).astype(np.int64)
    conv2_bias_q = round_half_up(weights["conv2.bias"] / (a1_scale * conv2_w_scale)).astype(np.int64)
    fc_bias_q = round_half_up(weights["fc.bias"] / (gap_scale * fc_w_scale)).astype(np.int64)
    for name, values in (("conv1", conv1_bias_q), ("conv2", conv2_bias_q), ("fc", fc_bias_q)):
        if values.min() < INT32_MIN or values.max() > INT32_MAX:
            raise SystemExit(f"ERROR: {name} bias exceeds int32")
    conv1_bound = conv_acc_bound(255, conv1_w, conv1_bias_q)
    conv2_bound = conv_acc_bound(127, conv2_w, conv2_bias_q)
    conv1_requant = choose_requant(input_scale * conv1_w_scale / a1_scale, conv1_bound)
    conv2_requant = choose_requant(a1_scale * conv2_w_scale / a2_scale, conv2_bound)
    gap_bound = 36 * 127
    gap_requant = choose_requant(a2_scale / (36.0 * gap_scale), gap_bound)
    fc_bound = int(np.max(np.abs(fc_w.astype(np.int64)).sum(axis=1) * 127 + np.abs(fc_bias_q)))
    if fc_bound > INT32_MAX:
        raise SystemExit("ERROR: FC scores exceed int32")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "conv1_w": args.out_dir / "conv1_w.mem",
        "conv1_b": args.out_dir / "conv1_b.mem",
        "conv2_w": args.out_dir / "conv2_w.mem",
        "conv2_b": args.out_dir / "conv2_b.mem",
        "fc_w": args.out_dir / "fc_w.mem",
        "fc_b": args.out_dir / "fc_b.mem",
    }
    write_hex(conv1_w.reshape(-1), files["conv1_w"], 8)
    write_hex(conv1_bias_q.reshape(-1), files["conv1_b"], 32)
    write_hex(conv2_w.reshape(-1), files["conv2_w"], 8)
    write_hex(conv2_bias_q.reshape(-1), files["conv2_b"], 32)
    write_hex(fc_w.reshape(-1), files["fc_w"], 8)
    write_hex(fc_bias_q.reshape(-1), files["fc_b"], 32)
    layers = [
        {
            **build_layer(
                "conv1",
                "conv2d",
                conv1_w,
                conv1_w_scale,
                conv1_bias_q,
                input_scale,
                a1_scale,
                conv1_requant,
                conv1_bound,
                "conv1_w.mem",
                "conv1_b.mem",
                "uint8",
            ),
            "conv": {"kernel": [3, 3], "stride": 1, "padding": 0, "cross_correlation": True},
            "output": {
                "dtype": "int8",
                "shape": [4, 30, 30],
                "scale": a1_scale,
                "zero_point": 0,
                "activation": "relu",
                "real_max": [0.0, float(a1_range)],
            },
        },
        {"name": "relu1", "type": "relu", "input": "conv1", "clamp": [0, 127]},
        {"name": "pool1", "type": "maxpool", "kernel": [2, 2], "stride": 2, "padding": 0, "input": "relu1", "output_shape": [4, 15, 15]},
        {
            **build_layer(
                "conv2",
                "conv2d",
                conv2_w,
                conv2_w_scale,
                conv2_bias_q,
                a1_scale,
                a2_scale,
                conv2_requant,
                conv2_bound,
                "conv2_w.mem",
                "conv2_b.mem",
                "int8",
            ),
            "conv": {"kernel": [3, 3], "stride": 1, "padding": 0, "cross_correlation": True},
            "input": {
                "dtype": "int8",
                "shape": [4, 15, 15],
                "scale": a1_scale,
                "zero_point": 0,
            },
            "output": {
                "dtype": "int8",
                "shape": [8, 13, 13],
                "scale": a2_scale,
                "zero_point": 0,
                "activation": "relu",
                "real_max": [0.0, float(a2_range)],
            },
        },
        {"name": "relu2", "type": "relu", "input": "conv2", "clamp": [0, 127]},
        {"name": "pool2", "type": "maxpool", "kernel": [2, 2], "stride": 2, "padding": 0, "input": "relu2", "output_shape": [8, 6, 6]},
        {
            "name": "gap",
            "type": "global_average_pool",
            "input": {"dtype": "int8", "shape": [8, 6, 6], "scale": a2_scale, "zero_point": 0},
            "output": {
                "dtype": "int8",
                "shape": [8],
                "scale": gap_scale,
                "zero_point": 0,
                "real_max": [0.0, float(gap_range)],
            },
            "divisor": 36,
            "requant": {
                "multiplier": int(gap_requant["multiplier"]),
                "shift": int(gap_requant["shift"]),
                "ratio_approx": float(gap_requant["ratio_approx"]),
                "relative_error": float(gap_requant["relative_error"]),
                "formula": "clamp((sum * multiplier + 2^(shift-1)) >> shift, -128, 127)",
            },
            "accumulator": {"dtype": "int32", "max_abs_bound": int(gap_bound)},
        },
        {
            "name": "fc",
            "type": "linear",
            "weight": {
                "file": "fc_w.mem",
                "shape": [2, 8],
                "dtype": "int8",
                "scale": float(fc_w_scale),
                "zero_point": 0,
                "order": "OC,IC",
            },
            "bias": {"file": "fc_b.mem", "shape": [2], "dtype": "int32"},
            "input": {"dtype": "int8", "shape": [8], "scale": gap_scale, "zero_point": 0},
            "output": {
                "dtype": "int32",
                "shape": [2],
                "score_scale": gap_scale * fc_w_scale,
                "argmax_tie": "PRESENT",
            },
            "accumulator": {"dtype": "int32", "max_abs_bound": int(fc_bound)},
        },
    ]
    config = {
        "format": FORMAT,
        "version": 1,
        "created_utc": utc_now(),
        "source_model": relative_to_root(args.model),
        "source_checkpoint": {
            "seed": int(payload.get("seed", 0)),
            "arch": payload.get("arch", {}),
        },
        "input": {
            "dtype": "uint8",
            "shape": [1, 32, 32],
            "scale": float(input_scale),
            "zero_point": 0,
            "layout": "raster row-major, row before column",
            "real_range": [0.0, 1.0],
        },
        "rounding": "half_up_ties_toward_positive_infinity",
        "rounding_formula": "(x + 2^(shift-1)) >> shift with arithmetic shift",
        "saturation": {"min": -128, "max": 127},
        "weight_quantization": "per-tensor symmetric int8, scale=max_abs/127, q in [-127,127]",
        "activation_quantization": "per-tensor symmetric int8, zero_point=0, ReLU clamps to [0,127]",
        "calibration": {
            "split": args.calibration_split,
            "method": "global maximum absolute post-ReLU activation over calibration set",
            "samples": len(calibration_rows),
        },
        "label_map": dict(LABEL_TO_INDEX),
        "scales": {
            "input": float(input_scale),
            "conv1_weight": float(conv1_w_scale),
            "conv1_output": float(a1_scale),
            "conv2_weight": float(conv2_w_scale),
            "conv2_output": float(a2_scale),
            "gap_output": float(gap_scale),
            "fc_weight": float(fc_w_scale),
        },
        "score_scale": gap_scale * fc_w_scale,
        "layers": layers,
        "quantization_error": {
            "conv1_weight_max_abs": conv1_w_err,
            "conv2_weight_max_abs": conv2_w_err,
            "fc_weight_max_abs": fc_w_err,
        },
    }
    config_path = args.out_dir / args.config_name
    config_path.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    params_path = args.out_dir / "model_int8_params.sv"
    params_text = f"""package cnn_params_pkg;
  localparam logic signed [31:0] CONV1_M = {int(conv1_requant["multiplier"])};
  localparam int unsigned CONV1_S = {int(conv1_requant["shift"])};
  localparam logic signed [31:0] CONV2_M = {int(conv2_requant["multiplier"])};
  localparam int unsigned CONV2_S = {int(conv2_requant["shift"])};
  localparam logic signed [31:0] GAP_M = {int(gap_requant["multiplier"])};
  localparam int unsigned GAP_S = {int(gap_requant["shift"])};
  localparam logic signed [31:0] FC_BIAS0 = 32'sh{int(fc_bias_q[0]) & 0xFFFFFFFF:08x};
  localparam logic signed [31:0] FC_BIAS1 = 32'sh{int(fc_bias_q[1]) & 0xFFFFFFFF:08x};
endpackage
"""
    params_path.write_text(params_text, encoding="utf-8")
    integer_model = IntegerCNN(config_path)
    integer_predictions = predict_rows(integer_model, test_rows)
    for prediction in integer_predictions:
        for key in ("score_present", "score_missing"):
            if not INT32_MIN <= int(prediction[key]) <= INT32_MAX:
                raise SystemExit(f"ERROR: {key} exceeds int32: {prediction[key]}")
    int_metrics = binary_metrics(
        [row["label_index"] for row in integer_predictions],
        [row["pred_index"] for row in integer_predictions],
    )
    fp_metrics, fp_predictions = evaluate_fp32(model, test_rows, device, batch_size=args.batch_size)
    agreement = float(
        np.mean([int(a["pred_index"] == b["pred_index"]) for a, b in zip(integer_predictions, fp_predictions)])
    )
    args.results_dir.mkdir(parents=True, exist_ok=True)
    write_csv(
        args.results_dir / f"quantization_predictions_{args.test_split}.csv",
        integer_predictions,
        list(integer_predictions[0].keys()) if integer_predictions else None,
    )
    int_row = {
        "model": "tinycnn_int8_golden",
        "split": args.test_split,
        **{key: f"{value:.6f}" if isinstance(value, float) else value for key, value in int_metrics.items()},
        "notes": "integer golden, post-training per-tensor quantization",
    }
    fp_row = {
        "model": "tinycnn_fp32",
        "split": args.test_split,
        **{key: f"{value:.6f}" if isinstance(value, float) else value for key, value in fp_metrics.items()},
        "notes": "torch float32",
    }
    write_csv(args.results_dir / "quantization_metrics.csv", [fp_row, int_row], CANONICAL_METRIC_FIELDS)
    upsert_metrics(args.results_dir / "classification_metrics.csv", [fp_row, int_row])
    summary = {
        "created_utc": utc_now(),
        "config": relative_to_root(config_path),
        "calibration_split": args.calibration_split,
        "calibration_samples": len(calibration_rows),
        "test_split": args.test_split,
        "test_samples": len(test_rows),
        "fp32_test": fp_metrics,
        "int8_golden_test": int_metrics,
        "fp32_int8_label_agreement": agreement,
        "requant": {
            "conv1": {key: conv1_requant[key] for key in ("multiplier", "shift", "relative_error")},
            "conv2": {key: conv2_requant[key] for key in ("multiplier", "shift", "relative_error")},
            "gap": {key: gap_requant[key] for key in ("multiplier", "shift", "relative_error")},
        },
        "scales": {
            "input": float(input_scale),
            "conv1_weight": float(conv1_w_scale),
            "conv1_output": a1_scale,
            "conv2_weight": float(conv2_w_scale),
            "conv2_output": a2_scale,
            "gap_output": gap_scale,
            "fc_weight": float(fc_w_scale),
        },
        "weight_max_abs_error": {
            "conv1": conv1_w_err,
            "conv2": conv2_w_err,
            "fc": fc_w_err,
        },
    }
    (args.results_dir / "quantization_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"FP32 test: {format_metrics(fp_metrics)}")
    print(f"INT8 test: {format_metrics(int_metrics)}")
    print(f"FP32/INT8 label agreement: {agreement:.4f}")
    print(f"config: {config_path}")
    print(f"summary: {args.results_dir / 'quantization_summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
