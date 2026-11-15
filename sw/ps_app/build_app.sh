#!/usr/bin/env bash
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
: "${EBF_TUTORIAL_DIR:?Set EBF_TUTORIAL_DIR to the vendor hello_world tutorial folder}"
TUT="$EBF_TUTORIAL_DIR"
BSP="$TUT/hello_world.sdk/hello_world_bsp/ps7_cortexa9_0"
VITIS_ROOT="${VITIS_ROOT:-${XILINX_VITIS:-}}"
if [[ -z "$VITIS_ROOT" ]]; then
    echo "Set VITIS_ROOT to your Vitis installation." >&2
    exit 2
fi
GCC="$VITIS_ROOT/gnu/aarch32/lin/gcc-arm-none-eabi/bin/arm-none-eabi-gcc"
SPEC="$TUT/hello_world.sdk/hello_world/Debug/Xilinx.spec"
LSCRIPT="$TUT/hello_world.sdk/hello_world/src/lscript.ld"

cd "$ROOT/sw/ps_app"
"$GCC" -O2 -mcpu=cortex-a9 -mfpu=vfpv3 -mfloat-abi=hard \
    -I"$BSP/include" -c cam_dump.c -o cam_dump.o
"$GCC" -mcpu=cortex-a9 -mfpu=vfpv3 -mfloat-abi=hard -Wl,-build-id=none \
    -specs="$SPEC" -Wl,-T -Wl,"$LSCRIPT" \
    -L"$BSP/lib" -o cam_dump.elf cam_dump.o \
    -Wl,--start-group,-lxil,-lgcc,-lc,--end-group
echo "ELF_OK: $ROOT/sw/ps_app/cam_dump.elf"
