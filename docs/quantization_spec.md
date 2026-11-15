# Quantization Specification (INT8)

Phiên bản 1 — khóa cùng `scripts/golden_int8.py`, `scripts/quantize_export.py`. Mọi thay đổi phải tăng version và chạy lại toàn bộ regression.

## 1. Định dạng số

| Đại lượng | Định dạng | Ghi chú |
|---|---|---|
| Ảnh đầu vào | `uint8` [0,255] | real = `q / 255`, zero-point 0 |
| Trọng số | `int8` symmetric per-tensor | q ∈ [-127,127], zero-point 0 |
| Bias | `int32` | đã gộp scale đầu vào/trọng số |
| Activation | `int8` | zero-point 0; ReLU clamp [0,127] |
| Accumulator | `int32` | không cắt sau từng MAC |
| FC score | `int32` | hai score cùng scale |
| Nhãn | 0/1 | `PRESENT=0`, `MISSING=1`, hòa → PRESENT |

Input scale cố định `s_in = 1/255`. Weight scale `s_w = max|w|/127`. Activation scale `s_a = max|a|/127` lấy trên tập calibration (train) sau ReLU; đây là per-tensor, không per-channel.

## 2. Công thức

### 2.1 Conv

```text
bias_q = round_half_up(bias_real / (s_in * s_w))
acc    = Σ q_in * q_w + bias_q              (int32)
r      = s_in * s_w / s_out
q_out  = clamp( (acc * M + 2^(S-1)) >> S, -128, 127 )
```

- `r ≈ M / 2^S`, M nguyên dương, S nguyên 0..31.
- `>>` là arithmetic shift trên số có dấu.
- ReLU: `q_relu = max(q_out, 0)`.
- Cross-correlation, kernel không lật; stride 1, padding 0.
- Thứ tự trọng số: `OC,IC,KH,KW` row-major. Conv1: `[4,1,3,3]`; Conv2: `[8,4,3,3]`.

### 2.2 Làm tròn

`round_half_up(x) = floor(x + 0.5)`, tức tie về phía +∞:

| x | Kết quả |
|---:|---:|
| 1.5 | 2 |
| -1.5 | -1 |
| 2.49 | 2 |
| -2.51 | -3 |

Với shift: `(x + 2^(S-1)) >> S`. Không dùng banker's rounding. Python/Numpy dùng `np.floor(x + 0.5)`; RTL dùng cộng hằng số làm tròn rồi arithmetic shift.

### 2.3 MaxPool

Cửa sổ 2×2, stride 2, VALID. `pool1`: 30×30 → 15×15. `pool2`: 13×13 → 6×6, bỏ hàng/cột cuối.

### 2.4 GAP

```text
sum     = Σ_{6×6} q_pool2                  (int32, mỗi kênh)
q_gap   = clamp( (sum * M_gap + 2^(S_gap-1)) >> S_gap, -128, 127 )
r_gap   ≈ s_pool2 / (36 * s_gap)
```

Không chia float; chia 36 nằm trong tỉ lệ M/2^S.

### 2.5 FC

```text
bias_q = round_half_up(bias_real / (s_gap * s_w_fc))
score[c] = Σ_{i=0..7} q_gap[i] * q_wfc[c,i] + bias_q[c]   (int32)
label = 1 if score[1] > score[0] else 0
```

Không softmax, không requant FC. `score_scale = s_gap * s_w_fc`; chỉ dùng để quy đổi khi báo cáo, argmax không phụ thuộc scale.

## 3. Tìm M/S

`choose_requant` quét `S = 0..31`, thử `M ∈ {floor(r·2^S)-1, ..., +1}`, chọn sai số tương đối nhỏ nhất, với ràng buộc:

```text
M ≤ 2^20
M * acc_bound + 2^(S-1) ≤ 2^31 - 1
```

`acc_bound` là chặn trên bảo thủ: `in_max * Σ|w| + |bias_q|`; GAP dùng `36*127`; FC kiểm tra riêng. Nhờ đó `acc*M` và phép cộng làm tròn nằm trong int32. Nếu không tìm được M, export dừng với lỗi thay vì lặng lẽ giảm độ chính xác.

## 4. Calibration và export

`scripts/quantize_export.py`:

1. Chạy FP32 trên split `train` (mặc định), lấy max tuyệt đối sau ReLU cho conv1, conv2, gap.
2. Lượng tử hóa trọng số/bias theo công thức trên.
3. Tìm M/S cho conv1, conv2, gap.
4. Ghi `.mem`, config JSON, rồi nạp lại bằng `IntegerCNN` để kiểm tra.
5. Chạy integer golden và FP32 trên `test`; ghi metrics/agreement.

Kết quả calibration nằm trong `results/quantization_summary.json`: scale, M/S, sai số weight, accuracy FP32/INT8, label agreement.

## 5. File `.mem`

- Mỗi dòng một giá trị hex, không comment, không tiền tố `0x`.
- int8: 2 chữ số, two's complement (`ff = -1`, `80 = -128`).
- int32: 8 chữ số, two's complement.
- Thứ tự đọc tuyến tính tương ứng shape trong config.

```text
models/
├── conv1_w.mem   36 giá trị   [4,1,3,3]
├── conv1_b.mem    4 giá trị
├── conv2_w.mem  288 giá trị   [8,4,3,3]
├── conv2_b.mem    8 giá trị
├── fc_w.mem      16 giá trị   [2,8]
├── fc_b.mem       2 giá trị
├── model_int8_config.json
└── model_int8_params.sv
```

Ví dụ đọc trong SystemVerilog:

```systemverilog
$readmemh("models/conv1_w.mem", conv1_w);
```

## 6. Config JSON

Các trường bắt buộc:

```json
{
  "format": "pcb-tinycnn-int8",
  "version": 1,
  "input": {"dtype": "uint8", "shape": [1, 32, 32], "scale": 0.0039215686, "zero_point": 0},
  "rounding": "half_up_ties_toward_positive_infinity",
  "saturation": {"min": -128, "max": 127},
  "label_map": {"PRESENT": 0, "MISSING": 1},
  "scales": {"input": 0.0039215686, "conv1_weight": 0.0, "conv1_output": 0.0,
             "conv2_weight": 0.0, "conv2_output": 0.0, "gap_output": 0.0, "fc_weight": 0.0},
  "layers": [
    {"name": "conv1", "type": "conv2d",
     "weight": {"file": "conv1_w.mem", "shape": [4,1,3,3], "dtype": "int8", "order": "OC,IC,KH,KW"},
     "bias": {"file": "conv1_b.mem", "shape": [4], "dtype": "int32"},
     "requant": {"multiplier": 0, "shift": 0,
                 "formula": "clamp((acc * multiplier + 2^(shift-1)) >> shift, -128, 127)"}}
  ]
}
```

Golden đọc `layers` theo `name`: `conv1`, `conv2`, `gap`, `fc`; các layer `relu1/2`, `pool1/2` mang metadata shape nhưng phép tính nằm trong golden.

## 7. Golden integer-only

```bash
python scripts/golden_int8.py --config models/model_int8_config.json \
    --image data/roi/test/present/xxx.png --dump-npz /tmp/out.npz
python scripts/golden_int8.py --config models/model_int8_config.json --split test
```

Golden chạy bằng Numpy int64 nội bộ nhưng mọi giá trị trung gian tuân theo biên int8/int32 của đặc tả. Đây là nguồn chân lý cho RTL, không phải PyTorch.

## 8. Test vector và so khớp RTL

```bash
python scripts/export_test_vectors.py --config models/model_int8_config.json \
    --split test --count 20 --save-intermediates
```

Sinh:

- `tb/vectors/roi_XXX.hex`: 1024 dòng hex, row-major.
- `tb/vectors/expected.csv`: nhãn, score, checksum các tensor.
- `tb/vectors/roi_XXX_intermediates.npz`: tensor đầy đủ để debug.
- `tb/vectors/manifest.json`.

Testbench RTL xuất CSV tối thiểu:

```csv
image_id,label,score_present,score_missing,conv1_sum,pool1_sum,conv2_sum,pool2_sum,gap_sum
roi_000,PRESENT,8163,-1337,73449,21405,16080,5545,221
```

So khớp:

```bash
python scripts/compare_rtl.py --strict --rtl results/rtl_output.csv \
    --expected tb/vectors/expected.csv
```

`--strict` bắt buộc có score và đủ 5 checksum. Checksum là tổng có dấu các phần tử tensor trong int64.

## 9. Lỗi thường gặp

| Triệu chứng | Nguyên nhân |
|---|---|
| RTL lệch ở mép phải/dưới conv | Sai VALID/shape hoặc lật kernel |
| Lệch 1 đơn vị ngẫu nhiên | Sai làm tròn (banker's vs half-up) hoặc shift số học |
| Lệch toàn bộ sau conv2 | Sai thứ tự `IC` hoặc `pool2` không bỏ hàng/cột cuối |
| Nhãn đúng nhưng score lệch | Bias chưa gộp scale hoặc FC đọc sai thứ tự |
| Accuracy INT8 tụt mạnh | Calibration max, scale quá thô; thử QAT hoặc per-channel (phải đổi spec) |
| Tràn accumulator | Bỏ qua `acc_bound`/M; kiểm tra lại `quantization_summary.json` |
