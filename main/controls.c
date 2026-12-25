// The buttons and the knob: see controls.h.

#include "controls.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "driver/gpio.h"
#include "driver/pulse_cnt.h"

#include "esp_check.h"
#include "esp_log.h"

#include "pc_link.h"
#include "ui_config.h"


static const char *TAG = "CONTROLS";

#define SCAN_PERIOD_MS          2

// A button has to read the same this many times in a row (contacts bounce).
#define BUTTON_STABLE_READS     4

// The hardware counter starts over at its limit, so it is cleared long
// before that.
#define COUNTER_LIMIT           30000
#define COUNTER_CLEAR_AT        15000

#define CONTROLS_TASK_STACK     3072
#define CONTROLS_TASK_PRIORITY  6


typedef struct {
    const char *name;
    int gpio;
    bool pressed;
    uint8_t changed_reads;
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

#define BUTTON_COUNT            (sizeof(s_buttons) / sizeof(s_buttons[0]))

static pcnt_unit_handle_t s_counter = NULL;


// ============================================================
// BUTTONS
// ============================================================

static void button_scan(button_t *button)
{
    const bool level_pressed = gpio_get_level(button->gpio) == BUTTON_PRESSED_LEVEL;

    if (level_pressed == button->pressed) {
        button->changed_reads = 0;
        return;
    }

    if (++button->changed_reads < BUTTON_STABLE_READS) {
        return;
    }

    button->changed_reads = 0;
    button->pressed = level_pressed;

    pc_link_send_event("B %s %d", button->name, level_pressed ? 1 : 0);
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


// Division that rounds down for negative numbers too.
static int floor_div(int a, int b)
{
    const int q = a / b;

    return (a % b != 0 && a < 0) ? q - 1 : q;
}


static void knob_scan(void)
{
    static int clicks_reported = 0;

    int count = 0;

    if (pcnt_unit_get_count(s_counter, &count) != ESP_OK) {
        return;
    }

    // A click counts when the knob is past the halfway point to it, so a
    // knob resting on a click never flickers between two values.
    const int clicks = floor_div(count + KNOB_COUNTS_PER_CLICK / 2, KNOB_COUNTS_PER_CLICK);
    const int turned = clicks - clicks_reported;

    if (turned != 0) {
        clicks_reported = clicks;
        pc_link_send_event("K %d", KNOB_REVERSED ? -turned : turned);
    }

    // Start over from zero while the knob rests exactly on a click.
    if ((count > COUNTER_CLEAR_AT || count < -COUNTER_CLEAR_AT) &&
        count % KNOB_COUNTS_PER_CLICK == 0) {
        pcnt_unit_clear_count(s_counter);
        clicks_reported = 0;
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

        for (size_t i = 0; i < BUTTON_COUNT; i++) {
            button_scan(&s_buttons[i]);
        }

        knob_scan();

        vTaskDelayUntil(&last_wake, period);
    }
}


esp_err_t controls_init(void)
{
    uint64_t mask = 0;

    for (size_t i = 0; i < BUTTON_COUNT; i++) {
        mask |= 1ULL << s_buttons[i].gpio;
    }

    const gpio_config_t cfg = {
        .pin_bit_mask = mask,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = BUTTON_PRESSED_LEVEL ? GPIO_PULLUP_DISABLE : GPIO_PULLUP_ENABLE,
        .pull_down_en = BUTTON_PRESSED_LEVEL ? GPIO_PULLDOWN_ENABLE : GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };

    ESP_RETURN_ON_ERROR(gpio_config(&cfg), TAG, "button pins");

    ESP_RETURN_ON_ERROR(knob_init(), TAG, "knob");

    // A button that reads pressed all the time is a wiring problem, and the
    // log is the easiest place to see it.
    vTaskDelay(pdMS_TO_TICKS(5));

    for (size_t i = 0; i < BUTTON_COUNT; i++) {
        if (gpio_get_level(s_buttons[i].gpio) == BUTTON_PRESSED_LEVEL) {
            ESP_LOGW(TAG, "Button '%s' (GPIO %d) already reads pressed at start-up",
                     s_buttons[i].name, s_buttons[i].gpio);
        }
    }

    if (xTaskCreatePinnedToCore(controls_task, "controls", CONTROLS_TASK_STACK, NULL,
                                CONTROLS_TASK_PRIORITY, NULL, 0) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }

    ESP_LOGI(TAG, "%u buttons and the knob are ready", (unsigned)BUTTON_COUNT);

    return ESP_OK;
}
