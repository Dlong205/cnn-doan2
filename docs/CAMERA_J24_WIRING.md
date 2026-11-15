# Đấu toàn bộ tín hiệu OV2640 vào PL qua J24

Áp dụng cho module OV2640 đầu 18 chân đang dùng và board 野火 皓月 XC7Z020. Số J24 là **số chân trên header**; mã W6/V6/... là **chân package FPGA**. Đối chiếu bảng J24 trong `docs/board/[野火]皓月_开发板硬件规格书V1.2.pdf` (trang in 51).

Tắt nguồn board trước khi chuyển dây. Rút toàn bộ dây tín hiệu OV2640 khỏi cổng camera cũ và nối lại theo bảng dưới, kể cả VSYNC: từ CAM_VS/M19 về J24-9/W6 nếu nó đang ở cổng camera. Không cắm dây vào J24-1/2 (5 V) hoặc J24-7/8 (bank 1,8 V). Nếu muốn chuyển cả nguồn lên J24, dùng J24-5 hoặc 6 (3,3 V) và J24-3/4/15/16 (GND); đo lại 3,3 V tại module trước khi bật bài thử.

| Chân OV2640 | Chân J24 | Chân FPGA | Hướng |
|---|---:|---|---|
| VSYNC | 9 | W6 | Camera → PL |
| PCLK / DCLK | 10 | V6 | Camera → PL |
| HREF / HS | 12 | V8 | Camera → PL |
| SCL | 14 | W10 | PL → camera (SCCB) |
| SDA | 17 | V10 | Hai chiều (SCCB) |
| RESET / RST | 18 | V11 | PL → camera |
| D0 | 19 | Y13 | Camera → PL |
| D1 | 20 | Y12 | Camera → PL |
| D2 | 21 | Y6 | Camera → PL |
| D3 | 22 | Y7 | Camera → PL |
| D4 | 23 | Y8 | Camera → PL |
| D5 | 24 | Y9 | Camera → PL |
| D6 | 25 | Y11 | Camera → PL |
| D7 | 26 | W11 | Camera → PL |
| PWDN / PDN | 29 | U5 | PL → camera |
| 3.3V | 5 hoặc 6 | Nguồn 3,3 V | Nguồn camera |
| GND | 3 hoặc 4 | GND | Mass chung |

**Giữ nguyên đường PC:** J24-13/W9 → phía RXD_1 của CH340 tại J22. J24-11/W8 để trống trong bài thử này vì có thể còn nối phía TXD_1 của CH340. Chân NC của camera để hở. Module đang có oscillator 12 MHz riêng, nên không nối XCLK của board.

Bitstream riêng cho sơ đồ này đã được build bằng `CAM_PINMAP=J24 CAM_UART_TX_PIN=W9 make camera-snapshot-build`. Chụp ảnh bằng `CAM_PINMAP=J24 .venv/bin/python scripts/grab_ov2640_uart.py --program --timeout 75`. Bản build J24 nằm trong `fpga/vivado/camera_snapshot/build_j24/`, tách khỏi bản dùng cổng camera cũ. Bản J24 đã nạp thành công; hiện bản camera→HDMI dùng cùng pinmap và đã hiển thị ảnh chuyển động.
