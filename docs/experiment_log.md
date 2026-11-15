# Experiment Log

## 2026-10-25 — Khởi tạo repo và pipeline phần mềm

**Môi trường**

- Linux, Python 3.10.12, venv `.venv`.
- numpy 1.26.4, opencv-python 4.10.0.84, torch 2.4.1+cpu, scikit-learn 1.5.2, pyserial 3.5, pytest 8.3.3.
- Camera hệ thống nhận `/dev/video0`, `/dev/video1` (chưa xác nhận ảnh PCB thật).
- Chưa có Vivado trong PATH; có Verilator 5.050 và Yosys để kiểm tra RTL sau này.
- Chưa xác nhận board XC7Z020, cổng nạp và USB-UART.

**Đã làm**

- Cấu trúc repo, config ROI normalized + pixel, metadata schema.
- `capture.py` (chọn ROI, burst, khóa exposure/focus), `preprocess.py`, `create_splits.py` (session-disjoint, cảnh báo val leak).
- Baseline template matching, Tiny CNN FP32 đúng kiến trúc 4/8 kênh.
- INT8 PTQ per-tensor symmetric, M/S, `.mem`, config JSON, golden integer, test vector, `compare_rtl.py`.
- UART protocol, `send_roi.py`, dashboard `fpga`/`golden`.
- 16 test tự động, gồm integration test end-to-end trên dữ liệu tổng hợp.

**Kiểm chứng tổng hợp (48 ROI, 6 phiên, task tổng hợp dễ)**

| Bước | Kết quả |
|---|---|
| Baseline template NCC | val/test balanced accuracy 1.000 |
| Tiny CNN FP32, 32 train / 8 val / 8 test | val/test balanced accuracy 1.000; test 8/8 |
| INT8 golden | test balanced accuracy 1.000; FP32/INT8 label agreement 1.000 |
| `compare_rtl` với CSV giả lập từ golden | 8/8 PASS, `bit_exact=true` |
| pytest | 16 passed |

Các số trên chỉ xác nhận toolchain, **không phải** kết quả trên PCB thật và không dùng để tuyên bố độ chính xác đề tài.

**Vấn đề / quyết định**

- OpenCV resize `INTER_AREA` và version được khóa để ảnh gửi FPGA ổn định giữa dataset/inference.
- Val mặc định phải tách phiên; với 2 phiên phải dùng `--allow-frame-val` và ghi rõ rò rỉ.
- RTL CNN + UART đã triển khai và mô phỏng với Verilator; golden và đặc tả số học đã khóa để RTL bám theo.
- Chưa chạy Vivado → chưa có LUT/FF/BRAM/DSP/Fmax.

**Bước tiếp theo**

1. Xác nhận board Zynq, nạp bitstream LED/Hello World, chụp ảnh board và log.
2. Chọn ROI, chụp ≥3 phiên PRESENT/MISSING thật; kiểm tra `results/roi_montage.png` bằng mắt.
3. Chạy baseline + FP32 + INT8 trên dữ liệu thật; ghi metrics vào `results/classification_metrics.csv`.
4. Nếu GATE 1 đạt: chạy regression RTL/UART với model thật; sau đó synthesis/implementation Vivado trên XC7Z020.

## 2026-10-25 — RTL CNN và UART mô phỏng bit-exact

**Đã làm**

- `cnn_math_pkg`, `mac_unit`, `input_ram`, `feat_ram`, `weight_rom`, `conv_engine`, `pool_engine`, `gap_fc`, `cnn_top`.
- `uart_rx`, `uart_tx`, `packet_parser`, `top` (reply 4 byte, BUSY/error, chặn ghi input RAM khi CNN busy).
- Testbench Verilator: `tb_cnn.cpp` xuất toàn bộ tensor; `tb_uart.cpp` bắt tay UART với `CLKS_PER_BIT=8`.
- Script `run_rtl_sim.py`, `run_uart_sim.py`; `compare_rtl.py` thêm `--tensor-dir`.

**Kết quả mô phỏng (model + 8 ROI tổng hợp)**

| Kiểm tra | Kết quả |
|---|---|
| 8 ROI qua `cnn_top` | 8/8 PASS, `bit_exact=true`, `tensor_fail=0` |
| Tensor conv1/pool1/conv2/pool2/gap | khớp từng phần tử |
| Cycles/ROI | 178.416 (1 MAC, 2 cycles/MAC) |
| UART valid packet (PRESENT/MISSING) | reply đúng `5A | ID | LABEL | 00` |
| UART checksum sai | reply status `01` |
| UART length sai | reply status `02` |
| UART gói bị cắt | parser timeout/resync, gói kế tiếp trả đúng |
| pytest sau khi thêm RTL/UART | 16 passed |

**Còn thiếu**

- Synthesis/implementation Vivado trên XC7Z020: LUT/FF/BRAM/DSP/WNS/Fmax.
- Đo UART thật (CLKS_PER_BIT=434 ở 50 MHz) và board bring-up.
- Dataset PCB thật, GATE 1.

## 2026-10-27 — Đổi hướng: camera OV2640 DVP + PL preprocess + PS control

**Quyết định**

- Webcam USB → **OV2640 cắm cổng DVP 20 chân** của board 皓月; PL tự capture → crop/gray/resize 32×32 → CNN.
- **PS (baremetal/Vitis)** làm control plane: init camera qua SCCB (bit-bang PS GPIO EMIO 54/55 → chân `I2C3_SCL/SDA = T17/R18`), nhận frame từ DDR, dump tensor/ROI ra **SD card**, giao tiếp PC qua CH340 onboard.
- Dataset lấy tensor 32×32 dump từ chính đường PL → train khớp bit inference; Python twin chỉ để test RTL offline.
- Giữ nguyên đường webcam→UART ROI feed (`packet_parser`, `send_roi.py`) làm **dự phòng**.
- Plan viết lại thành v2.0 (hiện trạng + lịch R1–R8); đồng bộ README, requirements, architecture, test_plan.

**Tài nguyên đĩa 野火 (`docs/board/A盘（资料盘）/`, 13GB — đã gitignore)**

- Ví dụ PS (Vivado 2018.3/SDK): `sccb_init.c`, `vdma_api.c`, BD `ov5640_to_lcd` (DVP→VDMA→DDR), `26/27 *_gray`, `29_*_take_photo` (ghi BMP vào SD/FatFS), `6_uart_interrupt`, `15_bram`, `16_axi_ddr_test`, `17_axi_dma`, `9_fsbl`.
- Sách PL/PS/Linux guide, bảng pin `.xls` → XDC, sơ đồ, ảnh boot test nhanh.
- Module materials chỉ có OV5640/OV7725 — **không có gì cho OV2640**.

**Rủi ro đã ghi nhận**

- OV2640 phải tự dựng bảng register init (tham khảo cộng đồng) và tự xác minh chân với cổng DVP; fallback OV5640/OV7725 nếu bring-up fail (đủ tài liệu trong đĩa).
- Ví dụ build bằng Vivado 2018.3/SDK → cần migrate nếu dùng Vivado mới/Vitis.
- Chưa có ảnh thật từ camera; chưa viết `dvp_capture/roi_preproc` trước GATE 0b.
