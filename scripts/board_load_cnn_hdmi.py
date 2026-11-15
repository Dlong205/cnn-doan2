#!/usr/bin/env python3
"""Upload cnn_hdmi_demo.elf + bitstream .bin to the board over the CH340
console and load the bitstream through the Linux fpga_manager.

Usage: .venv/bin/python scripts/board_load_cnn_hdmi.py
"""
from __future__ import annotations

import base64
import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import serial
from cnn_axi_board import ensure_login, read_until

PORT = "/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0"
ELF = Path("sw/ps_app/cnn_hdmi_demo.elf")
BIN = Path("build/zynq7_cnn_hdmi.bin")


def run(link: serial.Serial, cmd: str, timeout: float = 15) -> str:
    link.reset_input_buffer()
    link.write((cmd + "; printf '__D__\\n'\n").encode())
    try:
        out = read_until(link, b"__D__", timeout)
    except TimeoutError as e:
        return f"<TIMEOUT: {e}>"
    return "\n".join(
        l for l in out.decode(errors="replace").splitlines()
        if l.strip() and "__D__" not in l
    )


def put_file(link: serial.Serial, src: Path, remote: str) -> None:
    data = src.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    encoded = base64.encodebytes(data)
    total = len(encoded)
    link.reset_input_buffer()
    link.write(f"base64 -d > {remote} <<'__F__'\n".encode())
    chunk = 2048
    done = 0
    t0 = time.monotonic()
    for pos in range(0, total, chunk):
        link.write(encoded[pos : pos + chunk])
        done += chunk
        # Pace to the UART (115200 8N1 -> ~11.5 KB/s); block until drained.
        link.flush()
    link.write(b"__F__\n")
    link.write(f"sha256sum {remote}; printf '__END__\\n'\n".encode())
    out = read_until(link, b"__END__", 300)
    dt = time.monotonic() - t0
    print(f"  sent {total} bytes in {dt:.0f}s ({total / dt / 1024:.1f} KB/s)")
    if digest not in out.decode():
        raise RuntimeError(f"checksum mismatch for {remote}: {out[-300:]!r}")


def main() -> None:
    with serial.Serial(PORT, 115200, timeout=0.5, write_timeout=60) as link:
        link.reset_input_buffer()
        link.write(b"\n")
        time.sleep(0.5)
        link.reset_input_buffer()
        ensure_login(link)

        print("[1/3] upload cnn_hdmi_demo.elf")
        put_file(link, ELF, "/tmp/cnn_hdmi_demo")
        print(run(link, "chmod +x /tmp/cnn_hdmi_demo"))

        print("[2/3] upload bitstream bin (may take several minutes)")
        put_file(link, BIN, "/tmp/zynq7.bin")

        print("[3/3] load bitstream via fpga_manager")
        link.reset_input_buffer()
        link.write(b"echo /tmp/zynq7.bin > /sys/class/fpga_manager/fpga0/firmware\n")
        time.sleep(3)
        link.reset_input_buffer()
        link.write(b"cat /sys/class/fpga_manager/fpga0/state; printf '__S__\\n'\n")
        try:
            out = read_until(link, b"__S__", 30)
        except TimeoutError:
            out = b"<timeout reading fpga state>"
        print("fpga_manager state:", out.decode(errors="replace").strip())


if __name__ == "__main__":
    main()
