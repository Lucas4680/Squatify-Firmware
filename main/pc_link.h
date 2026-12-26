// The conversation with the PC app, over the same USB serial port that
// carries the log.
//
// PC to speaker, binary messages:
//
//   byte 0..1    'S' 'Q'
//   byte 2       type
//   byte 3       0
//   byte 4..5    sequence number, low byte first
//   byte 6..9    length of the data that follows, low byte first; at most
//                JPEG_MAX_BYTES (ui_config.h) and 4
//   byte 10..11  check: sum of bytes 0..9, exclusive-or 0x5AA5
//   byte 12..    data
//
//   type 1  picture      see below
//   type 2  backlight    1 byte, 0 to 255
//   type 3  light        3 bytes, red green blue
//   type 4  keep-alive   no data
//   type 5  screen setup 1 byte: bit 0 turned, bit 1 colours inverted, bit 2
//                        red and blue swapped, compared to what is normal;
//                        bit 3 fast clock even if it could not be tested
//   type 6  hello        no data, answered with "H"
//   type 7  JPEG headers see below
//
// Bytes between messages are ignored. The PC ends every write with one or
// more zero bytes where needed, so that it is never a multiple of 64 bytes
// long: a USB transfer only ends early on a packet that is not full.
//
// A picture is made of two baseline JPEG files with 4:2:0 colour, 128x320
// and 112x320 pixels: the left and the right part of the picture as the
// panel sees it (see display.h). The first 600 bytes of a JPEG file, up to
// where the pixels begin, are the same for every picture of the same
// quality. They are sent once, as type 7, and left out of the pictures:
//
//   type 7:  byte 0     number of these headers, any value
//            byte 1     0
//            byte 2..3  length of the left header, low byte first
//            ...        left header, right header
//
//   type 1:  byte 0     number of the headers that belong to it
//            byte 1     0
//            byte 2..3  length of the left data, low byte first
//            ...        left data, right data
//
// Speaker to PC, text lines. Each starts with the byte 0x1E, so they can be
// told apart from log lines, which go through the same port:
//
//   H <protocol> <width> <height> <largest picture> <period us> <turned>
//   R <sequence>                      picture received
//   D <sequence> <unpack us> <total us> <ok> <spare us> <period us>
//                                     picture on the screen. It could have
//                                     come <spare us> later; the best time
//                                     from one picture to the next is
//                                     <period us>
//   B ..., K ...                      buttons and knob, see controls.h
//   N <text>                          something the user should know, sent
//                                     before the answer to a hello

#pragma once

#include <stdbool.h>

#include "esp_err.h"

#define PC_LINK_PROTOCOL        2

esp_err_t pc_link_init(void);

// True while the PC app is talking to us.
bool pc_link_is_active(void);

// Send one line of text to the PC app. Does nothing without a USB serial
// port.
void pc_link_send_event(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
