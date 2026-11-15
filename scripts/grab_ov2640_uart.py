#!/usr/bin/env python3
"""Receive one OV2640 CIF snapshot from the PL UART and write two PGM views."""

import argparse
import pathlib
import struct
import subprocess
import sys
import time

import serial
from PIL import Image


ROOT = pathlib.Path(__file__).resolve().parents[1]
MAGIC = b"OV26"
MAX_PAYLOAD = 176 * 144 * 2


def read_exact(port, count, deadline, programmer=None):
    chunks = bytearray()
    while len(chunks) < count:
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Timed out after {len(chunks)}/{count} bytes")
        if programmer is not None and programmer.poll() not in (None, 0):
            raise RuntimeError("Vivado JTAG programming failed; inspect the program log")
        chunks.extend(port.read(min(4096, count - len(chunks))))
    return bytes(chunks)


def find_magic(port, deadline, programmer=None):
    window = bytearray()
    observed = 0
    first_bytes = bytearray()
    while time.monotonic() < deadline:
        try:
            chunk = read_exact(port, 1, deadline, programmer)
        except TimeoutError as exc:
            raise TimeoutError(
                f"No OV26 header; received {observed} serial bytes "
                f"(first bytes: {first_bytes.hex(' ')})"
            ) from exc
        observed += 1
        if len(first_bytes) < 16:
            first_bytes.extend(chunk)
        window.extend(chunk)
        if len(window) > len(MAGIC):
            del window[0]
        if window == MAGIC:
            return
    raise TimeoutError(
        f"No OV26 header; received {observed} serial bytes "
        f"(first bytes: {first_bytes.hex(' ')})"
    )


def save_pgm(path, width, height, pixels):
    path.write_bytes(f"P5\n{width} {height}\n255\n".encode() + pixels)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0")
    parser.add_argument("--output-dir", type=pathlib.Path, default=ROOT / "results" / "camera")
    parser.add_argument("--program", action="store_true", help="program FPGA after opening serial port")
    parser.add_argument("--timeout", type=float, default=45.0)
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    programmer = None
    log_handle = None
    log_path = args.output_dir / "snapshot_program.log"
    try:
        with serial.Serial(args.port, 115200, timeout=0.2) as port:
            port.reset_input_buffer()
            if args.program:
                log_handle = log_path.open("wb")
                programmer = subprocess.Popen(
                    ["make", "camera-snapshot-program"], cwd=ROOT,
                    stdout=log_handle, stderr=subprocess.STDOUT,
                )
            else:
                print("Serial port open. Program the camera snapshot bitstream now.", flush=True)
            deadline = time.monotonic() + args.timeout
            find_magic(port, deadline, programmer)
            width, height, count = struct.unpack("<HHH", read_exact(port, 6, deadline, programmer))
            if not (0 < width <= 176 and 0 < height <= 144 and count <= MAX_PAYLOAD + 64):
                raise ValueError(f"Invalid header: {width}x{height}, {count} bytes")
            payload = read_exact(port, count, deadline, programmer)
            raw_path = args.output_dir / "ov2640_snapshot.bin"
            raw_path.write_bytes(payload)
            print(f"Received {count} bytes; raw data: {raw_path}")
            expected = width * height * 2
            if count != expected:
                raise ValueError(
                    f"Frame incomplete: {count}/{expected} bytes. Check DVP timing/wiring; "
                    f"raw bytes preserved at {raw_path}"
                )
            # Stream measured as U Y0 V Y1 (OV2640 DA=0x00 sends the high
            # byte of each 16-bit word first). Conversion formula ported
            # from Espressif esp32-camera conversions/yuv.c (BT.601).
            gray = bytearray(width * height)
            rgb = bytearray(width * height * 3)
            idx = 0
            for r in range(height):
                for g in range(width // 2):
                    u = payload[idx]
                    y0 = payload[idx + 1]
                    v = payload[idx + 2]
                    y1 = payload[idx + 3]
                    idx += 4
                    cb = u - 128
                    cr = v - 128
                    vr = 1.596 * cr
                    vg = -0.813 * cr - 0.391 * cb
                    vb = 2.018 * cb
                    for j, yv in enumerate((y0, y1)):
                        x = g * 2 + j
                        gray[r * width + x] = yv
                        base = 1.164 * (yv - 16)
                        rpx = base + vr
                        gpx = base + vg
                        bpx = base + vb
                        o = (r * width + x) * 3
                        rgb[o] = 0 if rpx < 0 else (255 if rpx > 255 else int(rpx))
                        rgb[o + 1] = 0 if gpx < 0 else (255 if gpx > 255 else int(gpx))
                        rgb[o + 2] = 0 if bpx < 0 else (255 if bpx > 255 else int(bpx))
            gray_path = args.output_dir / "ov2640_byte0.png"
            color_path = args.output_dir / "ov2640_color.png"
            Image.frombytes("L", (width, height), bytes(gray)).save(gray_path)
            Image.frombytes("RGB", (width, height), bytes(rgb)).save(color_path)
            print(f"Open {gray_path} (grayscale) and {color_path} (color).")
            if programmer is not None:
                programmer.wait(timeout=5)
                if programmer.returncode != 0:
                    raise RuntimeError(f"JTAG programming failed; see {log_path}")
    finally:
        if programmer is not None and programmer.poll() is None:
            programmer.terminate()
            try:
                programmer.wait(timeout=5)
            except subprocess.TimeoutExpired:
                programmer.kill()
        if log_handle is not None:
            log_handle.close()


if __name__ == "__main__":
    try:
        main()
    except (TimeoutError, ValueError, RuntimeError, serial.SerialException) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
