#include "led_strip_rgb.h"

#include "led_strip.h"
#include "esp_log.h"
#include "esp_check.h"

static const char *TAG = "ledstrip";

static led_strip_handle_t s_strip;

esp_err_t led_strip_rgb_init(void)
{
    led_strip_config_t strip_cfg = {
        .strip_gpio_num   = LED_STRIP_GPIO,
        .max_leds         = LED_STRIP_COUNT,
        .led_pixel_format = LED_PIXEL_FORMAT_GRB,
        .led_model        = LED_MODEL_WS2812,
        .flags.invert_out = false,
    };
    led_strip_rmt_config_t rmt_cfg = {
        .clk_src           = RMT_CLK_SRC_DEFAULT,
        .resolution_hz     = 10 * 1000 * 1000,
        .mem_block_symbols = 64,
        .flags.with_dma    = false,
    };

    ESP_RETURN_ON_ERROR(led_strip_new_rmt_device(&strip_cfg, &rmt_cfg, &s_strip),
                        TAG, "led_strip_new_rmt_device failed");

    /* Half of the old Arduino sketch brightness (setBrightness(25)). */
    for (int i = 0; i < LED_STRIP_COUNT; i++) {
        ESP_RETURN_ON_ERROR(led_strip_set_pixel(s_strip, i, 25, 25, 25),
                            TAG, "set_pixel(%d) failed", i);
    }
    ESP_RETURN_ON_ERROR(led_strip_refresh(s_strip), TAG, "refresh failed");

    ESP_LOGI(TAG, "12 LEDs white on GPIO%d, brightness 25/255", LED_STRIP_GPIO);
    return ESP_OK;
}
