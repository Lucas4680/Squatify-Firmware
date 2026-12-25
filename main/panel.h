// The panel of the screen: an ST7789 with 240x320 pixels on SPI.
//
// A panel draws its glass from its own memory, line by line and without a
// pause, about 50 times per second. When the memory changes while that is
// going on, part of the old picture and part of the new one are visible at
// the same time, and moving things look torn. Two things prevent it here:
//
//   Pictures are written in the panel's own order, line 0 to line 319, the
//   short side first. The PC sends them turned accordingly.
//
//   The panel is asked which line it is drawing, and a picture only starts
//   when writing it stays between two passes of that line.
//
// Reading the line and the fast SPI clock are both tested at start-up. When
// a test fails the panel still works, only less smoothly.

#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

#define PANEL_WIDTH             240
#define PANEL_HEIGHT            320

// Pictures are written in strips.
#define PANEL_STRIP_LINES       16
#define PANEL_STRIPS            (PANEL_HEIGHT / PANEL_STRIP_LINES)
#define PANEL_STRIP_BYTES       (PANEL_WIDTH * PANEL_STRIP_LINES * 2)

// Strips in memory at once: one on its way to the panel, one waiting so that
// there is no gap, one being filled.
#define PANEL_STRIP_BUFFERS     3

// Options for a picture, each compared to what is normal (ui_config.h).
#define PANEL_TURNED            1       // by 180 degrees
#define PANEL_INVERTED          2       // colours
#define PANEL_SWAPPED           4       // red and blue
#define PANEL_FAST              8       // use the fast clock even if it could not be tested


// Set up the panel and find out how fast it can go. Takes about a second.
// The backlight should be off meanwhile.
esp_err_t panel_init(void);

// Memory for a strip, 16-bit pixels with the high byte first. Strip n uses
// the same memory as strip n + PANEL_STRIP_BUFFERS.
uint16_t *panel_strip(int strip);

// One picture: begin, send strips 0, 1, 2 ... in order, wait for each of
// them, end. Before a buffer is filled again, panel_wait_strip() has to have
// returned for the strip that used it before.
//
// panel_begin() waits for the right moment, so have the first strips ready
// before calling it. It returns how much later the picture could have come,
// in microseconds. A negative number means that it should come earlier.
int32_t panel_begin(uint8_t options);
void panel_send_strip(int strip);
void panel_wait_strip(void);
void panel_end(void);

// Best time from one picture to the next, in microseconds.
uint32_t panel_period_us(void);

// What the tests at start-up found, for the log and the PC app.
const char *panel_note(void);
