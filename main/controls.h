// The buttons and the knob.
//
// Nothing is decided here: every press and every turn is reported to the PC
// app, which knows what is on the screen and what the button should do.
//
//   B <name> 1      pressed
//   B <name> 0      released
//   K <clicks>      knob turned, right is positive
//
// Names: prev play next, front1 to front4 (top to bottom), knob.

#pragma once

#include "esp_err.h"

esp_err_t controls_init(void);
