// DBVF beacon firmware v3 (simple): coded blinking on several LEDs, timed by the ESP32's RMT hardware.
//
// Wiring (prototype, see device/hardware/BEACON_TEMPLATE.md): LED k = 0..4 (outer ring A-E) on
// GPIO 25, 26, 27, 32, 33, each through its own ~340 ohm resistor; LED 5 (inner group) on GPIO 13,
// through a transistor if it drives several LEDs.
//
// Timing: each LED is one RMT transmit channel (1 us ticks). One period of the code is loaded once
// and the RMT hardware repeats it forever, so CPU load cannot disturb the blink (crystal, ~20 ppm).
// Brightness: a 39 kHz carrier gated by the code; its duty sets brightness at constant peak current.
//
// BOOT button: short press = next mode, long press (>= 1 s) = next brightness level.
// Change the defaults below and rebuild for other code rates, Gold code index or LED mask.
//
// Older versions (not built): ../legacy/v1_vtaskdelay.c (1 Hz blink), ../legacy/v2_ledc.c (PWM dimming).

#include <math.h>
#include <stdbool.h>
#include <stdint.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "driver/rmt_tx.h"
#include "esp_log.h"

static const char *TAG = "beacon";

// ---- configuration ------------------------------------------------------------------------------
#define N_LED       6
#define RES_HZ      1000000      // RMT tick = 1 us
#define MAX_SYMBOLS 62           // per channel: 64-word RMT memory minus room for the end marker
#define CARRIER_HZ  39062
#define BUTTON_PIN  GPIO_NUM_0

static const gpio_num_t LED_PIN[N_LED] = {GPIO_NUM_25, GPIO_NUM_26, GPIO_NUM_27, GPIO_NUM_32, GPIO_NUM_33, GPIO_NUM_13};
static const float LEVEL_DUTY[] = {1.0f, 0.25f, 0.0625f, 0.015625f, 0.00390625f, 0.0009765625f};  // x4 steps
#define N_LEVELS (sizeof(LEVEL_DUTY) / sizeof(LEVEL_DUTY[0]))

// Modes; every LED blinks in phase except in GOLDPER, where LED k sends its own Gold code (k + 2).
typedef enum { M_OFF, M_STEADY, M_SQ1, M_SQ12, M_MSEQ63, M_MANCH31, M_GOLD, M_GOLDPER, N_MODES } mode_id;
static const char *MODE_NAME[N_MODES] = {"off", "steady", "sq1", "sq12", "mseq63", "manch31", "gold", "goldper"};

static const float CODE_RATE = 25.0f;   // chips per second for the coded modes
static const int GOLD_PAD = 2;          // Gold code index in M_GOLD (identifies the payload)
static const uint8_t LED_MASK = 0x1F;   // bit k = LED k on (inner group off by default)

static int s_mode = M_MSEQ63;
static int s_level = 0;                 // index into LEVEL_DUTY, same for all LEDs

static rmt_channel_handle_t s_chan[N_LED];
static rmt_encoder_handle_t s_copy;
static bool s_enabled[N_LED];
static rmt_symbol_word_t s_sym[N_LED][MAX_SYMBOLS];

// ---- codes (must match detector/beacon/codes.py bit for bit) -----------------------------------

// Maximum-length sequence from a Fibonacci LFSR with the given taps, seed 1.
static void mseq(int n, const int *taps, int ntaps, uint8_t *out) {
    uint32_t reg = 1;
    for (int i = 0; i < (1 << n) - 1; i++) {
        out[i] = (reg >> (n - 1)) & 1;
        uint32_t fb = 0;
        for (int t = 0; t < ntaps; t++) fb ^= (reg >> (taps[t] - 1)) & 1;
        reg = ((reg << 1) | fb) & ((1u << n) - 1);
    }
}

// One period of LED `led`'s pattern in `mode`, as on/off chips; returns the chip count.
static int build_chips(int led, int mode, uint8_t *chips, float *chip_rate) {
    static const int t6a[] = {6, 5}, t6b[] = {6, 5, 3, 2}, t5[] = {5, 3};
    uint8_t a[63], b[63], m[31];
    *chip_rate = CODE_RATE;
    switch (mode) {
    case M_STEADY:  chips[0] = 1; *chip_rate = 10.0f; return 1;
    case M_SQ1:     chips[0] = 1; chips[1] = 0; *chip_rate = 2.0f; return 2;   // 1 Hz square wave
    case M_SQ12:    chips[0] = 1; chips[1] = 0; *chip_rate = 24.6f; return 2;  // 12.3 Hz square wave
    case M_MSEQ63:  mseq(6, t6a, 2, chips); return 63;
    case M_MANCH31:                                                            // each bit -> bit, not bit
        mseq(5, t5, 2, m);
        for (int i = 0; i < 31; i++) { chips[2 * i] = m[i]; chips[2 * i + 1] = 1 - m[i]; }
        return 62;
    case M_GOLD:
    case M_GOLDPER: {                      // Gold code k = a XOR b shifted by k - 2 (k = 0: a, k = 1: b)
        int k = (mode == M_GOLD) ? GOLD_PAD : led + 2;
        mseq(6, t6a, 2, a);
        mseq(6, t6b, 2, b);
        for (int i = 0; i < 63; i++)
            chips[i] = (k == 0) ? a[i] : (k == 1) ? b[i] : (a[i] ^ b[((i - (k - 2)) % 63 + 63) % 63]);
        return 63;
    }
    default: return 0;
    }
}

// Runs of equal chips -> RMT symbols. Rounds on the running total, so the period never drifts;
// runs longer than one symbol (65534 ticks) are split evenly.
static int chips_to_symbols(const uint8_t *chips, int n, float chip_rate, rmt_symbol_word_t *sym) {
    double ticks_per_chip = RES_HZ / chip_rate, t_acc = 0;
    long t_done = 0;
    int ns = 0;
    for (int i = 0; i < n;) {
        int j = i;
        while (j < n && chips[j] == chips[i]) j++;
        t_acc += (j - i) * ticks_per_chip;
        long D = lround(t_acc) - t_done;
        t_done += D;
        int parts = (int)((D + 65533) / 65534);
        for (int s = 0; s < parts; s++) {
            long d = D / parts + (s < D % parts ? 1 : 0);
            if (ns >= MAX_SYMBOLS) return -1;
            uint16_t h0 = (uint16_t)(d / 2), h1 = (uint16_t)(d - d / 2);
            sym[ns++] = (rmt_symbol_word_t){.level0 = chips[i], .duration0 = h0 ? h0 : 1,
                                            .level1 = chips[i], .duration1 = h1};
        }
        i = j;
    }
    return ns;
}

// ---- output ---------------------------------------------------------------------------------------

// Stop all channels, load the current mode and brightness, and start them back to back
// (this ESP32 has no RMT start-sync; the skew is a few microseconds against 40 ms chips).
static void apply(void) {
    int nsym[N_LED] = {0};
    for (int k = 0; k < N_LED; k++) {
        if (s_enabled[k]) { rmt_disable(s_chan[k]); s_enabled[k] = false; }
        if (s_mode == M_OFF || !(LED_MASK & (1 << k))) continue;
        uint8_t chips[64];
        float rate;
        nsym[k] = chips_to_symbols(chips, build_chips(k, s_mode, chips, &rate), rate, s_sym[k]);
        if (nsym[k] <= 0) { ESP_LOGE(TAG, "LED %d: pattern does not fit", k); continue; }
        float duty = LEVEL_DUTY[s_level];
        rmt_carrier_config_t cc = {.frequency_hz = CARRIER_HZ, .duty_cycle = duty};
        rmt_apply_carrier(s_chan[k], duty >= 0.999f ? NULL : &cc);   // full brightness: no carrier
        ESP_ERROR_CHECK(rmt_enable(s_chan[k]));
        s_enabled[k] = true;
    }
    rmt_transmit_config_t tc = {.loop_count = -1};                    // repeat forever
    for (int k = 0; k < N_LED; k++)
        if (s_enabled[k]) ESP_ERROR_CHECK(rmt_transmit(s_chan[k], s_copy, s_sym[k], nsym[k] * sizeof(rmt_symbol_word_t), &tc));
    ESP_LOGI(TAG, "mode=%s level=%d (duty %.4f) rate=%.1f pad=%d", MODE_NAME[s_mode], s_level,
             LEVEL_DUTY[s_level], CODE_RATE, GOLD_PAD);
}

// Polls the BOOT button every 20 ms: short press = next mode, long press = next brightness.
static void button_task(void *arg) {
    int held_ms = 0;
    for (;;) {
        if (gpio_get_level(BUTTON_PIN) == 0) {
            held_ms += 20;
        } else if (held_ms > 0) {
            if (held_ms >= 1000) s_level = (s_level + 1) % N_LEVELS;
            else if (held_ms >= 40) s_mode = (s_mode + 1) % N_MODES;
            if (held_ms >= 40) apply();
            held_ms = 0;
        }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

void app_main(void) {
    rmt_copy_encoder_config_t ec = {};
    ESP_ERROR_CHECK(rmt_new_copy_encoder(&ec, &s_copy));
    for (int k = 0; k < N_LED; k++) {
        rmt_tx_channel_config_t cfg = {.gpio_num = LED_PIN[k], .clk_src = RMT_CLK_SRC_DEFAULT,
                                       .resolution_hz = RES_HZ, .mem_block_symbols = 64, .trans_queue_depth = 2};
        ESP_ERROR_CHECK(rmt_new_tx_channel(&cfg, &s_chan[k]));
    }
    gpio_config_t button = {.pin_bit_mask = 1ULL << BUTTON_PIN, .mode = GPIO_MODE_INPUT, .pull_up_en = GPIO_PULLUP_ENABLE};
    ESP_ERROR_CHECK(gpio_config(&button));
    apply();
    xTaskCreate(button_task, "button", 3072, NULL, 3, NULL);
}
