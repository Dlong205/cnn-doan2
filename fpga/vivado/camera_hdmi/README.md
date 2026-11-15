# Camera OV2640 trực tiếp lên HDMI

## Bản xem trước màu kín màn hình

`camera_preview_top.sv` lấy đúng nhóm byte OV2640 `U Y0 V Y1`, đổi YUV422 thành RGB và phóng ảnh 176×144 lên toàn bộ màn hình 640×480. Video tiếp tục cập nhật từ camera; không cần PC hay PS. Từ gốc repo chạy `make camera-preview-build` và `make camera-preview-program`. Bitstream ở `fpga/vivado/camera_hdmi/build_preview/camera_preview.runs/impl_1/camera_preview_top.bit`. Bản này đã build với timing đạt và đã nạp JTAG; đang chờ xác nhận trực quan màu/chất lượng từ màn hình.

Bản xám đã xác nhận hoạt động vẫn ở `build_camera/` và có thể nạp lại bằng `make camera-hdmi-program`.

Thiết kế `camera_hdmi_top.sv` hiện là chế độ xem camera liên tục trước khi đưa ảnh vào ROI/CNN. PL cấu hình OV2640 qua SCCB, lấy các byte độ sáng từ DVP và ghi luân phiên vào hai vùng BRAM. HDMI đọc vùng ảnh hoàn tất ở đầu chu kỳ màn hình để tránh đổi ảnh giữa chừng. Đầu ra là ảnh xám 176×144 phóng 3 lần, đặt giữa khung HDMI 640×480 khoảng 59,5 Hz. Độ phân giải và tốc độ cập nhật ảnh camera phụ thuộc cảm biến/cấu hình, không bằng tốc độ làm tươi HDMI.

## Kết nối và chạy

- Camera nối theo [bảng chân J24](../../../docs/CAMERA_J24_WIRING.md); HDMI nối với màn hình. Module OV2640 này có clock 12 MHz riêng nên không nối XCLK.
- Từ gốc repo, chạy `make camera-hdmi-build`, rồi `make camera-hdmi-program`. Bitstream nằm ở `fpga/vivado/camera_hdmi/build_camera/camera_hdmi.runs/impl_1/camera_hdmi_top.bit`. Sau khi tắt nguồn cần nạp lại qua JTAG.
- Bài kiểm tra riêng HDMI với tám dải màu dùng `make camera-hdmi-test-build` và `make camera-hdmi-test-program`; nạp bài này sẽ thay thế video camera đang chạy.

LED0 nhấp nháy khi clock PL chạy; LED1 sáng khi ghi xong cấu hình camera; LED2 sáng sau khi HDMI nhận được ít nhất một frame; LED3 sáng sau ít nhất hai frame. Viền đổi màu theo frame. Người dùng đã xác nhận trên board rằng ảnh thay đổi theo chuyển động trước ống kính, ảnh xám nằm giữa màn hình có viền xanh, và LED0/1/2/3 có trạng thái dự kiến.

## Giới hạn và bước tích hợp tiếp

- VSYNC trên dây J24-9/W6 chỉ được đo một cạnh trong 10 giây; hiện PL nhận biết đầu khung bằng khoảng trống dài giữa các xung HREF. Cần đo dạng sóng hoặc sửa đồng bộ VSYNC trước khi coi đường thu ảnh đủ ổn định cho dữ liệu huấn luyện.
- Camera hiện ở CIF YUV422, lấy độ sáng và giảm còn 176×144. Chưa có màu, chưa dùng PS/SD, chưa trích ROI hoặc chạy CNN. Bản snapshot PC trước đây còn sọc/xé hàng; cần kiểm tra chất lượng ảnh HDMI và khung chụp trước khi ghép CNN.
- PCLK ở J24-10/V6 không phải chân clock chuyên dụng. XDC dùng `CLOCK_DEDICATED_ROUTE FALSE` để route được bài thử; cần xem xét đường clock hoặc cách lấy mẫu cho bản cuối.

Luồng tích hợp dự kiến: `OV2640 → bộ nhận frame hiện tại → BRAM → HDMI` và đồng thời `BRAM → crop/resize ROI 32×32 → CNN → nhãn`. HDMI tiếp tục hiển thị video trong lúc CNN xử lý ROI của frame đã hoàn tất.
