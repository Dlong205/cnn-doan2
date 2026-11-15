#include "xparameters.h"
#include "xuartps.h"
#include "xil_cache.h"
#include "xil_types.h"

#define BRAM_BASE 0x40000000U
#define WIDTH     176U
#define HEIGHT    144U
#define PAYLOAD   (WIDTH * HEIGHT * 2U)
#define PAYLOAD_MAX (PAYLOAD + 64U)  /* chua du lieu chan doan kem theo */

static XUartPs uart;

void _exit(int code)
{
    (void)code;
    for (;;) { }
}

static void uout(const u8 *buf, unsigned n)
{
    unsigned sent = 0;
    while (sent < n) {
        unsigned k = XUartPs_Send(&uart, (u8 *)(buf + sent), n - sent);
        sent += k;
    }
}

static void uout16(unsigned v)
{
    u8 b[2];
    b[0] = (u8)(v & 0xFF);
    b[1] = (u8)((v >> 8) & 0xFF);
    uout(b, 2);
}

int main(void)
{
    XUartPs_Config *cfg = XUartPs_LookupConfig(XPAR_XUARTPS_0_DEVICE_ID);
    XUartPs_CfgInitialize(&uart, cfg, cfg->BaseAddress);
    XUartPs_SetBaudRate(&uart, 115200);

    const char *banner = "PS CAM DUMP READY\r\n";
    uout((const u8 *)banner, 19);

    volatile u32 *w = (volatile u32 *)BRAM_BASE;
    /* cho capture xong (timeout PL = 2 giay) — khong phu thuoc magic */
    for (volatile unsigned i = 0; i < 60000000U; i++) { }
    Xil_DCacheInvalidateRange(BRAM_BASE, PAYLOAD_MAX + 8U);

    /* DBG: in 12 word dau (0..47 byte, chua header + diag co dinh 24..39) */
    {
        const char *hexd = "0123456789abcdef";
        u8 line[130];
        unsigned n = 0;
        line[n++] = 'H'; line[n++] = ':';
        for (int i = 0; i < 12; i++) {
            u32 v = w[i];
            for (int s = 28; s >= 0; s -= 4) line[n++] = hexd[(v >> s) & 0xF];
            line[n++] = ' ';
        }
        line[n++] = '\r'; line[n++] = '\n';
        uout(line, n);
    }

    u32 count = PAYLOAD;

    const u8 magic[4] = { 'O', 'V', '2', '6' };
    uout(magic, 4);
    uout16(WIDTH);
    uout16(HEIGHT);
    uout16(count);
    uout((const u8 *)(BRAM_BASE + 8U), count);

    const char *tail = "\r\nPS DONE\r\n";
    uout((const u8 *)tail, 11);
    for (;;) { }
    return 0;
}
