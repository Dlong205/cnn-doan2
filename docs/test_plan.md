# Test Plan

## 1. Gates theo kế hoạch (plan v2.0)

| Gate | Điều kiện qua |
|---|---|
| GATE 0 (R1) | Board皓月 chạy bitstream LED, CH340 OK, module OV2640 khớp cổng DVP |
| GATE 0b (R2) | Init OV2640 (đọc ID), có ảnh thật từ camera trên board, dump được frame/ROI ra SD |
| GATE 1 (R5) | Dữ liệu thật dump từ board, ROI 32×32 nhìn thấy khác biệt, Tiny CNN FP32 test trên phiên mới đạt mức sử dụng được |
| GATE 2 (R4) | End-to-end camera→PL preprocess→CNN trên board với ≥2 vector PRESENT/MISSING đúng |
| GATE 3 (R7) | Vivado synthesis/implementation đạt timing; latency + robustness đo được |
| GATE FINAL (R8) | Demo 2 trạng thái, 30 lượt ổn định, source, testbench, kết quả, video dự phòng |

Không viết `dvp_capture/roi_preproc` khi chưa có ảnh thật từ camera (GATE 0b). Không ghép Conv2 khi Conv1 chưa bit-exact. Nếu GATE 1 chưa đạt: sửa dữ liệu/điều kiện chụp, chưa chạy tiếp INT8/RTL mới.

## 2. Test phần mềm tự động

```bash
make test
```

| Test | Nội dung |
|---|---|
| `test_pcb_common.py` | ROI normalized/pixel, clamp biên, grayscale/resize, row-major, rounding, saturation, conv integer vs tham chiếu naive, maxpool, metrics |
| `test_splits.py` | Split tách phiên; 2 phiên bắt buộc `--allow-frame-val`; đủ nhãn mỗi split |
| `test_fpga_link.py` | Layout packet, checksum, reply sync/frame id, timeout/retry |
| `test_pipeline.py` | Tạo ảnh tổng hợp → preprocess → split → baseline → train FP32 → quantize → golden → vector → `compare_rtl`; nếu có Verilator thì chạy RTL đầy đủ + so tensor + UART end-to-end |

Chạy thêm:

```bash
.venv/bin/python -m py_compile scripts/*.py
```

## 3. Checklist dữ liệu thật

- [ ] PCB 5×5 cm + gá + đèn; ROI cố định (toạ độ `ROI_X0/ROI_Y0` trong PL regs, ghi vào `config/roi.json`).
- [ ] Hai trạng thái PRESENT/MISSING thật, cùng ROI.
- [ ] ≥100–200 ROI/nhãn, ≥3 phiên độc lập; test là phiên mới.
- [ ] Tensor 32×32 + ROI 64×64 dump từ board (SD) — cùng đường PL preprocess với lúc inference.
- [ ] `data/metadata.csv` có `board_id`, `session_id`, `label`, `camera_setting`.
- [ ] Không có frame gần trùng giữa train/test từ cùng video/phiên.
- [ ] `results/roi_montage.png` cho thấy ROI 32×32 còn phân biệt được bằng mắt.
- [ ] `data/splits/summary.json` có `val_leak=false`, test sessions tách train.

## 4. Test FP32

```bash
python scripts/baseline_template.py
python scripts/train_cnn.py
python scripts/evaluate.py --split all
```

Ghi lại:

- `results/baseline_template.csv`, `baseline_confusion_test.txt`.
- `results/train_metrics.csv`, `train_history.csv`, `train_curves.png`.
- `results/predictions_test.csv`, `confusion_test.txt` để xem lỗi.

Không chọn hyperparameter bằng test. Early stopping dùng val.

## 5. Test INT8 golden

```bash
python scripts/quantize_export.py
python scripts/golden_int8.py --split test
```

Bắt buộc:

- `results/quantization_summary.json`: accuracy FP32 vs INT8, agreement.
- `results/classification_metrics.csv`: các dòng `tinycnn_fp32`, `tinycnn_int8_golden`, `template_ncc`.
- Nếu balanced accuracy INT8 giảm >2 điểm: thử calibration/QAT trước khi viết RTL.

## 6. Test vector cho RTL

```bash
python scripts/export_test_vectors.py --count 20 --save-intermediates
```

Testbench RTL phải kiểm tra:

- Reset giữa 2 ảnh, `start` khi busy, `done` đúng một xung.
- Đủ 1024 byte; thiếu/thừa; checksum sai; timeout; phục hồi sau reset.
- Conv1/Conv2: biên trên/trái/phải/dưới; thứ tự quét; cross-correlation.
- Requant: tie ±0.5, saturation ±127/-128, shift 0.
- Pool odd/even index; GAP 36 phần tử; FC đọc đúng thứ tự weight.
- End-to-end 20–100 ROI: nhãn, score, checksum hoặc tensor đầy đủ khớp golden.
- DVP capture (khi có `dvp_capture.sv`): mất khung, byte lệch phase YUV422, VS/HS sai, PCLK gián đoạn, CDC PCLK→system clock.
- Preprocess PL (khi có `roi_preproc.sv`): crop biên/toạ độ lẻ, rounding mean 2×2 `(a+b+c+d+2)>>2`; **so bit-exact với Python twin** trên frame ngẫu nhiên.
- UART end-to-end (dự phòng): gói hợp lệ, checksum sai, length sai, gói bị cắt rồi resync, frame id, timeout/retry; mô phỏng dùng `CLKS_PER_BIT=8`, trên board dùng giá trị theo clock thực (50 MHz → 434).

Chạy mô phỏng RTL bằng Verilator và so khớp:

```bash
make rtl-sim
python scripts/compare_rtl.py --strict --tensor-dir results/rtl_sim \
    --expected tb/vectors/expected.csv \
    --rtl results/rtl_sim/rtl_output.csv

make uart-sim
```

Kết quả đã đạt trên model tổng hợp: 8/8 ROI bit-exact, toàn bộ tensor khớp, 178.416 cycles/ROI; UART valid + checksum error trả đúng. Đây là mô phỏng, chưa phải số liệu board.

## 7. Test giao thức

### 7.1 PS↔PC (chế độ chính, khi có `sw/ps_app/`)

- `INIT` → đọc ID camera OK; `SET_ROI` → regs trên PL đổi đúng.
- `SNAP` → file ROI/tensor trên SD đúng nội dung, metadata đủ trường.
- `CHECK` → trả nhãn khớp golden trên cùng tensor; đo `latency_ms`.
- Rút cáp giữa chừng → timeout/retry, không treo PS.

### 7.2 UART ROI feed (dự phòng)

```bash
python scripts/send_roi.py --port /dev/ttyUSB0 --image data/roi/test/present/xxx.png
python scripts/send_roi.py --port /dev/ttyUSB0 --split test --count 10
```

- 10 ảnh liên tiếp không lỗi frame id/checksum.
- Rút cáp giữa chừng → timeout/retry, không treo dashboard.
- Nạp lại bitstream → frame id tiếp tục tăng, không cần khởi động lại PC.
- Đo `latency_ms` từ dashboard; ghi riêng `preprocess_ms` và UART overhead.

## 8. Test demo và độ ổn định

- 30 lượt liên tiếp; ghi `results/results.csv`; 0 timeout, 0 mất đồng bộ.
- Test điều kiện: sáng hơn/tối hơn, lệch PCB ±vài mm, thay linh kiện; không chỉnh test để tô đẹp.
- Quay video dự phòng toàn bộ demo; lưu waveform mô phỏng.
- Đo end-to-end gồm capture(DVP) + preprocess(PL) + inference(PL) + control/UI(PS/PC); ghi rõ chế độ demo (chính hay dự phòng webcam→UART).

## 9. Bảng kết quả bắt buộc

| Bộ thử | Accuracy | Balanced acc | Precision MISSING | Recall MISSING | F1 | Ghi chú |
|---|---:|---:|---:|---:|---:|---|
| Template matching | | | | | | PC, test |
| Tiny CNN FP32 | | | | | | PC, test |
| Tiny CNN INT8 golden | | | | | | PC integer |
| Tiny CNN INT8 RTL | | | | | | FPGA, cùng ROI |

| Thiết kế | LUT | FF | BRAM36 | DSP | WNS/Fmax | Cycles/ROI | Inference time |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 MAC | | | | | | | |
| 2–4 MAC (tuỳ chọn) | | | | | | | |

Chỉ điền số FPGA sau khi chạy synthesis/implementation thật. Không ước lượng rồi ghi như đo được.

## 10. Lỗi cần chặn trước khi bảo vệ

- Dùng test để chỉnh hyperparameter hoặc crop → kết quả không trung thực.
- Val rò rỉ phiên mà không ghi rõ (`val_leak`).
- Ảnh test gần trùng ảnh train (cùng video).
- Ghi “FPGA realtime” khi chỉ đo cycles hoặc khi PC suy luận.
- Báo cáo tài nguyên/Fmax không có report Vivado.
