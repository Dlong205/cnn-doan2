"""Read UVC probe/commit controls from the camera through usbfs on Zynq."""
import ctypes as C
import os
import struct
import sys

class Control(C.Structure):
    _fields_ = [("requesttype", C.c_ubyte), ("request", C.c_ubyte),
                ("value", C.c_ushort), ("index", C.c_ushort),
                ("length", C.c_ushort), ("timeout", C.c_uint),
                ("data", C.c_void_p)]

fd = os.open(sys.argv[1] if len(sys.argv) > 1 else "/dev/bus/usb/001/004", os.O_RDWR)
buf = C.create_string_buffer(48)
for selector in (1, 2):
    for request in (0x81, 0x82, 0x83, 0x87):
        ctrl = Control(0xa1, request, selector << 8, 1, 48, 1000, C.addressof(buf))
        ret = C.CDLL(None, use_errno=True).ioctl(fd, 0xc0105500, C.byref(ctrl))
        if ret < 0:
            print(selector, hex(request), "errno", C.get_errno())
            continue
        data = buf.raw
        print(selector, hex(request), "bytes", ret,
              "format", data[2], "frame", data[3],
              "interval", struct.unpack_from("<I", data, 4)[0],
              "maxframe", struct.unpack_from("<I", data, 18)[0],
              "maxpayload", struct.unpack_from("<I", data, 22)[0])
os.close(fd)
