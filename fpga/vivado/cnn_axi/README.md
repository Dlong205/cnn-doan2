# cnn_axi — PS↔PL CNN qua AXI BRAM

PS (Linux) đẩy tensor 32×32 (1.024 byte) vào PL và đọc nhãn/điểm mà không cần UART.

## Kiến trúc

```
PS (Linux) ──M_AXI_GP0──> axi_bram_ctrl ──BRAM PORTA──> blk_mem_gen (True Dual Port, 64 KiB)
                                                            │
                                                            └─PORTB──> cnn_ctrl ──> cnn_top ──> label/score
```

`cnn_ctrl` (rtl/cnn_ctrl.sv) là FSM trên port B: đọc tensor 256 word → nạp vào
`cnn_top` input RAM → start → đợi done → ghi label/score/status về BRAM.
`blk_mem_gen` dùng địa chỉ byte trên cả hai port: ADDRB lần lượt là
`0x000, 0x004, ...` cho tensor và `0x400` cho CTRL.

## Bản đồ BRAM (word 32-bit; byte = word*4)

| Word | Tên    | Ý nghĩa |
|---|---|---|
| 0..255 | tensor | 1.024 byte, little-endian (byte idx `4w+b` nằm ở bit `[8b+:8]`) |
| 256  | CTRL   | bit0 = START (PS ghi 1; FSM tự xóa) |
| 257  | STATUS | bit0 = DONE, bit1 = BUSY |
| 258  | LABEL  | bit7:0 = nhãn (0 PRESENT, 1 MISSING) |
| 259  | SCORE0 | int32 (PRESENT) |
| 260  | SCORE1 | int32 (MISSING) |
| 261  | DEBUG_FIRST | word tensor đầu tiên PL đọc từ port B |
| 262  | DEBUG_LAST | word tensor cuối cùng PL đọc từ port B |
| 263  | DEBUG_GAP0 | đầu ra GAP kênh 0 trước FC |
| 264  | DEBUG_BIAS0 | bias FC nhãn 0 trước FC |

## Chạy

```bash
# 1. Verify bằng Verilator (không cần board)
make cnn-axi-sim

# 2. Build bitstream Vivado (trọng số đang lấy từ fixture tổng hợp)
make cnn-axi-build

# 3. PS app (Linux trên board)
bash sw/ps_app/build_cnn_infer.sh   # -> sw/ps_app/cnn_infer.elf
# copy tensor.raw (1024 byte) + cnn_infer.elf lên board, rồi:
./cnn_infer tensor.raw
#   LABEL=0 SCORE0=13 SCORE1=0
```

## Bring-up trên board (tự động qua serial CH340→PS)

```bash
# 1. Nạp bitstream qua JTAG (thay bitstream vendor, mất HDMI tạm thời)
make cnn-axi-program

# 2. Gửi elf + tensor và chạy suy luận (yêu cầu board đã login root qua CH340)
.venv/bin/python scripts/cnn_axi_board.py --tensor build/tensor_present.raw
#   kỳ vọng: LABEL=0 SCORE0=13 SCORE1=0
.venv/bin/python scripts/cnn_axi_board.py --tensor build/tensor_missing.raw
#   kỳ vọng: LABEL=1 SCORE0=-9 SCORE1=0
```

Đã kiểm chứng trên XC7Z020 qua JTAG + Linux PS: cả hai tensor trả đúng các
giá trị trên. App cũng in `BRAM_FIRST`, `BRAM_LAST`, `GAP0`, `FC_BIAS0` để
đối chiếu các bước đọc BRAM và tính CNN. PRESENT có `GAP0=28`, MISSING có
`GAP0=6`; cả hai có `FC_BIAS0=-15`.

Port B dùng **địa chỉ byte**. Khi FSM quay về trạng thái chờ, nó phải đợi
đầu ra BRAM đồng bộ cập nhật theo địa chỉ CTRL trước khi kiểm tra START.
Bias FC được xuất thành hằng số 32 bit trong `model_int8_params.sv`, tránh
Vivado 2020.1 tổng hợp sai giá trị âm từ ROM bias nhỏ.

File tensor tổng hợp: `build/tensor_present.raw`, `build/tensor_missing.raw`
(1.024 byte mỗi file, khớp `roi_present.hex`/`roi_missing.hex`).

Trọng số hiện lấy từ `build/pl_smoke_fixture` (tổng hợp). Khi có model thật
(`models/conv*_w.mem`...), đổi `fixture_dir` và `WEIGHT_DIR` trong `build.tcl`
sang `models/`.

## Ghi chú nạp bitstream

`cnn_axi` dùng PS7 (không có HDMI) nên khi nạp sẽ **thay thế** bitstream vendor
đang phát HDMI. Đây là bước mang-up CNN độc lập; bước tích hợp giữ HDMI và thêm
CNN vào BD vendor là GĐ3 sau (xem `PLAN_WEBCAM_PS_PL.md`).
