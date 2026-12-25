// The screen.
//
// The PC draws every picture and sends it as a JPEG file; the ESP32 only
// unpacks it and passes it on to the panel. It is unpacked in strips of 16
// lines, so no memory for a whole picture is needed, and one strip travels
// to the panel by DMA while the next one is being unpacked.

#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

typedef struct {
    uint8_t *data;
    size_t length;
    uint16_t sequence;
} picture_t;


esp_err_t display_init(void);

// Largest JPEG that fits in the buffers.
size_t display_max_jpeg_bytes(void);

// Get an empty picture to fill, waiting until one is free. Returns NULL when
// the screen is not working. Hand it back with one of the two calls below.
picture_t *display_get_empty_picture(void);

// Show the picture. The PC is told when it is on the screen.
void display_show_picture(picture_t *picture);

// Give the picture back without showing it.
void display_return_picture(picture_t *picture);

// Backlight, 0 (off) to 255.
void display_set_backlight(uint8_t level);

// Turn the picture by 180 degrees, invert the colours, swap red and blue.
void display_set_orientation(bool flip, bool invert, bool swap_red_blue);
