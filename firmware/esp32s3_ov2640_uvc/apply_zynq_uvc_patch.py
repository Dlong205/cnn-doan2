#!/usr/bin/env python3
"""Keep the USB endpoint at FS bulk MPS=64 while advertising 128-byte UVC payloads.

Linux 5.15's uvcvideo skips URB allocation when max payload is one USB packet.
The ESP32-S3 can send a 128-byte bulk payload as two 64-byte USB packets.
Run after ESP-IDF downloads managed components and before `idf.py build`.
"""
from pathlib import Path

root = Path(__file__).resolve().parent
config = root / "managed_components/espressif__usb_device_uvc/tusb/tusb_config.h"
descriptors = root / "managed_components/espressif__usb_device_uvc/tusb/usb_descriptors.c"

def patch(path: Path, old: str, new: str) -> None:
    data = path.read_text()
    if new in data:
        print(f"already patched: {path.name}")
        return
    if data.count(old) != 1:
        raise RuntimeError(f"expected one patch location in {path}")
    path.write_text(data.replace(old, new))
    print(f"patched: {path.name}")

patch(config,
      "#define CFG_TUD_CAM1_VIDEO_STREAMING_EP_BUFSIZE  64",
      "#define CFG_TUD_CAM1_VIDEO_STREAMING_EP_BUFSIZE  128")
patch(descriptors,
      "UVC_CAM1_FRAME_WIDTH, UVC_CAM1_FRAME_HEIGHT, UVC_CAM1_FRAME_RATE,\n"
      "                                            CFG_TUD_CAM1_VIDEO_STREAMING_EP_BUFSIZE),",
      "UVC_CAM1_FRAME_WIDTH, UVC_CAM1_FRAME_HEIGHT, UVC_CAM1_FRAME_RATE,\n"
      "                                            64), /* FS bulk endpoint max packet is 64; UVC payload spans 2 packets. */")
