# Architecture

## 1. Luồng hệ thống (plan v2.0 — OV2640 DVP)

```text
PCB + gá + đèn
      │
      ▼
OV2640 (DVP 20 chân, YUV422 VGA) ◄── SCCB init từ PS (EMIO GPIO 54/55)
      │
      ▼
PL (data plane)
┌─────────────────────────────────────────────────────────────┐
│ cam_xclk → dvp_capture (tách byte Y) → roi_preproc          │
│            (crop 64×64 theo regs, mean 2×2 → 32×32)         │
│                              │                              │
│                        input_ram (32×32)                    │
│                              │                              │
│                     cnn_controller                          │
│            ┌──────────────┬──┴───────────┐                  │
│            ▼              ▼              ▼                  │
│        conv_engine     relu_pool      gap_fc                │
│            │              │              │                  │
│      weight_rom ×6    feature RAM    score[2] → label       │
│                                                    │        │
│ axi_regs (ROI/start/status/label) ◄───────────────┘        │
│ frame_writer/VDMA → DDR (frame/ROI/tensor)                  │
└─────────────────────────────────────────────────────────────┘
      │                              │
      ▼                              ▼
PS (control plane): init OV2640 · đọc DDR · ghi SD card (FatFS)
                    · UART CH340 ↔ PC (INIT/SET_ROI/SNAP/CHECK)
      │
      ▼
PC dashboard: ảnh + PRESENT/MISSING + latency · thu dataset · train/eval
```

PL tự capture → preprocess → CNN hoàn toàn trong FPGA; PS chỉ điều khiển và dump dữ liệu; PC không chạy CNN trong chế độ FPGA. Chế độ `golden` của dashboard chạy integer model trên PC và được dán nhãn rõ.

**Dự phòng:** webcam → PC preprocess → UART ROI feed (`uart_rx → packet_parser → input_ram`) với cùng CNN — dùng khi camera/DVP chưa chạy được; phải ghi rõ chế độ demo, không gọi là camera→FPGA realtime.

## 2. CNN và kích thước tensor

| Lớp | Input | Trọng số | Output | Ghi chú |
|---|---|---|---|---|
| conv1 | 1×32×32 uint8 | 4×1×3×3 int8, bias 4×int32 | 4×30×30 int8 | VALID, stride 1, cross-correlation |
| relu1 | 4×30×30 | — | 4×30×30 | clamp `[0,127]` |
| pool1 | 4×30×30 | — | 4×15×15 | max 2×2, stride 2 |
| conv2 | 4×15×15 int8 | 8×4×3×3 int8, bias 8×int32 | 8×13×13 int8 | VALID, stride 1 |
| relu2 | 8×13×13 | — | 8×13×13 | clamp `[0,127]` |
| pool2 | 8×13×13 | — | 8×6×6 | bỏ hàng/cột cuối (VALID) |
| gap | 8×6×6 | — | 8 int8 | tổng 36 giá trị rồi requant |
| fc | 8 int8 | 2×8 int8, bias 2×int32 | 2×int32 | argmax, hòa → PRESENT |

MAC/ROI: `30×30×4×9 + 13×13×8×4×9 + 2×8 = 129.760`. Một MAC → khoảng 129.760 chu kỳ cộng overhead; ở 50 MHz xấp xỉ 2,6 ms, chưa tính UART.

## 3. Ánh xạ bộ nhớ dự kiến

| Vùng | Kích thước | Nội dung |
|---|---:|---|
| input | 1.024 B | ROI uint8 |
| conv1/relu1 | 3.600 B | 4×30×30 int8 |
| pool1 | 900 B | 4×15×15 int8 |
| conv2/relu2 | 1.352 B | 8×13×13 int8 |
| pool2 | 288 B | 8×6×6 int8 |
| gap | 8 B | 8 int8 |
| weights | 340 B + bias 56 B | ROM int8/int32 |
| params | M/S, scale | package `.svh` sinh tự động |

Tổng feature RAM khoảng 6,1 KB, đủ nhỏ để dùng BRAM nội bộ. RTL dùng một MAC tái sử dụng; chỉ nâng 2–4 MAC sau khi bit-exact và timing đạt.

## 4. Giao tiếp

### 4.1 PS↔PC (chính — UART CH340 115200 8N1)

Gói lệnh (khóa chi tiết khi triển khai, xem plan mục C1): `INIT`, `SET_ROI x0 y0`, `SNAP` (lưu ROI 64×64 + tensor 32×32 ra SD), `CHECK` (trả `label, frame_id, latency`), `STATUS`. Metadata ghi kèm `metadata.csv` trên SD.

### 4.2 PS↔PL

- AXI-Lite regs: `ROI_X0, ROI_Y0, CTRL, LABEL, FRAME_ID, ERR`.
- Ảnh/tensor: PL ghi DDR qua AXI HP (VDMA hoặc `frame_writer`), PS đọc và ghi SD.

### 4.3 Dự phòng — gói gửi ảnh UART (webcam → PC → PL)

| Trường | Byte | Giá trị |
|---|---:|---|
| SYNC | 2 | `A5 5A` |
| TYPE | 1 | `01` |
| FRAME_ID | 1 | 0..255, tăng mỗi lần kiểm tra |
| LENGTH | 2 | `04 00` big-endian |
| PAYLOAD | 1024 | uint8 row-major |
| CHECKSUM | 1 | `sum(TYPE..PAYLOAD) mod 256` |

**Reply (dự phòng):** `5A | FRAME_ID | LABEL | STATUS`

- LABEL: `0=PRESENT`, `1=MISSING`; chỉ có nghĩa khi STATUS=0.
- STATUS: `0=OK`, `1=CHECKSUM_ERROR`, `2=LENGTH_ERROR`, `3=BUSY`, `0xFF=FPGA_ERROR`.

Thời gian truyền lý tưởng 1024 byte ở 115200 8N1: 88,9 ms. Reply không có checksum; đây là kiểm tra lỗi truyền cơ bản, không phải bảo mật.

### 4.4 Interface nội bộ RTL

```systemverilog
input  logic        in_valid;
input  logic [9:0]  in_addr;
input  logic [7:0]  in_data;
input  logic        start;
output logic        busy;
output logic        done;
output logic [7:0]  label;
output logic signed [31:0] score0;
output logic signed [31:0] score1;
output logic        error;
output logic        dbg_valid;
output logic [2:0]  dbg_tensor;
output logic [15:0] dbg_index;
output logic signed [31:0] dbg_value;
```

`dbg_*` phát tensor trong lúc ghi để testbench so từng phần tử với golden, không chỉ so nhãn.

## 5. Điều khiển

FSM dự kiến:

```text
IDLE → LOAD (đợi 1024 byte) → CONV1 → POOL1 → CONV2 → POOL2 → GAP → FC → DONE → IDLE
```

- `start` khi đủ ảnh; `busy` chặn `start` mới; `done` xung một chu kỳ.
- Reset/restart giữa 2 ROI phải xóa accumulator, con trỏ và output.
- `frame_id` được giữ ở tầng protocol, không đi vào CNN.
- Lỗi checksum/length → reply lỗi, không chạy CNN.

## 6. Thanh ghi/trọng số

`quantize_export.py` sinh:

- `models/conv1_w.mem`, `conv2_w.mem`, `fc_w.mem`: int8 hex 2 chữ số, thứ tự `OC,IC,KH,KW` (FC: `OC,IC`).
- `models/conv1_b.mem`, `conv2_b.mem`, `fc_b.mem`: int32 hex 8 chữ số.
- `models/model_int8_config.json`: scale, zero-point, M/S, shape, thứ tự, công thức.
- `models/model_int8_params.sv`: package `cnn_params_pkg` chứa M/S cho conv1/conv2/gap.

## 7. Latency

```text
T_total = T_capture(DVP) + T_preprocess(PL) + T_inference(PL) + T_control/UI(PS/PC)
```

Ghi rõ từng thành phần vào `results/results.csv`. Không dùng cycles RTL để tuyên bố “camera realtime”; chế độ dự phòng webcam→UART phải được ghi nhãn riêng.

## 8. Hiện trạng RTL

| File | Chức năng | Kiểm chứng |
|---|---|---|
| `cnn_math_pkg.sv` | requant/ReLU integer dùng chung | qua RTL vs golden |
| `mac_unit.sv` | 8-bit unsigned/signed × int8, acc int32, load bias | toàn mạng bit-exact |
| `input_ram.sv`, `feat_ram.sv` | buffer sync-read, write port | toàn mạng bit-exact |
| `weight_rom.sv` | `$readmemh` 6 file `.mem` | toàn mạng bit-exact |
| `conv_engine.sv` | Conv1/Conv2, 1 MAC, quét kernel/channel | toàn tensor khớp |
| `pool_engine.sv` | MaxPool 2×2 cho pool1/pool2 | toàn tensor khớp |
| `gap_fc.sv` | GAP int32 + FC int32 + argmax | score/nhãn khớp |
| `cnn_top.sv` | controller 2 Conv → 2 Pool → GAP/FC | 8/8 ROI bit-exact |
| `uart_rx.sv`, `uart_tx.sv` | 8N1, `CLKS_PER_BIT` tham số | mô phỏng UART |
| `packet_parser.sv` | sync/length/checksum, timeout/resync, ghi input RAM | valid + checksum + length + recovery |
| `top.sv` | UART → CNN → reply 4 byte, BUSY/error | mô phỏng end-to-end (valid/checksum/length/recovery) |

`models/model_int8_params.sv` sinh từ quantization; compile RTL với `-I<model_dir>` và macro `WEIGHT_DIR` trỏ tới thư mục chứa `.mem`.

Chu kỳ mô phỏng hiện tại: **178.416 cycles/ROI** (1 MAC, 2 cycles/MAC). Ở 50 MHz ≈ 3,57 ms. Chưa có synthesis nên không có LUT/FF/BRAM/DSP/Fmax.

## 9. Quyết định thiết kế

- Một ROI cố định, không dò toàn bo → giảm computation và dễ kiểm chứng.
- Không softmax trên FPGA: so sánh 2 score int32.
- Symmetric int8, zero-point 0 → datapath đơn giản, dễ bit-exact.
- Golden integer là nguồn chân lý; RTL chỉ được coi là đúng khi khớp từng tensor.
- Chưa tối ưu song song trước khi timing/tài nguyên và bit-exact đạt.
