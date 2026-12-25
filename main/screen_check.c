// Wiring check for the screen: see screen_check.h.

#include "screen_check.h"

#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "driver/gpio.h"

#include "esp_log.h"
#include "esp_rom_sys.h"

#include "ui_config.h"


static const char *TAG = "SCREEN_CHECK";

// "Read display ID". The panel answers with one empty clock and 24 bits.
#define CMD_READ_ID             0x04

// Half a clock period. Slow on purpose: speed does not matter here.
#define CLOCK_HALF_US           2

// Long enough for the ESP32's weak pull resistors to move a wire.
#define SETTLE_US               50

// Long enough to charge a capacitor that may sit on the reset line.
#define DRIVE_SETTLE_US         1000

#define MAX_NOTES               8
#define NOTE_SIZE               88

typedef struct {
    gpio_num_t gpio;
    const char *name;       // as printed on the screen's board
} screen_pin_t;

static const screen_pin_t PINS[] = {
    { LCD_SCL_GPIO, "SCL" },
    { LCD_SDA_GPIO, "SDA" },
    { LCD_RES_GPIO, "RES" },
    { LCD_DC_GPIO, "DC" },
    { LCD_CS_GPIO, "CS" },
    { LCD_BACKLIGHT_GPIO, "LED" },
};

#define PIN_COUNT               ((int)(sizeof(PINS) / sizeof(PINS[0])))

static char s_notes[MAX_NOTES][NOTE_SIZE];
static int s_note_count = 0;

static bool s_backlight_shorted = false;


static void add_note(const char *fmt, ...) __attribute__((format(printf, 1, 2)));

static void add_note(const char *fmt, ...)
{
    if (s_note_count >= MAX_NOTES) {
        return;
    }

    va_list args;

    va_start(args, fmt);
    vsnprintf(s_notes[s_note_count], NOTE_SIZE, fmt, args);
    va_end(args);

    ESP_LOGI(TAG, "%s", s_notes[s_note_count]);

    s_note_count++;
}


// ============================================================
// PINS
// ============================================================

static void listen(gpio_num_t gpio, gpio_pull_mode_t pull)
{
    gpio_set_direction(gpio, GPIO_MODE_INPUT);
    gpio_set_pull_mode(gpio, pull);
}


// Drive the pin and still be able to read what is really on the wire.
static void drive(gpio_num_t gpio, int level)
{
    gpio_set_level(gpio, (uint32_t)level);
    gpio_set_direction(gpio, GPIO_MODE_INPUT_OUTPUT);
}


static void listen_to_all(gpio_pull_mode_t pull)
{
    for (int i = 0; i < PIN_COUNT; i++) {
        listen(PINS[i].gpio, pull);
    }
}


// ============================================================
// SHORTS
// ============================================================

// A pin that does not follow when it is driven is held by something
// stronger. Returns a bit for each such pin.
static uint32_t find_stuck_pins(void)
{
    uint32_t stuck = 0;

    listen_to_all(GPIO_FLOATING);

    for (int i = 0; i < PIN_COUNT; i++) {

        const gpio_num_t gpio = PINS[i].gpio;

        drive(gpio, 1);
        esp_rom_delay_us(DRIVE_SETTLE_US);
        const int when_high = gpio_get_level(gpio);

        drive(gpio, 0);
        esp_rom_delay_us(DRIVE_SETTLE_US);
        const int when_low = gpio_get_level(gpio);

        listen(gpio, GPIO_FLOATING);

        if (when_high == 0) {
            add_note("%s is shorted to GND%s", PINS[i].name,
                     gpio == LCD_BACKLIGHT_GPIO ? ", which keeps the backlight off" : "");
            stuck |= 1u << i;
        }
        else if (when_low == 1) {
            add_note("%s is shorted to 3.3 V", PINS[i].name);
            stuck |= 1u << i;
        }
    }

    return stuck;
}


// Pins that touch each other: when one is driven, the other follows both up
// and down.
static bool find_bridges(uint32_t stuck)
{
    bool found = false;

    listen_to_all(GPIO_PULLDOWN_ONLY);

    for (int i = 0; i < PIN_COUNT; i++) {

        if (stuck & (1u << i)) {
            continue;
        }

        uint32_t when_high = 0;
        uint32_t when_low = 0;

        drive(PINS[i].gpio, 1);
        esp_rom_delay_us(DRIVE_SETTLE_US);

        for (int j = i + 1; j < PIN_COUNT; j++) {
            when_high |= (uint32_t)gpio_get_level(PINS[j].gpio) << j;
        }

        drive(PINS[i].gpio, 0);
        esp_rom_delay_us(DRIVE_SETTLE_US);

        for (int j = i + 1; j < PIN_COUNT; j++) {
            when_low |= (uint32_t)gpio_get_level(PINS[j].gpio) << j;
        }

        listen(PINS[i].gpio, GPIO_PULLDOWN_ONLY);

        for (int j = i + 1; j < PIN_COUNT; j++) {

            if (((when_high & ~when_low) & (1u << j)) != 0) {
                add_note("%s and %s touch each other", PINS[i].name, PINS[j].name);
                found = true;
            }
        }
    }

    return found;
}


// ============================================================
// BACKLIGHT WIRE
// ============================================================

// On the screen's board this pin leads to the base of a transistor, which
// holds it below 0.8 V against our weak pull-up. A pin with nothing on it
// follows the pull resistors both ways.
static void check_backlight_wire(void)
{
    listen(LCD_BACKLIGHT_GPIO, GPIO_PULLUP_ONLY);
    esp_rom_delay_us(SETTLE_US);
    const int up = gpio_get_level(LCD_BACKLIGHT_GPIO);

    listen(LCD_BACKLIGHT_GPIO, GPIO_PULLDOWN_ONLY);
    esp_rom_delay_us(SETTLE_US);
    const int down = gpio_get_level(LCD_BACKLIGHT_GPIO);

    if (up == 1 && down == 0) {
        add_note("LED looks unconnected (the backlight should then always be on)");
    }
}


// ============================================================
// PANEL ID
// ============================================================

static void clock_pulse(void)
{
    esp_rom_delay_us(CLOCK_HALF_US);
    gpio_set_level(LCD_SCL_GPIO, 1);
    esp_rom_delay_us(CLOCK_HALF_US);
    gpio_set_level(LCD_SCL_GPIO, 0);
}


// Ask the panel for its ID. The answer comes back on SDA. While the panel is
// not driving SDA, a pull resistor decides what is read: ours, or a stronger
// one on the board. CS and DC have to be low for the panel to listen;
// anything else is for panel_still_answers().
static uint32_t read_panel_id(gpio_pull_mode_t pull, int cs, int dc)
{
    gpio_set_level(LCD_CS_GPIO, (uint32_t)cs);
    gpio_set_level(LCD_DC_GPIO, (uint32_t)dc);

    for (int bit = 7; bit >= 0; bit--) {

        drive(LCD_SDA_GPIO, (CMD_READ_ID >> bit) & 1);
        esp_rom_delay_us(CLOCK_HALF_US);
        gpio_set_level(LCD_SCL_GPIO, 1);
        esp_rom_delay_us(CLOCK_HALF_US);

        // SDA has to be free before the last clock ends.
        if (bit == 0) {
            listen(LCD_SDA_GPIO, pull);
        }

        gpio_set_level(LCD_SCL_GPIO, 0);
    }

    gpio_set_level(LCD_DC_GPIO, 1);

    clock_pulse();

    uint32_t id = 0;

    for (int i = 0; i < 24; i++) {

        // The panel puts out the next bit when the clock falls. The pull
        // resistor needs time to win when there is no panel.
        esp_rom_delay_us(SETTLE_US);
        id = (id << 1) | (uint32_t)gpio_get_level(LCD_SDA_GPIO);
        clock_pulse();
    }

    gpio_set_level(LCD_CS_GPIO, 1);
    esp_rom_delay_us(CLOCK_HALF_US);

    return id;
}


// Compares with the ID and not with an idle line, because what an idle line
// reads as depends on the resistors on the board.
static bool panel_still_answers(uint32_t id, int cs, int dc)
{
    return read_panel_id(GPIO_PULLUP_ONLY, cs, dc) == id &&
           read_panel_id(GPIO_PULLDOWN_ONLY, cs, dc) == id;
}


// The panel answers, but an open wire may just happen to float at the right
// level. So each of these is also set to the level at which the panel must
// not answer.
static bool check_control_wires(uint32_t id)
{
    const bool cs_ok = !panel_still_answers(id, 1, 0);
    const bool dc_ok = !panel_still_answers(id, 0, 1);

    drive(LCD_RES_GPIO, 0);
    esp_rom_delay_us(DRIVE_SETTLE_US);

    const bool res_ok = !panel_still_answers(id, 0, 0);

    if (!cs_ok) {
        add_note("CS looks unconnected");
    }
    if (!dc_ok) {
        add_note("DC looks unconnected");
    }
    if (!res_ok) {
        add_note("RES looks unconnected");
    }

    return cs_ok && dc_ok && res_ok;
}


static void check_panel_answers(void)
{
    drive(LCD_CS_GPIO, 1);
    drive(LCD_SCL_GPIO, 0);
    drive(LCD_DC_GPIO, 1);

    drive(LCD_RES_GPIO, 0);
    esp_rom_delay_us(DRIVE_SETTLE_US);
    drive(LCD_RES_GPIO, 1);
    vTaskDelay(pdMS_TO_TICKS(120));

    const uint32_t id_up = read_panel_id(GPIO_PULLUP_ONLY, 0, 0);
    const uint32_t id_down = read_panel_id(GPIO_PULLDOWN_ONLY, 0, 0);

    // All ones or all zeros is a line that nobody drives.
    const bool up_idle = id_up == 0 || id_up == 0xFFFFFF;
    const bool down_idle = id_down == 0 || id_down == 0xFFFFFF;

    if (id_up == id_down && !up_idle) {
        if (check_control_wires(id_up)) {
            add_note("The screen answers (ID %06lx): power and all signal wires are fine",
                     (unsigned long)id_up);
        }
    }
    else if (up_idle && down_idle) {
        add_note("The screen does not answer: check VCC, GND, SCL, SDA, CS, DC and RES");
    }
    else {
        add_note("The screen's answer is garbled (%06lx, %06lx): check for a loose wire",
                 (unsigned long)id_up, (unsigned long)id_down);
    }
}


// ============================================================
// API
// ============================================================

void screen_check_run(void)
{
    s_note_count = 0;

    for (int i = 0; i < PIN_COUNT; i++) {
        gpio_reset_pin(PINS[i].gpio);

        // Go easy on a pin that may be shorted.
        gpio_set_drive_capability(PINS[i].gpio, GPIO_DRIVE_CAP_0);
    }

    const uint32_t stuck = find_stuck_pins();
    const bool bridged = find_bridges(stuck);

    // With a short, the other tests would only repeat it in other words.
    const uint32_t led = 1u << (PIN_COUNT - 1);

    s_backlight_shorted = (stuck & led) != 0;

    if (!s_backlight_shorted && !bridged) {
        check_backlight_wire();
    }

    if ((stuck & ~led) == 0 && !bridged) {
        check_panel_answers();
    }

    for (int i = 0; i < PIN_COUNT; i++) {
        gpio_set_drive_capability(PINS[i].gpio, GPIO_DRIVE_CAP_DEFAULT);
        gpio_reset_pin(PINS[i].gpio);
    }
}


bool screen_check_backlight_shorted(void)
{
    return s_backlight_shorted;
}


int screen_check_note_count(void)
{
    return s_note_count;
}


const char *screen_check_note(int index)
{
    return s_notes[index];
}
