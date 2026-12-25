// The buttons and the knob.
//
// Nothing is decided here: every press and every turn is reported to the PC
// app, which knows what is on the screen and what the button should do.
//
//   B <name> 1 <pin>     pressed
//   B <name> 0 <pin>     released
//   K <clicks>           knob turned, right is positive
//
// Names: prev play next, front1 to front4 (top to bottom), knob.
// <pin> says what the button's pin is connected to at that moment: open, GND
// or 3V3.

#pragma once

#include "esp_err.h"

esp_err_t controls_init(void);

// Buttons that look wrongly wired, one line of text each. Index counts from
// 0; NULL after the last one. The text is only valid until the next call.
const char *controls_note(int index);
