// The RGB light on the front panel: see status_light.h.

#include "status_light.h"

#include <math.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "driver/rmt_encoder.h"
#include "driver/rmt_tx.h"

#include "esp_check.h"
#include "esp_log.h"

#include "pc_link.h"
#include "ui_config.h"


static const char *TAG = "LIGHT";

// 0.1 us per tick.
#define RMT_RESOLUTION_HZ       (10 * 1000 * 1000)

#define UPDATE_PERIOD_MS        20

#define LIGHT_TASK_STACK        3072
#define LIGHT_TASK_PRIORITY     2


static rmt_channel_handle_t s_channel = NULL;
static rmt_encoder_handle_t s_encoder = NULL;

// 0x00RRGGBB. One aligned word, so tasks can share it without a lock.
static volatile uint32_t s_pc_colour = 0;

static volatile bool s_fault = false;


// ============================================================
// SENDING
// ============================================================

static void light_send(uint8_t r, uint8_t g, uint8_t b)
{
    // Must stay valid until the transfer is done.
    static uint8_t pixel[3];

    static const rmt_transmit_config_t tx_cfg = {
        .loop_count = 0,
    };

    if (rmt_tx_wait_all_done(s_channel, 100) != ESP_OK) {
        return;
    }

    // The LED takes green first.
    pixel[0] = g;
    pixel[1] = r;
    pixel[2] = b;

    rmt_transmit(s_channel, s_encoder, pixel, sizeof(pixel), &tx_cfg);
}


// ============================================================
// TASK
// ============================================================

static void light_task(void *arg)
{
    (void)arg;

    uint32_t shown = UINT32_MAX;
    uint32_t refresh = 0;
    float phase = 0.0f;

    while (1) {

        uint32_t colour;

        if (pc_link_is_active()) {
            colour = s_pc_colour;
            phase = 0.0f;
        }
        else {
            // One breath every four seconds, starting from dark.
            phase += (float)UPDATE_PERIOD_MS / 4000.0f;

            if (phase >= 1.0f) {
                phase -= 1.0f;
            }

            const float breath = 0.5f - 0.5f * cosf(phase * 2.0f * (float)M_PI);
            const uint32_t level = (uint32_t)(2.0f + 22.0f * breath * breath);

            colour = s_fault ? (level * 2) << 16
                             : (level << 16) | (level << 8) | level;
        }

        // The colour is repeated twice a second even when it did not change,
        // so a glitch on the wire corrects itself.
        if (colour != shown || ++refresh >= 500 / UPDATE_PERIOD_MS) {
            light_send((uint8_t)(colour >> 16), (uint8_t)(colour >> 8), (uint8_t)colour);
            shown = colour;
            refresh = 0;
        }

        vTaskDelay(pdMS_TO_TICKS(UPDATE_PERIOD_MS));
    }
}


// ============================================================
// API
// ============================================================

esp_err_t status_light_init(void)
{
    const rmt_tx_channel_config_t channel_cfg = {
        .gpio_num = LIGHT_GPIO,
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .resolution_hz = RMT_RESOLUTION_HZ,
        .mem_block_symbols = 48,
        .trans_queue_depth = 1,
    };

    ESP_RETURN_ON_ERROR(rmt_new_tx_channel(&channel_cfg, &s_channel), TAG, "RMT channel");

    // From the SK6805MICRO-J datasheet: a 0 is high for 0.25 to 0.40 us, a 1
    // is high for 0.63 to 1.00 us, and one bit takes at least 1.2 us.
    const rmt_bytes_encoder_config_t encoder_cfg = {
        .bit0 = { .level0 = 1, .duration0 = 3, .level1 = 0, .duration1 = 9 },
        .bit1 = { .level0 = 1, .duration0 = 7, .level1 = 0, .duration1 = 6 },
        .flags = { .msb_first = 1 },
    };

    ESP_RETURN_ON_ERROR(rmt_new_bytes_encoder(&encoder_cfg, &s_encoder), TAG, "RMT encoder");

    ESP_RETURN_ON_ERROR(rmt_enable(s_channel), TAG, "RMT enable");

    if (xTaskCreatePinnedToCore(light_task, "status_light", LIGHT_TASK_STACK, NULL,
                                LIGHT_TASK_PRIORITY, NULL, 0) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }

    return ESP_OK;
}


void status_light_set_rgb(uint8_t r, uint8_t g, uint8_t b)
{
    s_pc_colour = ((uint32_t)r << 16) | ((uint32_t)g << 8) | (uint32_t)b;
}


void status_light_set_fault(bool fault)
{
    s_fault = fault;
}
