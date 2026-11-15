/*
 * Runtime camera tuning over the serial console.
 *
 * Everything here drives OV2640 registers through esp32-camera's sensor_t, so
 * changes take effect on the next frame -- no reflash, and no restart of the
 * UVC stream. Frame *dimensions* are deliberately not adjustable at runtime:
 * the USB host negotiates those when it opens the stream, so changing them
 * underneath it produces corrupt frames.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "esp_console.h"
#include "esp_camera.h"
#include "esp_log.h"
#include "nvs.h"
#include "nvs_flash.h"

#include "cam_console.h"

static const char *TAG = "cam_cfg";
static const char *NVS_NS = "camcfg";

/* Each tunable: NVS key, range, and the sensor_t setter it drives. */
typedef struct {
    const char *name;
    const char *help;
    int         min;
    int         max;
    int (*apply)(sensor_t *s, int v);
    int (*read)(sensor_t *s);
} cam_setting_t;

static int set_quality(sensor_t *s, int v)    { return s->set_quality(s, v); }
static int get_quality(sensor_t *s)           { return s->status.quality; }
static int set_bright(sensor_t *s, int v)     { return s->set_brightness(s, v); }
static int get_bright(sensor_t *s)            { return s->status.brightness; }
static int set_contrast(sensor_t *s, int v)   { return s->set_contrast(s, v); }
static int get_contrast(sensor_t *s)          { return s->status.contrast; }
static int set_saturation(sensor_t *s, int v) { return s->set_saturation(s, v); }
static int get_saturation(sensor_t *s)        { return s->status.saturation; }
static int set_gainceiling(sensor_t *s, int v){ return s->set_gainceiling(s, (gainceiling_t)v); }
static int get_gainceiling(sensor_t *s)       { return s->status.gainceiling; }
static int set_hmirror(sensor_t *s, int v)    { return s->set_hmirror(s, v); }
static int get_hmirror(sensor_t *s)           { return s->status.hmirror; }
static int set_vflip(sensor_t *s, int v)      { return s->set_vflip(s, v); }
static int get_vflip(sensor_t *s)             { return s->status.vflip; }

static const cam_setting_t SETTINGS[] = {
    { "quality",     "JPEG quality, LOWER number = better image, bigger frames, fewer fps",
      0,  63, set_quality,     get_quality     },
    { "brightness",  "image brightness",              -2,  2, set_bright,      get_bright      },
    { "contrast",    "image contrast",                -2,  2, set_contrast,    get_contrast    },
    { "saturation",  "colour saturation",             -2,  2, set_saturation,  get_saturation  },
    { "gainceiling", "max auto-gain, higher = brighter in low light but noisier",
      0,   6, set_gainceiling, get_gainceiling },
    { "hmirror",     "mirror horizontally (0/1)",      0,  1, set_hmirror,     get_hmirror     },
    { "vflip",       "flip vertically (0/1)",          0,  1, set_vflip,       get_vflip       },
};

#define N_SETTINGS (sizeof(SETTINGS) / sizeof(SETTINGS[0]))

static const cam_setting_t *find_setting(const char *name)
{
    for (size_t i = 0; i < N_SETTINGS; i++) {
        if (strcmp(SETTINGS[i].name, name) == 0) {
            return &SETTINGS[i];
        }
    }
    return NULL;
}

/* ------------------------------------------------------------------ commands */

static int cmd_show(int argc, char **argv)
{
    sensor_t *s = esp_camera_sensor_get();
    if (!s) {
        printf("no camera\n");
        return 1;
    }

    printf("\n  %-12s %6s   %s\n", "setting", "value", "range");
    printf("  ---------------------------------------------------------\n");
    for (size_t i = 0; i < N_SETTINGS; i++) {
        printf("  %-12s %6d   %d..%d\n", SETTINGS[i].name, SETTINGS[i].read(s),
               SETTINGS[i].min, SETTINGS[i].max);
    }
    printf("\n  frame: %ux%u   (set by the USB host, not here)\n\n",
           (unsigned)resolution[s->status.framesize].width,
           (unsigned)resolution[s->status.framesize].height);
    return 0;
}

static int cmd_set(int argc, char **argv)
{
    if (argc != 3) {
        printf("usage: set <setting> <value>   (try `show` for the list)\n");
        return 1;
    }

    const cam_setting_t *cfg = find_setting(argv[1]);
    if (!cfg) {
        printf("unknown setting '%s' -- try `show`\n", argv[1]);
        return 1;
    }

    char *end = NULL;
    long v = strtol(argv[2], &end, 10);
    if (end == argv[2] || *end != '\0') {
        printf("'%s' is not a number\n", argv[2]);
        return 1;
    }
    if (v < cfg->min || v > cfg->max) {
        printf("%s must be %d..%d\n", cfg->name, cfg->min, cfg->max);
        return 1;
    }

    sensor_t *s = esp_camera_sensor_get();
    if (!s) {
        printf("no camera\n");
        return 1;
    }
    if (cfg->apply(s, (int)v) != 0) {
        printf("the sensor rejected that value\n");
        return 1;
    }

    printf("%s = %ld\n", cfg->name, v);
    return 0;
}

static int cmd_save(int argc, char **argv)
{
    sensor_t *s = esp_camera_sensor_get();
    if (!s) {
        printf("no camera\n");
        return 1;
    }

    nvs_handle_t h;
    esp_err_t err = nvs_open(NVS_NS, NVS_READWRITE, &h);
    if (err != ESP_OK) {
        printf("nvs_open failed: %s\n", esp_err_to_name(err));
        return 1;
    }

    for (size_t i = 0; i < N_SETTINGS; i++) {
        nvs_set_i32(h, SETTINGS[i].name, SETTINGS[i].read(s));
    }
    err = nvs_commit(h);
    nvs_close(h);

    printf(err == ESP_OK ? "saved -- these now apply at boot\n"
                         : "commit failed\n");
    return err == ESP_OK ? 0 : 1;
}

static int cmd_forget(int argc, char **argv)
{
    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READWRITE, &h) != ESP_OK) {
        printf("nvs_open failed\n");
        return 1;
    }
    nvs_erase_all(h);
    nvs_commit(h);
    nvs_close(h);
    printf("cleared -- firmware defaults apply at next boot\n");
    return 0;
}

/* ----------------------------------------------------------------- lifecycle */

void cam_console_apply_saved(void)
{
    sensor_t *s = esp_camera_sensor_get();
    if (!s) {
        return;
    }

    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READONLY, &h) != ESP_OK) {
        return;   /* nothing saved yet -- not an error */
    }

    int applied = 0;
    for (size_t i = 0; i < N_SETTINGS; i++) {
        int32_t v;
        if (nvs_get_i32(h, SETTINGS[i].name, &v) == ESP_OK) {
            if (v >= SETTINGS[i].min && v <= SETTINGS[i].max &&
                SETTINGS[i].apply(s, (int)v) == 0) {
                applied++;
            }
        }
    }
    nvs_close(h);

    if (applied) {
        ESP_LOGI(TAG, "restored %d saved camera settings", applied);
    }
}

void cam_console_start(void)
{
    esp_console_repl_t *repl = NULL;
    esp_console_repl_config_t repl_cfg = ESP_CONSOLE_REPL_CONFIG_DEFAULT();
    repl_cfg.prompt = "cam>";
    repl_cfg.max_cmdline_length = 128;

    esp_console_dev_uart_config_t uart_cfg = ESP_CONSOLE_DEV_UART_CONFIG_DEFAULT();
    if (esp_console_new_repl_uart(&uart_cfg, &repl_cfg, &repl) != ESP_OK) {
        ESP_LOGE(TAG, "could not start the console");
        return;
    }

    esp_console_register_help_command();

    const esp_console_cmd_t cmds[] = {
        { .command = "show",   .help = "print every setting and its range", .func = cmd_show },
        { .command = "set",    .help = "set <setting> <value>",             .func = cmd_set  },
        { .command = "save",   .help = "persist current settings to NVS",   .func = cmd_save },
        { .command = "forget", .help = "erase saved settings",              .func = cmd_forget },
    };
    for (size_t i = 0; i < sizeof(cmds) / sizeof(cmds[0]); i++) {
        ESP_ERROR_CHECK(esp_console_cmd_register(&cmds[i]));
    }

    ESP_ERROR_CHECK(esp_console_start_repl(repl));
    ESP_LOGI(TAG, "console ready -- type `help`, or `set quality 20` to trade detail for fps");
}
