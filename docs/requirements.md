# Requirements

## 1. Mục tiêu

Thiết kế hệ thống kiểm tra thiếu linh kiện tại một vị trí bắt buộc trên PCB 5×5 cm dùng Tiny CNN chạy trên FPGA Zynq-7000 XC7Z020 (board 皓月). Camera **OV2640** cắm cổng DVP 20 chân; **PL** bắt frame DVP (YUV422, lấy Y), crop ROI 64×64, trung bình 2×2 → grayscale 32×32 và tính Conv/ReLU/Pool/GAP/FC; **PS** init camera (SCCB/EMIO), điều khiển, dump dữ liệu ra SD; PC giao diện/thu dataset, trả nhãn `PRESENT`/`MISSING`. Dự phòng: webcam → PC preprocess → UART ROI feed (đã bit-exact sẵn).

## 2. MVP bắt buộc

1. OV2640 trên cổng DVP của 皓月, cấu hình qua SCCB từ PS, xuất YUV422 VGA 640×480.
2. PL cắt ROI 64×64 theo toạ độ thanh ghi, lấy kênh Y, `out = (a+b+c+d+2) >> 2` (mean 2×2, half-up) → grayscale 32×32 — hoàn toàn trong PL, có Python twin bit-exact.
3. Dataset `PRESENT`/`MISSING` dump từ board (tensor 32×32 + ROI 64×64 qua SD), metadata, split test/val theo phiên chụp độc lập.
4. Baseline OpenCV template matching.
5. Tiny CNN FP32 và INT8; đánh giá trên test không trùng phiên train.
6. Golden integer-only khớp đặc tả quantization, xuất trọng số `.mem`.
7. PL tự capture → preprocess → suy luận toàn mạng, trả nhãn. PS chỉ điều khiển; PC không suy luận ở chế độ FPGA.
8. Báo cáo LUT/FF/BRAM/DSP, Fmax/WNS, cycles/ROI, latency end-to-end (capture→kết quả).
9. Demo ổn định ≥30 lượt; có video dự phòng, waveform, screenshot.

## 3. Kiến trúc CNN khóa

```text
Input 32×32×1 uint8
Conv3×3 VALID, 4 filters   → 30×30×4
ReLU
MaxPool2×2 stride2         → 15×15×4
Conv3×3 VALID, 8 filters   → 13×13×8
ReLU
MaxPool2×2 stride2         → 6×6×8
Global Average Pooling     → 8
FC                         → 2 scores
Argmax                     → PRESENT/MISSING
```

Trọng số: 340; MAC/ROI: 129.760 (không tính pooling/GAP); input 1.024 byte.

## 4. Đặc tả số học bắt buộc

- Input uint8, real = `q/255`.
- Weight int8 symmetric per-tensor, zero-point 0.
- Activation int8 symmetric, zero-point 0, ReLU clamp `[0,127]`.
- Accumulator int32; bias int32 đã gộp scale.
- Requant: `clamp((acc*M + 2^(S-1)) >> S, -128, 127)`, làm tròn half-up về +∞, shift số học.
- GAP: cộng int32 rồi requant với tỉ lệ `s_in/(36*s_out)`.
- FC: score int32 cùng scale; argmax; hòa → PRESENT.
- RTL phải bit-exact với golden trên vector lưu trong `tb/vectors/expected.csv`.

Chi tiết đầy đủ: `docs/quantization_spec.md`.

## 5. Tiêu chí đánh giá

| Chỉ tiêu | Mục tiêu |
|---|---|
| Balanced accuracy test | ≥90% (báo cáo trung thực nếu thấp hơn) |
| Bit-exact RTL vs golden | ≥20 ROI, ưu tiên 100 ROI |
| Latency bấm → kết quả | <1 s (capture + preprocess PL + inference + PS/PC), đo thật |
| Ổn định | 30 lượt liên tiếp không treo/mất đồng bộ |
| Tài nguyên | Fit XC7Z020, timing đạt trước tối ưu |

## 6. Ngoài phạm vi

- Băng chuyền, servo, phát hiện mọi lỗi PCB, lỗi hàn, sai giá trị linh kiện.
- YOLO, nhận dạng từ ảnh toàn bo, ML-KEM/PUF.
- Suy luận trên PC rồi gửi nhãn giả làm kết quả FPGA.
- Tuyên bố Fmax/tài nguyên/điện năng khi chưa có báo cáo Vivado hoặc đo thực.

## 7. Giả định cần xác nhận ngày 1–2

- Board XC7Z020 (皓月) nạp được bitstream; xác định cổng nạp, UART CH340 nối PS.
- Module camera **OV2640 đầu 20 chân DVP** khớp cổng cam 皓月 (chân, 3.3V, XCLK); nếu không → chuyển OV5640/OV7725 (đủ tài liệu trong đĩa 野火).
- Vivado (+Vitis/SDK) cài được; ví dụ tham chiếu build bằng Vivado 2018.3/SDK, cần migrate nếu dùng bản mới.
- SCCB camera đi PS GPIO EMIO tới `I2C3_SCL/SDA = T17/R18`; xác nhận trên sơ đồ.
- Tạo được trạng thái MISSING thật (PCB thứ hai, connector/module tháo được), không dùng băng dính giả lập khi chốt đánh giá.
- Ảnh OV2640 nét đủ để ROI 32×32 còn khác biệt nhìn thấy bằng mắt; nếu không, đổi linh kiện lớn hơn/góc chụp trước khi thu dataset.
