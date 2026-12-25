// Pins and settings for the screen, the buttons, the knob and the light.
//
// Everything that depends on how the parts are wired is in this file.

#pragma once


// ============================================================
// SCREEN (2.4 inch, 240x320, ST7789V2, SPI)
// ============================================================

#define LCD_SCL_GPIO            12
#define LCD_SDA_GPIO            11
#define LCD_RES_GPIO            8
#define LCD_DC_GPIO             9
#define LCD_CS_GPIO             10
#define LCD_BACKLIGHT_GPIO      47

// SPI clock for the pictures. A whole picture takes 31 ms at 40 MHz and
// 15 ms at 80 MHz, so the fast clock is what makes smooth motion possible.
// It is above what the panel's datasheet promises, so it is only used after a
// test: at start-up the firmware writes test pictures at the fast clock and
// reads them back from the panel. A single wrong bit, and it stays with the
// safe clock. It also does with a panel that cannot be read, but there the PC
// app can ask for the fast one ("fast_screen" in config.json).
#define LCD_SPI_HZ              (40 * 1000 * 1000)
#define LCD_SPI_HZ_FAST         (80 * 1000 * 1000)

// Pictures per second at the fast clock. The panel is set to refresh itself
// at the same rate, so that every picture is shown for the same time. At the
// safe clock it is about 29.
#define LCD_PICTURES_PER_SECOND 50

// What "normal" means for this panel. The PC app can change each of these
// from its config.json without flashing.
#define LCD_DEFAULT_INVERT      0       // 1 = colours inverted (many IPS panels need it)
#define LCD_DEFAULT_BGR         0       // 1 = red and blue swapped
#define LCD_DEFAULT_TURNED      0       // 1 = turned by 180 degrees

// Backlight, 0 to 255.
#define LCD_DEFAULT_BACKLIGHT   200
#define LCD_STANDBY_BACKLIGHT   90

// Above the audible range, so the backlight cannot be heard.
#define LCD_BACKLIGHT_PWM_HZ    25000


// ============================================================
// BUTTONS
// ============================================================
//
// Each button connects its pin to GND when pressed. A button that connects to
// 3.3 V instead works as well: the firmware finds out by itself, see
// controls.c.

// Top panel, left to right.
#define BTN_TOP_1_GPIO          13      // previous track
#define BTN_TOP_2_GPIO          14      // play / pause
#define BTN_TOP_3_GPIO          21      // next track

// Front panel, top to bottom, left of the screen.
#define BTN_FRONT_1_GPIO        4
#define BTN_FRONT_2_GPIO        5
#define BTN_FRONT_3_GPIO        6
#define BTN_FRONT_4_GPIO        7

// Pressing the knob.
#define BTN_KNOB_GPIO           38


// ============================================================
// KNOB (ROTARY ENCODER)
// ============================================================

#define KNOB_A_GPIO             2
#define KNOB_B_GPIO             1

// Signal changes per click of the knob. If it takes two clicks to move one
// step, halve this; if one click moves two steps, double it.
#define KNOB_COUNTS_PER_CLICK   2

// Set to 1 if turning right turns the volume down.
#define KNOB_REVERSED           0


// ============================================================
// LIGHT (SK6805MICRO-J, one addressable RGB LED)
// ============================================================

#define LIGHT_GPIO              48


// ============================================================
// LINK TO THE PC
// ============================================================

// Without a message from the PC app for this long, the standby picture
// comes up.
#define PC_LINK_TIMEOUT_MS      3000

// Largest picture accepted, and how many of them are held at once: one being
// shown, one ready, and one arriving.
#define JPEG_MAX_BYTES          (24 * 1024)
#define JPEG_BUFFERS            3
