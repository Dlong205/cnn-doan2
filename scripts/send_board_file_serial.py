#!/usr/bin/env python3
"""Copy a local file to an already logged-in board shell over serial."""

import argparse
import base64
import hashlib
import re
import shlex
import time
from pathlib import Path

import serial


def read_until(link: serial.Serial, marker: bytes, timeout: float) -> bytes:
    deadline = time.monotonic() + timeout
    data = bytearray()
    while marker not in data:
        if time.monotonic() > deadline:
            raise TimeoutError(f"Timed out waiting for {marker!r}: {data[-300:]!r}")
        data.extend(link.read(4096))
    return bytes(data)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("remote", help="Absolute output path on the board")
    parser.add_argument("--port", default="/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0")
    args = parser.parse_args()

    data = args.source.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    remote = shlex.quote(args.remote)
    encoded = base64.encodebytes(data)
    with serial.Serial(args.port, 115200, timeout=0.2, write_timeout=10) as link:
        link.reset_input_buffer()
        link.write(b"stty -echo\n")
        time.sleep(0.3)
        link.reset_input_buffer()
        link.write(f"base64 -d > {remote} <<'__SERIAL_FILE__'\n".encode())
        for pos in range(0, len(encoded), 512):
            link.write(encoded[pos : pos + 512])
            time.sleep(0.07)
        link.write(b"__SERIAL_FILE__\n")
        link.write(f"sha256sum {remote}; printf '__TRANSFER_END__\\n'\n".encode())
        output = read_until(link, b"__TRANSFER_END__", 30)
    match = re.search(rb"([0-9a-f]{64})\s+", output)
    if match is None or match.group(1).decode() != digest:
        raise RuntimeError(f"Remote checksum mismatch: {output[-500:]!r}; local={digest}")
    print(f"Transferred {len(data)} bytes to {args.remote}; SHA256 {digest}")


if __name__ == "__main__":
    main()
