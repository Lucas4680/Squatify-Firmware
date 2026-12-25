#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdlib.h>
#include <math.h>

#include "sdkconfig.h"

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"

#include "driver/i2s_std.h"
#include "driver/gpio.h"

#include "esp_log.h"
#include "esp_attr.h"
#include "esp_err.h"
#include "esp_timer.h"
#include "soc/rtc.h"

#include "usb_device_uac.h"

#include "controls.h"
#include "display.h"
#include "max98390.h"
#include "pc_link.h"
#include "speaker_config.h"
#include "speaker_dsp.h"
#include "status_light.h"

// With CONFIG_USB_DEVICE_UAC_AS_PART enabled the device is a USB speaker
// plus a serial port that carries this log (see main/tusb). With it
// disabled the device is a plain USB speaker and the log is only on UART0.
#if CONFIG_USB_DEVICE_UAC_AS_PART
#include "usb_interfaces.h"
#include "usb_serial_log.h"
#endif


// ============================================================
// HARDWARE
// ============================================================

#define MAX98390_I2C_ADDR       0x38

#define I2C_SDA_GPIO            15
#define I2C_SCL_GPIO            35

#define MAX98390_RESET_GPIO     37

// GPIO wired to the MAX98390 IRQ pin (open drain, active low). The fault
// registers are only read over I2C while this line is low. Set to -1 to
// poll them every second instead.
#define MAX98390_IRQ_GPIO       36

#define I2S_DOUT_GPIO           16
#define I2S_BCLK_GPIO           17
#define I2S_WS_GPIO             18

#define I2S_PORT                I2S_NUM_0

// The screen, buttons, knob and light have their pins in ui_config.h.


// ============================================================
// AUDIO
// ============================================================

#define SAMPLE_RATE             48000

#define AUDIO_BITS              16
#define AUDIO_CHANNELS          2

#define AUDIO_FRAME_BYTES       4

_Static_assert((int)SPK_SAMPLE_RATE_HZ == SAMPLE_RATE,
               "speaker_config.h sample rate must match the I2S sample rate");

// The USB callback below reads the stream as 16-bit stereo frames.
_Static_assert(CONFIG_UAC_SPEAKER_CHANNEL_NUM == AUDIO_CHANNELS,
               "set 'UAC Speaker channel number' to 2 in the SDK configuration");

_Static_assert(CONFIG_UAC_SAMPLE_RATE == SAMPLE_RATE,
               "set 'UAC sample rate' to 48000 in the SDK configuration");

#ifdef CONFIG_UAC_BYTES_PER_SAMPLE
_Static_assert(CONFIG_UAC_BYTES_PER_SAMPLE * 8 == AUDIO_BITS,
               "set 'UAC bit resolution' to 16-bit in the SDK configuration");
#endif


// ============================================================
// VOLUME CONTROL
// ============================================================
//
// USB volume is treated as 0..100 and mapped linearly in dB:
//
//     0%   -> -60 dB
//     100% -> +5 dB
//
// The volume is applied BEFORE the speaker processing. At low volume the
// full bass EQ is heard; near the top of the range the limiters in
// speaker_dsp.c hold the bass and the peaks at what the speaker and the
// USB supply can take, so turning up further mostly adds density.

#define VOLUME_MIN_DB           -60.0f
#define VOLUME_MAX_DB           5.0f

#define VOLUME_MAX_GAIN         1.77827941f
#define VOLUME_MIN_GAIN         0.001f


// ============================================================
// VOLUME RAMP
// ============================================================
//
// Volume changes are never applied immediately.
//
// 30 ms gives a smooth transition while remaining responsive.

#define VOLUME_RAMP_MS          30.0f

#define VOLUME_RAMP_SAMPLES \
    ((uint32_t)((SAMPLE_RATE * VOLUME_RAMP_MS) / 1000.0f))


// ============================================================
// AUDIO QUEUE
// ============================================================

#define AUDIO_BLOCK_SIZE        1024
#define AUDIO_QUEUE_LENGTH      24


// ============================================================
// TASK CONFIGURATION
// ============================================================

#define AUDIO_I2S_TASK_STACK    6144
#define AUDIO_I2S_TASK_PRIORITY 24

#define MONITOR_TASK_STACK      4096
#define MONITOR_TASK_PRIORITY   5

// The task of the USB audio component that hands us each millisecond of
// sound. It has to run before the next millisecond arrives, so it goes ahead
// of the USB task (5), which is also busy with pictures for the screen.
#define USB_SPK_TASK_NAME       "usb_spk_task"
#define USB_SPK_TASK_PRIORITY   10


// ============================================================
// TAG
// ============================================================

static const char *TAG = "MAX98390_USB_AUDIO";


// ============================================================
// GLOBAL HANDLES
// ============================================================

static i2s_chan_handle_t i2s_tx = NULL;

static QueueHandle_t audio_queue = NULL;


// ============================================================
// FORWARD DECLARATIONS
// ============================================================

static void audio_i2s_task(void *arg);

static void audio_monitor_task(void *arg);


// ============================================================
// AUDIO BLOCK
// ============================================================

typedef struct {
    size_t len;
    uint8_t data[AUDIO_BLOCK_SIZE];
} audio_block_t;


// ============================================================
// AUDIO STATISTICS
// ============================================================

static volatile uint32_t audio_packets_received = 0;
static volatile uint32_t audio_bytes_received = 0;
static volatile uint32_t audio_packets_dropped = 0;
static volatile uint32_t audio_i2s_errors = 0;
static volatile uint32_t audio_short_writes = 0;

// Time spent processing audio, to show how much margin is left.
static volatile uint32_t audio_dsp_busy_us = 0;     // total since start
static volatile uint32_t audio_dsp_worst_us = 0;    // slowest block since last report
static volatile uint32_t audio_dsp_block_us = 0;    // how much audio one block holds

// Most blocks that were waiting in the queue at once since the last report.
static volatile uint32_t audio_queue_peak = 0;


// ============================================================
// VOLUME STATE
// ============================================================
//
// The USB callbacks only change the target gain. The audio task moves
// the current gain toward it one sample at a time, so the USB control path
// can never put a step into the waveform.

static volatile float volume_target_gain = 1.0f;
static volatile float volume_target_db = 0.0f;
static volatile uint32_t volume_percent = 100;
static volatile uint32_t volume_muted = 0;

// Only modified by the audio task.
static float volume_current_gain = 1.0f;


static void volume_init(void)
{
    volume_target_gain = 1.0f;
    volume_target_db = 0.0f;
    volume_percent = 100;
    volume_muted = 0;
    volume_current_gain = 1.0f;

    ESP_LOGI(TAG, "Volume control initialized");
    ESP_LOGI(TAG, "  Range       : %.1f dB to +%.1f dB", VOLUME_MIN_DB, VOLUME_MAX_DB);
    ESP_LOGI(TAG, "  Max gain    : %.6f", VOLUME_MAX_GAIN);
    ESP_LOGI(TAG, "  Ramp        : %.1f ms", VOLUME_RAMP_MS);
    ESP_LOGI(TAG, "  Ramp samples: %" PRIu32, (uint32_t)VOLUME_RAMP_SAMPLES);
}


// USB volume (0..100) -> dB -> linear gain.
static float volume_to_gain(uint32_t volume)
{
    if (volume > 100) {
        volume = 100;
    }

    if (volume == 0) {
        return VOLUME_MIN_GAIN;
    }

    const float normalized = (float)volume / 100.0f;

    const float db = VOLUME_MIN_DB + normalized * (VOLUME_MAX_DB - VOLUME_MIN_DB);

    float gain = powf(10.0f, db / 20.0f);

    if (!isfinite(gain)) {
        gain = VOLUME_MIN_GAIN;
    }

    if (gain < VOLUME_MIN_GAIN) {
        gain = VOLUME_MIN_GAIN;
    }

    if (gain > VOLUME_MAX_GAIN) {
        gain = VOLUME_MAX_GAIN;
    }

    return gain;
}


// Moves the current gain toward the target gain, one small step per sample.
static inline __attribute__((always_inline)) float volume_process_gain(void)
{
    const float target = volume_target_gain;

    float current = volume_current_gain;

    if (current == target) {
        return current;
    }

    const float difference = target - current;

    const float step = difference / (float)VOLUME_RAMP_SAMPLES;

    if (step == 0.0f) {
        // An extremely small step would be rounded away.
        current = target;
    }
    else {
        current += step;

        // Prevent overshoot.
        if ((difference > 0.0f) && (current > target)) {
            current = target;
        }

        if ((difference < 0.0f) && (current < target)) {
            current = target;
        }
    }

    volume_current_gain = current;

    return current;
}


// ============================================================
// FLOAT -> INT16
// ============================================================

static inline __attribute__((always_inline)) int16_t float_to_int16(float value)
{
    if (value > 0.999969f) {
        value = 0.999969f;
    }

    if (value < -1.0f) {
        value = -1.0f;
    }

    return (int16_t)(value * 32767.0f);
}


// ============================================================
// I2S INITIALIZATION
// ============================================================

static void i2s_init(void)
{
    i2s_chan_config_t chan_cfg =
        I2S_CHANNEL_DEFAULT_CONFIG(I2S_PORT, I2S_ROLE_MASTER);

    chan_cfg.dma_desc_num = 16;
    chan_cfg.dma_frame_num = 256;
    chan_cfg.auto_clear = false;

    ESP_ERROR_CHECK(i2s_new_channel(&chan_cfg, &i2s_tx, NULL));

    i2s_std_config_t std_cfg = {

        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(SAMPLE_RATE),

        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(
            I2S_DATA_BIT_WIDTH_16BIT,
            I2S_SLOT_MODE_STEREO),

        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = I2S_BCLK_GPIO,
            .ws = I2S_WS_GPIO,
            .dout = I2S_DOUT_GPIO,
            .din = I2S_GPIO_UNUSED,
            .invert_flags = {
                .mclk_inv = false,
                .bclk_inv = false,
                .ws_inv = false,
            },
        },
    };

    std_cfg.clk_cfg.mclk_multiple = I2S_MCLK_MULTIPLE_256;

    ESP_ERROR_CHECK(i2s_channel_init_std_mode(i2s_tx, &std_cfg));

    ESP_ERROR_CHECK(i2s_channel_enable(i2s_tx));

    ESP_LOGI(TAG, "I2S initialized: %d Hz / %d bit / stereo", SAMPLE_RATE, AUDIO_BITS);
}


// ============================================================
// AUDIO BUFFER INITIALIZATION
// ============================================================

static void audio_buffer_init(void)
{
    audio_queue = xQueueCreate(AUDIO_QUEUE_LENGTH, sizeof(audio_block_t));

    if (audio_queue == NULL) {
        ESP_LOGE(TAG, "FAILED TO CREATE AUDIO QUEUE");
        abort();
    }

    BaseType_t result = xTaskCreatePinnedToCore(
        audio_i2s_task,
        "audio_i2s",
        AUDIO_I2S_TASK_STACK,
        NULL,
        AUDIO_I2S_TASK_PRIORITY,
        NULL,
        1);

    if (result != pdPASS) {
        ESP_LOGE(TAG, "FAILED TO CREATE I2S TASK");
        abort();
    }

    result = xTaskCreatePinnedToCore(
        audio_monitor_task,
        "audio_monitor",
        MONITOR_TASK_STACK,
        NULL,
        MONITOR_TASK_PRIORITY,
        NULL,
        1);

    if (result != pdPASS) {
        ESP_LOGE(TAG, "FAILED TO CREATE MONITOR TASK");
        abort();
    }
}


// ============================================================
// AUDIO PROCESSING
// ============================================================
//
//     USB stereo
//         |
//     INT16 -> FLOAT
//         |
//     Stereo -> Mono
//         |
//     Smooth volume ramp
//         |
//     Speaker processing (speaker_dsp.c):
//         virtual bass, protection high-pass, EQ, bass/excursion limiter,
//         peak limiter, power budget
//         |
//     FLOAT -> INT16
//         |
//     Mono -> L/R
//
// Works on one block in place. Kept in internal RAM (IRAM_ATTR here, and
// main/linker.lf for speaker_dsp.c) so its speed does not depend on the
// flash cache, which the two processor cores share with everything else.

static void IRAM_ATTR audio_process_block(uint8_t *data, size_t len)
{
    for (size_t offset = 0; offset < len; offset += AUDIO_FRAME_BYTES) {

        int16_t left;
        int16_t right;

        memcpy(&left, &data[offset], sizeof(left));
        memcpy(&right, &data[offset + 2], sizeof(right));

        // Stereo -> mono.
        float mono_f = ((float)left + (float)right) * (0.5f / 32768.0f);

        // Volume first, so the protection only works when it is loud.
        mono_f *= volume_process_gain();

        // EQ and speaker protection.
        mono_f = speaker_dsp_process(mono_f);

        const int16_t mono = float_to_int16(mono_f);

        // Mono -> L/R.
        memcpy(&data[offset], &mono, sizeof(mono));
        memcpy(&data[offset + 2], &mono, sizeof(mono));
    }
}


// ============================================================
// AUDIO TASK: PROCESS, THEN I2S
// ============================================================
//
// The USB side only drops raw blocks into the queue. All the processing
// happens here, so a block that takes longer than usual just waits in the
// queue for a moment instead of being overwritten by the next USB packet.

static void audio_i2s_task(void *arg)
{
    (void)arg;

    audio_block_t block;

    while (1) {

        if (xQueueReceive(audio_queue, &block, portMAX_DELAY) != pdTRUE) {
            continue;
        }

        if (block.len == 0) {
            continue;
        }

        // Volume, EQ and speaker protection, timed for the LOAD log line.
        const int64_t t_start = esp_timer_get_time();

        audio_process_block(block.data, block.len);

        const uint32_t t_used = (uint32_t)(esp_timer_get_time() - t_start);

        audio_dsp_busy_us += t_used;

        if (t_used > audio_dsp_worst_us) {
            audio_dsp_worst_us = t_used;
        }

        audio_dsp_block_us =
            (uint32_t)((block.len / AUDIO_FRAME_BYTES) * 1000000ULL / SAMPLE_RATE);

        size_t offset = 0;

        while (offset < block.len) {

            size_t bytes_written = 0;

            esp_err_t err = i2s_channel_write(
                i2s_tx,
                block.data + offset,
                block.len - offset,
                &bytes_written,
                pdMS_TO_TICKS(100));

            if (err != ESP_OK) {
                audio_i2s_errors++;
                ESP_LOGE(TAG, "I2S write failed: %s", esp_err_to_name(err));
                break;
            }

            if (bytes_written == 0) {
                audio_i2s_errors++;
                break;
            }

            offset += bytes_written;
        }

        if (offset != block.len) {
            audio_short_writes++;
        }
    }
}


// ============================================================
// USB AUDIO OUTPUT CALLBACK
// ============================================================
//
// Called by the usb_device_uac component for every millisecond of audio.
// The component reuses one buffer for the next packet, so this must return
// quickly: it only copies the raw block into the queue. The audio task does
// the processing (see audio_process_block).

static esp_err_t usb_audio_output_cb(uint8_t *buf, size_t len, void *arg)
{
    (void)arg;

    if (audio_queue == NULL) {
        return ESP_ERR_INVALID_STATE;
    }

    if (buf == NULL || len == 0) {
        return ESP_OK;
    }

    if ((len % AUDIO_FRAME_BYTES) != 0) {
        len -= len % AUDIO_FRAME_BYTES;
    }

    if (len == 0) {
        return ESP_OK;
    }

    if (len > AUDIO_BLOCK_SIZE) {
        audio_packets_dropped++;
        return ESP_OK;
    }

    audio_block_t block;

    block.len = len;

    memcpy(block.data, buf, len);

    if (xQueueSend(audio_queue, &block, 0) != pdTRUE) {
        audio_packets_dropped++;
        return ESP_OK;
    }

    audio_packets_received++;
    audio_bytes_received += len;

    const uint32_t waiting = (uint32_t)uxQueueMessagesWaiting(audio_queue);

    if (waiting > audio_queue_peak) {
        audio_queue_peak = waiting;
    }

    return ESP_OK;
}


// ============================================================
// USB MICROPHONE INPUT
// ============================================================

static esp_err_t usb_audio_input_cb(uint8_t *buf, size_t len, size_t *bytes_read, void *arg)
{
    (void)arg;

    if (buf == NULL) {
        return ESP_ERR_INVALID_ARG;
    }

    memset(buf, 0, len);

    if (bytes_read != NULL) {
        *bytes_read = len;
    }

    return ESP_OK;
}


// ============================================================
// USB MUTE CALLBACK
// ============================================================
//
// The buffer is never zeroed directly: that would click. Only the target
// gain changes and the normal sample ramp handles the transition.

static void usb_audio_mute_cb(uint32_t mute, void *arg)
{
    (void)arg;

    volume_muted = mute ? 1 : 0;

    if (mute) {
        volume_target_gain = VOLUME_MIN_GAIN;
    }
    else {
        volume_target_gain = volume_to_gain(volume_percent);
    }

    ESP_LOGI(TAG, "USB mute = %" PRIu32, mute);
}


// ============================================================
// USB VOLUME CALLBACK
// ============================================================

static void usb_audio_volume_cb(uint32_t volume, void *arg)
{
    (void)arg;

    if (volume > 100) {
        volume = 100;
    }

    volume_percent = volume;

    const float db =
        VOLUME_MIN_DB + ((float)volume / 100.0f) * (VOLUME_MAX_DB - VOLUME_MIN_DB);

    const float gain = volume_to_gain(volume);

    volume_target_db = db;

    if (volume_muted) {
        volume_target_gain = VOLUME_MIN_GAIN;
    }
    else {
        volume_target_gain = gain;
    }

    ESP_LOGI(TAG, "USB volume = %" PRIu32 " -> %.2f dB -> gain %.6f", volume, db, gain);
}


// ============================================================
// USB AUDIO INITIALIZATION
// ============================================================

static void usb_audio_init(void)
{
    ESP_LOGI(TAG, "CONFIGURING USB AUDIO");

    uac_device_config_t config = {
        .output_cb = usb_audio_output_cb,
        .input_cb = usb_audio_input_cb,
        .set_mute_cb = usb_audio_mute_cb,
        .set_volume_cb = usb_audio_volume_cb,
        .cb_ctx = NULL,

#if CONFIG_USB_DEVICE_UAC_AS_PART
        // With our own descriptors, the audio component has to be told
        // which interfaces carry the audio streams.
#if CONFIG_UAC_SPEAKER_CHANNEL_NUM > 0
        .spk_itf_num = ITF_NUM_AUDIO_STREAMING_SPK,
#endif
#if CONFIG_UAC_MIC_CHANNEL_NUM > 0
        .mic_itf_num = ITF_NUM_AUDIO_STREAMING_MIC,
#endif
#endif
    };

    ESP_ERROR_CHECK(uac_device_init(&config));

    TaskHandle_t spk_task = xTaskGetHandle(USB_SPK_TASK_NAME);

    if (spk_task != NULL) {
        vTaskPrioritySet(spk_task, USB_SPK_TASK_PRIORITY);
    }
    else {
        ESP_LOGW(TAG, "Task '%s' not found, its priority stays as it is", USB_SPK_TASK_NAME);
    }

#if CONFIG_USB_DEVICE_UAC_AS_PART
    // The USB stack is running: the log can now go to the USB serial port.
    usb_serial_log_usb_started();

    ESP_LOGI(TAG, "USB Audio initialized, log also on the USB serial port");
#else
    ESP_LOGI(TAG, "USB Audio initialized (no USB serial port: "
                  "CONFIG_USB_DEVICE_UAC_AS_PART is off)");
#endif
}


// ============================================================
// AUDIO MONITOR TASK
// ============================================================

static float gain_to_db(float gain)
{
    if (gain < 0.000001f) {
        gain = 0.000001f;
    }

    return 20.0f * log10f(gain);
}


static void audio_monitor_task(void *arg)
{
    (void)arg;

    uint32_t last_packets = 0;
    uint32_t last_bytes = 0;
    uint32_t last_dropped = 0;
    uint32_t last_errors = 0;
    uint32_t last_short = 0;
    uint32_t last_busy_us = 0;
    int64_t last_time_us = esp_timer_get_time();

    while (1) {

        const UBaseType_t queued = uxQueueMessagesWaiting(audio_queue);

        const uint32_t packets = audio_packets_received;
        const uint32_t bytes = audio_bytes_received;
        const uint32_t dropped = audio_packets_dropped;
        const uint32_t errors = audio_i2s_errors;
        const uint32_t short_writes = audio_short_writes;

        ESP_LOGI(TAG,
                 "AUDIO: queue=%u/%u "
                 "packets=%" PRIu32 " (+%" PRIu32 ") "
                 "bytes=%" PRIu32 " (+%" PRIu32 ") "
                 "dropped=%" PRIu32 " (+%" PRIu32 ") "
                 "i2s_err=%" PRIu32 " (+%" PRIu32 ") "
                 "short=%" PRIu32 " (+%" PRIu32 ")",
                 (unsigned)queued, (unsigned)AUDIO_QUEUE_LENGTH,
                 packets, packets - last_packets,
                 bytes, bytes - last_bytes,
                 dropped, dropped - last_dropped,
                 errors, errors - last_errors,
                 short_writes, short_writes - last_short);

        // How much processor time the audio processing needs. The average
        // has to stay well below 100 %. A single slow block is harmless as
        // long as "queue peak" stays far from the queue length: the queue
        // and the I2S buffer cover it.
        const uint32_t busy_us = audio_dsp_busy_us;
        const uint32_t worst_us = audio_dsp_worst_us;
        const uint32_t queue_peak = audio_queue_peak;
        const int64_t now_us = esp_timer_get_time();

        audio_dsp_worst_us = 0;
        audio_queue_peak = 0;

        uint32_t span_us = (uint32_t)(now_us - last_time_us);

        if (span_us == 0) {
            span_us = 1;
        }

        ESP_LOGI(TAG,
                 "LOAD: audio processing %.1f %%  slowest block %" PRIu32 " us "
                 "(a block holds %" PRIu32 " us)  queue peak %" PRIu32 "/%u",
                 100.0f * (float)(busy_us - last_busy_us) / (float)span_us,
                 worst_us, (uint32_t)audio_dsp_block_us,
                 queue_peak, (unsigned)AUDIO_QUEUE_LENGTH);

        last_busy_us = busy_us;
        last_time_us = now_us;

        // What the speaker processing did during the last second.
        // The gains are 0 dB when a stage is idle and negative when it is
        // holding something back. "extra bass" is the lowest it went:
        // 100 % = bass lift fully on, 0 % = given up to stay within limits.
        speaker_dsp_stats_t dsp;

        speaker_dsp_read_stats(&dsp);

        ESP_LOGI(TAG,
                 "DSP: out=%.2f V  cone=%.2f/%.1f mm  radiator=%.2f/%.1f mm  "
                 "power=%.2f/%.1f W  extra bass=%.0f %%  bass=%.1f dB  peak=%.1f dB  "
                 "budget=%.1f dB  clamped=%" PRIu32,
                 dsp.out_peak_v,
                 dsp.xd_peak_mm, SPK_DRV_XMAX_MM,
                 dsp.xp_peak_mm, SPK_PR_XLIMIT_MM,
                 dsp.power_avg_w, SPK_POWER_BUDGET_W,
                 100.0f * dsp.xbass_gain_min,
                 gain_to_db(dsp.bass_gain_min),
                 gain_to_db(dsp.peak_gain_min),
                 gain_to_db(dsp.power_gain),
                 dsp.clamped);

        // What the amplifier measured: the supply line is the one to watch
        // on USB power.
        max98390_status_t amp;

        if (max98390_read_status(&amp) == ESP_OK) {

            ESP_LOGI(TAG,
                     "AMP: supply=%.2f V (low %.2f V)  boost=%.2f V  die=%.0f C  "
                     "brownout=%u (worst %u)",
                     amp.vbat_v, amp.vbat_lowest_v,
                     amp.pvdd_v, amp.die_temp_c,
                     (unsigned)amp.bde_level, (unsigned)amp.bde_lowest);

            if (amp.coil_valid) {
                ESP_LOGI(TAG, "AMP: coil=%.2f ohm  coil temp=%.0f C",
                         amp.coil_rdc_ohm, amp.coil_temp_c);
            }

            max98390_log_faults(&amp);
        }
        else {
            ESP_LOGW(TAG, "AMP: status read failed");
        }

        float current_db = -INFINITY;

        if (volume_current_gain > 0.0000001f) {
            current_db = 20.0f * log10f(volume_current_gain);
        }

        ESP_LOGI(TAG,
                 "VOLUME: usb=%" PRIu32 " target=%.2f dB  current=%.2f dB  muted=%" PRIu32,
                 volume_percent, volume_target_db, current_db, volume_muted);

        last_packets = packets;
        last_bytes = bytes;
        last_dropped = dropped;
        last_errors = errors;
        last_short = short_writes;

        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}


// ============================================================
// APP MAIN
// ============================================================

static void warn_if_failed(esp_err_t err, const char *what)
{
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "The %s did not start: %s", what, esp_err_to_name(err));
    }
}


// Unless the project configuration says otherwise, the ESP32-S3 runs at only
// 160 MHz. Showing 50 pictures per second next to the audio needs all of its
// 240 MHz. This is done here and not only in sdkconfig.defaults, because that
// file is ignored once a project has its sdkconfig.
static void use_full_speed(void)
{
    rtc_cpu_freq_config_t cpu;

    rtc_clk_cpu_freq_get_config(&cpu);

#if !CONFIG_FREERTOS_SYSTICK_USES_CCOUNT
    if (cpu.freq_mhz < 240 && rtc_clk_cpu_freq_mhz_to_config(240, &cpu)) {
        rtc_clk_cpu_freq_set_config_fast(&cpu);
        rtc_clk_cpu_freq_get_config(&cpu);
    }
#endif

    ESP_LOGI(TAG, "Processor speed: %" PRIu32 " MHz", cpu.freq_mhz);
}


void app_main(void)
{
#if CONFIG_USB_DEVICE_UAC_AS_PART
    // Start keeping the log so the start-up messages can be replayed on the
    // USB serial port when a terminal connects.
    usb_serial_log_install();
#endif

    ESP_LOGI(TAG, "======================================");
    ESP_LOGI(TAG, "ESP32-S3 / MAX98390 USB AUDIO");
    ESP_LOGI(TAG, "======================================");

    use_full_speed();

    // Amplifier: reset, I2C, full configuration. Stays off for now.
    const max98390_config_t amp_cfg = {
        .i2c_sda_gpio = I2C_SDA_GPIO,
        .i2c_scl_gpio = I2C_SCL_GPIO,
        .reset_gpio = MAX98390_RESET_GPIO,
        .irq_gpio = MAX98390_IRQ_GPIO,
        .i2c_addr = MAX98390_I2C_ADDR,
    };

    // Without the amplifier there is no sound, but the screen, the controls
    // and the log still work, which helps to find out why.
    bool amp_ok = max98390_init(&amp_cfg) == ESP_OK;

    // I2S clocks must run before the amplifier is enabled.
    i2s_init();

    // Speaker model, EQ and limiters.
    speaker_dsp_init();

    volume_init();

    // Audio queue and tasks.
    audio_buffer_init();

    // Amplifier on.
    if (amp_ok) {
        amp_ok = max98390_enable() == ESP_OK;
    }

    if (!amp_ok) {
        ESP_LOGE(TAG, "AMPLIFIER NOT RUNNING: no sound");
        status_light_set_fault(true);
    }

    // USB audio.
    usb_audio_init();

    // Screen, light, buttons and knob. They come after everything that makes
    // sound, so that sound gets the memory it needs first. A problem with one
    // of them is logged and the rest carries on.
    warn_if_failed(status_light_init(), "light");
    warn_if_failed(display_init(), "screen");
    warn_if_failed(controls_init(), "buttons and knob");
    warn_if_failed(pc_link_init(), "PC link");

    ESP_LOGI(TAG, "======================================");
    ESP_LOGI(TAG, "USB AUDIO READY");
    ESP_LOGI(TAG, "======================================");
    ESP_LOGI(TAG, "High-pass       : %.1f Hz", SPK_HPF_HZ);
    ESP_LOGI(TAG, "Bass split      : %.1f Hz", SPK_SPLIT_HZ);
    ESP_LOGI(TAG, "Cone limit      : %.2f mm", SPK_DRV_XMAX_MM);
    ESP_LOGI(TAG, "Radiator limit  : %.2f mm", SPK_PR_XLIMIT_MM);
    ESP_LOGI(TAG, "Output ceiling  : %.2f V", SPK_OUT_CEILING_V);
    ESP_LOGI(TAG, "Power budget    : %.2f W", SPK_POWER_BUDGET_W);
    ESP_LOGI(TAG, "DSP latency     : %" PRIu32 " samples", speaker_dsp_latency_samples());
    ESP_LOGI(TAG, "Volume range    : %.1f to +%.1f dB", VOLUME_MIN_DB, VOLUME_MAX_DB);
    ESP_LOGI(TAG, "Volume ramp     : %.1f ms", VOLUME_RAMP_MS);
    ESP_LOGI(TAG, "======================================");

    while (1) {
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
