// The buttons and the knob: see controls.h.

#include "controls.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "driver/gpio.h"
#include "driver/pulse_cnt.h"

#include "esp_check.h"
#include "esp_log.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"

#include "pc_link.h"
#include "ui_config.h"


static const char *TAG = "CONTROLS";

#define SCAN_PERIOD_MS          2

// Contacts bounce. A new state has to be read this many times in a row, and
// after a change was reported, the button is left alone for a moment.
#define BUTTON_STABLE_READS     2
#define BUTTON_LOCK_MS          30

// A state that lasts this long is not a finger any more. It becomes the
// button's state of rest.
#define BUTTON_REST_MS          20000

// How long the pins are watched at start-up to learn their state of rest.
#define SETTLE_FAST_MS          2
#define SETTLE_SLOW_MS          30

// The hardware counter starts over at its limit, so it is cleared long
// before that.
#define COUNTER_LIMIT           30000
#define COUNTER_CLEAR_AT        15000

// After this long without a count, the knob is at rest.
#define KNOB_REST_MS            400

#define CONTROLS_TASK_STACK     3072
#define CONTROLS_TASK_PRIORITY  6


// What a pin is connected to.
typedef enum {
    PIN_OPEN,
    PIN_GND,
    PIN_3V3,
    PIN_UNCLEAR,
} pin_state_t;

typedef struct {
    const char *name;
    int gpio;
    bool slow;              // a capacitor on the wire: cannot be read both ways
    int level_pulled_up;
    pin_state_t rest;
    pin_state_t state;
    pin_state_t candidate;
    uint8_t candidate_reads;
    uint32_t changed_ms;
    bool pressed;
} button_t;

static button_t s_buttons[] = {
    { .name = "prev",   .gpio = BTN_TOP_1_GPIO },
    { .name = "play",   .gpio = BTN_TOP_2_GPIO },
    { .name = "next",   .gpio = BTN_TOP_3_GPIO },
    { .name = "front1", .gpio = BTN_FRONT_1_GPIO },
    { .name = "front2", .gpio = BTN_FRONT_2_GPIO },
    { .name = "front3", .gpio = BTN_FRONT_3_GPIO },
    { .name = "front4", .gpio = BTN_FRONT_4_GPIO },
    { .name = "knob",   .gpio = BTN_KNOB_GPIO },
};

#define BUTTON_COUNT            ((int)(sizeof(s_buttons) / sizeof(s_buttons[0])))

static pcnt_unit_handle_t s_counter = NULL;


// ============================================================
// BUTTONS
// ============================================================
//
// A button connects its pin to something else while it is pressed. That is
// usually GND, but it does not have to be, so each pin is read twice: while a
// resistor inside the ESP32 pulls it up, and while one pulls it down. A pin
// with nothing on it follows the resistor. A connected pin does not:
//
//   pulled up reads low      connected to GND
//   pulled down reads high   connected to 3.3 V
//
// A button is pressed when its pin is not in its state of rest. The two
// reads are one scan apart, so the pin has 2 ms to follow the resistor.

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000);
}


static const char *state_name(pin_state_t state)
{
    switch (state) {
    case PIN_GND:
        return "GND";
    case PIN_3V3:
        return "3V3";
    default:
        return "open";
    }
}


static pin_state_t classify(int level_pulled_up, int level_pulled_down)
{
    if (level_pulled_up && !level_pulled_down) {
        return PIN_OPEN;
    }

    if (!level_pulled_up && !level_pulled_down) {
        return PIN_GND;
    }

    // Low when pulled up and high when pulled down: it changed in between.
    return level_pulled_up ? PIN_3V3 : PIN_UNCLEAR;
}


static void pull(const button_t *button, bool up)
{
    gpio_set_pull_mode(button->gpio, up ? GPIO_PULLUP_ONLY : GPIO_PULLDOWN_ONLY);
}


static void button_update(button_t *button, pin_state_t state)
{
    const uint32_t now = now_ms();

    if (state != button->state && state != PIN_UNCLEAR) {

        button->candidate_reads = state == button->candidate ? button->candidate_reads + 1 : 1;
        button->candidate = state;

        if (button->candidate_reads >= BUTTON_STABLE_READS &&
            now - button->changed_ms >= BUTTON_LOCK_MS) {
            button->state = state;
            button->changed_ms = now;
            button->candidate_reads = 0;
        }
    }
    else {
        button->candidate_reads = 0;
    }

    // No button connects its pin to something when it is let go. So a pin
    // that is open is always at rest, also when the button was held down
    // while the speaker started.
    if (button->state == PIN_OPEN || now - button->changed_ms >= BUTTON_REST_MS) {
        button->rest = button->state;
    }

    const bool pressed = button->state != button->rest;

    if (pressed != button->pressed) {
        button->pressed = pressed;
        pc_link_send_event("B %s %d %s", button->name, pressed ? 1 : 0,
                           state_name(button->state));
    }
}


static void buttons_scan(void)
{
    static bool pulled_up = true;

    for (int i = 0; i < BUTTON_COUNT; i++) {

        button_t *button = &s_buttons[i];
        const int level = gpio_get_level(button->gpio);

        if (button->slow) {
            // Always pulled up: only a connection to GND can be seen.
            if (pulled_up) {
                button_update(button, level ? PIN_OPEN : PIN_GND);
            }
            continue;
        }

        if (pulled_up) {
            button->level_pulled_up = level;
        }
        else {
            button_update(button, classify(button->level_pulled_up, level));
        }

        pull(button, !pulled_up);
    }

    pulled_up = !pulled_up;
}


static esp_err_t buttons_init(void)
{
    uint64_t mask = 0;

    for (int i = 0; i < BUTTON_COUNT; i++) {
        mask |= 1ULL << s_buttons[i].gpio;
    }

    const gpio_config_t cfg = {
        .pin_bit_mask = mask,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };

    ESP_RETURN_ON_ERROR(gpio_config(&cfg), TAG, "button pins");

    vTaskDelay(pdMS_TO_TICKS(SETTLE_SLOW_MS));

    // Pull each pin down and then up again. A pin that is still on its way
    // after 2 ms has a capacitor on it.
    for (int up = 0; up <= 1; up++) {

        int early[BUTTON_COUNT];

        for (int i = 0; i < BUTTON_COUNT; i++) {
            s_buttons[i].level_pulled_up = gpio_get_level(s_buttons[i].gpio);
            pull(&s_buttons[i], up != 0);
        }

        esp_rom_delay_us(SETTLE_FAST_MS * 1000);

        for (int i = 0; i < BUTTON_COUNT; i++) {
            early[i] = gpio_get_level(s_buttons[i].gpio);
        }

        vTaskDelay(pdMS_TO_TICKS(SETTLE_SLOW_MS));

        for (int i = 0; i < BUTTON_COUNT; i++) {

            button_t *button = &s_buttons[i];
            const int late = gpio_get_level(button->gpio);

            button->slow = button->slow || early[i] != late;

            if (!up) {
                button->state = classify(button->level_pulled_up, late);
            }
        }
    }

    const uint32_t now = now_ms();

    for (int i = 0; i < BUTTON_COUNT; i++) {

        button_t *button = &s_buttons[i];

        if (button->state == PIN_UNCLEAR || (button->slow && button->state == PIN_3V3)) {
            button->state = PIN_OPEN;
        }

        button->rest = button->state;
        button->changed_ms = now;
    }

    for (int i = 0; controls_note(i) != NULL; i++) {
        ESP_LOGW(TAG, "%s", controls_note(i));
    }

    return ESP_OK;
}


// Written anew each time: a button that was only held down while the speaker
// started is fine as soon as it was let go.
const char *controls_note(int index)
{
    static char text[96];

    for (int i = 0; i < BUTTON_COUNT; i++) {

        const button_t *button = &s_buttons[i];

        if (button->rest == PIN_OPEN || button->slow || index-- > 0) {
            continue;
        }

        snprintf(text, sizeof(text),
                 "Button %s (GPIO %d) is always connected to %s: use two legs that are diagonal",
                 button->name, button->gpio, button->rest == PIN_GND ? "GND" : "3.3 V");

        return text;
    }

    return NULL;
}


// ============================================================
// KNOB
// ============================================================
//
// The pulse counter hardware follows both encoder signals, so no step is
// missed however busy the processor is. Contact bounce makes it count one
// up and one down again, which cancels out.

static esp_err_t knob_init(void)
{
    const pcnt_unit_config_t unit_cfg = {
        .low_limit = -COUNTER_LIMIT,
        .high_limit = COUNTER_LIMIT,
    };

    ESP_RETURN_ON_ERROR(pcnt_new_unit(&unit_cfg, &s_counter), TAG, "counter");

    const pcnt_glitch_filter_config_t filter_cfg = {
        .max_glitch_ns = 10000,
    };

    ESP_RETURN_ON_ERROR(pcnt_unit_set_glitch_filter(s_counter, &filter_cfg), TAG, "filter");

    pcnt_channel_handle_t channel_a = NULL;
    pcnt_channel_handle_t channel_b = NULL;

    const pcnt_chan_config_t cfg_a = {
        .edge_gpio_num = KNOB_A_GPIO,
        .level_gpio_num = KNOB_B_GPIO,
    };

    const pcnt_chan_config_t cfg_b = {
        .edge_gpio_num = KNOB_B_GPIO,
        .level_gpio_num = KNOB_A_GPIO,
    };

    ESP_RETURN_ON_ERROR(pcnt_new_channel(s_counter, &cfg_a, &channel_a), TAG, "channel A");
    ESP_RETURN_ON_ERROR(pcnt_new_channel(s_counter, &cfg_b, &channel_b), TAG, "channel B");

    ESP_RETURN_ON_ERROR(pcnt_channel_set_edge_action(channel_a,
                            PCNT_CHANNEL_EDGE_ACTION_DECREASE,
                            PCNT_CHANNEL_EDGE_ACTION_INCREASE), TAG, "edges A");
    ESP_RETURN_ON_ERROR(pcnt_channel_set_level_action(channel_a,
                            PCNT_CHANNEL_LEVEL_ACTION_KEEP,
                            PCNT_CHANNEL_LEVEL_ACTION_INVERSE), TAG, "levels A");
    ESP_RETURN_ON_ERROR(pcnt_channel_set_edge_action(channel_b,
                            PCNT_CHANNEL_EDGE_ACTION_INCREASE,
                            PCNT_CHANNEL_EDGE_ACTION_DECREASE), TAG, "edges B");
    ESP_RETURN_ON_ERROR(pcnt_channel_set_level_action(channel_b,
                            PCNT_CHANNEL_LEVEL_ACTION_KEEP,
                            PCNT_CHANNEL_LEVEL_ACTION_INVERSE), TAG, "levels B");

    // Encoder contacts switch to ground. Set after the counter took the pins.
    gpio_set_pull_mode(KNOB_A_GPIO, GPIO_PULLUP_ONLY);
    gpio_set_pull_mode(KNOB_B_GPIO, GPIO_PULLUP_ONLY);

    ESP_RETURN_ON_ERROR(pcnt_unit_enable(s_counter), TAG, "enable");
    ESP_RETURN_ON_ERROR(pcnt_unit_clear_count(s_counter), TAG, "clear");
    ESP_RETURN_ON_ERROR(pcnt_unit_start(s_counter), TAG, "start");

    return ESP_OK;
}


static void knob_scan(void)
{
    // The count at which the last click was reported.
    static int reported_at = 0;

    static int last_count = 0;
    static uint32_t moved_ms = 0;

    int count = 0;

    if (pcnt_unit_get_count(s_counter, &count) != ESP_OK) {
        return;
    }

    if (count != last_count) {
        last_count = count;
        moved_ms = now_ms();
    }

    // Only a whole click away from there counts, so a contact that flickers
    // while the knob rests does nothing. Rounds towards zero.
    const int turned = (count - reported_at) / KNOB_COUNTS_PER_CLICK;

    if (turned != 0) {
        reported_at += turned * KNOB_COUNTS_PER_CLICK;
        pc_link_send_event("K %d", KNOB_REVERSED ? -turned : turned);
    }

    if (now_ms() - moved_ms < KNOB_REST_MS) {
        return;
    }

    // The knob snaps into place, so where it rests is a whole click. If a
    // count got lost on the way, this puts it right again.
    reported_at = count;

    if (count > COUNTER_CLEAR_AT || count < -COUNTER_CLEAR_AT) {
        pcnt_unit_clear_count(s_counter);
        reported_at = 0;
        last_count = 0;
    }
}


// ============================================================
// TASK
// ============================================================

static void controls_task(void *arg)
{
    (void)arg;

    // At least one tick, whatever tick rate the project is built with.
    const TickType_t period =
        pdMS_TO_TICKS(SCAN_PERIOD_MS) > 0 ? pdMS_TO_TICKS(SCAN_PERIOD_MS) : 1;

    TickType_t last_wake = xTaskGetTickCount();

    while (1) {

        buttons_scan();
        knob_scan();

        vTaskDelayUntil(&last_wake, period);
    }
}


esp_err_t controls_init(void)
{
    ESP_RETURN_ON_ERROR(buttons_init(), TAG, "buttons");
    ESP_RETURN_ON_ERROR(knob_init(), TAG, "knob");

    if (xTaskCreatePinnedToCore(controls_task, "controls", CONTROLS_TASK_STACK, NULL,
                                CONTROLS_TASK_PRIORITY, NULL, 0) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }

    ESP_LOGI(TAG, "%d buttons and the knob are ready", BUTTON_COUNT);

    return ESP_OK;
}
