from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import serial

from pcb_common import INDEX_TO_LABEL, ROI_SIZE, roi_to_bytes

SYNC = bytes([0xA5, 0x5A])
REPLY_SYNC = 0x5A
TYPE_IMAGE = 0x01
PAYLOAD_LENGTH = ROI_SIZE * ROI_SIZE
STATUS_TEXT = {
    0: "OK",
    1: "CHECKSUM_ERROR",
    2: "LENGTH_ERROR",
    3: "BUSY",
    0xFF: "FPGA_ERROR",
}


class ProtocolError(RuntimeError):
    pass


@dataclass
class FrameResult:
    frame_id: int
    label_index: int
    label: str | None
    status: int
    status_text: str
    attempts: int


def build_packet(frame_id: int, payload: bytes) -> bytes:
    if len(payload) != PAYLOAD_LENGTH:
        raise ValueError(f"payload must be {PAYLOAD_LENGTH} bytes, got {len(payload)}")
    header = SYNC + bytes([TYPE_IMAGE, frame_id & 0xFF]) + PAYLOAD_LENGTH.to_bytes(2, "big")
    body = header[2:] + payload
    checksum = sum(body) & 0xFF
    return header + payload + bytes([checksum])


def checksum(payload: bytes, frame_id: int) -> int:
    body = bytes([TYPE_IMAGE, frame_id & 0xFF]) + PAYLOAD_LENGTH.to_bytes(2, "big") + payload
    return sum(body) & 0xFF


def open_serial(port: str, baud: int = 115200, timeout: float = 2.0) -> serial.Serial:
    return serial.Serial(port=port, baudrate=baud, bytesize=8, parity="N", stopbits=1, timeout=timeout)


def read_exact(handle: serial.Serial, count: int, timeout: float) -> bytes:
    deadline = time.monotonic() + timeout
    buffer = bytearray()
    while len(buffer) < count:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        handle.timeout = min(remaining, 0.1)
        chunk = handle.read(count - len(buffer))
        if chunk:
            buffer.extend(chunk)
    return bytes(buffer)


def parse_reply(reply: bytes, frame_id: int, attempts: int) -> FrameResult:
    if len(reply) != 4:
        raise ProtocolError(f"short reply: {reply.hex(' ') or '<empty>'}")
    header, reply_frame, label, status = reply
    if header != REPLY_SYNC:
        raise ProtocolError(f"bad reply sync: 0x{header:02X}")
    if reply_frame != (frame_id & 0xFF):
        raise ProtocolError(f"frame id mismatch: sent {frame_id & 0xFF}, got {reply_frame}")
    status_text = STATUS_TEXT.get(status, f"UNKNOWN_0x{status:02X}")
    label_name = INDEX_TO_LABEL.get(label) if status == 0 else None
    if status == 0 and label_name is None:
        raise ProtocolError(f"invalid label byte: 0x{label:02X}")
    return FrameResult(
        frame_id=reply_frame,
        label_index=label,
        label=label_name,
        status=status,
        status_text=status_text,
        attempts=attempts,
    )


def send_frame(
    handle: serial.Serial,
    frame_id: int,
    roi: bytes | Any,
    timeout: float = 2.0,
    retries: int = 2,
) -> FrameResult:
    payload = roi if isinstance(roi, (bytes, bytearray)) else roi_to_bytes(roi)
    if len(payload) != PAYLOAD_LENGTH:
        raise ValueError(f"expected {PAYLOAD_LENGTH} bytes, got {len(payload)}")
    packet = build_packet(frame_id, payload)
    last_error: Exception | None = None
    for attempt in range(1, max(1, retries + 1) + 1):
        try:
            handle.reset_input_buffer()
            handle.write(packet)
            handle.flush()
            reply = read_exact(handle, 4, timeout)
            return parse_reply(reply, frame_id, attempt)
        except (ProtocolError, serial.SerialException, OSError) as exc:
            last_error = exc
            time.sleep(0.05)
    raise ProtocolError(f"no valid reply after {retries + 1} attempts: {last_error}")
