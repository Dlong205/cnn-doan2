#!/usr/bin/env python3
from __future__ import annotations

import importlib
import platform
import shutil
import sys
from pathlib import Path

from pcb_common import MODELS_DIR, REPO_ROOT

PACKAGES = (
    ("numpy", "numpy"),
    ("cv2", "opencv-python"),
    ("torch", "torch"),
    ("sklearn", "scikit-learn"),
    ("serial", "pyserial"),
    ("matplotlib", "matplotlib"),
)


def package_version(module_name: str) -> str:
    try:
        module = importlib.import_module(module_name)
    except ImportError:
        return "MISSING"
    return str(getattr(module, "__version__", "unknown"))


def main() -> int:
    print(f"python: {sys.version.split()[0]} ({platform.platform()})")
    print(f"repo: {REPO_ROOT}")
    for module_name, package_name in PACKAGES:
        print(f"{package_name:16s} {package_version(module_name)}")
    for tool in ("vivado", "verilator", "yosys"):
        path = shutil.which(tool)
        print(f"{tool:16s} {path or 'not found'}")
    cameras = sorted(str(path) for path in Path("/dev").glob("video*"))
    serial_ports = sorted(str(path) for path in Path("/dev").glob("ttyUSB*"))
    serial_ports += sorted(str(path) for path in Path("/dev").glob("ttyACM*"))
    print(f"cameras: {', '.join(cameras) or 'none'}")
    print(f"serial:  {', '.join(serial_ports) or 'none'}")
    required = ["model_int8_config.json", "conv1_w.mem", "model_int8_params.sv"]
    for name in required:
        path = MODELS_DIR / name
        print(f"model {name:24s} {'OK' if path.exists() else 'missing'}")
    if not (MODELS_DIR / "model_fp32.pt").exists():
        print("model model_fp32.pt             missing")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
