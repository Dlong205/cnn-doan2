/*
 * OV2640 USB UVC webcam for ESP32-S3.
 *
 * Boot sequence:
 *   1. Self-test in RGB565/QVGA -- proves SCCB talks and the parallel bus moves
 *      real data. This is the part that tells you whether your wiring is right.
 *   2. Re-init in JPEG/VGA and expose the camera over native USB UVC.
 */
#include "esp_log.h"
#include "esp_camera.h"
#include "esp_psram.h"
#include "nvs_flash.h"

#include "esp_check.h"
#include "esp_heap_caps.h"

#include "cam_console.h"
#include "cam_pins.h"
#include "led_strip_rgb.h"

#include "usb_device_uvc.h"

static const char *TAG = "ov2640";

/*
 * AEC/AGC only converge across successive captures, so throw frames away for a
 * moment. Sleeping without grabbing does not settle exposure.
 */
static void settle_exposure(int frames)
{
    for (int i = 0; i < frames; i++) {
        camera_fb_t *warm = esp_camera_fb_get();
        if (warm) esp_camera_fb_return(warm);
    }
}

/* ------------------------------------------------------------------ camera */

static camera_config_t make_cfg(pixformat_t fmt, framesize_t size, int fb_count)
{
    camera_config_t c = {
        .pin_pwdn     = CAM_PIN_PWDN,
        .pin_reset    = CAM_PIN_RESET,
        .pin_xclk     = CAM_PIN_XCLK,
        .pin_sccb_sda = CAM_PIN_SIOD,
        .pin_sccb_scl = CAM_PIN_SIOC,

        .pin_d7 = CAM_PIN_D7, .pin_d6 = CAM_PIN_D6,
        .pin_d5 = CAM_PIN_D5, .pin_d4 = CAM_PIN_D4,
        .pin_d3 = CAM_PIN_D3, .pin_d2 = CAM_PIN_D2,
        .pin_d1 = CAM_PIN_D1, .pin_d0 = CAM_PIN_D0,

        .pin_vsync = CAM_PIN_VSYNC,
        .pin_href  = CAM_PIN_HREF,
        .pin_pclk  = CAM_PIN_PCLK,

        .xclk_freq_hz = CAM_XCLK_HZ,
        .ledc_timer   = LEDC_TIMER_0,
        .ledc_channel = LEDC_CHANNEL_0,

        .pixel_format = fmt,
        .frame_size   = size,
        .jpeg_quality = 14,   /* higher number = smaller frames; 12 overflows at SVGA+ */
        .fb_count     = fb_count,
        .fb_location  = CAMERA_FB_IN_PSRAM,
        .grab_mode    = CAMERA_GRAB_WHEN_EMPTY,
    };
    return c;
}

static void explain_init_failure(esp_err_t err)
{
    ESP_LOGE(TAG, "esp_camera_init failed: %s (0x%x)", esp_err_to_name(err), err);
    ESP_LOGE(TAG, " ");
    ESP_LOGE(TAG, "Most likely causes, in order:");
    ESP_LOGE(TAG, "  1. SCCB has no pull-ups. Measure SIOC(GPIO%d) and SIOD(GPIO%d)",
             CAM_PIN_SIOC, CAM_PIN_SIOD);
    ESP_LOGE(TAG, "     to 3V3 -- you want ~4.7k. Open circuit means add your own.");
    ESP_LOGE(TAG, "  2. Camera not powered. Check 3V3 and GND are actually seated.");
    ESP_LOGE(TAG, "  3. PWDN floating. It is active HIGH -- tie it to GND.");
    ESP_LOGE(TAG, "  4. RESET floating. It is active LOW -- tie it to 3V3.");
    ESP_LOGE(TAG, "  5. SIOC and SIOD swapped.");
#if CAM_PIN_XCLK < 0
    ESP_LOGE(TAG, " ");
    ESP_LOGE(TAG, "XCLK is -1 because this board has no master-clock input (pin 18 NC");
    ESP_LOGE(TAG, "is Not Used per the datasheet). It must clock itself. Do NOT wire");
    ESP_LOGE(TAG, "anything to the NC pad -- it goes nowhere.");
#endif
}

/*
 * Looks at the spread of byte values in the frame. A bus that is disconnected,
 * or stuck because PCLK/HREF/VSYNC are miswired, produces a frame that is
 * entirely one value. Real image data never does.
 */
static bool frame_looks_alive(const camera_fb_t *fb)
{
    uint8_t lo = 0xFF, hi = 0x00;
    uint64_t sum = 0;

    for (size_t i = 0; i < fb->len; i++) {
        uint8_t v = fb->buf[i];
        if (v < lo) lo = v;
        if (v > hi) hi = v;
        sum += v;
    }

    ESP_LOGI(TAG, "  %ux%u  %u bytes  min=%u max=%u mean=%llu",
             fb->width, fb->height, (unsigned)fb->len, lo, hi,
             (unsigned long long)(sum / (fb->len ? fb->len : 1)));

    return hi != lo;
}

static bool camera_selftest(void)
{
    ESP_LOGI(TAG, "--- self-test: RGB565 QVGA ---");

    camera_config_t cfg = make_cfg(PIXFORMAT_RGB565, FRAMESIZE_QVGA, 2);
    esp_err_t err = esp_camera_init(&cfg);
    if (err != ESP_OK) {
        explain_init_failure(err);
        return false;
    }

    sensor_t *s = esp_camera_sensor_get();
    if (!s) {
        ESP_LOGE(TAG, "sensor handle is NULL after a successful init");
        esp_camera_deinit();
        return false;
    }

    ESP_LOGI(TAG, "sensor PID=0x%02x VER=0x%02x MIDH=0x%02x MIDL=0x%02x",
             s->id.PID, s->id.VER, s->id.MIDH, s->id.MIDL);
    if (s->id.PID == OV2640_PID) {
        ESP_LOGI(TAG, "OV2640 detected -- SCCB is working");
    } else {
        ESP_LOGW(TAG, "expected OV2640 (PID 0x%02x), got 0x%02x", OV2640_PID, s->id.PID);
    }

    int alive = 0;
    for (int i = 0; i < 5; i++) {
        camera_fb_t *fb = esp_camera_fb_get();
        if (!fb) {
            ESP_LOGE(TAG, "  frame %d: capture TIMED OUT", i);
            ESP_LOGE(TAG, "  -> no VSYNC edges. Check VSYNC(GPIO%d), HREF(GPIO%d), PCLK(GPIO%d)",
                     CAM_PIN_VSYNC, CAM_PIN_HREF, CAM_PIN_PCLK);
            continue;
        }
        if (frame_looks_alive(fb)) alive++;
        esp_camera_fb_return(fb);
    }

    esp_camera_deinit();

    if (alive == 0) {
        ESP_LOGE(TAG, " ");
        ESP_LOGE(TAG, "Every frame was a single flat value -- the data bus is not moving.");
        ESP_LOGE(TAG, "Check D0-D7 continuity, and that PCLK is connected.");
        return false;
    }

    ESP_LOGI(TAG, "self-test PASSED (%d/5 frames carried real data)", alive);
    return true;
}

/* ---------------------------------------------------------------- uvc webcam */
/* One frame in flight: the UVC stack asks for a buffer, then hands it back. */
static camera_fb_t *s_cam_fb;
static uvc_fb_t     s_uvc_fb;

static esp_err_t uvc_start_cb(uvc_format_t format, int width, int height, int rate, void *ctx)
{
    ESP_LOGI(TAG, "UVC host opened stream: %dx%d @ %d fps (format %d)",
             width, height, rate, (int)format);

    sensor_t *s = esp_camera_sensor_get();
    if (s) {
        framesize_t fs = FRAMESIZE_SVGA;
        if (width <= 320)      fs = FRAMESIZE_QVGA;
        else if (width <= 480) fs = FRAMESIZE_HVGA;
        else if (width <= 640) fs = FRAMESIZE_VGA;
        else if (width <= 800) fs = FRAMESIZE_SVGA;
        else if (width <= 1280) fs = FRAMESIZE_HD;
        else                    fs = FRAMESIZE_UXGA;
        s->set_framesize(s, fs);
        settle_exposure(4);
    }
    return ESP_OK;
}

static uvc_fb_t *uvc_fb_get_cb(void *ctx)
{
    s_cam_fb = esp_camera_fb_get();
    if (!s_cam_fb) {
        return NULL;
    }
    s_uvc_fb.buf       = s_cam_fb->buf;
    s_uvc_fb.len       = s_cam_fb->len;
    s_uvc_fb.width     = s_cam_fb->width;
    s_uvc_fb.height    = s_cam_fb->height;
    s_uvc_fb.format    = UVC_FORMAT_JPEG;
    s_uvc_fb.timestamp = s_cam_fb->timestamp;
    return &s_uvc_fb;
}

static void uvc_fb_return_cb(uvc_fb_t *fb, void *ctx)
{
    if (s_cam_fb) {
        esp_camera_fb_return(s_cam_fb);
        s_cam_fb = NULL;
    }
}

static void uvc_stop_cb(void *ctx)
{
    ESP_LOGI(TAG, "UVC host closed stream");
    if (s_cam_fb) {
        esp_camera_fb_return(s_cam_fb);
        s_cam_fb = NULL;
    }
}

#define UVC_XFER_BUF_SIZE  (512 * 1024)   /* must exceed one JPEG frame; UXGA needs room */

static esp_err_t uvc_start(void)
{
    uint8_t *buf = heap_caps_malloc(UVC_XFER_BUF_SIZE, MALLOC_CAP_SPIRAM);
    if (!buf) {
        ESP_LOGE(TAG, "no PSRAM for the UVC transfer buffer");
        return ESP_ERR_NO_MEM;
    }

    uvc_device_config_t cfg = {
        .uvc_buffer      = buf,
        .uvc_buffer_size = UVC_XFER_BUF_SIZE,
        .start_cb        = uvc_start_cb,
        .fb_get_cb       = uvc_fb_get_cb,
        .fb_return_cb    = uvc_fb_return_cb,
        .stop_cb         = uvc_stop_cb,
        .cb_ctx          = NULL,
    };

    ESP_RETURN_ON_ERROR(uvc_device_config(0, &cfg), TAG, "uvc_device_config failed");
    ESP_RETURN_ON_ERROR(uvc_device_init(), TAG, "uvc_device_init failed");
    return ESP_OK;
}

/* --------------------------------------------------------------------- main */

void app_main(void)
{
    if (led_strip_rgb_init() != ESP_OK) {
        ESP_LOGW(TAG, "LED strip failed -- continuing without it");
    }

    esp_err_t nvs = nvs_flash_init();
    if (nvs == ESP_ERR_NVS_NO_FREE_PAGES || nvs == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ESP_ERROR_CHECK(nvs_flash_init());
    }

    if (esp_psram_is_initialized()) {
        ESP_LOGI(TAG, "PSRAM: %u KB", (unsigned)(esp_psram_get_size() / 1024));
    } else {
        ESP_LOGE(TAG, "No PSRAM. Enable it in menuconfig and pick the right mode");
        ESP_LOGE(TAG, "(octal for N8R8/N16R8, quad for N8R2) or frames will not fit.");
    }

    if (!camera_selftest()) {
        ESP_LOGE(TAG, "stopping -- fix the wiring above, then reset the board");
        return;
    }

    camera_config_t cfg = make_cfg(PIXFORMAT_JPEG, FRAMESIZE_VGA, 2);
    ESP_ERROR_CHECK(esp_camera_init(&cfg));
    ESP_LOGI(TAG, "camera up in JPEG/VGA");

    cam_console_apply_saved();
    cam_console_start();

    ESP_ERROR_CHECK(uvc_start());
    ESP_LOGI(TAG, "USB UVC webcam ready");
}
