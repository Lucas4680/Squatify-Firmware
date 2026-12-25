// The panel of the screen: see panel.h.

#include "panel.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "driver/gpio.h"
#include "driver/spi_master.h"

#include "esp_attr.h"
#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"

#include "ui_config.h"


static const char *TAG = "PANEL";

// Commands of the ST7789. The pages are those of its datasheet, version 1.3.
#define CMD_SLEEP_OUT           0x11
#define CMD_INVERT_OFF          0x20
#define CMD_INVERT_ON           0x21
#define CMD_DISPLAY_ON          0x29
#define CMD_COLUMNS             0x2A
#define CMD_ROWS                0x2B
#define CMD_WRITE_MEMORY        0x2C
#define CMD_READ_MEMORY         0x2E        // page 204
#define CMD_DIRECTION           0x36        // page 215
#define CMD_PIXEL_FORMAT        0x3A
#define CMD_READ_LINE           0x45        // page 231
#define CMD_RAM_CONTROL         0xB0
#define CMD_PORCH               0xB2        // page 263
#define CMD_REFRESH_RATE        0xC6        // page 284

#define DIRECTION_TURNED        0xC0        // both directions reversed
#define DIRECTION_BGR           0x08

#define FORMAT_16_BIT           0x55
#define FORMAT_18_BIT           0x66        // needed for reading

// For commands, and for everything that is read: the panel cannot answer
// faster than 6.6 MHz.
#define SLOW_HZ                 (5 * 1000 * 1000)

// The panel counts 12 invisible lines, then the 320 visible ones, then 12
// invisible ones again.
#define PORCH_LINES             12

// The time for one line has a fixed part and 16 steps for each unit of this
// setting.
#define RATE_TIME(setting)      ((float)(250 + 16 * (setting)))
#define RATE_60_HZ              0x0F
#define RATE_SLOWEST            0x1F        // 39 Hz

// Distance to keep between writing and drawing.
#define GUARD_LINES             8

// Shorter than this, a window to start in is of no use.
#define SHORTEST_WINDOW_US      300.0f

// How long before its time a picture should be there, so that a small delay
// does no harm.
#define RESERVE_US              5000.0f

// The first strips are unpacked while nothing is on the wire. That takes
// about this long.
#define FIRST_STRIPS_US         3500.0f

#define NEVER                   INT64_MIN


static spi_device_handle_t s_slow = NULL;
static spi_device_handle_t s_fast = NULL;

static uint16_t *s_strips[PANEL_STRIP_BUFFERS];
static spi_transaction_t s_transfers[PANEL_STRIP_BUFFERS];

static int s_options = -1;                  // those the panel has now
static uint32_t s_clock_hz = LCD_SPI_HZ;
static bool s_untested = false;             // the panel does not let its pixels be read

static esp_timer_handle_t s_alarm = NULL;
static TaskHandle_t s_waiting = NULL;

// Where an answer starts, in bits after the command. Found at start-up.
// Negative: it cannot be read.
static int s_pixel_shift = -1;
static int s_line_shift = -1;

// What is known about the line being drawn: the time at which it was line 0,
// the time for one line, and the number of lines in one refresh.
static int64_t s_line_zero_us = 0;
static float s_line_us = 0.0f;
static float s_lines = 0.0f;

// An older time of line 0, for measuring the time for one line exactly.
static int64_t s_reference_us = NEVER;

static int64_t s_begun_us = 0;
static float s_write_us = 0.0f;             // how long writing usually takes
static uint32_t s_period_us = 1000000 / LCD_PICTURES_PER_SECOND;

static char s_note[92] = "";


// ============================================================
// SENDING AND READING
// ============================================================

// Start talking to the panel. The clock is switched over while CS is still
// high, so that the panel cannot mistake that for a clock pulse.
static void open_command(spi_device_handle_t device, uint8_t command)
{
    spi_transaction_t t = {
        .length = 8,
        .flags = SPI_TRANS_USE_TXDATA,
        .tx_data = { command },
    };

    spi_device_acquire_bus(device, portMAX_DELAY);

    gpio_set_level(LCD_CS_GPIO, 0);
    gpio_set_level(LCD_DC_GPIO, 0);
    spi_device_polling_transmit(device, &t);
    gpio_set_level(LCD_DC_GPIO, 1);
}


static void close_command(spi_device_handle_t device)
{
    gpio_set_level(LCD_CS_GPIO, 1);

    spi_device_release_bus(device);
}


static void command(uint8_t code, const uint8_t *data, size_t bytes)
{
    open_command(s_slow, code);

    // Up to four bytes fit into a transaction.
    for (size_t at = 0; at < bytes; at += 4) {

        const size_t count = bytes - at < 4 ? bytes - at : 4;
        spi_transaction_t t = { .length = count * 8, .flags = SPI_TRANS_USE_TXDATA };

        memcpy(t.tx_data, data + at, count);
        spi_device_polling_transmit(s_slow, &t);
    }

    close_command(s_slow);
}


static void command_1(uint8_t code, uint8_t value)
{
    command(code, &value, 1);
}


// Read the answer to a command. It comes back on the same wire, SDA. The
// buffer has to be suitable for DMA.
static esp_err_t read_answer(uint8_t code, uint8_t *dst, size_t bytes)
{
    spi_transaction_t t = { .rxlength = bytes * 8, .rx_buffer = dst };

    open_command(s_slow, code);
    const esp_err_t err = spi_device_polling_transmit(s_slow, &t);
    close_command(s_slow);

    return err;
}


// Eight bits from anywhere in the buffer.
static uint8_t bits_at(const uint8_t *data, size_t bit)
{
    const uint8_t *p = data + bit / 8;

    return (uint8_t)((((unsigned)p[0] << 8) | p[1]) >> (8 - bit % 8));
}


// ============================================================
// CLOCK
// ============================================================

// Change the clock for pixels. Nothing may be on its way at this time.
static esp_err_t set_clock(uint32_t hz)
{
    const spi_device_interface_config_t cfg = {
        .clock_speed_hz = (int)hz,
        .mode = 0,
        .spics_io_num = -1,
        .queue_size = PANEL_STRIP_BUFFERS,
        .flags = SPI_DEVICE_HALFDUPLEX | SPI_DEVICE_NO_DUMMY,
    };

    spi_device_handle_t device = NULL;

    ESP_RETURN_ON_ERROR(spi_bus_add_device(SPI2_HOST, &cfg, &device), TAG, "new clock");

    if (s_fast != NULL) {
        spi_bus_remove_device(s_fast);
    }

    s_fast = device;
    s_clock_hz = hz;

    return ESP_OK;
}


// Time on the wire for a whole picture.
static float wire_us(void)
{
    return PANEL_WIDTH * PANEL_HEIGHT * 16 * 1e6f / (float)s_clock_hz;
}


// Time from one picture to the next when it does not depend on the panel.
static uint32_t free_period_us(void)
{
    return (uint32_t)fmaxf(wire_us() + FIRST_STRIPS_US, 1e6f / LCD_PICTURES_PER_SECOND);
}


// ============================================================
// SETTINGS
// ============================================================

// The lines of the memory that the next pixels are for.
static void set_lines(int first, int count)
{
    const int last = first + count - 1;

    const uint8_t columns[4] = { 0, 0, 0, PANEL_WIDTH - 1 };
    const uint8_t rows[4] = {
        (uint8_t)(first >> 8), (uint8_t)first,
        (uint8_t)(last >> 8), (uint8_t)last,
    };

    command(CMD_COLUMNS, columns, sizeof(columns));
    command(CMD_ROWS, rows, sizeof(rows));
}


static void set_options(uint8_t options)
{
    const bool turned = (options & PANEL_TURNED) != 0;
    const bool inverted = LCD_DEFAULT_INVERT ^ ((options & PANEL_INVERTED) != 0);
    const bool bgr = LCD_DEFAULT_BGR ^ ((options & PANEL_SWAPPED) != 0);

    command_1(CMD_DIRECTION, (uint8_t)((turned ? DIRECTION_TURNED : 0) |
                                       (bgr ? DIRECTION_BGR : 0)));
    command(inverted ? CMD_INVERT_ON : CMD_INVERT_OFF, NULL, 0);

    // Without a test, it is up to the user to judge how the fast clock looks.
    const uint32_t clock = (options & PANEL_FAST) ? LCD_SPI_HZ_FAST : LCD_SPI_HZ;

    if (s_untested && clock != s_clock_hz && set_clock(clock) == ESP_OK) {
        s_period_us = free_period_us();
    }

    s_options = options;
}


static void reset(void)
{
    gpio_set_level(LCD_RES_GPIO, 0);
    vTaskDelay(pdMS_TO_TICKS(10) + 1);
    gpio_set_level(LCD_RES_GPIO, 1);

    // The controller needs up to 120 ms before it can be woken up, and then
    // as long again until its voltages are stable.
    vTaskDelay(pdMS_TO_TICKS(120) + 1);
    command(CMD_SLEEP_OUT, NULL, 0);
    vTaskDelay(pdMS_TO_TICKS(120) + 1);

    // Pixels with the high byte first.
    const uint8_t ram_control[] = { 0x00, 0xF0 };
    const uint8_t porch[] = { PORCH_LINES, PORCH_LINES, 0x00, 0x33, 0x33 };

    command(CMD_RAM_CONTROL, ram_control, sizeof(ram_control));
    command(CMD_PORCH, porch, sizeof(porch));
    command_1(CMD_REFRESH_RATE, RATE_60_HZ);
    command_1(CMD_PIXEL_FORMAT, FORMAT_16_BIT);

    set_options(0);

    command(CMD_DISPLAY_ON, NULL, 0);
}


// ============================================================
// STRIPS
// ============================================================

uint16_t *panel_strip(int strip)
{
    return s_strips[strip % PANEL_STRIP_BUFFERS];
}


void panel_send_strip(int strip)
{
    spi_transaction_t *t = &s_transfers[strip % PANEL_STRIP_BUFFERS];

    memset(t, 0, sizeof(*t));
    t->length = PANEL_STRIP_BYTES * 8;
    t->tx_buffer = panel_strip(strip);

    ESP_ERROR_CHECK_WITHOUT_ABORT(spi_device_queue_trans(s_fast, t, portMAX_DELAY));
}


void panel_wait_strip(void)
{
    spi_transaction_t *done = NULL;

    // A strip takes 1.5 ms at most. The limit is there so that a fault cannot
    // stop the screen for good.
    spi_device_get_trans_result(s_fast, &done, pdMS_TO_TICKS(100));
}


// ============================================================
// TEST OF THE CLOCK
// ============================================================

#define READ_LINES              2
#define READ_PIXELS             (PANEL_WIDTH * READ_LINES)
#define MAX_SHIFT               32
#define READ_BYTES              (READ_PIXELS * 3 + MAX_SHIFT / 8 + 4)

#define TEST_STRIPS             12


// Odd seeds give noise, even ones the pattern that is hardest for the wires:
// nearly every bit is different from the one before.
static void fill_with_test_pixels(uint16_t *pixels, uint32_t seed)
{
    uint32_t x = seed * 2654435761u + 1;

    for (int i = 0; i < PANEL_STRIP_BYTES / 2; i++) {
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        pixels[i] = (seed & 1) ? (uint16_t)(x >> 8) : ((x & 0x700) ? 0x5555 : 0xAAAA);
    }
}


// Pixels are written with 5, 6 and 5 bits, and come back as three bytes of
// which the upper bits count.
static bool pixel_matches(const uint8_t *answer, size_t shift, int pixel, uint16_t sent)
{
    const uint16_t expected = (uint16_t)((sent << 8) | (sent >> 8));
    const size_t bit = shift + (size_t)pixel * 24;

    return (bits_at(answer, bit) >> 3) == (expected >> 11) &&
           (bits_at(answer, bit + 8) >> 2) == ((expected >> 5) & 0x3F) &&
           (bits_at(answer, bit + 16) >> 3) == (expected & 0x1F);
}


// Find out how many empty bits come before the first pixel.
static int find_pixel_shift(const uint8_t *answer, const uint16_t *expected)
{
    for (int shift = 0; shift <= MAX_SHIFT; shift++) {

        int matches = 0;

        for (int i = 0; i < READ_PIXELS; i++) {
            matches += pixel_matches(answer, (size_t)shift, i, expected[i]);
        }

        if (matches > READ_PIXELS * 9 / 10) {
            return shift;
        }
    }

    return -1;
}


// Write a strip with the current clock and read it back slowly. Returns the
// number of wrong pixels.
static int test_strip(uint32_t seed, uint8_t *answer)
{
    const uint16_t *pixels = panel_strip(0);
    int wrong = 0;

    fill_with_test_pixels(panel_strip(0), seed);

    set_lines(0, PANEL_STRIP_LINES);
    open_command(s_fast, CMD_WRITE_MEMORY);
    panel_send_strip(0);
    panel_wait_strip();
    close_command(s_fast);

    command_1(CMD_PIXEL_FORMAT, FORMAT_18_BIT);

    for (int line = 0; line < PANEL_STRIP_LINES; line += READ_LINES) {

        const uint16_t *expected = pixels + line * PANEL_WIDTH;

        memset(answer, 0, READ_BYTES);
        set_lines(line, READ_LINES);
        read_answer(CMD_READ_MEMORY, answer, READ_BYTES);

        if (s_pixel_shift < 0) {
            s_pixel_shift = find_pixel_shift(answer, expected);
        }

        for (int i = 0; i < READ_PIXELS; i++) {
            wrong += s_pixel_shift < 0 ||
                     !pixel_matches(answer, (size_t)s_pixel_shift, i, expected[i]);
        }
    }

    command_1(CMD_PIXEL_FORMAT, FORMAT_16_BIT);

    return wrong;
}


// Use the fast clock if not a single bit gets lost with it.
static esp_err_t choose_clock(void)
{
    ESP_RETURN_ON_ERROR(set_clock(LCD_SPI_HZ), TAG, "safe clock");

    if (LCD_SPI_HZ_FAST <= LCD_SPI_HZ) {
        return ESP_OK;
    }

    uint8_t *answer = heap_caps_malloc(READ_BYTES, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);

    if (answer == NULL) {
        return ESP_OK;
    }

    // First with the safe clock: does reading back work at all?
    int wrong = test_strip(1, answer);

    if (wrong > 0) {
        ESP_LOGW(TAG, "Pixels cannot be read back (%d wrong)", wrong);
        s_untested = true;
    }
    else if (set_clock(LCD_SPI_HZ_FAST) == ESP_OK) {

        for (int i = 0; i < TEST_STRIPS && wrong == 0; i++) {
            wrong = test_strip((uint32_t)i + 2, answer);
        }

        if (wrong > 0) {
            ESP_LOGW(TAG, "%d wrong pixels at %d MHz", wrong, LCD_SPI_HZ_FAST / 1000000);
        }
    }

    heap_caps_free(answer);

    if (wrong > 0 && s_clock_hz != LCD_SPI_HZ) {
        ESP_RETURN_ON_ERROR(set_clock(LCD_SPI_HZ), TAG, "safe clock");
    }

    return ESP_OK;
}


// ============================================================
// THE LINE BEING DRAWN
// ============================================================

typedef struct {
    int64_t when;
    uint32_t answer;
} line_sample_t;

#define LINE_SAMPLES            72


// Ask for the line. Returns false when something came in between, so that it
// is not clear when the answer was given.
static bool read_line(line_sample_t *sample)
{
    WORD_ALIGNED_ATTR uint8_t bytes[4] = { 0 };

    const int64_t before = esp_timer_get_time();
    const esp_err_t err = read_answer(CMD_READ_LINE, bytes, sizeof(bytes));
    const int64_t after = esp_timer_get_time();

    sample->when = before + (after - before) / 2;
    sample->answer = ((uint32_t)bytes[0] << 24) | ((uint32_t)bytes[1] << 16) |
                     ((uint32_t)bytes[2] << 8) | bytes[3];

    return err == ESP_OK && after - before < 200;
}


// The line is a 16-bit number somewhere in the answer.
static int line_at(const line_sample_t *sample, int shift)
{
    return (int)((sample->answer >> (16 - shift)) & 0xFFFF);
}


// Does this position in the answer hold a number that counts up evenly and
// starts over about 60 times per second? If so, that is the line.
static bool lines_count_up(const line_sample_t *samples, int count, int shift)
{
    float rise = 0.0f;
    float rise_us = 0.0f;
    int falls = 0;

    for (int i = 1; i < count; i++) {

        const int step = line_at(&samples[i], shift) - line_at(&samples[i - 1], shift);

        if (step >= 0) {
            rise += (float)step;
            rise_us += (float)(samples[i].when - samples[i - 1].when);
        }
        else {
            falls++;
        }
    }

    if (falls < 2 || rise < 100.0f) {
        return false;
    }

    // From each answer follows a time at which the panel was at line 0. The
    // first and the last of these are "falls" refreshes apart.
    const float line_us = rise_us / rise;

    const int64_t first_zero = samples[0].when -
                               (int64_t)((float)line_at(&samples[0], shift) * line_us);
    const int64_t last_zero = samples[count - 1].when -
                              (int64_t)((float)line_at(&samples[count - 1], shift) * line_us);

    const float refresh_us = (float)(last_zero - first_zero) / (float)falls;
    const float lines = refresh_us / line_us;

    if (lines < 325.0f || lines > 370.0f || refresh_us < 11000.0f || refresh_us > 30000.0f) {
        return false;
    }

    // All the others have to fit in.
    int off = 0;

    for (int i = 1; i < count; i++) {

        const float zero = (float)(samples[i].when - first_zero) -
                           (float)line_at(&samples[i], shift) * line_us;

        off += fabsf(remainderf(zero, refresh_us)) > 5.0f * line_us;
    }

    if (off > count / 10) {
        return false;
    }

    s_line_us = line_us;
    s_lines = lines;

    return true;
}


static void measure_lines(void)
{
    // The memory for strips is not needed at this time.
    line_sample_t *samples = (line_sample_t *)panel_strip(0);
    int count = 0;

    for (int tries = 0; tries < 2 * LINE_SAMPLES && count < LINE_SAMPLES; tries++) {

        count += read_line(&samples[count]);

        // A bit less than 20 lines. Now and then the other tasks get a turn.
        esp_rom_delay_us(900);

        if (tries % 16 == 15) {
            vTaskDelay(1);
        }
    }

    s_line_shift = -1;
    s_reference_us = NEVER;

    for (int shift = 0; shift <= 16 && count >= LINE_SAMPLES / 2; shift++) {

        if (lines_count_up(samples, count, shift)) {
            s_line_shift = shift;
            return;
        }
    }
}


// Find out when the panel was at line 0. Also measures the time for one line
// more exactly, over one second at a time.
static bool follow_lines(void)
{
    for (int tries = 0; tries < 3 && s_line_shift >= 0; tries++) {

        line_sample_t sample;

        if (!read_line(&sample)) {
            continue;
        }

        const int line = line_at(&sample, s_line_shift);

        if ((float)line > s_lines + 8.0f) {
            continue;
        }

        s_line_zero_us = sample.when - (int64_t)((float)line * s_line_us);

        if (s_reference_us == NEVER) {
            s_reference_us = s_line_zero_us;
            return true;
        }

        const float passed = (float)(s_line_zero_us - s_reference_us);
        const float refreshes = roundf(passed / (s_line_us * s_lines));

        // After a long time without pictures, counting the refreshes that
        // have passed would be guessing.
        if (refreshes >= 50.0f) {

            const float measured = passed / refreshes / s_lines;

            if (refreshes <= 200.0f && fabsf(measured - s_line_us) < 0.01f * s_line_us) {
                s_line_us += 0.5f * (measured - s_line_us);
            }

            s_reference_us = s_line_zero_us;
        }

        return true;
    }

    return false;
}


// ============================================================
// TIMING
// ============================================================

static void on_alarm(void *arg)
{
    (void)arg;

    xTaskNotifyGive(s_waiting);
}


static void sleep_us(float us)
{
    // Setting the alarm takes a moment as well.
    if (us < 80.0f) {
        return;
    }

    s_waiting = xTaskGetCurrentTaskHandle();

    if (esp_timer_start_once(s_alarm, (uint64_t)(us - 40.0f)) == ESP_OK) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    }
}


// When a picture may start, counted from the moment the panel is at line 0.
// It must not catch up with the line being drawn, and each of its lines has
// to be written before the panel comes by the next time.
static void find_window(float *opens, float *closes)
{
    const float guard = s_line_us * GUARD_LINES;
    const float first_line = s_line_us * PORCH_LINES;
    const float drawing = s_line_us * PANEL_HEIGHT;
    const float refresh = s_line_us * s_lines;

    const float fastest = wire_us();
    const float usual = fmaxf(s_write_us, fastest);

    *opens = first_line + guard + fmaxf(drawing - fastest, 0.0f);
    *closes = first_line - guard + refresh - fmaxf(usual - drawing, 0.0f);
}


// Wait until the panel is out of the way. Returns false when it is not known
// where it is.
static bool wait_for_window(int32_t *spare_us)
{
    if (!follow_lines()) {
        return false;
    }

    float opens = 0.0f;
    float closes = 0.0f;

    find_window(&opens, &closes);

    const float window = closes - opens;
    const float refresh = s_line_us * s_lines;

    if (window < SHORTEST_WINDOW_US) {
        return false;
    }

    const float now = fmodf((float)(esp_timer_get_time() - s_line_zero_us), refresh);

    float wait = 0.0f;
    float left = 0.0f;          // until the last good moment

    if (now + refresh <= closes) {
        left = closes - refresh - now;
    }
    else if (now >= opens && now <= closes) {
        left = closes - now;
    }
    else {
        wait = opens - now + (now < opens ? 0.0f : refresh);
        left = wait + window;
    }

    // Any earlier than needed, and the picture would be old already. A
    // refresh earlier or later comes down to the same.
    *spare_us = (int32_t)remainderf(left - fmaxf(0.55f * window, RESERVE_US), refresh);

    sleep_us(wait);

    return true;
}


// The other way: keep the pictures evenly apart.
static int32_t wait_for_beat(void)
{
    const float passed = (float)(esp_timer_get_time() - s_begun_us);
    const float left = fmaxf((float)s_period_us - passed, 0.0f);

    sleep_us(left);

    return (int32_t)(left - RESERVE_US);
}


// Choose how often the panel refreshes itself.
static void choose_refresh(void)
{
    const float wire = wire_us();
    float wanted = 1e6f / LCD_PICTURES_PER_SECOND;

    if (s_line_shift >= 0) {

        // With the fast clock, one refresh for each picture. With the safe
        // clock, writing takes longer than a refresh: the picture starts
        // right behind the line being drawn, and has to finish before the
        // panel has drawn all lines a second time. This is the shortest
        // refresh that allows it.
        if (wire + 1000.0f > wanted) {
            wanted = (wire + 2600.0f) / (1.0f + PANEL_HEIGHT / s_lines);
        }

        const float at_60_hz = s_line_us * s_lines;
        int setting = 0;

        while (setting < RATE_SLOWEST &&
               at_60_hz * RATE_TIME(setting) / RATE_TIME(RATE_60_HZ) < 0.995f * wanted) {
            setting++;
        }

        command_1(CMD_REFRESH_RATE, (uint8_t)setting);
        vTaskDelay(pdMS_TO_TICKS(40) + 1);
        measure_lines();
    }

    if (s_line_shift >= 0) {
        const float refresh = s_line_us * s_lines;

        s_period_us = (uint32_t)(refresh * ceilf((wire + 500.0f) / refresh));
    }
    else {
        s_period_us = free_period_us();
    }
}


// ============================================================
// PICTURES
// ============================================================

int32_t panel_begin(uint8_t options)
{
    if (options != s_options) {
        set_options(options);
    }

    set_lines(0, PANEL_HEIGHT);

    int32_t spare_us = 0;

    if (!wait_for_window(&spare_us)) {
        spare_us = wait_for_beat();
    }

    s_begun_us = esp_timer_get_time();

    open_command(s_fast, CMD_WRITE_MEMORY);

    return spare_us;
}


void panel_end(void)
{
    close_command(s_fast);

    // Follow a longer time quickly and a shorter one slowly.
    const float took = (float)(esp_timer_get_time() - s_begun_us);

    s_write_us += (took > s_write_us ? 0.3f : 0.02f) * (took - s_write_us);
}


uint32_t panel_period_us(void)
{
    return s_period_us;
}


const char *panel_note(void)
{
    return s_note;
}


// ============================================================
// START-UP
// ============================================================

static esp_err_t pins_init(void)
{
    const gpio_config_t cfg = {
        .pin_bit_mask = (1ULL << LCD_CS_GPIO) | (1ULL << LCD_DC_GPIO) | (1ULL << LCD_RES_GPIO),
        .mode = GPIO_MODE_OUTPUT,
    };

    // CS high: the panel does not listen.
    gpio_set_level(LCD_CS_GPIO, 1);
    gpio_set_level(LCD_DC_GPIO, 1);
    gpio_set_level(LCD_RES_GPIO, 1);

    return gpio_config(&cfg);
}


esp_err_t panel_init(void)
{
    ESP_RETURN_ON_ERROR(pins_init(), TAG, "pins");

    const spi_bus_config_t bus_cfg = {
        .mosi_io_num = LCD_SDA_GPIO,
        .miso_io_num = -1,
        .sclk_io_num = LCD_SCL_GPIO,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = PANEL_STRIP_BYTES,
    };

    ESP_RETURN_ON_ERROR(spi_bus_initialize(SPI2_HOST, &bus_cfg, SPI_DMA_CH_AUTO), TAG, "SPI bus");

    // 3-wire: answers come back on the data output.
    const spi_device_interface_config_t slow_cfg = {
        .clock_speed_hz = SLOW_HZ,
        .mode = 0,
        .spics_io_num = -1,
        .queue_size = 1,
        .flags = SPI_DEVICE_HALFDUPLEX | SPI_DEVICE_3WIRE,
    };

    ESP_RETURN_ON_ERROR(spi_bus_add_device(SPI2_HOST, &slow_cfg, &s_slow), TAG, "SPI device");

    const esp_timer_create_args_t alarm_cfg = { .callback = on_alarm, .name = "panel" };

    ESP_RETURN_ON_ERROR(esp_timer_create(&alarm_cfg, &s_alarm), TAG, "alarm");

    for (int i = 0; i < PANEL_STRIP_BUFFERS; i++) {
        s_strips[i] = heap_caps_aligned_calloc(16, 1, PANEL_STRIP_BYTES,
                                               MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
        ESP_RETURN_ON_FALSE(s_strips[i] != NULL, ESP_ERR_NO_MEM, TAG, "strip buffer");
    }

    reset();

    ESP_RETURN_ON_ERROR(choose_clock(), TAG, "clock");

    measure_lines();
    choose_refresh();

    s_write_us = wire_us() + 500.0f;

    if (s_line_shift >= 0) {
        snprintf(s_note, sizeof(s_note),
                 "Screen speed: %u MHz, %.1f pictures/s, in step with the panel (%.1f Hz)",
                 (unsigned)(s_clock_hz / 1000000), 1e6f / (float)s_period_us,
                 1e6f / (s_line_us * s_lines));
    }
    else {
        snprintf(s_note, sizeof(s_note), "Screen speed: %u MHz, %.1f pictures/s%s",
                 (unsigned)(s_clock_hz / 1000000), 1e6f / (float)s_period_us,
                 s_untested ? ". This panel cannot be tested for more" : "");
    }

    ESP_LOGI(TAG, "%s", s_note);

    return ESP_OK;
}
