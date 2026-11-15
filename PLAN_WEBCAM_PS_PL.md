# Trạng thái dự án: OV2640 UVC → PS Linux → CNN trên PL → HDMI

Cập nhật tài liệu: 15/11/2026. Lần xác nhận phần cứng được ghi nhận gần nhất: 04/11/2026.

## Mục tiêu và kiến trúc hiện tại

Demo nhận diện tình trạng linh kiện trên ba ROI PCB cố định (R1/R3/R5):

```text
OV2640 → ESP32-S3 UVC → USB HOST Zynq → Linux/V4L2
        → PS decode + crop/resize/grayscale 32×32
        → AXI BRAM → CNN RTL trên PL
        → PS vẽ kết quả vào video BRAM → HDMI
```

PS gửi tensor 1.024 byte cho mỗi lần suy luận; không chuyển cả frame qua AXI tới CNN. HDMI phát ảnh camera cùng các khung và nhãn kết quả.

## Tiến độ

| Giai đoạn | Trạng thái | Bằng chứng / giới hạn |
|---|---|---|
| GĐ1 — Linux và camera | **Đạt** | Linux 5.15 của 野火 boot ổn trên thẻ SD 2 GB. CH340 qua J22 nối PS dùng được. OV2640 trên ESP32-S3 xuất UVC MJPEG 640×480 khoảng 15 fps; firmware ở `firmware/esp32s3_ov2640_uvc/`. |
| GĐ2 — Camera lên HDMI | **Đạt** | Preview V4L2/GStreamer hiển thị video chuyển động qua HDMI 720p/60; tự chạy sau reboot. HDMI từng chớp đen ở 1080p, hết sau khi chuyển 720p/60. |
| GĐ3a — Dataset/model | **Đạt bản preview** | Đã chụp 1.110 bản ghi cho R1/R3/R5, lớp PRESENT/MISSING; FP32 + INT8 tại `models/preview_20261104_R1_R3_R5_int8/`. Golden INT8: 125/138 đúng, accuracy 90,58%, balanced accuracy 90,70%. Cần thêm phiên chụp/biến thiên và đánh giá độc lập trước khi xem là model tổng quát. |
| GĐ3b — CNN RTL/AXI | **Đạt trong thiết kế tích hợp** | `cnn_ctrl` đọc tensor từ AXI BRAM, điều khiển `cnn_top`, ghi nhãn/score; thiết kế `fpga/vivado/cnn_hdmi/` đã build. Bản `cnn_axi` standalone ban đầu không phản hồi trên silicon; đường demo hiện tại dùng thiết kế CNN+HDMI tích hợp đã được kiểm chứng end-to-end. |
| GĐ3c — Demo tích hợp trên board | **Đạt** | Người dùng xác nhận HDMI hiển thị ảnh PCB + khung R1/R3/R5 và nhãn `R1=PRESENT, R3=MISSING, R5=MISSING`, thay đổi theo frame. Luồng gồm UVC → xử lý PS → CNN PL → PS cập nhật video BRAM → HDMI. |

Kết quả phân lớp test cho mô hình ba ROI nằm ở `results/preview_20261104/R1_R3_R5/confusion_test.txt` và `results/preview_20261104/R1_R3_R5/int8/classification_metrics.csv`. Ảnh demo board được lưu trong `results/preview_20261104/live_fpga/`.

## Cách chạy lại demo

Sau mỗi lần tắt nguồn, FSBL/BOOT.BIN nạp lại bitstream mặc định của vendor. Vì vậy cần:

1. Nạp bitstream `cnn_hdmi` qua JTAG bằng `fpga/vivado/cnn_hdmi/program.tcl`.
2. Đưa `sw/ps_app/cnn_hdmi_demo.elf` lên PS Linux và chạy demo qua CH340.
3. Khởi động luồng camera và xử lý bằng `scripts/board_cnn_hdmi_live.sh`; `scripts/board_load_cnn_hdmi.py` hỗ trợ nạp file và bitstream qua console.

## Việc còn lại

1. Sửa lỗi firmware ESP32-S3: sau khi đóng UVC stream, lần mở thứ hai đôi khi treo do luồng bulk TinyUSB còn pending. Hiện script demo tạm reset thiết bị bằng sysfs re-authorize mà không rút cáp.
2. Tăng số phiên chụp và thay đổi điều kiện ánh sáng/vị trí PCB; đo lại confusion matrix trên phiên test tách biệt.
3. Tự động hóa nạp bitstream và khởi động demo sau power-cycle nếu quy trình trình diễn cần một thao tác.
4. Lưu một bản log/release cho lần demo end-to-end đã xác nhận, gồm model, bitstream, firmware và ảnh kết quả tương ứng.

## Ghi chú phần cứng đã thử

- Board: 野火 皓月 Zynq-7020, Linux mẫu kernel 5.15.0-xilinx, Vivado/Vitis 2020.1.
- Thẻ 2 GB đã ghi và xác minh ảnh Linux. Thẻ 32 GB từng đọc lại sai tại một vùng nên không dùng cho bring-up.
- OV2640 DVP cắm trực tiếp vào PL đã nhận SCCB và tín hiệu ảnh, nhưng kết quả có sọc/nhiễu; demo chuyển sang OV2640 qua ESP32-S3 UVC.
- Một kernel Xilinx chung có UVC nhưng thiếu driver HDMI riêng của board; đã khôi phục kernel vendor và nạp mô-đun UVC tương thích.
- Dự án Vivado vendor là bản 2022.2. Thiết kế tích hợp hiện có build script riêng; không sửa trực tiếp project gốc của vendor.
