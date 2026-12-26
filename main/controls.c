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

#include "hal/gpio_ll.h"

#include "pc_link.h"
#include "ui_config.h"


static const char *TAG = "CONTROLS";

#define SCAN_PERIOD_MS          2

// The tests with a charged wire, see BUTTONS below: how long a wire is
// charged, how long after letting go of it it is read, and by how much that
// may be late when something more important comes in between.
#define CHARGE_US               2
#define LET_GO_US               12
#define LATE_US                 18

// At start-up it is found out on which wires these tests work. That takes a
// margin: a wire has to follow faster and keep its charge for longer than it
// is needed afterwards.
#define TRIAL_CHARGE_US         1
#define TRIAL_LET_GO_US         30
#define TRIAL_TESTS             16

// Long enough to charge a wire with a capacitor on it.
#define SLOW_CHARGE_US          1000

// A contact has to last for this long to count, so that a disturbance from
// outside does not.
#define LOOKS_AGAIN             3
#define LOOK_AGAIN_US           15

// A weak contact has to be there in this many tests.
#define WEAK_TESTS              3

// How long the contact has to be gone until the button counts as let go. A
// bad contact may come back while the finger is still there, so there it
// takes longer. It is a bad one if it lasted shorter than any finger does, or
// had gaps that are longer than the normal bounce.
//
// Measured on the finished speaker: a normal press lasts 110 to 200 ms. When
// a button is not pushed in all the way, the same press can be 22 ms of
// contact, nothing for 160 ms, and 10 ms of contact again.
#define RELEASE_MS              40
#define RELEASE_BAD_MS          250
#define SHORTEST_PRESS_MS       60
#define LONGEST_BOUNCE_MS       10

// A button that is down for this long is not pressed by a finger any more, but
// stuck.
#define STUCK_MS                20000

// It is free again after it was open in this many scans.
#define FREE_SCANS              5

// When a wire loses its charge this often in a minute, and it is never a
// press, there is noise on it. It is then not tested for weak contacts.
#define MOST_STRAYS             50

// How long the pins get at start-up to settle, also those with a capacitor.
#define SETTLE_MS               30

// The hardware counter starts over at its limit, so it is cleared long
// before that.
#define COUNTER_LIMIT           30000
#define COUNTER_CLEAR_AT        15000

// After this long without a count, the knob is at rest.
#define KNOB_REST_MS            400

#define CONTROLS_TASK_STACK     3072
#define CONTROLS_TASK_PRIORITY  6


typedef struct {
    const char *name;
    int gpio;
    bool pressed;
    uint8_t weak_tests;     // tests in which only a weak contact was seen
    uint8_t free_scans;
    uint32_t first_ms;      // this press: first and latest contact
    uint32_t latest_ms;
    bool gaps;
    uint32_t looks;         // how often the pin was read since the first one,
    uint32_t looks_latest;  // the same at the latest contact,
    uint32_t closed;        // and how often the contact was really closed
    uint8_t strays;
    uint32_t strays_since_ms;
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
#define ALL_BUTTONS             ((1U << BUTTON_COUNT) - 1)

// One bit for each button.
static unsigned s_idle = ALL_BUTTONS;   // level of the pin while nobody presses
static unsigned s_stuck = 0;            // closed all the time: held down at
                                        // start-up, or wrongly wired
static unsigned s_slow = 0;             // a capacitor on the wire: no tests
static unsigned s_leaky = 0;            // no test for weak contacts

static pcnt_unit_handle_t s_counter = NULL;


// ============================================================
// BUTTONS
// ============================================================
//
// A button connects its pin to something else while it is pressed. That is
// usually GND, but 3.3 V works as well. A good button closes with less than
// an ohm and stays closed. One with flux from soldering inside, or with a bad
// joint, may only close for moments, or with a hundred kiloohms. Such a
// button should still work.
//
// Every pin has an idle level, the one it has while nobody presses. For a
// button to GND that is high. A resistor inside the ESP32 pulls it there.
//
// Every scan: is a pin at its other level, although it is pulled to the idle
// one? Then the contact is closed. Seeing that once is enough for a press.
//
// Every other scan, two tests:
//
// The ESP32 pushes the pin to its other level with an output. If it does not
// get there, something stronger holds it at its idle level. That is a button
// that connects to the other side than expected, so its idle level changes.
//
// Then the wire is charged to its idle level and let go, and read a moment
// later. With nothing on it, it keeps its level. A weak contact takes the
// charge away, and does so with up to about 300 kiloohms, ten times as much
// as the resistor allows for.

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000);
}


// The pins are handled directly here, without the functions of the driver.
// Those also check and set up everything else each time, and with hundreds of
// scans per second that took 15 percent of a processor core. The screen needs
// that time.

// The levels of all button pins.
static unsigned read_pins(void)
{
    unsigned levels = 0;

    for (int i = 0; i < BUTTON_COUNT; i++) {
        if (gpio_ll_get_level(&GPIO, (uint32_t)s_buttons[i].gpio)) {
            levels |= 1U << i;
        }
    }

    return levels;
}


// Those of the pins that stay away from the given levels.
static unsigned stay_away(unsigned pins, unsigned levels)
{
    for (int n = 0; n < LOOKS_AGAIN && pins != 0; n++) {
        esp_rom_delay_us(LOOK_AGAIN_US);
        pins &= read_pins() ^ levels;
    }

    return pins;
}


// Pull the pins to their idle level, or not at all.
static void pull(unsigned pins, bool on)
{
    for (int i = 0; i < BUTTON_COUNT; i++) {

        const uint32_t gpio = (uint32_t)s_buttons[i].gpio;
        const bool idle_high = (s_idle & (1U << i)) != 0;

        if (!(pins & (1U << i))) {
            continue;
        }

        if (on && idle_high) {
            gpio_ll_pulldown_dis(&GPIO, gpio);
            gpio_ll_pullup_en(&GPIO, gpio);
        }
        else if (on) {
            gpio_ll_pullup_dis(&GPIO, gpio);
            gpio_ll_pulldown_en(&GPIO, gpio);
        }
        else {
            gpio_ll_pullup_dis(&GPIO, gpio);
            gpio_ll_pulldown_dis(&GPIO, gpio);
        }
    }
}


static void push(unsigned pins, unsigned levels)
{
    for (int i = 0; i < BUTTON_COUNT; i++) {
        if (pins & (1U << i)) {
            gpio_ll_set_level(&GPIO, (uint32_t)s_buttons[i].gpio, (levels >> i) & 1);
            gpio_ll_output_enable(&GPIO, (uint32_t)s_buttons[i].gpio);
        }
    }
}


static void let_go(unsigned pins)
{
    for (int i = 0; i < BUTTON_COUNT; i++) {
        if (pins & (1U << i)) {
            gpio_ll_output_disable(&GPIO, (uint32_t)s_buttons[i].gpio);
        }
    }
}


// The two tests.
//   held: the pin stays at its idle level although it is pushed away from it
//   weak: the pin leaves its idle level as soon as nothing keeps it there
static void test_wires(unsigned pins, uint32_t charge_us, uint32_t let_go_us,
                       unsigned *held, unsigned *weak)
{
    pull(pins, false);

    push(pins, ~s_idle);
    esp_rom_delay_us(charge_us);

    *held = pins & (read_pins() ^ ~s_idle);

    push(pins, s_idle);
    esp_rom_delay_us(charge_us);

    const int64_t start = esp_timer_get_time();

    let_go(pins);
    esp_rom_delay_us(let_go_us);

    *weak = pins & (read_pins() ^ s_idle);

    if (esp_timer_get_time() - start > let_go_us + LATE_US) {
        *weak = 0;
    }

    pull(pins, true);
}


// Those of the pins that are held each time.
static unsigned stay_held(unsigned pins)
{
    for (int n = 0; n < LOOKS_AGAIN && pins != 0; n++) {

        unsigned held = 0;
        unsigned weak = 0;

        esp_rom_delay_us(LOOK_AGAIN_US);
        test_wires(pins, CHARGE_US, 0, &held, &weak);
        pins &= held;
    }

    return pins;
}


// What the button connects its pin to.
static const char *other_side(int i)
{
    return s_idle & (1U << i) ? "GND" : "3V3";
}


static void button_down(int i, bool closed, uint32_t now)
{
    button_t *button = &s_buttons[i];

    button->pressed = true;
    button->first_ms = now;
    button->latest_ms = now;
    button->gaps = false;
    button->looks = 1;
    button->looks_latest = 1;
    button->closed = closed;

    pc_link_send_event("B %s 1 %s", button->name, other_side(i));
}


static void button_up(int i)
{
    button_t *button = &s_buttons[i];

    button->pressed = false;
    button->weak_tests = 0;

    // The app uses the numbers to tell which buttons have a bad contact.
    pc_link_send_event("B %s 0 %s %u %u", button->name, other_side(i),
                       (unsigned)(button->latest_ms - button->first_ms),
                       (unsigned)(button->closed * 100 / button->looks_latest));
}


// A weak contact that came to nothing.
static void count_stray(int i, uint32_t now)
{
    button_t *button = &s_buttons[i];

    if (now - button->strays_since_ms > 60000) {
        button->strays_since_ms = now;
        button->strays = 0;
    }

    if (++button->strays >= MOST_STRAYS) {
        s_leaky |= 1U << i;
    }
}


// Do the tests work on these wires? One with a capacitor does not follow, and
// a leaky one loses its charge by itself.
static void try_tests(unsigned pins)
{
    for (int i = 0; i < BUTTON_COUNT; i++) {

        const unsigned pin = pins & ~s_slow & (1U << i);
        unsigned held = 0;
        unsigned weak = 0;

        if (pin == 0) {
            continue;
        }

        pull(pin, false);

        for (int n = 0; n < 2; n++) {
            const unsigned levels = n == 0 ? ~s_idle : s_idle;

            push(pin, levels);
            esp_rom_delay_us(TRIAL_CHARGE_US);
            s_slow |= pin & (read_pins() ^ levels);
        }

        test_wires(pin, TRIAL_CHARGE_US, TRIAL_LET_GO_US, &held, &weak);
        s_leaky |= weak;
    }
}


// Does this scan change what we know about the button? Returns whether its
// contact is closed.
static bool check_idle(int i, bool closed, bool held)
{
    const unsigned bit = 1U << i;
    button_t *button = &s_buttons[i];

    if (s_stuck & bit) {

        button->free_scans = closed ? 0 : button->free_scans + 1;

        if (button->free_scans >= FREE_SCANS) {

            button->free_scans = 0;

            // This could not be found out while the contact was closed. When
            // there is a capacitor, it needs time again after that.
            const bool known = (s_slow & bit) != 0;

            for (int n = 0; n < LOOKS_AGAIN; n++) {
                try_tests(bit);
            }

            if (known || !(s_slow & bit)) {
                s_stuck &= ~bit;
            }
        }

        return false;
    }

    if (held) {
        s_idle ^= bit;
        pull(bit, true);
        return true;
    }

    return closed;
}


static void button_update(int i, bool closed, bool tested, bool weak)
{
    const uint32_t now = now_ms();
    button_t *button = &s_buttons[i];

    if (!button->pressed) {

        if (weak) {
            button->weak_tests++;
        }
        else if (tested && button->weak_tests > 0 && --button->weak_tests == 0 && !closed) {
            count_stray(i, now);
        }

        if (closed || button->weak_tests >= WEAK_TESTS) {
            button_down(i, closed, now);
        }

        return;
    }

    button->looks++;

    if (closed || weak) {
        button->gaps = button->gaps || now - button->latest_ms > LONGEST_BOUNCE_MS;
        button->latest_ms = now;
        button->looks_latest = button->looks;
        button->closed += closed;
    }

    const bool bad = button->gaps || button->latest_ms - button->first_ms < SHORTEST_PRESS_MS;

    if (now - button->latest_ms >= (bad ? RELEASE_BAD_MS : RELEASE_MS)) {
        button_up(i);
    }
    else if (now - button->first_ms >= STUCK_MS) {

        button_up(i);

        if (button->closed > 0) {
            s_stuck |= 1U << i;
        }
        else {
            s_leaky |= 1U << i;
        }
    }
}


static void buttons_scan(void)
{
    static bool test = false;

    unsigned known = s_stuck;

    for (int i = 0; i < BUTTON_COUNT; i++) {
        if (s_buttons[i].pressed) {
            known |= 1U << i;
        }
    }

    const unsigned away = ALL_BUTTONS & (read_pins() ^ s_idle);
    const unsigned closed = (away & known) | stay_away(away & ~known, s_idle);

    unsigned tested = 0;
    unsigned held = 0;
    unsigned weak = 0;

    test = !test;

    if (test) {
        tested = ALL_BUTTONS & ~s_slow & ~s_stuck;
        test_wires(tested, CHARGE_US, LET_GO_US, &held, &weak);
        held = stay_held(held);
        weak &= ~s_leaky;
    }

    for (int i = 0; i < BUTTON_COUNT; i++) {

        const unsigned bit = 1U << i;

        button_update(i, check_idle(i, (closed & bit) != 0, (held & bit) != 0),
                      (tested & bit) != 0, (weak & bit) != 0);
    }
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

    // The weakest there is, about 5 mA. It is plenty for a wire, and does no
    // harm to a pin that is connected to GND or 3.3 V.
    for (int i = 0; i < BUTTON_COUNT; i++) {
        ESP_RETURN_ON_ERROR(gpio_set_drive_capability(s_buttons[i].gpio, GPIO_DRIVE_CAP_0),
                            TAG, "button pins");

        // Connects the output to the pin. From here on, push() and let_go()
        // only have to switch it on and off.
        gpio_set_level(s_buttons[i].gpio, 1);
        gpio_output_enable(s_buttons[i].gpio);
    }

    // The idle level is high, unless something stronger than the resistor
    // inside the ESP32 pulls the pin down. The push is for large capacitors,
    // which would take too long to charge through that resistor.
    push(ALL_BUTTONS, ALL_BUTTONS);
    esp_rom_delay_us(SLOW_CHARGE_US);
    let_go(ALL_BUTTONS);
    vTaskDelay(pdMS_TO_TICKS(SETTLE_MS));

    s_idle = read_pins();

    // Is it even stronger than the output? Then the contact is closed, and
    // the pin will leave this level when it opens.
    unsigned held = 0;
    unsigned weak = 0;

    test_wires(ALL_BUTTONS, SLOW_CHARGE_US, LET_GO_US, &held, &weak);

    s_stuck = held;
    s_idle ^= held;

    for (int n = 0; n < TRIAL_TESTS; n++) {
        vTaskDelay(1);
        try_tests(ALL_BUTTONS & ~s_stuck);
    }

    // Brings all wires to their idle level, also those with a capacitor.
    test_wires(ALL_BUTTONS, SLOW_CHARGE_US, LET_GO_US, &held, &weak);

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

        if (!(s_stuck & (1U << i)) || index-- > 0) {
            continue;
        }

        snprintf(text, sizeof(text),
                 "Button %s (GPIO %d) is always connected to %s: use two legs that are diagonal",
                 button->name, button->gpio, s_idle & (1U << i) ? "GND" : "3.3 V");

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
