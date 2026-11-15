from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from fpga_link import (
    PAYLOAD_LENGTH,
    ProtocolError,
    build_packet,
    checksum,
    parse_reply,
    send_frame,
)


class FakeSerial:
    def __init__(self, incoming: bytes, empty_after_first: bool = False) -> None:
        self.incoming = bytearray(incoming)
        self.empty_after_first = empty_after_first
        self.timeout = 1.0
        self.written: list[bytes] = []
        self.reads = 0

    def reset_input_buffer(self) -> None:
        pass

    def write(self, payload: bytes) -> int:
        self.written.append(payload)
        return len(payload)

    def flush(self) -> None:
        pass

    def read(self, count: int) -> bytes:
        self.reads += 1
        if self.empty_after_first and self.reads > 1:
            self.empty_after_first = False
            self.incoming.clear()
        out = bytes(self.incoming[:count])
        del self.incoming[:count]
        return out


def test_packet_layout_and_checksum() -> None:
    payload = bytes(range(256)) * 4
    packet = build_packet(7, payload)
    assert len(packet) == 2 + 1 + 1 + 2 + PAYLOAD_LENGTH + 1
    assert packet[:4] == b"\xa5\x5a\x01\x07"
    assert packet[4:6] == b"\x04\x00"
    assert packet[6:-1] == payload
    assert packet[-1] == checksum(payload, 7)


def test_parse_reply_ok() -> None:
    result = parse_reply(bytes([0x5A, 3, 1, 0]), 3, 1)
    assert result.label == "MISSING"
    assert result.status_text == "OK"
    assert result.attempts == 1


def test_parse_reply_rejects_bad_sync() -> None:
    with pytest.raises(ProtocolError):
        parse_reply(bytes([0x00, 3, 0, 0]), 3, 1)


def test_parse_reply_rejects_frame_mismatch() -> None:
    with pytest.raises(ProtocolError):
        parse_reply(bytes([0x5A, 4, 0, 0]), 3, 1)


def test_send_frame_roundtrip() -> None:
    fake = FakeSerial(bytes([0x5A, 9, 0, 0]))
    result = send_frame(fake, 9, bytes(PAYLOAD_LENGTH), timeout=0.01, retries=1)
    assert result.label == "PRESENT"
    assert len(fake.written) == 1
    assert len(fake.written[0]) == 1031


def test_send_frame_times_out() -> None:
    fake = FakeSerial(b"", empty_after_first=True)
    with pytest.raises(ProtocolError):
        send_frame(fake, 2, bytes(PAYLOAD_LENGTH), timeout=0.001, retries=1)
    assert len(fake.written) == 2
