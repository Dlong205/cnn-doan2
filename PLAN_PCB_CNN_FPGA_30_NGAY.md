# KẾ HOẠCH — KIỂM TRA THIẾU LINH KIỆN PCB BẰNG TINY CNN TRÊN FPGA

**Phiên bản:** 2.0 — 27/10/2026 (thay thế v1.0 ngày 25/10/2026)
**Đề tài đăng ký:** Thiết kế hệ thống kiểm tra lỗi thiếu linh kiện trên bo mạch PCB sử dụng mạng CNN và FPGA.
**Phần cứng mục tiêu:** Board 野火皓月 Zynq-7000 **XC7Z020** + camera **OV2640 đầu 18 chân** nối từng tín hiệu bằng dây tới cổng DVP của board.
**Mục tiêu:** Demo một vị trí linh kiện PASS/FAIL. FPGA (PL) tự bắt ảnh từ camera, tiền xử lý ROI và tính toàn bộ Tiny CNN; PS làm control plane (init camera, điều khiển, dump dữ liệu); PC chỉ giao diện/thu dataset.

**Thay đổi lớn so với v1.0:**
1. Webcam USB → **OV2640 nối từng tín hiệu tới DVP board bằng dây đúng chân và điện áp** (không qua PC).
2. Tiền xử lý crop/gray/resize **chuyển từ PC sang PL**.
3. **PS tham gia** (baremetal/Vitis): init camera qua SCCB/EMIO, nhận frame từ DDR, dump ra SD card, giao tiếp PC qua UART CH340 onboard.
4. Dataset thu từ **chính đường PL preprocess** (tensor 32×32 dump từ board) → train khớp bit với inference.

> **Cam kết phạm vi (giữ nguyên v1.0):** Không hứa phát hiện mọi lỗi PCB, không làm băng chuyền, không nhận dạng cực nhỏ từ ảnh toàn bo, không dùng YOLO, không tích hợp ML-KEM/PUF, không chạy CNN trên PC rồi chỉ gửi nhãn sang FPGA.

---

## 0. Trạng thái hiện tại (cập nhật 29/10/2026)

| Hạng mục | Trạng thái |
|---|---|
| Cấu trúc repo, config ROI, metadata schema | **Xong** |
| `capture.py`, `preprocess.py`, `create_splits.py` (split theo phiên) | **Xong** — sẽ mở rộng cho nguồn OV2640/SD |
| Baseline template matching | **Xong** |
| Tiny CNN FP32 (đúng kiến trúc 4/8 kênh) | **Xong** |
| Quantize INT8 PTQ, `.mem`, config JSON, golden integer | **Xong** |
| Test vector + `compare_rtl.py` | **Xong** |
| UART protocol + `send_roi.py`, dashboard | **Xong** — giữ làm **phương án dự phòng** |
| RTL CNN (`rtl/`) bit-exact với golden (Verilator, 8 ROI, đủ tensor) | **Xong** — 178.416 chu kỳ/ROI (1 MAC, 2 chu kỳ/MAC) |
| RTL UART + packet parser (mô phỏng end-to-end) | **Xong** |
| 16 pytest (pipeline + RTL/UART sim) | **Xong** |
| Bring-up board皓月, nạp bitstream thật | **JTAG + LED blink + hai ROI CNN PL thử đã xác nhận trên board** |
| Camera OV2640: init, DVP capture, PL preprocess | **Chưa** |
| Phần mềm PS (init cam, dump SD, command loop) | **Chưa** |
| Dataset PCB thật | **Chưa** |
| Vivado synthesis/implementation (LUT/FF/BRAM/DSP/Fmax) | **Đã chạy cho bài thử CNN dùng dữ liệu nhân tạo; chưa chạy hệ thống camera hoàn chỉnh** |

**Ghi chú camera/UART:** Module thực tế là OV2640 **18 chân**, được nối từng tín hiệu bằng dây tới cổng board **20 chân** theo bảng người dùng gửi; không có adapter nguyên khối. Cần đo nguồn, mức I/O và xác nhận thứ tự chân vật lý trước khi điều khiển camera. Schematic được gửi có oscillator 12 MHz riêng, nhưng chưa xác nhận module thực tế trùng schematic. CH340 hiện nối vào **PL**, nên không thể dùng để đọc stdout của chương trình PS. Chi tiết bring-up: [`results/bringup_2026-10-29.md`](results/bringup_2026-10-29.md).

**Tài nguyên tham chiếu sẵn có** (`docs/board/`, đĩa 野火 13GB — *không commit vào git*):
- Ví dụ PS đầy đủ (Vivado 2018.3/SDK): `sccb_init.c` (SCCB bit-bang EMIO GPIO 54/55), `vdma_api.c`, BD DVP→VDMA→DDR (`ov5640_to_lcd`), `26/27 *_gray`, `29_*_take_photo` (ghi BMP vào SD/FatFS), `6_uart_interrupt`, `15_bram`, `16_axi_ddr_test`, `17_axi_dma`, `9_fsbl`.
- Sách *PL/PS/Linux实战指南*, bảng pin map `.xls` (dùng cho XDC), sơ đồ nguyên lý, ảnh boot test nhanh.
- Module materials chỉ có **OV5640/OV7725** — không có gì cho OV2640 (xem mục F).

---

## A. Mục tiêu, tiêu chí nghiệm thu và giả định

### A1. Mức bắt buộc (MVP)

1. OV2640 đầu 18 chân nối từng tín hiệu bằng dây đã xác minh tới cổng DVP 20 chân của 皓月, cấu hình qua SCCB từ PS, xuất ảnh YUV422 (khuyến nghị VGA 640×480).
2. PL bắt frame DVP, **cắt ROI 64×64 theo toạ độ đăng ký**, lấy kênh Y (grayscale), trung bình 2×2 → **32×32 uint8** — hoàn toàn trong PL.
3. Chỉ định **một ROI** tại một vị trí linh kiện bắt buộc; dữ liệu `PRESENT`/`MISSING` được dump từ board qua SD card.
4. Huấn luyện Tiny CNN trên dữ liệu OV2640 thật, đánh giá trên phiên chụp tách biệt. Có golden integer + xuất `.mem`.
5. PL suy luận toàn bộ CNN từ ảnh camera (không nhận ROI từ PC trong chế độ demo chính). PS chỉ điều khiển và hiển thị kết quả qua PC.
6. Báo cáo synthesis/implementation: LUT, FF, BRAM, DSP, Fmax/WNS, số chu kỳ, độ trễ end-to-end (capture→kết quả).
7. Demo ổn định nhiều lần liên tiếp; có video dự phòng.

### A2. Mục tiêu đánh giá (không cam kết kết quả)

- Balanced Accuracy ≥90% trên ảnh test tách phiên chụp; nếu thấp hơn, báo cáo trung thực.
- Bit-exact: RTL khớp golden integer trên ≥20 ROI, ưu tiên 100 ROI.
- Độ trễ nút Kiểm tra → kết quả: mục tiêu <1 giây, đo thật.
- 30 lượt chạy liên tiếp không treo/mất đồng bộ.
- Fit XC7Z020 và đạt timing ở clock mục tiêu.

### A3. Giả định / điều phải xác nhận sớm

- Có module camera **OV2640 đầu 18 chân** nối bằng dây; cần xác minh từng chân tín hiệu tới cổng cam 20 chân 皓月, mức I/O, nguồn và oscillator/XCLK. Nếu dây nối không an toàn hoặc khó xác minh, cân nhắc OV5640 đúng đầu cắm — đĩa 野火 hỗ trợ đầy đủ (xem F).
- Đã cài Vivado tương thích; ví dụ tham chiếu build bằng **Vivado 2018.3/SDK** — nếu dùng Vivado 2020.2+/Vitis phải migrate (BD thường mở lại được; SDK → Vitis app).
- CH340 người dùng đang dùng nối **PL**, không nối PS. Đường PC↔PS dự kiến trong các mục sau chưa được đấu/kiểm chứng; phải chọn nối lại UART PS hoặc làm cầu PL↔PS trước khi dùng giao thức PS.
- SCCB của camera đi qua **PS GPIO EMIO** tới chân PL `I2C3_SCL/SDA = T17/R18` (khớp `SCCB_SCL=54/SCCB_SDA=55` trong `sccb_init.c`); xác nhận lại trên nguyên lý/schematic.
- Có PCB 5×5 cm + cặp trạng thái PRESENT/MISSING thật (linh kiện tháo được hoặc 2 bo tương đương).

---

## B. Hệ thống mục tiêu

```text
PCB 5×5 cm + gá + đèn cố định
        |
        v
OV2640 (module 18 chân nối từng dây tới DVP 20 chân, YUV422 VGA) <── SCCB init từ PS (EMIO GPIO)
        |
        v
PL (data plane): XCLK → dvp_capture → roi_preproc (crop 64×64 theo regs,
                 lấy Y, mean 2×2 làm tròn xác định) → 32×32 → Input RAM
                 → CONV1 → ReLU → MaxPool → CONV2 → ReLU → MaxPool
                 → GAP → FC(2) → argmax → label (LED + AXI-Lite regs)
        |                          |
        | frame/ROI window         | label, status
        v                          v
PS (control plane): init OV2640 · nhận frame từ DDR (VDMA/AXI) · ghi SD card
                    · nhận lệnh PC qua UART CH340 (INIT/SET_ROI/SNAP/CHECK)
        |
        v
PC: dashboard (ảnh, PRESENT/MISSING, latency) · thu dataset từ SD · train/eval
```

**Phân chia trách nhiệm:**
- **PL:** toàn bộ data plane — sinh XCLK, bắt DVP, tiền xử lý ROI, CNN, ghi frame/ROI xuống DDR, cung cấp thanh ghi điều khiển/kết quả. Toàn bộ tính toán ảnh nằm ở FPGA.
- **PS (baremetal):** control plane — khởi tạo camera (SCCB bit-bang qua EMIO, bảng register OV2640 tự dựng), cấu hình VDMA/địa chỉ DDR, lưu frame/tensor vào SD (FatFS, theo mẫu `29_*_take_photo`), giao tiếp PC qua UART CH340. **PS không tính CNN, không preprocess ảnh.**
- **PC:** UI + dataset + huấn luyện. Không preprocess cho inference, không suy luận trong chế độ FPGA.

### B1. Mạng CNN cố định (giữ nguyên v1.0)

```text
Input 32×32×1 (uint8)
  ├─ Conv3×3 VALID, 4 filters  → 30×30×4
  ├─ ReLU                     → 30×30×4
  ├─ MaxPool2×2 stride2       → 15×15×4
  ├─ Conv3×3 VALID, 8 filters  → 13×13×8
  ├─ ReLU                     → 13×13×8
  ├─ MaxPool2×2 stride2       →  6×6×8
  ├─ Global Average Pooling   →  8
  └─ FC                      →  2 scores (PRESENT/MISSING)
```

- Trọng số (không kể bias): `4×1×3×3 + 8×4×3×3 + 2×8 = 340`. MAC/ROI: `129.760`.
- ROM/BRAM cho trọng số; input/feature map trong BRAM. Không Softmax trên FPGA; hòa score → `PRESENT`.
- Không tối ưu khi chưa bit-exact. Conv1 lỗi thì chưa ghép Conv2.

### B2. Đặc tả số học (khóa trước khi viết RTL)

**CNN (giữ nguyên v1.0):** input uint8 raster-scan; weights int8; accumulator int32; requant `round(acc * multiplier / 2^shift)` với hệ số cố định từ Python; ReLU→clamp; Pool lấy max; GAP cộng đủ độ rộng rồi chia 36 làm tròn xác định; Python xuất golden integer kèm tensor từng lớp.

**Tiền xử lý PL (mới — phải khóa):**
1. Dòng pixel YUV422 trên DVP 8-bit: **lấy byte Y** (bỏ byte U/V) → grayscale, không cần RGB→gray.
2. Cửa sổ crop **64×64** tại toạ độ `(x0, y0)` lấy từ thanh ghi AXI-Lite (toạ độ pixel trong frame VGA, chẵn).
3. Resize 32×32 bằng **trung bình nguyên của khối 2×2**: `out = (a+b+c+d+2) >> 2` (làm tròn up-half). Đây là phép duy nhất được phép — không thay đổi sang bilinear.
4. **Python twin bit-exact** (`scripts/preprocess_pl.py` hoặc mở rộng `preprocess.py`) mô phỏng đúng phép trên để kiểm thử RTL offline; khi chạy thật, dataset lấy tensor 32×32 dump từ PL nên luôn khớp.

### B3. Chuẩn bị dữ liệu

- **PRESENT/MISSING** thật tại cùng ROI; không dùng băng dính che giả khi chốt đánh giá.
- Thu ≥2–3 phiên độc lập (tháo/đặt lại PCB, lệch vị trí nhỏ, sáng hợp lý); mỗi phiên là một `session_id`; ghi `board_id`, `session_id`, `timestamp`, `label`, `roi_id`, `camera_setting`.
- **Nguồn dữ liệu:** PS ghi vào SD: (a) ROI window 64×64 (Y) để xem/debug, (b) tensor 32×32 để train, (c) optional ảnh preview/BMP. Tên file theo phiên + nhãn.
- Split train/val/test **tách phiên** (giữ nguyên `create_splits.py`); augmentation nhẹ như v1.0.
- Mốc ban đầu: 100–200 ROI/nhãn. Test cuối bằng phiên chụp hoàn toàn mới.

---

## C. Giao diện phần mềm/phần cứng

### C1. PS↔PC (UART CH340, 115200 8N1)

Gói lệnh text hoặc binary đơn giản (khóa khi triển khai, ghi vào README):

| Lệnh | Ý nghĩa |
|---|---|
| `INIT` | init camera, bắt đầu stream |
| `SET_ROI x0 y0` | đặt toạ độ crop (ghi xuống PL regs) |
| `SNAP` | chụp 1 frame: lưu ROI 64×64 + tensor 32×32 ra SD, trả ACK |
| `CHECK` | kích hoạt PL CNN trên frame hiện tại, trả `label, frame_id, latency` |
| `STATUS` | trạng thái cam/PL |

Metadata được PS ghi kèm vào file `metadata.csv` trên SD; PC nhập về sau mỗi phiên.

### C2. PS↔PL

- **AXI-Lite regs:** `ROI_X0, ROI_Y0, CTRL (start/status), LABEL, FRAME_ID, ERR`.
- **Dữ liệu ảnh:** PL ghi ROI window/tensor/frame Y xuống **DDR qua AXI HP** (VDMA hoặc DMA tự viết); PS đọc và ghi SD. Địa chỉ buffer do PS khởi tạo.
- Giữ nguyên interface nội bộ CNN: `in_valid/in_ready/in_data[7:0]` (1024 pixel), `start`, `out_valid/out_label/done/error` — nay do `roi_preproc` cấp phát thay cho `packet_parser`.

### C3. Dự phòng (giữ nguyên đường v1.0)

Giữ nguyên `uart_rx/packet_parser/top` + giao thức `A5 5A | 01 | FRAME_ID | 04 00 | 1024 byte | CHECKSUM`, reply `5A | ID | LABEL | STATUS`, và `send_roi.py` — dùng khi camera/DVP chưa chạy được (demo fallback, hoặc test CNN không cần camera). Trong báo cáo phải ghi rõ chế độ nào đang demo.

---

## D. Kiến trúc RTL/PS và tiêu chí xong

### D1. Module RTL

| File | Nhiệm vụ | Test độc lập |
|---|---|---|
| `cam_xclk.sv` *(mới)* | sinh XCLK ~24 MHz cho cam (ODDR) | đo tần số |
| `dvp_capture.sv` *(mới)* | nhận PCLK/VS/HS/D[7:0], tách byte Y, ra pixel-stream | TB pixel-stream tổng hợp, sai sync |
| `roi_preproc.sv` *(mới)* | crop 64×64 theo regs, mean 2×2 → 32×32 | **bit-exact với Python twin** |
| `axi_regs.sv` *(mới)* | thanh ghi AXI-Lite điều khiển/kết quả | đọc/ghi từng reg |
| `frame_writer.sv` *(mới)* hoặc VDMA IP | ghi frame/ROI xuống DDR | đối chiếu DDR |
| `mac_unit.sv`, `conv_engine.sv`, `pool_engine.sv`, `gap_fc.sv`, `input_ram.sv`, `feat_ram.sv`, `weight_rom.sv`, `cnn_top.sv` | **Giữ nguyên** (đã bit-exact) | đã có |
| `uart_rx/tx.sv`, `packet_parser.sv`, `top.sv` | Giữ — giao diện dự phòng UART | đã có |

Test bắt buộc mới: timing DVP (PCLK domain, CDC sang clock hệ thống), thứ tự byte YUV422, crop đúng cửa sổ, rounding mean 2×2.

### D2. Phần mềm PS (`sw/ps_app/`)

| Module | Gốc từ | Việc |
|---|---|---|
| `sccb/` | `sccb_init.c` đĩa 野火 | bit-bang SCCB qua EMIO GPIO 54/55 |
| `ov2640_init.c` | **tự dựng** (tham khảo bảng cộng đồng STM32/正点原子; đối chiếu datasheet OV2640) | bảng register: XCLK, YUV422, VGA 640×480 |
| `sd_dump.c` | mẫu `29_*_take_photo` (FatFS) | ghi ROI/tensor/BMP + metadata |
| `cmd_loop.c` | mẫu `6_uart_interrupt` | nhận lệnh PC qua CH340 |
| `vdma_api/` | `vdma_api.c` đĩa 野火 | điều khiển DMA frame → DDR |

### D3. Tái dùng từ đĩa 野火 (`docs/board/A盘（资料盘）/`, không commit)

BD `ov5640_to_lcd` (DVP→VDMA→DDR) làm khung front-end; ví dụ gray (`26/27`) tham khảo chuẩn hoá grayscale; bảng pin `.xls` → file XDC; sách PS guide cho baremetal; `ZYNQ镜像.zip` test boot nhanh. Lưu ý version Vivado 2018.3 của ví dụ.

---

## E. Lịch triển khai còn lại (~22 ngày, có GATE)

### R1 (Ngày 1–2): Toolchain + bring-up board — **GATE 0**

| Việc | Bằng chứng |
|---|---|
| Cài Vivado (+Vitis hoặc SDK theo version); mở 1 project mẫu từ đĩa; nạp bitstream LED/Hello World | Board chạy, DONE LED, log |
| Test UART CH340 (mẫu `6_uart_interrupt`) | PC nhận/ký gửi được |
| Kiểm tra module OV2640: chân cắm, điện áp, xác minh sơ đồ với bảng pin `.xls` | Ảnh module + note chân |

### R2 (Ngày 3–5): Camera bring-up — **GATE 0b**

| Việc | Bằng chứng |
|---|---|
| Port `sccb_init` sang Vitis hiện tại; dựng bảng init OV2640 (YUV422, VGA), xác nhận clock module trước khi cấp XCLK | Đọc lại ID sensor (reg `0x0A/0x0B`) thành công |
| BD DVP→VDMA→DDR (theo mẫu `ov5640_to_lcd`), preview qua HDMI/LCD nếu có | Ảnh thật từ OV2640 trên board |
| Dump 1 frame/ROI về SD (mẫu `29_take_photo`) | File ảnh xem được trên PC |

### R3 (Ngày 6–8): PL preprocess

| Việc | Bằng chứng |
|---|---|
| Khóa phép mean 2×2 + rounding; viết Python twin bit-exact + unit test | Test pass |
| RTL `roi_preproc` (+ `dvp_capture` nếu không dùng IP có sẵn) | TB so sánh từng pixel với twin |

### R4 (Ngày 9–11): Tích hợp data path — **GATE 2**

| Việc | Bằng chứng |
|---|---|
| Ghép dvp_capture → roi_preproc → input_ram → cnn_top; AXI-Lite regs | Waveform + regs đọc đúng |
| PS `cmd_loop` + `sd_dump`; `CHECK` trả nhãn | End-to-end camera→CNN trên board với ≥2 vector PRESENT/MISSING đúng |

### R5 (Ngày 12–14): Dataset thật — **GATE 1**

| Việc | Bằng chứng |
|---|---|
| Gá PCB + đèn; ≥2–3 phiên PRESENT/MISSING; dump tensor 32×32 + ROI 64×64 + metadata qua SD | ≥50 mẫu/nhãn, montage xem bằng mắt |
| `create_splits` tách phiên; baseline template matching | Confusion matrix baseline |
| Train Tiny CNN FP32 (lại trên dữ liệu OV2640) | `model_fp32.pt`, val metrics; **CNN phân biệt được** |

### R6 (Ngày 15–17): INT8 + regression RTL

| Việc | Bằng chứng |
|---|---|
| Quantize INT8 → golden → xuất `.mem` mới | Bảng FP32 vs INT8 |
| Regression 20–100 ROI thật trên Verilator + `compare_rtl` | `bit_exact=true` |
| Nạp weight mới vào FPGA, test CHECK nhiều lần | Kết quả khớp golden trên board |

### R7 (Ngày 18–19): Vivado — **GATE 3**

| Việc | Bằng chứng |
|---|---|
| Synthesis/implementation XC7Z020 | `utilization.csv`, `timing.rpt` (LUT/FF/BRAM/DSP/Fmax/WNS) |
| Đo latency: capture→preprocess→inference→nhãn; robustness (sáng/tối, lệch PCB) | Bảng latency + robustness |

### R8 (Ngày 20–22): Demo + báo cáo — **GATE FINAL**

| Việc | Bằng chứng |
|---|---|
| 30 lượt demo liên tiếp; dashboard ổn định | Bảng 30 lượt |
| Video dự phòng, slide 10–12 trang, báo cáo (kể cả phần fallback webcam nếu đã dùng) | Slide + video |
| Đóng gói Git: source, testbench, `.bit`, `.mem`, trọng số, dữ liệu mẫu | Repo sạch |

**GATE 1 (cuối R5):** nếu CNN không phân biệt được trên dữ liệu camera thật → sửa điều kiện chụp/ROI/dữ liệu, **chưa** chạy tiếp INT8/RTL mới.
**GATE 3 (cuối R7):** nếu full CNN trên PL chưa đạt, không giả vờ hoàn thành; demo phần đã chạy được và ghi rõ phạm vi.

---

## F. Phương án dự phòng (quyết định sớm)

| Tình huống | Thời điểm | Hành động |
|---|---|---|
| **Không mua/bring-up được OV2640** (sai chân, init fail, ảnh rác) | R1–R2 | Chuyển **OV5640/OV7725** — có đủ datasheet + bảng init + ví dụ trong đĩa 野火; kiến trúc PL/PS không đổi vì cùng DVP/SCCB |
| Bảng init OV2640 sai/tìm không được | R2 | Soát lại datasheet chính thức; mượn bảng init từ ví dụ STM32/正点原子 uy tín; nếu vẫn fail → OV5640 |
| Vitis/PS toolchain chậm hoặc lỗi migrate 2018.3 | R2–R4 | SCCB bit-bang chuyển vào **PL** (pure PL, tự viết FSM như phương án cũ); dump ROI qua UART thay SD |
| DVP timing khó ổn định | R3 | Dùng nguyên IP `ov5640_to_lcd` từ đĩa làm front-end, chỉ tap dòng pixel vào `roi_preproc` |
| Camera path fail hoàn toàn | R5+ | **Fallback webcam→UART→CNN** (đã bit-exact sẵn); demo ghi rõ “webcam front-end, CNN trên FPGA”, không gọi là camera→FPGA realtime |
| Ảnh không nét/ROI 32×32 không đủ thông tin | R5 | Đổi vị trí linh kiện (connector/header/1206), đổi góc/khoảng cách/crop |
| CNN không chính xác | R5 | Kiểm tra label/leakage/ánh sáng; đơn giản 1 vị trí; chưa viết thêm RTL |
| INT8 mất mát quá lớn | R6 | Calibrate/QAT hoặc mô hình 1 Conv |
| RTL Conv quá khó | R3–R6 | Thu về 1 Conv, huấn luyện lại trên cùng dataset |
| Gần hết thời gian | R7 | Khóa tính năng, ưu tiên test lại + báo cáo + video |

---

## G. Cấu trúc project Git

```text
pcb-cnn-fpga/
├── README.md
├── PLAN_PCB_CNN_FPGA_30_NGAY.md      # bản này
├── docs/
│   ├── requirements.md · architecture.md · quantization_spec.md
│   ├── experiment_log.md · test_plan.md · report/
│   └── board/                        # datasheet board + (A盘: GITIGNORE)
├── data/ · models/ · results/        # như v1.0
├── scripts/                          # thêm preprocess_pl.py (Python twin)
├── rtl/                              # thêm cam_xclk, dvp_capture, roi_preproc,
│                                     # axi_regs, frame_writer; giữ CNN/UART cũ
├── sw/ps_app/                        # MỚI: sccb/, ov2640_init.c, sd_dump.c,
│                                     # cmd_loop.c, vdma_api/
├── tb/                               # thêm tb_dvp_capture, tb_preprocess
├── fpga/vivado/                      # BD/block design + XDC (không commit build)
└── requirements.txt
```

- **`.gitignore`: thêm `docs/board/A盘（资料盘）/`** (đĩa 13GB) + các zip/gz lớn trong `docs/board/`.
- Nên trích riêng vài file thật sự dùng (`sccb_init.c`, `vdma_api.c`, ảnh mẫu) vào `sw/` hoặc `docs/board/refs/` thay vì commit cả đĩa.

---

## H. Kế hoạch kiểm thử và số liệu bắt buộc

### H1. Testbench RTL

- **DVP capture:** mất khung, byte lệch phase YUV422, VS/HS sai, PCLK gián đoạn, CDC.
- **Preprocess:** toạ độ crop biên, rounding mean 2×2, so bit-exact với Python twin trên frame ngẫu nhiên.
- **MAC/Conv/Quant/Pool/ROM/Controller/Interface/End-to-end:** giữ nguyên mục H1 v1.0 (đã có test).
- **UART fallback:** giữ nguyên test gói sai checksum/length/timeout.

### H2. Bảng kết quả tối thiểu (như v1.0)

| Bộ thử | Accuracy | Precision | Recall MISSING | F1 | Ghi chú |
|---|---:|---:|---:|---:|---|
| Template Matching | | | | | PC, same split |
| Tiny CNN FP32 | | | | | PC, dữ liệu OV2640 |
| Tiny CNN INT8 | | | | | golden integer |
| Tiny CNN INT8 RTL | | | | | FPGA, cùng ROI |

| Thiết kế FPGA | LUT | FF | BRAM36 | DSP | Fmax/WNS | Cycles/ROI | Inference time |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 MAC | | | | | | | |

### H3. Phân biệt latency

`T_total = T_capture + T_preprocess(PL) + T_inference(PL) + T_control/UI(PS/PC)`

- Ghi rõ từng thành phần; không dùng cycles CNN để tuyên bố “camera realtime”.
- Không đo công suất thật thì không tuyên bố điện năng thực nghiệm.

---

## I. Checklist nghiệm thu

- [ ] Board皓月 + module OV2640 (hoặc OV5640 fallback) hoạt động trên cổng DVP.
- [ ] PS init camera thành công; ảnh preview đúng.
- [ ] PL preprocess 32×32 bit-exact với Python twin.
- [ ] Dataset PRESENT/MISSING từ board (tensor dump qua SD), metadata, split tách phiên.
- [ ] Baseline template matching + Tiny CNN FP32 + INT8.
- [ ] Golden integer độc lập; RTL bit-exact ≥20 ROI.
- [ ] Demo camera→CNN trên board 2 trạng thái; 30 lượt liên tiếp ổn định.
- [ ] Số liệu Vivado: LUT/FF/BRAM/DSP/Fmax/WNS + latency end-to-end.
- [ ] Waveform, screenshot, video dự phòng.
- [ ] Báo cáo nêu rõ PL/PS/PC phân chia, chế độ demo (chính/fallback) và hạn chế.
- [ ] Repo sạch (đĩa 13GB không vào git).

---

## J. Việc làm ngay trong ngày 1

1. **Thêm `.gitignore`** cho `docs/board/A盘（资料盘）/` trước khi commit bất cứ thứ gì.
2. Cài/cập nhật Vivado; quyết định version 2018.3 (mở nguyên ví dụ) hay mới (migrate SDK→Vitis).
3. Xác nhận dây nối module OV2640 18 chân tới cổng 20 chân, nguồn, mức I/O và oscillator; nếu không khớp → quyết định chuyển OV5640 đúng cổng.
4. Nạp thử bitstream LED (ví dụ `12_water_led`/`1_zynq_ps_start`), test CH340.
5. Đọc nhanh sách PS guide chương GPIO EMIO/SD/UART; đối chiếu `sccb_init.c` với sơ đồ cam.
6. **Chưa viết `dvp_capture/roi_preproc` khi chưa có ảnh thật từ camera.**

### Dấu hiệu nên đổi hướng ngay

- Module cam không khớp cổng DVP hoặc init fail quá 2 ngày → OV5640/OV7725.
- Ảnh OV2640 không nét ở khoảng cách gá → đổi lens/góc/module (OV5640 có autofocus).
- Không tạo được MISSING thật → PCB thứ hai/module tháo được.
- Vitis migrate mất >2 ngày → pure PL (SCCB trong PL, dump UART).

---

## K. Cách trả lời khi bảo vệ

**Hỏi: Vì sao chọn OV2640?** — Thành thật: dựa trên camera module sẵn có/khả dụng; kiến trúc driver tách sensor khỏi pipeline (SCCB + DVP chuẩn) nên có thể thay OV5640/OV7725 mà không đổi PL; trong tài liệu board hỗ trợ chính thức là OV5640/OV7725 và đó là phương án dự phòng đã chuẩn bị.

**Hỏi: PL và PS chia việc thế nào?** — PL là data plane: toàn bộ đường ảnh DVP→preprocess→CNN; PS là control plane: init camera (SCCB), điều khiển qua thanh ghi, lưu kết quả/ảnh ra SD, giao tiếp PC. Không có phép tính CNN nào trên PS hay PC trong chế độ demo.

**Hỏi: Có thật CNN chạy trong FPGA?** — Cùng ROI được đưa vào golden integer và RTL/PL; các lớp Conv/Pool/FC chạy tại PL, PC chỉ hiển thị nhãn trả về.

**Hỏi: Vì sao preprocess làm trong PL?** — Để chứng minh chuỗi camera→FPGA hoàn chỉnh và để dữ liệu huấn luyện (tensor dump từ PL) trùng bit với lúc suy luận.

**Hỏi: Giới hạn đề tài?** — Một vị trí linh kiện, gá/ánh sáng cố định; chưa phát hiện lỗi hàn/thiếu giá trị điện trở/mọi lỗi PCB; không băng chuyền, không YOLO.

**Hỏi: Nếu demo camera fail hôm bảo vệ?** — Có video dự phòng và chế độ fallback UART ROI feed; báo cáo ghi rõ ranh giới từng chế độ.
