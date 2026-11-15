#!/bin/sh
# Start the USB webcam preview on the vendor HDMI framebuffer.

case "$1" in
    start)
        video_device=${VIDEO_DEVICE:-/dev/video1}
        video_width=${VIDEO_WIDTH:-640}
        video_height=${VIDEO_HEIGHT:-480}
        grep -q '^videobuf2_vmalloc ' /proc/modules || insmod /boot/videobuf2-vmalloc.ko || exit 1
        grep -q '^uvcvideo ' /proc/modules || insmod /boot/uvcvideo.ko || exit 1
        sleep 2
        if [ ! -e "$video_device" ] || [ ! -e /dev/fb0 ]; then
            echo 'Webcam or HDMI framebuffer unavailable' >&2
            exit 1
        fi
        gst-launch-1.0 -q v4l2src device="$video_device" ! \
            "image/jpeg,width=$video_width,height=$video_height" ! jpegdec ! videoconvert ! \
            videoscale ! fbdevsink device=/dev/fb0 sync=false \
            > /var/log/webcam-preview.log 2>&1 &
        echo "$!" > /var/run/webcam-preview.pid
        ;;
    stop)
        if [ -f /var/run/webcam-preview.pid ]; then
            kill "$(cat /var/run/webcam-preview.pid)" 2>/dev/null || true
            rm -f /var/run/webcam-preview.pid
        fi
        ;;
    *)
        echo "Usage: $0 {start|stop}" >&2
        exit 1
        ;;
esac
