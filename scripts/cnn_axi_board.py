#!/usr/bin/env python3
"""Board bring-up for cnn_axi: send cnn_infer.elf + tensor to the board and run it.

Assumes the cnn_axi bitstream is already loaded via JTAG and the board has a
Linux login shell on the CH340 serial (J22 -> PS, 115200 8N1, root/root).

Usage:
    .venv/bin/python scripts/cnn_axi_board.py --tensor build/tensor_present.raw
"""

from __future__ import annotations

import argparse
import re
import shlex
import time
from pathlib import Path

import serial

BOARD_DIR = "/tmp"
ELF_LOCAL = Path("sw/ps_app/cnn_infer.elf")


def read_until(link: serial.Serial, marker: bytes, timeout: float) -> bytes:
    deadline = time.monotonic() + timeout
    data = bytearray()
    while marker not in data:
        if time.monotonic() > deadline:
            raise TimeoutError(f"Timed out waiting for {marker!r}: {data[-400:]!r}")
        data.extend(link.read(4096))
    return bytes(data)


def transfer(link: serial.Serial, src: Path, remote: str) -> None:
    import base64
    import hashlib

    data = src.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    encoded = base64.encodebytes(data)
    link.reset_input_buffer()
    link.write(f"base64 -d > {remote} <<'__F__'\n".encode())
    for pos in range(0, len(encoded), 128):
        link.write(encoded[pos : pos + 128])
        time.sleep(0.08)
    link.write(b"__F__\n")
    link.write(f"sha256sum {remote}; printf '__END__\\n'\n".encode())
    out = read_until(link, b"__END__", 60)
    matches = re.findall(rb"(?<![0-9a-f])([0-9a-f]{64})(?![0-9a-f])", out)
    if not matches or matches[-1].decode() != digest:
        raise RuntimeError(f"checksum mismatch for {remote}: {out[-500:]!r}")


def ensure_login(link: serial.Serial) -> None:
    """Drive the getty prompt to a root shell (user root, password root)."""
    deadline = time.monotonic() + 30
    data = bytearray()
    logged = False
    while time.monotonic() < deadline:
        link.write(b"\r")
        time.sleep(0.8)
        data.extend(link.read(8192))
        text = data.decode(errors="replace")
        if "login:" in text[-300:]:
            link.write(b"root\r")
            time.sleep(1.5)
            data.extend(link.read(8192))
            text = data.decode(errors="replace")
            if "Password:" in text[-300:]:
                link.write(b"root\r")
                time.sleep(1.5)
                data.extend(link.read(8192))
        elif "#" in text[-100:]:
            logged = True
            break
        # getty backoff after failed tries prints the banner again; keep going.
        if data.count(b"login:") > 6:
            raise RuntimeError(f"login keeps failing: {text[-400:]!r}")
    if not logged:
        raise RuntimeError(f"cannot get root shell: {data.decode(errors='replace')[-400:]!r}")
    link.reset_input_buffer()
    link.write(b"echo __BOARD_READY__\r")
    time.sleep(1.0)
    tail = link.read(8192).decode(errors="replace")
    if "__BOARD_READY__" not in tail:
        raise RuntimeError(f"shell not responding: {tail[-400:]!r}")
    link.write(b"stty -echo\r")
    time.sleep(0.5)
    link.read(8192)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tensor", default="build/tensor_present.raw")
    ap.add_argument("--port", default="/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0")
    ap.add_argument("--baud", type=int, default=115200)
    args = ap.parse_args()

    tensor = Path(args.tensor)
    if not tensor.exists():
        raise SystemExit(f"missing {tensor}; run the fixture generator first")
    if not ELF_LOCAL.exists():
        raise SystemExit(f"missing {ELF_LOCAL}; run sw/ps_app/build_cnn_infer.sh")

    with serial.Serial(args.port, args.baud, timeout=0.2, write_timeout=10) as link:
        link.reset_input_buffer()
        link.write(b"\n")
        time.sleep(0.5)
        link.reset_input_buffer()

        print("[0/3] login (root/root if prompted)")
        ensure_login(link)

        print(f"[1/3] upload {ELF_LOCAL.name} -> {BOARD_DIR}")
        transfer(link, ELF_LOCAL, f"{BOARD_DIR}/cnn_infer")
        link.write(f"chmod +x {BOARD_DIR}/cnn_infer\n".encode())
        time.sleep(0.2)

        print(f"[2/3] upload {tensor} -> {BOARD_DIR}/tensor.raw")
        transfer(link, tensor, f"{BOARD_DIR}/tensor.raw")

        print("[3/3] run inference")
        link.write(f"{BOARD_DIR}/cnn_infer {BOARD_DIR}/tensor.raw; printf '__DONE__\\n'\n".encode())
        out = read_until(link, b"__DONE__", 60)
        print(out.decode(errors="replace"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
