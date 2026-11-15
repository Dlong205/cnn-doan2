from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from golden_int8 import conv2d_int8, maxpool2x2, requantize, round_shift
from pcb_common import (
    binary_metrics,
    crop_roi,
    get_roi_pixels,
    preprocess_frame,
    roi_from_bytes,
    roi_to_bytes,
)


def make_config(mode: str = "normalized") -> dict:
    return {
        "camera": {"width": 128, "height": 64},
        "roi": {"mode": mode, "x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5},
    }


def test_normalized_roi_pixels_and_crop() -> None:
    config = make_config()
    frame = np.arange(64 * 128, dtype=np.int32).reshape(64, 128)
    x, y, w, h = get_roi_pixels(config, 128, 64)
    assert (x, y, w, h) == (32, 16, 64, 32)
    roi = crop_roi(frame, config)
    assert roi.shape == (32, 64)
    assert int(roi[0, 0]) == int(frame[16, 32])


def test_pixel_roi_clamps_to_frame() -> None:
    config = make_config("pixel")
    config["roi"] = {"mode": "pixel", "x": 120, "y": 60, "w": 50, "h": 50}
    assert get_roi_pixels(config, 128, 64) == (120, 60, 8, 4)


def test_preprocess_is_32x32_uint8_and_row_major() -> None:
    config = make_config()
    frame = np.zeros((64, 128, 3), dtype=np.uint8)
    frame[:, :, 1] = 255
    roi = preprocess_frame(frame, config)
    assert roi.shape == (32, 32)
    assert roi.dtype == np.uint8
    payload = roi_to_bytes(roi)
    assert len(payload) == 1024
    assert payload[:32] == roi[0].tobytes()
    assert np.array_equal(roi_from_bytes(payload), roi)


def test_rounding_and_saturation() -> None:
    values = np.asarray([-3, -1, 1, 3], dtype=np.int64)
    assert round_shift(values, 1).tolist() == [-1, 0, 1, 2]
    assert requantize(np.asarray([1000, -1000], dtype=np.int64), 1, 0).tolist() == [127, -128]
    assert requantize(np.asarray([3], dtype=np.int64), 1, 1).tolist() == [2]


def test_conv2d_matches_naive_integer_reference() -> None:
    rng = np.random.default_rng(3)
    x = rng.integers(-20, 21, size=(2, 7, 7), dtype=np.int8)
    weights = rng.integers(-30, 31, size=(3, 2, 3, 3), dtype=np.int8)
    bias = rng.integers(-500, 501, size=(3,), dtype=np.int32)
    multiplier, shift = 913, 9
    actual = conv2d_int8(x, weights, bias, multiplier, shift)
    expected = np.zeros((3, 5, 5), dtype=np.int8)
    for oc in range(3):
        for oy in range(5):
            for ox in range(5):
                acc = int(bias[oc])
                for ic in range(2):
                    for ky in range(3):
                        for kx in range(3):
                            acc += int(x[ic, oy + ky, ox + kx]) * int(weights[oc, ic, ky, kx])
                expected[oc, oy, ox] = requantize(np.asarray([acc]), multiplier, shift)[0]
    assert np.array_equal(actual, expected)


def test_maxpool_2x2_valid() -> None:
    image = np.arange(5 * 5, dtype=np.int8).reshape(1, 5, 5)
    pooled = maxpool2x2(image)
    assert pooled.shape == (1, 2, 2)
    assert pooled.tolist() == [[[6, 8], [16, 18]]]


def test_binary_metrics_missing_positive() -> None:
    metrics = binary_metrics([0, 0, 1, 1], [0, 1, 1, 1])
    assert metrics["tn"] == 1
    assert metrics["fp"] == 1
    assert metrics["fn"] == 0
    assert metrics["tp"] == 2
    assert metrics["balanced_accuracy"] == pytest.approx((0.5 + 1.0) / 2)
    assert metrics["recall_missing"] == pytest.approx(1.0)
