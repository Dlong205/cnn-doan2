#pragma once

#include "esp_err.h"

/* WS2812B strip. GPIO 2 is free on this board: GPIO 4 is taken by the
 * camera SCCB SDA (CAM_PIN_SIOD), and 5/6/7/8-13/16-18 by the camera bus. */
#define LED_STRIP_GPIO   2
#define LED_STRIP_COUNT  12

/* Turn on all LEDs white at ~20% brightness (50/255), mirroring the old
 * Arduino sketch. Temporary until the real illumination wiring is fixed. */
esp_err_t led_strip_rgb_init(void);
