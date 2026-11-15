#!/bin/sh
set -eu

CAM=/dev/video1
APP=/tmp/cnn_hdmi_demo
LOG=/tmp/pcb_cnn.log
GSTLOG=/tmp/pcb_gst.log
SYSFS=/sys/bus/usb/devices/1-1.3/authorized

case "${1:-start}" in
  run)
    gst-launch-1.0 -q v4l2src device="$CAM" \
      ! 'image/jpeg,width=640,height=480,framerate=15/1' \
      ! jpegdec ! videoconvert \
      ! 'video/x-raw,format=BGR,width=640,height=480' \
      ! fdsink fd=1 sync=false 2>"$GSTLOG" \
      | "$APP" 2>"$LOG"
    ;;
  start)
    test -x "$APP"
    test -e "$SYSFS"
    if pidof cnn_hdmi_demo >/dev/null 2>&1; then
      echo "PCB camera demo already running"
      exit 0
    fi
    # TinyUSB's bulk stream can remain pending after the previous V4L2 close.
    # Reauthorizing the device resets the UVC session without unplugging it.
    echo 0 > "$SYSFS"
    sleep 1
    echo 1 > "$SYSFS"
    sleep 2
    nohup sh "$0" run </dev/null >/tmp/pcb_live_shell.log 2>&1 &
    echo "PCB camera demo started as PID $!"
    ;;
  stop)
    killall cnn_hdmi_demo gst-launch-1.0 2>/dev/null || true
    ;;
  status)
    if pidof cnn_hdmi_demo >/dev/null 2>&1; then
      echo "running"
      tail -3 "$LOG"
    else
      echo "stopped"
      tail -3 "$LOG" 2>/dev/null || true
      tail -3 "$GSTLOG" 2>/dev/null || true
    fi
    if [ -e /sys/bus/usb/devices/1-1.3/authorized ]; then
      echo "FCLK0=$(devmem 0xF8000170 32)"
    fi
    ;;
  *) echo "usage: $0 {start|stop|status|run}" >&2; exit 2;;
esac
