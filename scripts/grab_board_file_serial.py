#!/usr/bin/env python3
"""Copy a file from an already logged-in board shell over its serial console."""

import argparse
import base64
import re
import shlex
import time
from pathlib import Path

import serial


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("remote", help="Absolute file path on the board")
    parser.add_argument("output", type=Path, help="Output path on the PC")
    parser.add_argument(
        "--port", default="/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0"
    )
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args()

    with serial.Serial(args.port, 115200, timeout=0.2) as link:
        link.reset_input_buffer()
        link.write(b"stty -echo\n")
        time.sleep(0.3)
        link.reset_input_buffer()
        command = (
            "printf '__FILE_BEGIN__\\n'; "
            f"base64 {shlex.quote(args.remote)}; "
            "printf '__FILE_END__\\n'\n"
        )
        link.write(command.encode("ascii"))
        deadline = time.monotonic() + args.timeout
        received = bytearray()
        while b"__FILE_END__" not in received:
            if time.monotonic() > deadline:
                raise TimeoutError("Timed out receiving file over serial")
            received.extend(link.read(4096))

    match = re.search(rb"__FILE_BEGIN__\s*(.*?)\s*__FILE_END__", received, re.S)
    if match is None:
        raise RuntimeError("File transfer markers missing")
    data = base64.b64decode(re.sub(rb"\s+", b"", match.group(1)), validate=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(data)
    print(f"Saved {len(data)} bytes to {args.output}")


if __name__ == "__main__":
    main()
