# Chụp nhanh nhiều vị trí linh kiện bằng OV2640 USB

Giữ bo và camera cố định. Tắt cửa sổ `ffplay` trước khi chạy công cụ chụp để `/dev/video2` không bị chiếm.

```bash
cd /path/to/your/cnn_doan2
.venv/bin/python scripts/capture_multi.py --config config/roi.local.json --count 2
```

Lần đầu, khoanh từng vị trí linh kiện, nhấn **Enter** sau mỗi ô. Chọn vùng vừa đủ chứa linh kiện cùng một ít nền mạch quanh nó. Có thể dùng `--count 3` nếu muốn theo dõi ba vị trí. Các lần sau chạy cùng lệnh mà không cần `--count`; ô đã chọn được lưu trong `config/roi.local.json`. Muốn chọn lại, thêm `--select-rois --count 2` (hoặc 3).

Trong cửa sổ chụp:

- Mặc định tất cả vị trí là **PRESENT** (màu xanh).
- Phím **1**, **2**, **3**... đổi nhãn của ô R1, R2, R3... sang **MISSING** (màu đỏ), bấm lại để đổi về PRESENT.
- Phím **R** đặt tất cả về PRESENT.
- Phím **Space** hoặc **C** lưu một ảnh và nhãn của *tất cả* các ô.
- Phím **Q** thoát.

Chỉ gán MISSING khi linh kiện ở đúng vị trí đó thực sự vắng mặt. Sau khi thay đổi bo, kiểm tra lại màu/nhãn trên màn hình rồi mới lưu. Mỗi lần bấm lưu tạo một ảnh gốc trong `data/raw/multi/` và một dòng metadata cho mỗi ô. Không dùng các ảnh liên tiếp của cùng một trạng thái làm toàn bộ tập dữ liệu; hãy chụp nhiều phiên với thay đổi vị trí bo/ánh sáng nhỏ, và cả hai trạng thái thật cho từng ô.

Sau khi chụp:

```bash
.venv/bin/python scripts/preprocess.py --config config/roi.local.json
```

Xem `results/roi_montage.png`: cả trạng thái có và thiếu cần còn phân biệt được sau khi thu nhỏ xuống 32×32. Công cụ này chuẩn bị dữ liệu nhiều ô; bước suy luận trên FPGA hiện vẫn xử lý một ROI mỗi lượt, nên nhiều ô sẽ được gửi lần lượt.
