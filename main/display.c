// The screen: see display.h.

#include "display.h"

#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#include "driver/ledc.h"

#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"

#include "esp_jpeg_common.h"
#include "esp_jpeg_dec.h"

#include "panel.h"
#include "pc_link.h"
#include "screen_check.h"
#include "ui_config.h"


static const char *TAG = "DISPLAY";

#define DISPLAY_TASK_STACK      6144

// Below everything that handles audio and USB: a late picture is harmless.
#define DISPLAY_TASK_PRIORITY   3

// The part of the unpacking on the other core shares it with the task that
// prints the log once a second (5). That takes 50 ms, most of it spent waiting
// for the UART, and must not hold up a picture. The sound stays far ahead.
#define RIGHT_TASK_PRIORITY     6

// Memory to leave for the rest of the firmware. Unpacking takes about 10 KB
// for each of the two parts, only while a picture is being shown.
#define MEMORY_TO_LEAVE         (64 * 1024)
#define SMALLEST_PICTURE        (10 * 1024)

#define BACKLIGHT_BITS          LEDC_TIMER_10_BIT
#define BACKLIGHT_MAX_DUTY      1023

// Shown while the PC app is not running, see main/CMakeLists.txt: the length
// of the left JPEG file in two bytes, low byte first, then the two files.
extern const uint8_t standby_start[] asm("_binary_standby_pic_start");
extern const uint8_t standby_end[] asm("_binary_standby_pic_end");

// One of the two parts of a picture while it is being unpacked.
typedef struct {
    int x;
    int width;
    const uint8_t *data;
    size_t bytes;
    uint8_t *rgb;               // one strip, before its colours are reduced
    jpeg_dec_handle_t decoder;
    jpeg_dec_io_t io;
} part_t;

static part_t s_left = { .x = 0, .width = PICTURE_LEFT_WIDTH };
static part_t s_right = { .x = PICTURE_LEFT_WIDTH, .width = PICTURE_RIGHT_WIDTH };

// The right part is unpacked by a task of its own on the other core.
static TaskHandle_t s_right_task = NULL;
static SemaphoreHandle_t s_right_may = NULL;        // memory for one more strip is free
static SemaphoreHandle_t s_right_done = NULL;       // one more strip is finished
static volatile bool s_give_up = false;

// Strips of the last picture that are still on their way to the panel. The
// next picture is unpacked meanwhile, which saves several milliseconds.
static int s_on_wire = 0;

// Which strip memory a picture begins with: they take turns.
static int s_first_memory = 0;

static picture_t s_pictures[JPEG_BUFFERS];
static size_t s_picture_bytes = 0;

static QueueHandle_t s_empty = NULL;
static QueueHandle_t s_ready = NULL;

static volatile uint8_t s_backlight = LCD_DEFAULT_BACKLIGHT;
static bool s_backlight_ready = false;

static volatile uint8_t s_options = 0;


// ============================================================
// BACKLIGHT
// ============================================================

static esp_err_t backlight_init(void)
{
    const ledc_timer_config_t timer_cfg = {
        .speed_mode = LEDC_LOW_SPEED_MODE,
        .duty_resolution = BACKLIGHT_BITS,
        .timer_num = LEDC_TIMER_0,
        .freq_hz = LCD_BACKLIGHT_PWM_HZ,
        .clk_cfg = LEDC_AUTO_CLK,
    };

    ESP_RETURN_ON_ERROR(ledc_timer_config(&timer_cfg), TAG, "backlight timer");

    // Dark until there is something to show.
    const ledc_channel_config_t channel_cfg = {
        .gpio_num = LCD_BACKLIGHT_GPIO,
        .speed_mode = LEDC_LOW_SPEED_MODE,
        .channel = LEDC_CHANNEL_0,
        .timer_sel = LEDC_TIMER_0,
        .duty = 0,
        .hpoint = 0,
    };

    ESP_RETURN_ON_ERROR(ledc_channel_config(&channel_cfg), TAG, "backlight pin");

    s_backlight_ready = true;

    return ESP_OK;
}


static void backlight_apply(uint8_t level)
{
    static int applied = -1;

    if (level == applied || !s_backlight_ready) {
        return;
    }

    applied = level;

    // The eye sees equal steps when the light grows with the square.
    uint32_t duty = (uint32_t)level * level * BACKLIGHT_MAX_DUTY / (255 * 255);

    if (level > 0 && duty == 0) {
        duty = 1;
    }

    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, duty);
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
}


// ============================================================
// COLOURS
// ============================================================
//
// The panel gets 5 bits for red, 6 for green and 5 for blue. Simply cutting
// off the rest would turn a soft glow into visible steps. Instead, each pixel
// is rounded up or down depending on its place in a pattern of 4x4 pixels,
// so that the average of the area is right. The pattern never moves, so it
// does not flicker.

static const uint8_t PATTERN[4][4] = {
    { 0, 8, 2, 10 },
    { 12, 4, 14, 6 },
    { 3, 11, 1, 9 },
    { 15, 7, 13, 5 },
};

// The finished bits for each of the 256 levels of a colour, with the high
// byte first. Red and blue have 8 steps between two levels, green has 4.
static uint16_t (*s_red)[256] = NULL;
static uint16_t (*s_green)[256] = NULL;
static uint16_t (*s_blue)[256] = NULL;


static uint16_t high_byte_first(int value)
{
    return (uint16_t)((value << 8) | (value >> 8));
}


static esp_err_t colours_init(void)
{
    uint16_t (*tables)[256] = heap_caps_malloc((8 + 4 + 8) * sizeof(*tables),
                                               MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);

    ESP_RETURN_ON_FALSE(tables != NULL, ESP_ERR_NO_MEM, TAG, "colour tables");

    s_red = tables;
    s_green = tables + 8;
    s_blue = tables + 12;

    for (int level = 0; level < 256; level++) {

        // level - level / 32 goes up to 248, so nothing runs over at the top.
        for (int step = 0; step < 8; step++) {
            const int value = (level - (level >> 5) + step) >> 3;

            s_red[step][level] = high_byte_first(value << 11);
            s_blue[step][level] = high_byte_first(value);
        }

        for (int step = 0; step < 4; step++) {
            const int value = (level - (level >> 6) + step) >> 2;

            s_green[step][level] = high_byte_first(value << 5);
        }
    }

    return ESP_OK;
}


static void reduce_colours(const part_t *part, uint16_t *strip)
{
    const uint8_t *rgb = part->rgb;

    for (int y = 0; y < PANEL_STRIP_LINES; y++) {

        uint16_t *out = strip + y * PANEL_WIDTH + part->x;
        const uint8_t *steps = PATTERN[y & 3];

        const uint16_t *red[4];
        const uint16_t *green[4];
        const uint16_t *blue[4];

        // Green is rounded up where the others are rounded down. That way
        // the brightness changes less from pixel to pixel.
        for (int i = 0; i < 4; i++) {
            red[i] = s_red[steps[i] >> 1];
            green[i] = s_green[(15 - steps[i]) >> 2];
            blue[i] = s_blue[steps[i] >> 1];
        }

        for (int x = 0; x < part->width; x += 4) {

            out[0] = red[0][rgb[0]] | green[0][rgb[1]] | blue[0][rgb[2]];
            out[1] = red[1][rgb[3]] | green[1][rgb[4]] | blue[1][rgb[5]];
            out[2] = red[2][rgb[6]] | green[2][rgb[7]] | blue[2][rgb[8]];
            out[3] = red[3][rgb[9]] | green[3][rgb[10]] | blue[3][rgb[11]];

            out += 4;
            rgb += 12;
        }
    }
}


// ============================================================
// UNPACKING
// ============================================================

static void part_close(part_t *part)
{
    if (part->decoder != NULL) {
        jpeg_dec_close(part->decoder);
        part->decoder = NULL;
    }
}


// A new decoder is used for each picture: it only takes a moment, and a
// damaged picture cannot affect the next one.
static bool part_open(part_t *part)
{
    jpeg_dec_config_t cfg = DEFAULT_JPEG_DEC_CONFIG();
    jpeg_dec_header_info_t info = { 0 };

    cfg.output_type = JPEG_PIXEL_FORMAT_RGB888;
    cfg.block_enable = true;

    part->io = (jpeg_dec_io_t) {
        .inbuf = (uint8_t *)part->data,
        .inbuf_len = (int)part->bytes,
        .outbuf = part->rgb,
    };

    int strip_bytes = 0;

    return jpeg_dec_open(&cfg, &part->decoder) == JPEG_ERR_OK &&
           jpeg_dec_parse_header(part->decoder, &part->io, &info) == JPEG_ERR_OK &&
           info.width == part->width && info.height == PANEL_HEIGHT &&
           jpeg_dec_get_outbuf_len(part->decoder, &strip_bytes) == JPEG_ERR_OK &&
           strip_bytes == part->width * PANEL_STRIP_LINES * 3;
}


static bool part_unpack(part_t *part, int strip)
{
    if (jpeg_dec_process(part->decoder, &part->io) != JPEG_ERR_OK) {
        return false;
    }

    reduce_colours(part, panel_strip(s_first_memory + strip));

    return true;
}


static void right_task(void *arg)
{
    (void)arg;

    while (1) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);

        bool ok = part_open(&s_right);

        for (int strip = 0; strip < PANEL_STRIPS; strip++) {

            xSemaphoreTake(s_right_may, portMAX_DELAY);

            ok = ok && !s_give_up && part_unpack(&s_right, strip);

            if (!ok) {
                s_give_up = true;
            }

            // With the last strip, the other task may go on to the next
            // picture.
            if (strip == PANEL_STRIPS - 1) {
                part_close(&s_right);
            }

            xSemaphoreGive(s_right_done);
        }
    }
}


// ============================================================
// PICTURES
// ============================================================

typedef struct {
    uint32_t unpack_us;         // time it took to unpack the left part
    int32_t spare_us;           // see panel_begin()
} show_info_t;


// Wait for the oldest strip on its way. After the last one of a picture, the
// panel is free for the next.
static void strip_arrived(void)
{
    panel_wait_strip();

    if (--s_on_wire == 0) {
        panel_end();
    }
}


static void finish_picture(void)
{
    while (s_on_wire > 0) {
        strip_arrived();
    }
}


// Unpack a picture and send it to the panel.
//
// This task unpacks the left part and sends the strips, the other task
// unpacks the right part. There is memory for three strips, so both can be
// ahead of the panel a little. When a part turns out to be damaged, the rest
// of the picture is left out and the panel keeps showing what it has there.
//
// Returns while the last strips are still being sent: see finish_picture().
static bool show(const uint8_t *data, size_t left_bytes, size_t right_bytes, uint8_t options,
                 show_info_t *info)
{
    s_left.data = data;
    s_left.bytes = left_bytes;
    s_right.data = data + left_bytes;
    s_right.bytes = right_bytes;
    s_give_up = false;

    int may = 0;                // strips the right part was allowed to unpack
    int sent = 0;

    xTaskNotifyGive(s_right_task);

    bool ok = part_open(&s_left);

    for (int strip = 0; strip < PANEL_STRIPS; strip++) {

        // Wait until the memory for this strip is free. Until this picture
        // begins, the strips on the wire are those of the one before.
        while (ok && strip - sent + s_on_wire >= PANEL_STRIP_BUFFERS) {
            strip_arrived();
        }

        while (may < PANEL_STRIPS &&
               (may <= strip || may - sent + s_on_wire < PANEL_STRIP_BUFFERS)) {
            xSemaphoreGive(s_right_may);
            may++;
        }

        const int64_t start = esp_timer_get_time();

        ok = ok && part_unpack(&s_left, strip);

        info->unpack_us += (uint32_t)(esp_timer_get_time() - start);

        if (!ok) {
            s_give_up = true;
        }

        xSemaphoreTake(s_right_done, portMAX_DELAY);

        ok = ok && !s_give_up;

        // Start when all the memory is filled, so that nothing can hold up
        // the panel once the picture is on its way.
        if (!ok || strip < PANEL_STRIP_BUFFERS - 1) {
            continue;
        }

        if (strip == PANEL_STRIP_BUFFERS - 1) {
            info->spare_us = panel_begin(options);
        }

        while (sent <= strip) {
            panel_send_strip(s_first_memory + sent);
            s_on_wire++;
            sent++;
        }
    }

    if (sent == 0) {
        finish_picture();
    }

    s_first_memory = (s_first_memory + sent) % PANEL_STRIP_BUFFERS;

    part_close(&s_left);

    return ok;
}


static void show_picture(picture_t *picture)
{
    const int64_t start = esp_timer_get_time();
    const int32_t waited = (int32_t)(start - picture->received_us);

    show_info_t info = { 0 };

    const bool ok = show(picture->data, picture->left_bytes, picture->right_bytes,
                         s_options & ~PANEL_TURNED, &info);

    const uint16_t sequence = picture->sequence;

    xQueueSend(s_empty, &picture, portMAX_DELAY);

    if (!ok) {
        ESP_LOGW(TAG, "Picture %u is damaged", (unsigned)sequence);
    }

    pc_link_send_event("D %u %u %u %d %d %u", (unsigned)sequence, (unsigned)info.unpack_us,
                       (unsigned)(esp_timer_get_time() - start), ok ? 1 : 0,
                       (int)(waited + info.spare_us), (unsigned)panel_period_us());
}


static void show_standby(void)
{
    const size_t left_bytes = (size_t)(standby_start[0] | (standby_start[1] << 8));
    const uint8_t *left = standby_start + 2;
    const size_t right_bytes = (size_t)(standby_end - left) - left_bytes;

    show_info_t info = { 0 };

    show(left, left_bytes, right_bytes, s_options ^ (LCD_DEFAULT_TURNED ? PANEL_TURNED : 0), &info);
}


// ============================================================
// TASK
// ============================================================

static void display_task(void *arg)
{
    (void)arg;

    bool standby = false;
    uint8_t standby_options = 0;

    while (1) {

        picture_t *picture = NULL;

        // Go straight on to the next picture if it is there already.
        if (xQueueReceive(s_ready, &picture, 0) != pdTRUE) {
            finish_picture();
            xQueueReceive(s_ready, &picture, pdMS_TO_TICKS(100));
        }

        if (picture != NULL) {
            show_picture(picture);

            standby = false;
            backlight_apply(s_backlight);
        }
        else if (pc_link_is_active()) {
            // The app is there but has nothing new to show.
            if (!standby) {
                backlight_apply(s_backlight);
            }
        }
        else if (!standby || standby_options != s_options) {
            standby_options = s_options;
            standby = true;

            show_standby();
            backlight_apply(LCD_STANDBY_BACKLIGHT);
        }
    }
}


// ============================================================
// API
// ============================================================

// Take less memory for the pictures when there is not enough: the PC is told
// how much there is, and makes them fit.
static esp_err_t pictures_init(void)
{
    const uint32_t caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;

    for (size_t size = JPEG_MAX_BYTES; size >= SMALLEST_PICTURE; size -= 2 * 1024) {

        int count = 0;

        while (count < JPEG_BUFFERS) {

            s_pictures[count].data = heap_caps_malloc(size, caps);

            if (s_pictures[count].data == NULL) {
                break;
            }

            count++;
        }

        const bool enough_left = heap_caps_get_free_size(caps) >= MEMORY_TO_LEAVE;

        if (count == JPEG_BUFFERS && (enough_left || size == SMALLEST_PICTURE)) {
            s_picture_bytes = size;
            return ESP_OK;
        }

        while (count > 0) {
            heap_caps_free(s_pictures[--count].data);
        }
    }

    return ESP_ERR_NO_MEM;
}


static esp_err_t parts_init(void)
{
    part_t *parts[] = { &s_left, &s_right };

    // The JPEG unpacker needs memory aligned to 16 bytes.
    for (int i = 0; i < 2; i++) {
        parts[i]->rgb = heap_caps_aligned_calloc(16, 1,
                                                 (size_t)parts[i]->width * PANEL_STRIP_LINES * 3,
                                                 MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
        ESP_RETURN_ON_FALSE(parts[i]->rgb != NULL, ESP_ERR_NO_MEM, TAG, "strip");
    }

    s_right_may = xSemaphoreCreateCounting(PANEL_STRIPS, 0);
    s_right_done = xSemaphoreCreateCounting(PANEL_STRIPS, 0);

    ESP_RETURN_ON_FALSE(s_right_may != NULL && s_right_done != NULL, ESP_ERR_NO_MEM, TAG,
                        "semaphores");

    return ESP_OK;
}


esp_err_t display_init(void)
{
    // Needs the pins for itself, so it comes first.
    screen_check_run();

    // Do not push current into a short. A pin that is left alone means full
    // brightness, as soon as the short is gone.
    if (!screen_check_backlight_shorted()) {
        ESP_RETURN_ON_ERROR(backlight_init(), TAG, "backlight");
    }

    ESP_RETURN_ON_ERROR(panel_init(), TAG, "panel");
    ESP_RETURN_ON_ERROR(colours_init(), TAG, "colours");
    ESP_RETURN_ON_ERROR(parts_init(), TAG, "parts");

    s_empty = xQueueCreate(JPEG_BUFFERS, sizeof(picture_t *));
    s_ready = xQueueCreate(JPEG_BUFFERS, sizeof(picture_t *));

    ESP_RETURN_ON_FALSE(s_empty != NULL && s_ready != NULL, ESP_ERR_NO_MEM, TAG, "queues");

    // The audio processing runs on core 1 at a much higher priority, and
    // leaves enough time there for half of the unpacking.
    if (xTaskCreatePinnedToCore(right_task, "display_right", DISPLAY_TASK_STACK, NULL,
                                RIGHT_TASK_PRIORITY, &s_right_task, 1) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }

    ESP_RETURN_ON_ERROR(pictures_init(), TAG, "picture buffers");

    if (xTaskCreatePinnedToCore(display_task, "display", DISPLAY_TASK_STACK, NULL,
                                DISPLAY_TASK_PRIORITY, NULL, 0) != pdPASS) {
        s_picture_bytes = 0;
        return ESP_ERR_NO_MEM;
    }

    for (int i = 0; i < JPEG_BUFFERS; i++) {
        picture_t *picture = &s_pictures[i];
        xQueueSend(s_empty, &picture, 0);
    }

    ESP_LOGI(TAG, "Screen ready: pictures up to %u bytes, %u bytes of memory left",
             (unsigned)s_picture_bytes,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));

    return ESP_OK;
}


size_t display_max_picture_bytes(void)
{
    return s_picture_bytes;
}


picture_t *display_get_empty_picture(void)
{
    picture_t *picture = NULL;

    if (s_picture_bytes == 0) {
        return NULL;
    }

    xQueueReceive(s_empty, &picture, pdMS_TO_TICKS(500));

    return picture;
}


void display_show_picture(picture_t *picture)
{
    picture->received_us = esp_timer_get_time();

    xQueueSend(s_ready, &picture, portMAX_DELAY);
}


void display_return_picture(picture_t *picture)
{
    xQueueSend(s_empty, &picture, portMAX_DELAY);
}


void display_set_backlight(uint8_t level)
{
    s_backlight = level;
}


void display_set_options(bool turned, bool inverted, bool swapped, bool fast)
{
    s_options = (uint8_t)((turned ? PANEL_TURNED : 0) |
                          (inverted ? PANEL_INVERTED : 0) |
                          (swapped ? PANEL_SWAPPED : 0) |
                          (fast ? PANEL_FAST : 0));
}
