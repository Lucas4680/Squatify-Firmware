// The conversation with the PC app: see pc_link.h.

#include "pc_link.h"

#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "sdkconfig.h"

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"

#include "controls.h"
#include "display.h"
#include "panel.h"
#include "screen_check.h"
#include "status_light.h"
#include "ui_config.h"

#if CONFIG_USB_DEVICE_UAC_AS_PART
#include "usb_serial_log.h"
#endif


static const char *TAG = "PC_LINK";

#define LINK_TASK_STACK         3072
#define LINK_TASK_PRIORITY      4

#define HEADER_SIZE             12

// A message that stops arriving halfway is given up after this long.
#define MESSAGE_STALL_MS        400

enum {
    MSG_PICTURE = 1,
    MSG_BACKLIGHT = 2,
    MSG_LIGHT = 3,
    MSG_KEEP_ALIVE = 4,
    MSG_SCREEN_SETUP = 5,
    MSG_HELLO = 6,
    MSG_JPEG_HEADERS = 7,
};

// Pictures and JPEG headers both start with a number and a length.
#define PREFIX_SIZE             4

#define MAX_JPEG_HEADER         700

// Nothing the PC sends is longer than the largest picture. A header that
// promises more is damaged or made up, and is not believed.
#define LONGEST_MESSAGE         (PREFIX_SIZE + JPEG_MAX_BYTES)

// Time of the last good message, in milliseconds since start. 0 = none yet.
static volatile uint32_t s_last_message_ms = 0;


static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000);
}


// ============================================================
// TO THE PC
// ============================================================

void pc_link_send_event(const char *fmt, ...)
{
#if CONFIG_USB_DEVICE_UAC_AS_PART
    char line[96];

    line[0] = 0x1E;

    va_list args;

    va_start(args, fmt);
    int len = vsnprintf(line + 1, sizeof(line) - 2, fmt, args);
    va_end(args);

    if (len < 0) {
        return;
    }

    if (len > (int)sizeof(line) - 3) {
        len = (int)sizeof(line) - 3;
    }

    line[1 + len] = '\n';

    usb_serial_send(line, (size_t)len + 2);
#else
    (void)fmt;
#endif
}


bool pc_link_is_active(void)
{
    const uint32_t last = s_last_message_ms;

    return last != 0 && (now_ms() - last) < PC_LINK_TIMEOUT_MS;
}


// ============================================================
// FROM THE PC
// ============================================================

#if CONFIG_USB_DEVICE_UAC_AS_PART

typedef struct {
    uint8_t type;
    uint16_t sequence;
    uint32_t length;
} header_t;

static TaskHandle_t s_task = NULL;


// Called by the USB task when bytes have arrived.
static void on_bytes_waiting(void)
{
    xTaskNotifyGive(s_task);
}


// Wait for bytes and read up to max of them. Returns 0 after the timeout.
static size_t read_some(uint8_t *dst, size_t max, uint32_t timeout_ms)
{
    size_t n = usb_serial_read(dst, max);

    if (n > 0) {
        return n;
    }

    ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(timeout_ms));

    return usb_serial_read(dst, max);
}


// Read exactly len bytes, or throw them away when dst is NULL.
static bool read_exactly(uint8_t *dst, size_t len)
{
    uint8_t scrap[64];
    uint32_t last_progress = now_ms();

    while (len > 0) {

        uint8_t *target = dst != NULL ? dst : scrap;
        const size_t want = dst != NULL || len < sizeof(scrap) ? len : sizeof(scrap);

        const size_t n = read_some(target, want, 50);

        if (n == 0) {
            if (now_ms() - last_progress > MESSAGE_STALL_MS) {
                return false;
            }
            continue;
        }

        last_progress = now_ms();
        len -= n;

        if (dst != NULL) {
            dst += n;
        }
    }

    return true;
}


static uint32_t message_length(const uint8_t *h)
{
    return (uint32_t)h[6] | ((uint32_t)h[7] << 8) |
           ((uint32_t)h[8] << 16) | ((uint32_t)h[9] << 24);
}


static bool header_is_valid(const uint8_t *h)
{
    uint16_t sum = 0;

    for (int i = 0; i < HEADER_SIZE - 2; i++) {
        sum = (uint16_t)(sum + h[i]);
    }

    return h[0] == 'S' && h[1] == 'Q' &&
           (uint16_t)(h[10] | (h[11] << 8)) == (uint16_t)(sum ^ 0x5AA5) &&
           message_length(h) <= LONGEST_MESSAGE;
}


// Find the next message header, skipping anything that is not one.
static void read_header(header_t *header)
{
    uint8_t h[HEADER_SIZE];
    size_t have = 0;

    while (1) {

        have += read_some(h + have, HEADER_SIZE - have, 1000);

        // Drop bytes until what is left could be the start of a header.
        while (have > 0 &&
               (h[0] != 'S' ||
                (have > 1 && h[1] != 'Q') ||
                (have == HEADER_SIZE && !header_is_valid(h)))) {
            have--;
            memmove(h, h + 1, have);
        }

        if (have == HEADER_SIZE) {
            header->type = h[2];
            header->sequence = (uint16_t)(h[4] | (h[5] << 8));
            header->length = message_length(h);
            return;
        }
    }
}


// The JPEG headers that the pictures belong to.
static uint8_t s_jpeg_headers[2 * MAX_JPEG_HEADER];
static size_t s_left_header = 0;
static size_t s_right_header = 0;
static int s_headers_number = -1;


// The number and the length that a picture and the JPEG headers start with.
// Returns false when the message makes no sense.
static bool read_prefix(const header_t *header, int *number, size_t *left, size_t *right)
{
    uint8_t prefix[PREFIX_SIZE];

    if (header->length < PREFIX_SIZE || !read_exactly(prefix, PREFIX_SIZE)) {
        return false;
    }

    const size_t rest = header->length - PREFIX_SIZE;

    *number = prefix[0];
    *left = (size_t)(prefix[2] | (prefix[3] << 8));
    *right = rest - *left;

    if (*left > rest) {
        read_exactly(NULL, rest);
        return false;
    }

    return true;
}


static void handle_jpeg_headers(const header_t *header)
{
    int number = 0;
    size_t left = 0;
    size_t right = 0;

    s_headers_number = -1;

    if (!read_prefix(header, &number, &left, &right)) {
        return;
    }

    if (left + right > sizeof(s_jpeg_headers)) {
        read_exactly(NULL, left + right);
        return;
    }

    if (read_exactly(s_jpeg_headers, left + right)) {
        s_left_header = left;
        s_right_header = right;
        s_headers_number = number;
    }
}


static void handle_picture(const header_t *header)
{
    int number = 0;
    size_t left = 0;
    size_t right = 0;

    if (!read_prefix(header, &number, &left, &right)) {
        return;
    }

    // Compared in two steps, so that no sum can run over and look small.
    const size_t space = display_max_picture_bytes();
    const size_t headers = s_left_header + s_right_header;
    const bool fits = headers <= space && left + right <= space - headers;

    // Waits while the screen is still busy with earlier pictures. Nothing is
    // lost meanwhile: the USB hardware makes the PC wait.
    picture_t *picture = NULL;

    if (number == s_headers_number && fits) {
        picture = display_get_empty_picture();
    }

    if (picture == NULL) {
        read_exactly(NULL, left + right);

        // Not shown. The PC then sends the headers again.
        pc_link_send_event("D %u 0 0 0 0 %u", (unsigned)header->sequence,
                           (unsigned)panel_period_us());
        return;
    }

    // Put the two files together again.
    uint8_t *at = picture->data;

    memcpy(at, s_jpeg_headers, s_left_header);
    at += s_left_header;
    bool ok = read_exactly(at, left);
    at += left;

    memcpy(at, s_jpeg_headers + s_left_header, s_right_header);
    at += s_right_header;
    ok = ok && read_exactly(at, right);

    if (!ok) {
        display_return_picture(picture);
        return;
    }

    picture->left_bytes = s_left_header + left;
    picture->right_bytes = s_right_header + right;
    picture->sequence = header->sequence;

    pc_link_send_event("R %u", (unsigned)header->sequence);

    display_show_picture(picture);
}


static const char *start_reason(void)
{
    switch (esp_reset_reason()) {
    case ESP_RST_POWERON:
        return "power on";
    case ESP_RST_BROWNOUT:
    case ESP_RST_PWR_GLITCH:
        return "the supply voltage dropped";
    case ESP_RST_PANIC:
    case ESP_RST_CPU_LOCKUP:
        return "the program crashed";
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_WDT:
        return "the program hung";
    case ESP_RST_SW:
    case ESP_RST_EXT:
    case ESP_RST_USB:
    case ESP_RST_JTAG:
        return "reset or flashed";
    default:
        return "unknown reason";
    }
}


// What the app shows when it connects: helps to find faults without having
// to read the log.
static void send_notes(void)
{
    pc_link_send_event("N Speaker started %u s ago: %s", (unsigned)(now_ms() / 1000),
                       start_reason());

    for (int i = 0; i < screen_check_note_count(); i++) {
        pc_link_send_event("N %s", screen_check_note(i));
    }

    if (panel_note()[0] != '\0') {
        pc_link_send_event("N %s", panel_note());
    }

    for (int i = 0; controls_note(i) != NULL; i++) {
        pc_link_send_event("N %s", controls_note(i));
    }
}


static void handle_message(const header_t *header)
{
    if (header->type == MSG_PICTURE) {
        handle_picture(header);
        return;
    }

    if (header->type == MSG_JPEG_HEADERS) {
        handle_jpeg_headers(header);
        return;
    }

    uint8_t data[8] = { 0 };

    if (header->length > sizeof(data)) {
        // A newer app may know messages that this firmware does not.
        read_exactly(NULL, header->length);
        return;
    }

    if (!read_exactly(data, header->length)) {
        return;
    }

    switch (header->type) {

    case MSG_BACKLIGHT:
        display_set_backlight(data[0]);
        break;

    case MSG_LIGHT:
        status_light_set_rgb(data[0], data[1], data[2]);
        break;

    case MSG_SCREEN_SETUP:
        display_set_options((data[0] & 1) != 0, (data[0] & 2) != 0, (data[0] & 4) != 0,
                            (data[0] & 8) != 0);
        break;

    case MSG_HELLO:
        ESP_LOGI(TAG, "PC app connected");
        send_notes();
        pc_link_send_event("H %d %d %d %u %u %d", PC_LINK_PROTOCOL, PANEL_WIDTH, PANEL_HEIGHT,
                           (unsigned)display_max_picture_bytes(), (unsigned)panel_period_us(),
                           LCD_DEFAULT_TURNED);
        break;

    default:
        break;
    }
}


static void link_task(void *arg)
{
    (void)arg;

    while (1) {
        header_t header;

        read_header(&header);

        // Never 0, which stands for "no message yet".
        s_last_message_ms = now_ms() | 1;

        handle_message(&header);
    }
}

#endif // CONFIG_USB_DEVICE_UAC_AS_PART


esp_err_t pc_link_init(void)
{
#if CONFIG_USB_DEVICE_UAC_AS_PART
    if (xTaskCreatePinnedToCore(link_task, "pc_link", LINK_TASK_STACK, NULL,
                                LINK_TASK_PRIORITY, &s_task, 0) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }

    usb_serial_set_rx_callback(on_bytes_waiting);
#else
    ESP_LOGW(TAG, "No link to the PC app: CONFIG_USB_DEVICE_UAC_AS_PART is off");
#endif

    return ESP_OK;
}
