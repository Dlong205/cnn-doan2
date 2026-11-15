/*
 * OV2640 red 18-pin breakout (2 rows of 9) -> ESP32-S3.
 *
 * Board silkscreen, as labelled:
 *   top row:    GND  SCL  SDA  D0  D2  D4  D6  DCLK  PWDN
 *   bottom row: 3.3  VSYNC HREF RST D1  D3  D5  D7    NC
 *
 * DCLK is the pixel clock (what most boards call PCLK). This board exposes no
 * XCLK pin, so it is expected to clock itself -- see CAM_PIN_XCLK below.
 *
 * These GPIOs avoid every pin the S3 reserves: flash/PSRAM (26-37, and 33-37 are
 * in use because this is an N16R8 with octal PSRAM), USB (19/20), UART0 (43/44)
 * and strapping (0, 3, 45, 46). GPIO22-25 do not exist on the S3.
 */
#pragma once

#define CAM_PIN_PWDN    -1   /* board "PWDN" -> tie to GND (active high) */
#define CAM_PIN_RESET   -1   /* board "RST"  -> tie to 3V3 (active low)  */

/*
 * CONFIRMED from the board datasheet: pin 18 "NC" is Not Used, and the P1
 * schematic has no XCLK line at all. This board has no master-clock input, so
 * it carries its own oscillator (on the underside -- nothing on the front).
 *
 * -1 tells the driver not to generate a master clock. Do not wire anything to
 * the NC pad; it goes nowhere.
 */
#define CAM_PIN_XCLK    -1

#define CAM_PIN_SIOD     4   /* board "SDA" */
#define CAM_PIN_SIOC     5   /* board "SCL" */

#define CAM_PIN_D7      16
#define CAM_PIN_D6      17
#define CAM_PIN_D5      18
#define CAM_PIN_D4      12
#define CAM_PIN_D3      10
#define CAM_PIN_D2       8
#define CAM_PIN_D1       9
#define CAM_PIN_D0      11

#define CAM_PIN_VSYNC    6
#define CAM_PIN_HREF     7
#define CAM_PIN_PCLK    13   /* board "DCLK" */

/* Only used when CAM_PIN_XCLK is a real pin. 20 MHz is the safe default;
 * drop to 10000000 if frames come out torn or striped. */
#define CAM_XCLK_HZ     20000000

