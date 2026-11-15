# PCB Tiny CNN on FPGA

Kiểm tra linh kiện trên PCB: PS lấy ảnh UVC, tiền xử lý ROI 32×32 grayscale, PL chạy Tiny CNN (2 conv, 2 pool, GAP, FC), rồi HDMI hiển thị ảnh và nhãn `PRESENT` / `MISSING`. Nguồn ảnh demo hiện tại là OV2640 nối ESP32-S3 chạy UVC; đường OV2640 DVP trực tiếp đã được thử riêng nhưng ảnh còn nhiễu/sọc.

Kế hoạch chuyển hướng: [`PLAN_WEBCAM_PS_PL.md`](PLAN_WEBCAM_PS_PL.md). Kế hoạch OV2640 trước đây: [`PLAN_PCB_CNN_FPGA_30_NGAY.md`](PLAN_PCB_CNN_FPGA_30_NGAY.md).

## Trạng thái hiện tại (15/11/2026; lần xác nhận board gần nhất 04/11)

| Hạng mục | Trạng thái |
|---|---|
| Pipeline phần mềm và RTL CNN | Train/quantize INT8, golden Python, RTL bit-exact và kiểm thử Verilator đã có. Các bài kiểm tra repo gần nhất được ghi nhận: 16 pytest pass. |
| PS Linux và thẻ SD | Linux 5.15 của 野火 boot trên thẻ 2 GB; CH340 qua J22 nối PS cho console. Thẻ 32 GB có lỗi đọc lại, không dùng cho bring-up. |
| Camera UVC | OV2640 nối ESP32-S3 chạy MJPEG 640×480 khoảng 15 fps. Firmware và pinmap tại `firmware/esp32s3_ov2640_uvc/`; LED trắng 12 bóng hỗ trợ soi PCB. Lần mở UVC thứ hai đôi khi chờ; script demo reset phiên USB bằng re-authorize. |
| UVC → PS Linux → HDMI | Video chuyển động tự hiện sau reboot ở HDMI 720p/60. Preview cơ bản: `scripts/board_webcam_preview.sh`; demo tích hợp: `scripts/board_cnn_hdmi_live.sh`. |
| Dataset PCB | `data/metadata.csv` có 1.110 bản ghi cho ba ROI R1/R3/R5 và hai lớp PRESENT/MISSING. Model FP32/INT8 tại `models/preview_20261104_R1_R3_R5_int8/`. Golden INT8 đạt 90,6% accuracy (125/138) trên test split ba ROI; đây là kết quả preview, cần thêm dữ liệu độc lập để đánh giá tổng quát. |
| CNN + HDMI trên PL | Bitstream `fpga/vivado/cnn_hdmi/` đã build và chạy board: PS7 + AXI BRAM + `cnn_ctrl` + video BRAM + rgb2dvi. Cấu hình demo chạy ổn với FCLK0 100 MHz. |
| Demo camera→PS preprocess→CNN PL→HDMI | **Đã chạy end-to-end trên board và được người dùng xác nhận.** HDMI hiển thị ảnh PCB và nhãn R1=PRESENT, R3=MISSING, R5=MISSING cập nhật theo frame. Sau power-cycle phải nạp lại bitstream qua JTAG và khởi động ứng dụng; xem `scripts/board_load_cnn_hdmi.py` và `scripts/board_cnn_hdmi_live.sh`. |
| CNN AXI standalone | Bản bring-up đầu tiên `cnn_ctrl` không phản hồi trên silicon. Sau đó thiết kế tích hợp `cnn_hdmi` đã chạy end-to-end; bài standalone không còn là đường demo hiện tại. |
| OV2640 DVP trực tiếp và UART | Đã thử riêng; ảnh DVP còn nhiễu/sọc, không dùng làm nguồn demo hiện tại. |

Pipeline phần mềm đã được kiểm tra end-to-end bằng dữ liệu tổng hợp trong `tests/test_pipeline.py`: tạo ảnh → preprocess → split theo phiên → train FP32 → quantize → golden INT8 → vector → so khớp RTL.

## Bắt đầu nhanh

Pipeline dưới đây dùng webcam/UVC cho chụp và phát triển phần mềm. Dataset PCB đã được chụp bằng OV2640 qua ESP32-S3; demo phần cứng dùng PS để tiền xử lý ROI và gửi tensor qua AXI tới CNN trong PL.

```bash
make venv
make install
source .venv/bin/activate

# 1. Chọn ROI trên khung hình camera, lưu vào config/roi.json
python scripts/capture.py --select-roi
python scripts/capture.py --check

# 2. Chụp dữ liệu: phím p = PRESENT, m = MISSING, q = thoát
python scripts/capture.py --burst 3

# 3. Tiền xử lý ROI 32x32 và chia split theo phiên
python scripts/preprocess.py
python scripts/create_splits.py --clean

# 4. Baseline + train FP32
python scripts/baseline_template.py
python scripts/train_cnn.py

# 5. INT8, golden, test vector
python scripts/quantize_export.py
python scripts/golden_int8.py --split test
python scripts/export_test_vectors.py --count 20 --save-intermediates

# 6. Kiểm thử phần mềm và RTL
make test
make rtl-sim
make uart-sim
```

## Build phần cứng CNN + HDMI

Yêu cầu Vivado 2020.1, Vitis 2020.1 và Tcl handoff của block design Zynq7 từ
bộ tài liệu board. Tài liệu vendor không nằm trong repository; đặt biến môi
trường trỏ tới file `zynq7_bd.tcl` của bộ đó. Ví dụ:

```bash
export VIVADO=/tools/Xilinx/Vivado/2020.1/bin/vivado
export VITIS_ROOT=/tools/Xilinx/Vitis/2020.1
export EBF_ZYNQ7_BD_TCL=/path/to/vendor/hello_world.srcs/sources_1/bd/zynq7/hw_handoff/zynq7_bd.tcl
make cnn-hdmi-build
./sw/ps_app/build_cnn_hdmi_demo.sh
```

`cnn-hdmi-program` nạp bitstream qua JTAG. Không đưa file PDF/archive vendor,
ảnh riêng, `.elf` hay bitstream build vào commit; xem `.gitignore`.

Trước khi chụp dữ liệu, chạy `make env` để kiểm tra Python/package/camera/serial/Vivado/Verilator.

Mỗi lần chụp là một `session_id` mới. `create_splits.py` mặc định bắt buộc test/val tách phiên; khi mới có 2 phiên, phải chụp thêm hoặc chấp nhận rõ ràng `--allow-frame-val` (val sẽ rò rỉ phiên, được ghi `val_leak=1`).

## Kết quả RTL đã kiểm chứng

- Verilator chạy `cnn_top` cho 8 ROI test tổng hợp: nhãn, score và **toàn bộ tensor** conv1/pool1/conv2/pool2/gap khớp integer golden (`bit_exact=true`, `tensor_fail=0`).
- 178.416 chu kỳ/ROI (1 MAC, 2 chu kỳ/MAC). Ở 50 MHz tương đương khoảng 3,57 ms tính toán, chưa gồm UART/camera/GUI.
- Mô phỏng UART end-to-end: gói hợp lệ → `5A | ID | LABEL | 00`; checksum sai → `01`; sai length → `02`; gói bị cắt → parser tự timeout/resync rồi nhận gói kế tiếp; cả PRESENT và MISSING.
- Đã nạp bitstream LED và CNN thử qua JTAG; người dùng xác nhận cả LED blink lẫn hai ROI CNN thử đều đạt. Không dùng số liệu bài thử làm số liệu toàn hệ thống camera/PS.

## Cấu trúc

```text
config/roi.json               ROI cố định + cấu hình camera/serial
data/raw/{present,missing}/   ảnh gốc theo phiên
data/metadata.csv             nguồn chuẩn: nhãn, phiên, đường dẫn raw/ROI
data/roi_32/                  ROI grayscale 32×32
data/roi/{train,val,test}/    split đã copy, dùng cho train/eval
data/splits/{train,val,test}.csv + summary.json
scripts/                      capture → preprocess → split → train → quantize → golden → UART
models/                       checkpoint FP32, cấu hình INT8, trọng số .mem, params .svh
tb/vectors/                   ROI .hex, expected.csv, intermediate .npz
tb/tb_cnn.cpp                 Testbench Verilator cho CNN
tb/tb_uart.cpp                Testbench Verilator cho UART end-to-end
rtl/                          CNN, UART, packet parser, top
                              (kế hoạch thêm: cam_xclk, dvp_capture, roi_preproc, axi_regs)
sw/ps_app/                    phần mềm PS: SCCB init OV2640, dump SD, command loop
results/                      metrics, confusion matrix, latency, waveform, video
docs/                         requirements, architecture, quantization spec, test plan, log
docs/board/                   datasheet/sơ đồ board皓月 (đĩa 野火 13GB: gitignore)
```

## Nhãn và giao thức

- `PRESENT = 0`, `MISSING = 1`. Hòa score FC → `PRESENT`.
- **Chế độ chính (plan v2.0):** PS↔PC qua UART CH340 onboard với gói lệnh `INIT / SET_ROI / SNAP / CHECK / STATUS` (khóa chi tiết khi triển khai, xem plan mục C1); PS↔PL qua AXI-Lite regs + DMA frame → DDR.
- **Chế độ dự phòng (webcam → UART ROI feed):** UART 115200 8N1, gói PC→FPGA: `A5 5A | 01 | FRAME_ID | 04 00 | 1024 byte ROI | CHECKSUM` (checksum = tổng `TYPE..PAYLOAD` mod 256). Reply 4 byte: `5A | FRAME_ID | LABEL | STATUS`; status `0=OK`, `1=CHECKSUM_ERROR`, `2=LENGTH_ERROR`, `3=BUSY`, `0xFF=FPGA_ERROR`. Ảnh gửi theo raster row-major, hàng trước cột sau.

Chi tiết: [`docs/architecture.md`](docs/architecture.md), [`docs/quantization_spec.md`](docs/quantization_spec.md).

## Chế độ dashboard

```bash
# Suy luận thật trên FPGA
python scripts/dashboard.py --mode fpga --port /dev/ttyUSB0

# Kiểm tra golden integer trên PC (không phải FPGA; UI ghi rõ)
python scripts/dashboard.py --mode golden
```

## Kiểm thử

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m py_compile scripts/*.py
```

Test hiện có: ROI/resize/rounding/conv integer/protocol packet, split theo phiên (kể cả 2 phiên), integration test đầy đủ tới `compare_rtl.py`, và nếu có Verilator thì build/chạy RTL + UART simulation và so tensor với golden. Các test RTL cần Verilator ≥5; Yosys/Vivado không bắt buộc cho test này.

## Giới hạn phải nêu trong báo cáo

- Chỉ một ROI cố định, một loại linh kiện; không phát hiện mọi lỗi PCB.
- Đã có demo tích hợp camera→PS preprocess→CNN PL→HDMI cho ba ROI. Model preview đạt 90,6% trên test split 138 mẫu; cần mở rộng phiên chụp và đánh giá độc lập trước khi khẳng định chất lượng tổng quát.
- Sau power-cycle cần nạp lại bitstream CNN+HDMI qua JTAG và chạy ứng dụng. Luồng UVC ESP32-S3 đôi khi cần reset USB sau khi mở stream lần thứ hai.
- Không dùng PC để suy luận trong chế độ FPGA; dashboard `golden` được dán nhãn riêng. Nếu demo ở chế độ dự phòng webcam→UART phải ghi rõ, không gọi là camera→FPGA realtime.
