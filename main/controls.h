// The buttons and the knob.
//
// Nothing is decided here: every press and every turn is reported to the PC
// app, which knows what is on the screen and what the button should do.
//
//   B <name> 1 <side>    pressed
//   B <name> 0 <side> <ms> <percent>
//                        released. From the first to the last contact it took
//                        <ms>, and for <percent> of that time the contact was
//                        really closed. With a good button that is about 100.
//   K <clicks>           knob turned, right is positive
//
// Names: prev play next, front1 to front4 (top to bottom), knob.
// <side> says what the button connects its pin to: GND or 3V3.

#pragma once

#include "esp_err.h"

esp_err_t controls_init(void);

// Buttons that look wrongly wired, one line of text each. Index counts from
// 0; NULL after the last one. The text is only valid until the next call.
const char *controls_note(int index);
