#pragma once

/*
 * Serial console for tuning the camera at runtime, on the same UART as the
 * logs (COM6). Type `help` for the command list.
 *
 * Settings are applied immediately and can be persisted to NVS with `save`,
 * so they survive a reboot without reflashing.
 */

/* Re-apply whatever was saved with `save`. Call after esp_camera_init(). */
void cam_console_apply_saved(void);

/* Start the REPL. Call after cam_console_apply_saved(). */
void cam_console_start(void);
