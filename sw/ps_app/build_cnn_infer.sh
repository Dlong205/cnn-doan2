#!/usr/bin/env bash
# Build cnn_infer for the vendor Linux (ARM hard-float, dynamic glibc 2.30).
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VITIS_ROOT="${VITIS_ROOT:-${XILINX_VITIS:-}}"
if [[ -z "$VITIS_ROOT" ]]; then
    echo "Set VITIS_ROOT to your Vitis installation (for example /tools/Xilinx/Vitis/2020.1)." >&2
    exit 2
fi
G="$VITIS_ROOT/gnu/aarch32/lin/gcc-arm-linux-gnueabi"
SYS="$G/cortexa9t2hf-neon-xilinx-linux-gnueabi"
cd "$ROOT/sw/ps_app"
"$G/bin/arm-linux-gnueabihf-gcc" -O2 -mcpu=cortex-a9 -mfpu=vfpv3 -mfloat-abi=hard \
    --sysroot="$SYS" cnn_infer.c -o cnn_infer.elf
echo "ELF_OK: $ROOT/sw/ps_app/cnn_infer.elf"
