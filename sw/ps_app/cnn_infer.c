/*
 * cnn_infer.c - Linux userspace driver for the cnn_axi PL design.
 *
 * The PL exposes a 64 KiB BRAM at 0x40000000 (AXI GP0). Layout (word = u32):
 *   0x000..0x0FF  tensor (1024 bytes, little-endian)
 *   0x100         CTRL   (bit0 = START)
 *   0x101         STATUS (bit0 = DONE, bit1 = BUSY)
 *   0x102         LABEL
 *   0x103         SCORE0 (PRESENT)
 *   0x104         SCORE1 (MISSING)
 *
 * Usage: cnn_infer <tensor.raw>   # 1024-byte uint8 raster 32x32
 * Prints: LABEL=<0|1> SCORE0=<int> SCORE1=<int>
 */

#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#define BRAM_BASE 0x40000000UL
#define BRAM_SIZE 0x10000UL
#define OFF_CTRL   0x400U
#define OFF_STATUS 0x404U
#define OFF_LABEL  0x408U
#define OFF_SCORE0 0x40CU
#define OFF_SCORE1 0x410U
#define OFF_DEBUG_FIRST 0x414U
#define OFF_DEBUG_LAST  0x418U
#define OFF_DEBUG_GAP0  0x41CU
#define OFF_DEBUG_BIAS0 0x420U

static void die(const char *msg) {
    perror(msg);
    exit(1);
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s <tensor.raw>\n", argv[0]);
        return 2;
    }

    uint8_t tensor[1024];
    FILE *f = fopen(argv[1], "rb");
    if (!f) die("fopen");
    if (fread(tensor, 1, 1024, f) != 1024) {
        fprintf(stderr, "ERROR: tensor file must be exactly 1024 bytes\n");
        return 2;
    }
    fclose(f);

    int fd = open("/dev/mem", O_RDWR | O_SYNC);
    if (fd < 0) die("/dev/mem");
    volatile uint32_t *bram = (volatile uint32_t *)mmap(
        NULL, BRAM_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, BRAM_BASE);
    if (bram == MAP_FAILED) die("mmap");
    close(fd);

    /* Reset result words and CTRL. */
    bram[OFF_STATUS / 4] = 0;
    bram[OFF_LABEL / 4] = 0xDEADBEEF;
    bram[OFF_SCORE0 / 4] = 0;
    bram[OFF_SCORE1 / 4] = 0;
    bram[OFF_DEBUG_FIRST / 4] = 0;
    bram[OFF_DEBUG_LAST / 4] = 0;
    bram[OFF_DEBUG_GAP0 / 4] = 0;
    bram[OFF_DEBUG_BIAS0 / 4] = 0;
    bram[OFF_CTRL / 4] = 0;

    /* Pack 1024 bytes into 256 little-endian words. */
    for (unsigned w = 0; w < 256; ++w) {
        uint32_t word = 0;
        for (int b = 0; b < 4; ++b)
            word |= (uint32_t)tensor[4 * w + b] << (8 * b);
        bram[w] = word;
    }

    /* Trigger. */
    bram[OFF_CTRL / 4] = 1;

    /* Poll DONE (status bit0). */
    unsigned timeout = 0;
    while (!(bram[OFF_STATUS / 4] & 1u)) {
        if (++timeout > 10000000u) {
            fprintf(stderr, "ERROR: timeout waiting for CNN DONE\n");
            return 1;
        }
    }

    uint32_t label = bram[OFF_LABEL / 4] & 0xFF;
    int32_t score0 = (int32_t)bram[OFF_SCORE0 / 4];
    int32_t score1 = (int32_t)bram[OFF_SCORE1 / 4];
    printf("LABEL=%u SCORE0=%d SCORE1=%d\n", label, score0, score1);
    printf("BRAM_FIRST=0x%08x BRAM_LAST=0x%08x\n",
           bram[OFF_DEBUG_FIRST / 4], bram[OFF_DEBUG_LAST / 4]);
    printf("GAP0=%d FC_BIAS0=%d\n", (int32_t)bram[OFF_DEBUG_GAP0 / 4],
           (int32_t)bram[OFF_DEBUG_BIAS0 / 4]);

    munmap((void *)bram, BRAM_SIZE);
    return 0;
}
