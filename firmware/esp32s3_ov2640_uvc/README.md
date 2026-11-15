# OV2640 → ESP32-S3 → USB UVC

Firmware này biến module OV2640 18 chân thành USB webcam MJPEG 640×480.
Không bật Wi-Fi hoặc HTTP server. Ảnh đi qua cổng **USB native/OTG** của
ESP32-S3; cổng USB-UART/CH340 chỉ dùng để nạp và xem log, nếu board có cổng đó.

Mã nguồn dựa trên [vhp8rc7p/esp32s3-ov2640-uvc](https://github.com/vhp8rc7p/esp32s3-ov2640-uvc)
commit `0ee3cfa5cb32f995c64a5b90239185611fd288af` (MIT; xem `LICENSE`).
Pinmap trong `main/cam_pins.h` trùng với sketch Arduino mà người dùng đã chạy:
SDA=4, SCL=5, VSYNC=6, HREF=7, PCLK=13, D0..D7=11,9,8,10,12,18,17,16.
Module có oscillator trên bo camera, vì vậy XCLK=-1. PWDN phải được giữ thấp,
RESET giữ cao như sơ đồ đấu dây hiện đang chạy tốt với ESP32-S3.

## Build và nạp

Cần ESP-IDF 5.5.x và board ESP32-S3 có PSRAM. Cấu hình mặc định lấy từ bản
upstream cho N16R8 (flash 16 MB, PSRAM octal 8 MB). **Kiểm tra biến thể board**
trước khi nạp; nếu flash/PSRAM khác, sửa `sdkconfig.defaults` rồi xóa file
`sdkconfig` và build lại.

```bash
source /duong-dan/esp-idf/export.sh
cd firmware/esp32s3_ov2640_uvc
idf.py set-target esp32s3
python3 apply_zynq_uvc_patch.py
idf.py build
idf.py -p /dev/ttyUSBX flash monitor
```

Chọn `/dev/ttyUSBX` bằng `ls -l /dev/serial/by-id/`. Tùy board, cổng nạp có
thể là `/dev/ttyACMX`. Sau khi nạp, nối **cổng USB native/OTG** tới cổng USB
host của máy tính. USB-UART không mang hình ảnh UVC. Đừng nối nguồn 5 V trực
tiếp vào các chân tín hiệu 3,3 V của camera.

## Kiểm tra trên máy tính

```bash
v4l2-ctl --list-devices
v4l2-ctl -d /dev/videoX --list-formats-ext
v4l2-ctl -d /dev/videoX --set-fmt-video=width=640,height=480,pixelformat=MJPG --stream-mmap --stream-count=60 --stream-poll
```

Thay `X` bằng số thiết bị OV2640. Tiêu chí đạt: thiết bị UVC xuất hiện,
liệt kê MJPEG 640×480, nhận 60 frame mà không báo lỗi. Trên máy phát triển
đã đo được khoảng 15 fps. Có thể kiểm tra ảnh
và chọn ROI bằng công cụ của dự án:

```bash
cp config/roi.json config/roi.local.json
.venv/bin/python scripts/capture.py --config config/roi.local.json --camera X --width 640 --height 480 --check
.venv/bin/python scripts/capture.py --config config/roi.local.json --camera X --width 640 --height 480 --select-roi
```

Trong cửa sổ chụp, nhấn `p` cho ảnh **đủ linh kiện**, `m` cho ảnh **thiếu linh
kiện**, `q` để thoát. Chụp PCB và ánh sáng giống lúc demo; dữ liệu lưu trong
`data/raw/` và `data/metadata.csv`.

## Kiểm tra trên Zynq

Nối cổng USB native của ESP32-S3 vào **USB HOST** của Zynq. Kernel vendor gốc
cần hai mô-đun UVC tương thích đã được cài trên thẻ bring-up; cấu hình CMA và
HDMI 720p được lưu trong `PLAN_WEBCAM_PS_PL.md`. Trên Linux của Zynq:

```bash
lsusb
v4l2-ctl --list-devices
v4l2-ctl -d /dev/videoX --list-formats-ext
VIDEO_DEVICE=/dev/videoX VIDEO_WIDTH=640 VIDEO_HEIGHT=480 /etc/rc5.d/S99webcam-preview start
```

Trước khi chạy dòng cuối, dừng preview cũ bằng
`/etc/rc5.d/S99webcam-preview stop`. Biến `VIDEO_DEVICE` chỉ có tác dụng sau
khi cập nhật script trên board từ `scripts/board_webcam_preview.sh`; bản cũ
cố định `/dev/video1`.

## LED trắng (tạm)

Khi boot, firmware bật 12 LED WS2812B (GRB) trắng ~10% ở **GPIO 2** — mã
trong `main/led_strip_rgb.{c,h}` (`LED_STRIP_GPIO`, `LED_STRIP_COUNT`). GPIO 4
bị camera SCCB SDA chiếm nên không dùng được chân của sketch Arduino cũ.
Đây chỉ là phần tạm để soi sáng khi chụp PCB; bỏ bằng cách xoá 2 file, dòng
`"led_strip_rgb.c"` trong `main/CMakeLists.txt`, dependency `led_strip` và
cuộc gọi trong `app_main`.

## Lỗi đã biết — mở lại luồng lần hai

Sau khi host đóng V4L2 stream rồi mở lại, lần mở thứ hai có thể **chờ mãi**:
stream bulk của TinyUSB còn pending sau lần đóng trước. Đang sửa để demo có
thể chạy lại mà không rút cáp. Trong lúc đó, trên Zynq dùng cách re-authorize
thiết bị USB để reset phiên UVC không cần rút cáp:

```bash
echo 0 > /sys/bus/usb/devices/1-1.3/authorized; sleep 1
echo 1 > /sys/bus/usb/devices/1-1.3/authorized; sleep 2
```

(`board_cnn_hdmi_live.sh` đã tự làm bước này trước mỗi lần chạy demo.)

## Kết quả trên phần cứng (2026-11-03)

- ESP32-S3 được nhận trên cổng COM `/dev/ttyACM0`, flash 16 MB và PSRAM 8 MB.
  Firmware Arduino cũ đã được sao lưu toàn bộ 16 MB trước khi nạp bản UVC.
- ESP-IDF 5.5.1 build thành công; firmware được nạp và kiểm tra hash thành công.
- USB native hiện là `303a:8000 DIY OV2640 ESP32-S3`, V4L2 `/dev/video2`
  trên máy phát triển. Thiết bị công bố duy nhất MJPEG 640×480 @ 15 fps.
- OpenCV đọc được khung hình 480×640. `v4l2-ctl` nhận 60 frame trong 4,4 giây,
  báo khoảng 15 fps. Ảnh thử lưu ở `results/camera/ov2640_uvc_check.jpg`;
  hiện camera hướng vào mặt bàn tối, chưa đánh giá được độ nét PCB.
- Trên Zynq Linux 5.15, cấu hình UVC bulk mặc định (payload 64 byte) gây lỗi
  cấp phát URB; chế độ isochronous gây lỗi submit URB (-27). Bản vá cục bộ
  giữ endpoint USB full-speed 64 byte và gửi payload UVC 128 byte (hai gói).
  Chạy `apply_zynq_uvc_patch.py` sau khi IDF tải managed components.
- Bản `cnn_axi` độc lập ban đầu được dùng để bring-up, nhưng không phản hồi
  trên silicon. Sau đó thiết kế `fpga/vivado/cnn_hdmi/` tích hợp CNN với HDMI
  đã chạy end-to-end trên board bằng model PCB preview; hướng dẫn hiện tại ở
  `PLAN_WEBCAM_PS_PL.md`.

## Kết quả trên phần cứng (2026-11-04)

- LED trắng GPIO 2 hoạt động (ban đầu không sáng do lỗi dây nối phía người
  dùng, không phải firmware); độ sáng cuối cùng 25/255.
- Dùng camera này chụp dataset PCB 3 ROI (R1/R3/R5) → `models/preview_20261104_R1_R3_R5_int8/`.
- Luồng hoàn chỉnh đã chạy trên Zynq: USB camera → decode/preprocess PS → CNN trong PL
  (bitstream `fpga/vivado/cnn_hdmi/`) → PS ghi ảnh + khung kết quả vào BRAM
  HDMI. 3 khung đầu: R1 đủ, R3 thiếu, R5 thiếu — nhãn CNN đúng. Sau khi xác
  định màn đen là lỗi màn hình (không phải FPGA) và hoàn nguyên thiết kế HDMI
  về `FCLK_CLK0` 100 MHz, người dùng xác nhận **màn HDMI hiện hoàn chỉnh**:
  ảnh PCB + khung R1/R3/R5, nhãn cập nhật theo frame.
