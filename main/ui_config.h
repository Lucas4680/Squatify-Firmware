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

// The panel is used in landscape.
#define LCD_WIDTH               320
#define LCD_HEIGHT              240

// SPI clock. The panel's datasheet allows a 16 ns write cycle (62.5 MHz),
// and the ESP32-S3 can make 40 or 80 MHz. 40 MHz is within the datasheet
// and draws a full picture in 31 ms. 80 MHz is out of spec for the panel,
// but often works with short wires and halves that: if the picture has
// wrong pixels or stripes at 80, go back to 40.
#define LCD_SPI_HZ              (40 * 1000 * 1000)

// How the picture is shown until the PC says otherwise. The PC app sends
// these from its config.json, so they can be corrected without flashing.
#define LCD_DEFAULT_FLIP        0       // 1 = turned by 180 degrees
#define LCD_DEFAULT_INVERT      1       // 1 is right for IPS panels
#define LCD_DEFAULT_BGR         0       // 1 = red and blue swapped

// Backlight, 0 to 255.
#define LCD_DEFAULT_BACKLIGHT   200
#define LCD_STANDBY_BACKLIGHT   90

// Above the audible range, so the backlight cannot be heard.
#define LCD_BACKLIGHT_PWM_HZ    25000


// ============================================================
// BUTTONS
// ============================================================
//
// Each button connects its pin to ground when pressed; the ESP32 holds the
// pin high otherwise. Set BUTTON_PRESSED_LEVEL to 1 for buttons that
// connect to 3.3 V instead.

#define BUTTON_PRESSED_LEVEL    0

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

// Signal changes per click of the knob. 4 is usual. If one click counts
// double, or it takes two clicks to count once, try 2 or 1.
#define KNOB_COUNTS_PER_CLICK   4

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

// Largest JPEG picture accepted, and how many of them are held at once: one
// being shown while the next one arrives.
#define JPEG_MAX_BYTES          (32 * 1024)
#define JPEG_BUFFERS            2
