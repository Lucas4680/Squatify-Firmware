// The screen: see display.h.

#include "display.h"

#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

#include "driver/gpio.h"
#include "driver/ledc.h"
#include "driver/spi_master.h"

#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_lcd_io_spi.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_st7789.h"
#include "esp_log.h"
#include "esp_timer.h"

#include "esp_jpeg_common.h"
#include "esp_jpeg_dec.h"

#include "pc_link.h"
#include "screen_check.h"
#include "ui_config.h"


static const char *TAG = "DISPLAY";

// The JPEG unpacker delivers 16 lines at a time for the 4:2:0 pictures the
// PC sends, and 8 lines for other kinds.
#define STRIP_LINES             16
#define STRIP_BYTES             (LCD_WIDTH * STRIP_LINES * 2)

#define DISPLAY_TASK_STACK      6144

// Below everything that handles audio and USB: a late picture is harmless.
#define DISPLAY_TASK_PRIORITY   3

#define BACKLIGHT_BITS          LEDC_TIMER_10_BIT
#define BACKLIGHT_MAX_DUTY      1023

// Shown while the PC app is not running. See main/CMakeLists.txt.
extern const uint8_t standby_start[] asm("_binary_standby_jpg_start");
extern const uint8_t standby_end[] asm("_binary_standby_jpg_end");


static esp_lcd_panel_io_handle_t s_io = NULL;
static esp_lcd_panel_handle_t s_panel = NULL;

static uint8_t *s_strips[2] = { NULL, NULL };

static picture_t s_pictures[JPEG_BUFFERS];
static size_t s_jpeg_bytes = 0;

static QueueHandle_t s_empty = NULL;
static QueueHandle_t s_ready = NULL;

static volatile uint8_t s_backlight = LCD_DEFAULT_BACKLIGHT;
static bool s_backlight_ready = false;

// Bit 0 flip, bit 1 invert, bit 2 swap red and blue. Applied by the display
// task, the only one that talks to the panel.
static volatile uint8_t s_orientation = LCD_DEFAULT_FLIP |
                                        (LCD_DEFAULT_INVERT << 1) |
                                        (LCD_DEFAULT_BGR << 2);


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
// PANEL
// ============================================================

static esp_err_t panel_init(void)
{
    const spi_bus_config_t bus_cfg = {
        .mosi_io_num = LCD_SDA_GPIO,
        .miso_io_num = -1,
        .sclk_io_num = LCD_SCL_GPIO,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = STRIP_BYTES,
    };

    ESP_RETURN_ON_ERROR(spi_bus_initialize(SPI2_HOST, &bus_cfg, SPI_DMA_CH_AUTO), TAG, "SPI bus");

    const esp_lcd_panel_io_spi_config_t io_cfg = {
        .cs_gpio_num = LCD_CS_GPIO,
        .dc_gpio_num = LCD_DC_GPIO,
        .spi_mode = 0,
        .pclk_hz = LCD_SPI_HZ,
        .trans_queue_depth = 4,
        .lcd_cmd_bits = 8,
        .lcd_param_bits = 8,
    };

    ESP_RETURN_ON_ERROR(esp_lcd_new_panel_io_spi(SPI2_HOST, &io_cfg, &s_io), TAG, "SPI device");

    return ESP_OK;
}


// Create the panel with the current orientation. Also used to change it: the
// red/blue order is fixed when the panel object is created.
static esp_err_t panel_configure(uint8_t orientation)
{
    const bool flip = (orientation & 1) != 0;
    const bool invert = (orientation & 2) != 0;
    const bool swap_red_blue = (orientation & 4) != 0;

    if (s_panel != NULL) {
        esp_lcd_panel_del(s_panel);
        s_panel = NULL;
    }

    const esp_lcd_panel_dev_config_t panel_cfg = {
        .reset_gpio_num = LCD_RES_GPIO,
        .rgb_ele_order = swap_red_blue ? LCD_RGB_ELEMENT_ORDER_BGR : LCD_RGB_ELEMENT_ORDER_RGB,
        .data_endian = LCD_RGB_DATA_ENDIAN_BIG,
        .bits_per_pixel = 16,
    };

    ESP_RETURN_ON_ERROR(esp_lcd_new_panel_st7789(s_io, &panel_cfg, &s_panel), TAG, "panel");

    ESP_RETURN_ON_ERROR(esp_lcd_panel_reset(s_panel), TAG, "panel reset");

    // The controller needs up to 120 ms after a reset before it can be woken
    // up; the driver itself only waits 10 ms.
    vTaskDelay(pdMS_TO_TICKS(120));

    ESP_RETURN_ON_ERROR(esp_lcd_panel_init(s_panel), TAG, "panel init");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_invert_color(s_panel, invert), TAG, "panel invert");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_swap_xy(s_panel, true), TAG, "panel landscape");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_mirror(s_panel, !flip, flip), TAG, "panel direction");
    ESP_RETURN_ON_ERROR(esp_lcd_panel_disp_on_off(s_panel, true), TAG, "panel on");

    return ESP_OK;
}


// ============================================================
// PICTURES
// ============================================================

// Unpack a JPEG and draw it. The two strip buffers take turns:
// esp_lcd_panel_draw_bitmap() first waits until the previous strip has been
// sent, so the buffer that is unpacked into next is always free.
static jpeg_error_t draw_jpeg(jpeg_dec_handle_t decoder, const uint8_t *data, size_t length,
                              uint32_t *decode_us)
{
    jpeg_dec_io_t io = {
        .inbuf = (uint8_t *)data,
        .inbuf_len = (int)length,
    };

    jpeg_dec_header_info_t info = { 0 };

    jpeg_error_t err = jpeg_dec_parse_header(decoder, &io, &info);

    if (err != JPEG_ERR_OK) {
        return err;
    }

    if (info.width != LCD_WIDTH || info.height != LCD_HEIGHT) {
        return JPEG_ERR_UNSUPPORT_FMT;
    }

    int strip_bytes = 0;
    int strip_count = 0;

    if (jpeg_dec_get_outbuf_len(decoder, &strip_bytes) != JPEG_ERR_OK ||
        jpeg_dec_get_process_count(decoder, &strip_count) != JPEG_ERR_OK ||
        strip_bytes <= 0 || strip_bytes > STRIP_BYTES) {
        return JPEG_ERR_UNSUPPORT_FMT;
    }

    int y = 0;

    for (int i = 0; i < strip_count && y < LCD_HEIGHT; i++) {

        io.outbuf = s_strips[i & 1];

        const int64_t start = esp_timer_get_time();

        err = jpeg_dec_process(decoder, &io);

        *decode_us += (uint32_t)(esp_timer_get_time() - start);

        if (err != JPEG_ERR_OK) {
            return err;
        }

        int lines = io.out_size / (LCD_WIDTH * 2);

        if (lines <= 0) {
            return JPEG_ERR_BAD_DATA;
        }

        if (lines > LCD_HEIGHT - y) {
            lines = LCD_HEIGHT - y;
        }

        if (esp_lcd_panel_draw_bitmap(s_panel, 0, y, LCD_WIDTH, y + lines, io.outbuf) != ESP_OK) {
            return JPEG_ERR_FAIL;
        }

        y += lines;
    }

    return JPEG_ERR_OK;
}


static jpeg_error_t decoder_open(jpeg_dec_handle_t *decoder)
{
    jpeg_dec_config_t cfg = DEFAULT_JPEG_DEC_CONFIG();

    // The panel wants the high byte first.
    cfg.output_type = JPEG_PIXEL_FORMAT_RGB565_BE;
    cfg.block_enable = true;

    return jpeg_dec_open(&cfg, decoder);
}


// One picture from start to finish. A new decoder is used for each: it only
// takes a moment, and a damaged picture cannot affect the next one.
static bool show_jpeg(const uint8_t *data, size_t length, uint32_t *decode_us)
{
    jpeg_dec_handle_t decoder = NULL;

    jpeg_error_t err = decoder_open(&decoder);

    if (err == JPEG_ERR_OK) {
        err = draw_jpeg(decoder, data, length, decode_us);
        jpeg_dec_close(decoder);
    }

    if (err != JPEG_ERR_OK) {
        ESP_LOGW(TAG, "Picture not shown (JPEG error %d, %u bytes)", (int)err, (unsigned)length);
    }

    return err == JPEG_ERR_OK;
}


// ============================================================
// TASK
// ============================================================

static void display_task(void *arg)
{
    (void)arg;

    uint8_t orientation = s_orientation;
    bool standby = false;

    while (1) {

        picture_t *picture = NULL;

        xQueueReceive(s_ready, &picture, pdMS_TO_TICKS(100));

        if (orientation != s_orientation) {
            orientation = s_orientation;

            if (panel_configure(orientation) != ESP_OK) {
                ESP_LOGE(TAG, "Could not change the screen setup");
            }

            standby = false;
        }

        if (picture != NULL) {
            const int64_t start = esp_timer_get_time();
            uint32_t decode_us = 0;

            const bool ok = show_jpeg(picture->data, picture->length, &decode_us);
            const uint16_t sequence = picture->sequence;

            xQueueSend(s_empty, &picture, portMAX_DELAY);

            pc_link_send_event("D %u %u %u %d", (unsigned)sequence, (unsigned)decode_us,
                               (unsigned)(esp_timer_get_time() - start), ok ? 1 : 0);

            standby = false;
            backlight_apply(s_backlight);
        }
        else if (pc_link_is_active()) {
            // The app is there but has nothing new to show.
            if (!standby) {
                backlight_apply(s_backlight);
            }
        }
        else if (!standby) {
            uint32_t decode_us = 0;

            show_jpeg(standby_start, (size_t)(standby_end - standby_start), &decode_us);
            backlight_apply(LCD_STANDBY_BACKLIGHT);

            standby = true;
        }
    }
}


// ============================================================
// API
// ============================================================

esp_err_t display_init(void)
{
    // Needs the pins for itself, so it comes first.
    screen_check_run();

    // Do not push current into a short. A pin that is left alone means full
    // brightness, as soon as the short is gone.
    if (!screen_check_backlight_shorted()) {
        ESP_RETURN_ON_ERROR(backlight_init(), TAG, "backlight");
    }

    ESP_RETURN_ON_ERROR(panel_init(), TAG, "bus");
    ESP_RETURN_ON_ERROR(panel_configure(s_orientation), TAG, "setup");

    // The JPEG unpacker needs 16-byte alignment, and DMA needs internal RAM.
    for (int i = 0; i < 2; i++) {
        s_strips[i] = heap_caps_aligned_calloc(16, 1, STRIP_BYTES,
                                               MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
        ESP_RETURN_ON_FALSE(s_strips[i] != NULL, ESP_ERR_NO_MEM, TAG, "strip buffer");
    }

    s_empty = xQueueCreate(JPEG_BUFFERS, sizeof(picture_t *));
    s_ready = xQueueCreate(JPEG_BUFFERS, sizeof(picture_t *));

    ESP_RETURN_ON_FALSE(s_empty != NULL && s_ready != NULL, ESP_ERR_NO_MEM, TAG, "queues");

    // Take less when memory is short: the PC is told how much there is and
    // makes its pictures fit.
    for (size_t size = JPEG_MAX_BYTES; size >= 12 * 1024; size -= 4 * 1024) {

        int count = 0;

        while (count < JPEG_BUFFERS) {
            s_pictures[count].data = heap_caps_malloc(size, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);

            if (s_pictures[count].data == NULL) {
                break;
            }

            count++;
        }

        if (count == JPEG_BUFFERS) {
            s_jpeg_bytes = size;
            break;
        }

        while (count > 0) {
            heap_caps_free(s_pictures[--count].data);
        }
    }

    ESP_RETURN_ON_FALSE(s_jpeg_bytes > 0, ESP_ERR_NO_MEM, TAG, "picture buffers");

    if (xTaskCreatePinnedToCore(display_task, "display", DISPLAY_TASK_STACK, NULL,
                                DISPLAY_TASK_PRIORITY, NULL, 0) != pdPASS) {
        s_jpeg_bytes = 0;
        return ESP_ERR_NO_MEM;
    }

    for (int i = 0; i < JPEG_BUFFERS; i++) {
        picture_t *picture = &s_pictures[i];
        xQueueSend(s_empty, &picture, 0);
    }

    ESP_LOGI(TAG, "Screen ready: %dx%d at %d MHz, pictures up to %u bytes, %u bytes of RAM left",
             LCD_WIDTH, LCD_HEIGHT, LCD_SPI_HZ / 1000000, (unsigned)s_jpeg_bytes,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));

    return ESP_OK;
}


size_t display_max_jpeg_bytes(void)
{
    return s_jpeg_bytes;
}


picture_t *display_get_empty_picture(void)
{
    picture_t *picture = NULL;

    if (s_jpeg_bytes == 0) {
        return NULL;
    }

    xQueueReceive(s_empty, &picture, pdMS_TO_TICKS(500));

    return picture;
}


void display_show_picture(picture_t *picture)
{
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


void display_set_orientation(bool flip, bool invert, bool swap_red_blue)
{
    s_orientation = (uint8_t)((flip ? 1 : 0) | (invert ? 2 : 0) | (swap_red_blue ? 4 : 0));
}
