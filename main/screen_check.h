// Looks for wiring faults of the screen, without a multimeter.
//
// The panel gives no feedback while pictures are sent to it, so a black
// screen looks like success to the ESP32. This check runs once at start-up,
// before the screen is set up. It finds pins that are shorted to GND or to
// 3.3 V, pins that touch each other, and an open backlight wire, and it asks
// the panel for its ID. The findings go to the log and to the PC app.

#pragma once

#include <stdbool.h>

// Uses the screen's pins as plain inputs and outputs, and hands them back in
// their start-up state. Takes about 150 ms.
void screen_check_run(void);

// True when the backlight pin is held at GND or 3.3 V and must not be driven.
bool screen_check_backlight_shorted(void);

// The findings, one line of text each.
int screen_check_note_count(void);
const char *screen_check_note(int index);
