// The screen.
//
// The PC draws every picture and sends it as JPEG; the ESP32 only unpacks it
// and passes it on to the panel. A picture consists of two JPEG files, its
// left and its right part, so that both processor cores can unpack at the
// same time. Both do it in strips of 16 lines, so no memory for a whole
// picture is needed, and one strip travels to the panel by DMA while the
// next one is being unpacked.
//
// "Left" and "right" are meant as the panel sees it, 240 pixels wide and 320
// high. The screen is mounted sideways, so to the user the two parts are one
// above the other.

#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

// Width of the two parts. A multiple of 16, which is what JPEG works with.
#define PICTURE_LEFT_WIDTH      128
#define PICTURE_RIGHT_WIDTH     112

typedef struct {
    uint8_t *data;              // the left JPEG file, then the right one
    size_t left_bytes;
    size_t right_bytes;
    uint16_t sequence;
    int64_t received_us;        // when the last byte arrived
} picture_t;


esp_err_t display_init(void);

// Largest picture that fits in the buffers, both files together. 0 when the
// screen is not working.
size_t display_max_picture_bytes(void);

// Get an empty picture to fill, waiting until one is free. Returns NULL when
// the screen is not working. Hand it back with one of the two calls below.
picture_t *display_get_empty_picture(void);

// Show the picture. The PC is told when it is on the screen.
void display_show_picture(picture_t *picture);

// Give the picture back without showing it.
void display_return_picture(picture_t *picture);

// Backlight, 0 (off) to 255.
void display_set_backlight(uint8_t level);

// Invert the colours, swap red and blue, and turn the standby picture by 180
// degrees, all compared to what is normal (ui_config.h). The PC turns its own
// pictures itself. "fast" is for panels that do not allow a test of the fast
// clock.
void display_set_options(bool turned, bool inverted, bool swapped, bool fast);
