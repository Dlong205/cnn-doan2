#!/usr/bin/env python3
"""Quick board diagnostics over the CH340 console: FCLK0, BRAM access, demo app."""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import serial
from cnn_axi_board import ensure_login, read_until

PORT = "/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0"


def run(link: serial.Serial, cmd: str, timeout: float = 8.0) -> str:
    link.reset_input_buffer()
    link.write((cmd + "; printf '__CMD_DONE__\\n'\n").encode())
    try:
        out = read_until(link, b"__CMD_DONE__", timeout)
    except TimeoutError as e:
        return f"<TIMEOUT/ERROR: {e}>"
    text = out.decode(errors="replace")
    lines = [ln for ln in text.splitlines() if "__CMD_DONE__" not in ln and ln.strip() and "sh" not in ln or True]
    return "\n".join(l for l in text.splitlines() if l.strip() and "__CMD_DONE__" not in l)


def main() -> None:
    with serial.Serial(PORT, 115200, timeout=0.2, write_timeout=10) as link:
        link.reset_input_buffer()
        link.write(b"\n")
        time.sleep(0.5)
        link.reset_input_buffer()
        ensure_login(link)

        print("== FCLK0 clock config (0x00200500=100MHz, 0x00400500=50MHz) ==")
        print(run(link, "devmem 0xF8000170 32"))

        print("== CNN BRAM @0x40000000 (first 2 words) ==")
        print(run(link, "devmem 0x40000000 32; devmem 0x40000004 32", 10))

        print("== Video BRAM @0x40080000 (first 4 words) ==")
        print(run(link, "devmem 0x40080000 32; devmem 0x40080004 32; devmem 0x40080008 32; devmem 0x4008000c 32", 10))

        print("== demo app ==")
        print(run(link, "pidof cnn_hdmi_demo; tail -n 5 /tmp/pcb_cnn.log 2>/dev/null"))

        print("== dmesg tail ==")
        print(run(link, "dmesg | tail -n 6"))


if __name__ == "__main__":
    main()
