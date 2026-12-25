// The conversation with the PC app, over the same USB serial port that
// carries the log.
//
// PC to speaker, binary messages:
//
//   byte 0..1    'S' 'Q'
//   byte 2       type
//   byte 3       0
//   byte 4..5    sequence number, low byte first
//   byte 6..9    length of the data that follows, low byte first
//   byte 10..11  check: sum of bytes 0..9, exclusive-or 0x5AA5
//   byte 12..    data
//
//   type 1  picture      baseline JPEG, 320x240, at most JPEG_MAX_BYTES
//   type 2  backlight    1 byte, 0 to 255
//   type 3  light        3 bytes, red green blue
//   type 4  keep-alive   no data
//   type 5  screen setup 1 byte: bit 0 flip, bit 1 invert, bit 2 blue/red swapped
//   type 6  hello        no data, answered with "H"
//
// Bytes between messages are ignored. The PC ends every write with one or
// more zero bytes where needed, so that it is never a multiple of 64 bytes
// long: a USB transfer only ends early on a packet that is not full.
//
// Speaker to PC, text lines. Each starts with the byte 0x1E, so they can be
// told apart from log lines, which go through the same port:
//
//   H <protocol> <width> <height> <largest JPEG>
//   R <sequence>                      picture received
//   D <sequence> <decode us> <total us> <ok>   picture on the screen
//   B <button> <1 or 0>, K <clicks>   see controls.h
//   N <text>                          something the user should know, sent
//                                     before the answer to a hello

#pragma once

#include <stdbool.h>

#include "esp_err.h"

#define PC_LINK_PROTOCOL        1

esp_err_t pc_link_init(void);

// True while the PC app is talking to us.
bool pc_link_is_active(void);

// Send one line of text to the PC app. Does nothing without a USB serial
// port.
void pc_link_send_event(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
