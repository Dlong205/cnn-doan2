# Vivado bring-up

Đã có kết quả Vivado 2020.1 cho bài thử CNN chỉ dùng PL; xem [`results/bringup_2026-10-29.md`](../../results/bringup_2026-10-29.md). Phần hướng dẫn bên dưới dành cho top UART cũ và chưa được kiểm chứng trên board.

## Bài thử CNN chỉ dùng PL

Từ gốc repo, chạy `make pl-smoke-sim`, `make pl-smoke-build`, rồi `make pl-smoke-program`. Thiết kế dùng hai ROI và trọng số **nhân tạo**; không cần camera, PS hay thẻ SD. LED0 nhấp nháy; LED1/LED2 sáng khi ROI tương ứng cho đúng cả nhãn lẫn điểm số; LED3 sáng nếu bài thử thất bại. Bitstream sẽ mất sau khi tắt nguồn hoặc nạp cấu hình khác.

## Quan sát camera thụ động

Chạy `make camera-passive-build` rồi `make camera-passive-program`. Thiết kế chỉ đọc PCLK/VSYNC/HREF trên các chân L19/M19/M20 của cổng camera theo XDC ví dụ OV7725 của board; **không điều khiển** camera. LED0 nhấp nháy; LED1 ghi nhận PCLK, LED2 ghi nhận VSYNC, LED3 ghi nhận HREF. LED1–3 giữ trạng thái sáng sau khi thấy cạnh tín hiệu; reset board để thử lại. Việc LED không sáng không chứng minh camera hỏng vì sensor có thể chưa được khởi tạo. PCLK được lấy mẫu bằng clock 50 MHz, nên xung quá nhanh hoặc đồng bộ bất lợi có thể bị bỏ lỡ.

## Đọc ID OV2640 qua SCCB

Chạy `make camera-sccb-build` rồi `make camera-sccb-program` sau khi xác nhận nguồn module 3,3 V và dây RESET/PWDN/SCL/SDA đúng tên tín hiệu. Bài thử giữ PWDN thấp, RESET thấp 5 ms rồi cao; đợi thêm 5 ms, chọn bank sensor và đọc thanh ghi `0x0A/0x0B` qua SCCB dưới 100 kHz. Board CAM_XCLK không được điều khiển vì schematic module người dùng gửi có oscillator 12 MHz riêng. LED0 nhấp nháy, LED1 sáng nếu có ít nhất một ACK, LED2 sáng nếu PIDH=`0x26`, LED3 sáng nếu PIDL=`0x41` hoặc `0x42`. Đèn tắt cần kiểm tra dây/clock/nguồn hoặc nội dung ID, chưa tự chứng minh module hỏng.

## Tín hiệu ảnh sau khi ra khỏi reset

Chạy `make camera-live-build` rồi `make camera-live-program`. Bài thử tái dùng trình tự RESET/PWDN/SCCB đọc ID, sau 50 ms mới ghi nhận cạnh PCLK/VSYNC/HREF. LED0 nhấp nháy; LED1=PCLK, LED2=VSYNC, LED3=HREF **và** hai byte ID đúng. Thiết kế chưa nạp bảng cấu hình chế độ ảnh nên LED tắt vẫn chưa kết luận camera không xuất ảnh sau khi khởi tạo đầy đủ.

## Khởi tạo ảnh CIF trên OV2640

Chạy `make camera-init-build` rồi `make camera-init-program`. Bài thử giữ PWDN thấp, đưa RESETB thấp 5 ms rồi cao, và gửi 157 cặp thanh ghi của bảng CIF từ [Espressif esp32-camera](https://github.com/espressif/esp32-camera/blob/f37e65608f709bd94846dee01d947f02ae07c0b0/sensors/private_include/ov2640_settings.h) qua SCCB khoảng 67 kHz. Bảng này được viết cho nguồn clock 24 MHz; module đang dùng oscillator 12 MHz nên tốc độ khung hình có thể thấp hơn. Không lái chân CAM_XCLK của board. Sau khi ghi xong và đợi 50 ms, LED0 nhấp nháy; LED1/LED2/LED3 sáng và giữ sáng nếu thấy cạnh PCLK/VSYNC/HREF tương ứng. Bài thử này chưa đọc ACK từng lần ghi, chưa lưu pixel và chưa xác nhận định dạng ảnh.

## Chụp một ảnh về PC qua CH340 nối PL

CH340 tích hợp của board nối với PS qua hai jumper J22 theo sơ đồ board V1.2; J24-13/W9 của PL không tự nối tới cổng USB này. Để dùng bài chụp chỉ có PL, cần tắt nguồn, tháo hai jumper J22, rồi nối J24-13/W9 tới phía CH340 RXD_1 (J22 pin 1, hàng trên bên trái theo sơ đồ); GND đã chung trên board. Không nối W9 vào phía PS UART_TX (J22 pin 2) khi jumper còn lắp. Chỉ chạy bài thử sau khi đã xác nhận chân thực tế trên board. Từ gốc repo, build bằng `CAM_UART_TX_PIN=W9 CAM_VSYNC_PIN=W6 make camera-snapshot-build` khi dây VSYNC ở J24-9/W6 (bỏ `CAM_VSYNC_PIN=W6` khi dây ở camera VS/M19), rồi chạy `.venv/bin/python scripts/grab_ov2640_uart.py --program`. Chương trình mở `/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0` trước khi nạp JTAG để không mất dữ liệu đầu luồng. Các file `ov2640_byte0.png` và `ov2640_byte1.png` được lưu ở `results/camera/` vì byte Y có thể ở pha chẵn hoặc lẻ. Nếu khác độ dài dự kiến, script lưu `ov2640_snapshot.bin` và báo lỗi thay vì dựng ảnh thiếu dữ liệu.

Thiết kế lấy mỗi hàng thứ hai và hai byte đầu của mỗi nhóm bốn byte từ luồng CIF 352×288 YUV422, cho hai ảnh xám 176×144. Gói UART 115200 8N1 gồm `OV26`, width/height/length dạng `u16le`, rồi payload. LED0 nhấp nháy sau init; LED1 sáng khi bắt xong frame; LED2 sáng khi đủ 50.688 byte; LED3 sáng khi truyền xong. Đây là bài chụp một frame, không phải truyền video liên tục. Bản chụp hiện đã thấy cấu trúc cảnh nhưng còn nhiễu/sọc; chưa dùng làm ảnh đầu vào CNN.

Kết quả 30/10: đường UART W9 → RXD_1 đã chạy và PC nhận đủ byte; che ống kính làm ảnh tối rõ rệt. Bảng 157 thanh ghi CIF ban đầu chưa cấu hình hết cửa sổ đầu ra và định dạng pixel. Bài chụp hiện dùng thêm 59 lệnh từ các bước `set_framesize`, `set_window`, `set_pixformat` của [driver OV2640 Espressif](https://github.com/espressif/esp32-camera/blob/f37e65608f709bd94846dee01d947f02ae07c0b0/sensors/ov2640.c), tổng 216 lệnh trong `camera_snapshot/ov2640_cif_full.mem`. Đồng thời thử `R_DVP_SP=0x08` cho module clock 12 MHz. Ảnh `results/camera/ov2640_cif_full_scene_y.png` đã hiện vùng sáng/tối theo cảnh, nhưng còn sọc/xé hàng. Phép đo mới dùng 216 lệnh cho thấy HREF 18.139 cạnh trong 10 giây và mỗi dòng tối đa 1.409 cạnh PCLK, tương ứng 704 byte/dòng CIF; VSYNC vẫn chỉ 1 cạnh. Cần cải thiện đồng bộ khung và chất lượng pixel trước khi đưa ảnh vào CNN.

Thử chuyển riêng VSYNC sang J24-9/W6: bài đo sau 10 giây vẫn chỉ thấy 1 cạnh VSYNC; HREF 18.133 cạnh, PCLK/dòng tối đa 1.409 cạnh. Đã build/nạp bản chụp với `CAM_VSYNC_PIN=W6`; PC vẫn nhận đủ 50.688 byte và ảnh có cấu trúc cảnh nhưng còn sọc. Đổi chân FPGA không giải quyết được hiện tượng VSYNC; cần kiểm tra dạng sóng tại đầu ra module hoặc đồng bộ khung bằng khoảng trống HREF.

## Chuyển toàn bộ tín hiệu camera sang J24

Sơ đồ đấu dây cụ thể nằm ở [CAMERA_J24_WIRING.md](../../docs/CAMERA_J24_WIRING.md). Bản bitstream chụp ảnh J24 nằm riêng trong `camera_snapshot/build_j24/`. Build bằng `CAM_PINMAP=J24 CAM_UART_TX_PIN=W9 make camera-snapshot-build`; chụp bằng `CAM_PINMAP=J24 .venv/bin/python scripts/grab_ov2640_uart.py --program --timeout 75`. Bản J24 đã nạp và PC nhận đủ dữ liệu nhưng ảnh còn sọc; bài đo VSYNC vẫn chỉ thấy một cạnh trong 10 giây.

Bài đo tín hiệu cho đúng pinmap có thể nạp với `CAM_PINMAP=J24 vivado -mode batch -source fpga/vivado/camera_diag/program.tcl` sau khi đã build bằng Vivado và chuyển xong dây camera.

## Xem camera trực tiếp qua HDMI

Bản hiện dùng dây OV2640 trên J24 và cổng HDMI của board, chạy liên tục trên PL. Xem [hướng dẫn riêng](camera_hdmi/README.md). Từ gốc repo: `make camera-hdmi-build`, `make camera-hdmi-program`. Người dùng đã xác nhận ảnh xám ở giữa, viền xanh và ảnh đổi theo chuyển động; LED0 nhấp nháy, LED1/2/3 sáng. Phần lấy ROI và CNN chưa được ghép vào bản HDMI.

## 1. Điều kiện

- Vivado hỗ trợ XC7Z020 và board thực tế.
- Đã chạy `python scripts/quantize_export.py`, tạo `models/model_int8_params.sv` và 6 file `.mem`.
- Xác nhận `XILINX_PART` đúng package (ví dụ `xc7z020clg400-1` hoặc `xc7z020clg484-1`).

## 2. Tạo project

```bash
cd fpga/vivado
XILINX_PART=xc7z020clg400-1 MODEL_DIR=$(realpath ../../models) CLK_PERIOD_NS=20 \
  vivado -mode batch -source create_project.tcl
```

Mặc định clock 50 MHz, `CLKS_PER_BIT=434` cho UART 115200. Nếu clock khác:

```text
CLKS_PER_BIT = round(f_clk / 115200)
50 MHz  → 434
100 MHz → 868
```

`WEIGHT_DIR` là define trỏ tới thư mục chứa `.mem`; file `.mem` được đọc bằng `$readmemh` lúc synthesis/simulation.

## 3. Pin constraints

Thêm `PACKAGE_PIN`, `IOSTANDARD`, và `set_property -dict` cho:

| Port | Hướng | Ghi chú |
|---|---|---|
| `clk` | in | clock PL |
| `rst_n` | in | active-low reset, nút hoặc PS |
| `uart_rx` | in | USB-UART TX → FPGA RX, đúng mức I/O |
| `uart_tx` | out | FPGA TX → USB-UART RX |
| `led[1:0]` | out | `{busy, label}` |

Không nối RS-232 ±12 V trực tiếp vào FPGA. Kiểm tra bank voltage và dùng level shifter nếu cần.

## 4. Thứ tự kiểm tra

1. Synthesis: không lỗi, `$readmemh` tìm thấy file.
2. Implementation + timing: WNS ≥ 0 ở clock mục tiêu.
3. Bitstream, nạp board.
4. Nạp ảnh/trọng số qua UART; thử `send_roi.py` với một ROI.
5. Chỉ sau đó mới ghi `results/utilization.csv`, `results/timing.rpt` từ report thật.

## 5. Đọc kết quả

- Utilization: `report_utilization` → LUT, FF, BRAM36, DSP.
- Timing: `report_timing_summary` → WNS/TNS, clock constraint.
- Cycles/ROI: 178.416 ở thiết kế 1 MAC hiện tại (mô phỏng); thời gian = cycles / f_clk.
- Không dùng số mô phỏng thay cho số implementation.

## 6. Giới hạn hiện tại

- Chưa có pin XDC cho board cụ thể.
- Top UART cũ chưa chạy synthesis/implementation; bài thử CNN chỉ dùng PL đã chạy ở 50 MHz.
- UART trên board chưa được đo; mô phỏng dùng `CLKS_PER_BIT=8` để tăng tốc.
- `initial $readmemh` cần đường dẫn hợp lệ trong môi trường Vivado; kiểm tra log synthesis.
