// Mock beacon v2: crystal-timed square-wave blink with PWM dimming and button control.
// (v1, vTaskDelay + logging, is kept as v1_vtaskdelay.c in this folder)
//
// LED: GPIO 32 -> 340 ohm -> red LED -> GND  (~4.1 mA when fully on at 3.3 V)
//
// Blink envelope: esp_timer (1 us resolution, crystal clock, ~20 ppm), 50% duty.
//   No logging in the timing path (v1 used vTaskDelay + ESP_LOGI: measured 0.990 Hz).
// Brightness: LEDC PWM carrier 39062.5 Hz, 11-bit, gated by the envelope.
//   PWM keeps the LED's peak current fixed, so brightness is linear in duty.
//   Levels (x4 steps): 100, 25, 6.25, 1.56, 0.39, 0.10 %  of full
//   = 4.1, 1.0, 0.26, 0.064, 0.016, 0.004 mA average  (~340 ohm .. ~350 kohm equivalents)
//   At the dimmest levels each PWM pulse is only 25-100 ns. Fine for millisecond camera
//   exposures (night: hundreds of pulses per frame); in bright daylight with ~0.1 ms
//   exposures prefer levels 0-3 (or dim with a bigger resistor instead).
// Blink rates: 1.0 Hz (matches the 2026-11-18 clip) and 12.3 Hz (away from low-frequency
//   motion noise, not a multiple of 1 Hz keyframes, not locked to 100 FPS, away from the
//   20 Hz alias of 120 Hz mains lighting).
//
// BOOT button (GPIO 0):
//   short press (< 1 s) -> next brightness level; LED shows (level+1) quick flashes at full
//                          brightness, pauses 1.5 s, then blinks in the new mode
//   long press (>= 1 s) -> next blink rate; LED shows (rate index+1) long flashes
// The mode is saved in NVS, so it survives a power-bank restart. Change modes BEFORE
// starting a recording: the feedback flashes would otherwise be in the clip.
// The mode is printed on the serial console (115200) at boot and on every change.

#include <stdio.h>
#include <stdbool.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "driver/gpio.h"
#include "driver/ledc.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "nvs.h"
#include "nvs_flash.h"

#define LED_PIN        GPIO_NUM_32
#define BUTTON_PIN     GPIO_NUM_0
#define LEDC_MODE      LEDC_HIGH_SPEED_MODE
#define LEDC_TIMER     LEDC_TIMER_0
#define LEDC_CHANNEL   LEDC_CHANNEL_0
#define LEDC_BITS      LEDC_TIMER_11_BIT
#define LEDC_FREQ_HZ   39062            // 80 MHz APB / 2^11
#define DUTY_FULL      (1u << 11)       // 2048 = 100 %

static const char *TAG = "beacon";

static const uint32_t LEVEL_DUTY[] = {2048, 512, 128, 32, 8, 2};
static const char *LEVEL_NAME[] = {"100%", "25%", "6.25%", "1.56%", "0.39%", "0.10%"};
#define N_LEVELS (sizeof(LEVEL_DUTY) / sizeof(LEVEL_DUTY[0]))

static const double RATE_HZ[] = {1.0, 12.3};
#define N_RATES (sizeof(RATE_HZ) / sizeof(RATE_HZ[0]))

static volatile uint32_t s_level = 0;
static volatile uint32_t s_rate = 0;
static volatile bool s_on = false;
static esp_timer_handle_t s_timer;

static void led_duty(uint32_t duty) {
    ledc_set_duty(LEDC_MODE, LEDC_CHANNEL, duty);
    ledc_update_duty(LEDC_MODE, LEDC_CHANNEL);
}

// Envelope: toggles every half period. Runs in the esp_timer task; keep it short.
static void envelope_cb(void *arg) {
    s_on = !s_on;
    led_duty(s_on ? LEVEL_DUTY[s_level] : 0);
}

static uint64_t half_period_us(void) {
    return (uint64_t)(500000.0 / RATE_HZ[s_rate] + 0.5);
}

static void blink_start(void) {
    s_on = false;
    led_duty(0);
    ESP_ERROR_CHECK(esp_timer_start_periodic(s_timer, half_period_us()));
}

static void blink_stop(void) {
    esp_timer_stop(s_timer);   // returns an error if not running; that's fine
    led_duty(0);
}

static void flashes(int n, int on_ms, int off_ms) {
    for (int i = 0; i < n; i++) {
        led_duty(DUTY_FULL);
        vTaskDelay(pdMS_TO_TICKS(on_ms));
        led_duty(0);
        vTaskDelay(pdMS_TO_TICKS(off_ms));
    }
}

static void save_mode(void) {
    nvs_handle_t h;
    if (nvs_open("beacon", NVS_READWRITE, &h) == ESP_OK) {
        nvs_set_u32(h, "level", s_level);
        nvs_set_u32(h, "rate", s_rate);
        nvs_commit(h);
        nvs_close(h);
    }
}

static void load_mode(void) {
    nvs_handle_t h;
    if (nvs_open("beacon", NVS_READONLY, &h) == ESP_OK) {
        uint32_t v;
        if (nvs_get_u32(h, "level", &v) == ESP_OK && v < N_LEVELS) s_level = v;
        if (nvs_get_u32(h, "rate", &v) == ESP_OK && v < N_RATES) s_rate = v;
        nvs_close(h);
    }
}

static void print_mode(void) {
    ESP_LOGI(TAG, "mode: rate %.1f Hz (half period %llu us), brightness level %lu = %s of full "
             "(PWM duty %lu/2048, ~%.3f mA avg with 340 ohm)",
             RATE_HZ[s_rate], (unsigned long long)half_period_us(), (unsigned long)s_level,
             LEVEL_NAME[s_level], (unsigned long)LEVEL_DUTY[s_level], 4.1 * LEVEL_DUTY[s_level] / 2048.0);
}

static void button_task(void *arg) {
    int held_ms = 0;
    bool was_down = false;
    while (1) {
        bool down = gpio_get_level(BUTTON_PIN) == 0;
        if (down) {
            held_ms += 20;
        } else if (was_down) {
            if (held_ms >= 40) {             // debounce
                blink_stop();
                if (held_ms >= 1000) {
                    s_rate = (s_rate + 1) % N_RATES;
                    vTaskDelay(pdMS_TO_TICKS(300));
                    flashes((int)s_rate + 1, 600, 400);
                } else {
                    s_level = (s_level + 1) % N_LEVELS;
                    vTaskDelay(pdMS_TO_TICKS(300));
                    flashes((int)s_level + 1, 120, 250);
                }
                save_mode();
                print_mode();
                vTaskDelay(pdMS_TO_TICKS(1500));
                blink_start();
            }
            held_ms = 0;
        }
        was_down = down;
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

void app_main(void) {
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    load_mode();

    ledc_timer_config_t tcfg = {
        .speed_mode = LEDC_MODE,
        .duty_resolution = LEDC_BITS,
        .timer_num = LEDC_TIMER,
        .freq_hz = LEDC_FREQ_HZ,
        .clk_cfg = LEDC_AUTO_CLK,
    };
    ESP_ERROR_CHECK(ledc_timer_config(&tcfg));
    ledc_channel_config_t ccfg = {
        .gpio_num = LED_PIN,
        .speed_mode = LEDC_MODE,
        .channel = LEDC_CHANNEL,
        .timer_sel = LEDC_TIMER,
        .duty = 0,
        .hpoint = 0,
    };
    ESP_ERROR_CHECK(ledc_channel_config(&ccfg));

    gpio_config_t bcfg = {
        .pin_bit_mask = 1ULL << BUTTON_PIN,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&bcfg));

    const esp_timer_create_args_t targs = {
        .callback = envelope_cb,
        .name = "beacon_envelope",
    };
    ESP_ERROR_CHECK(esp_timer_create(&targs, &s_timer));

    print_mode();
    blink_start();
    xTaskCreate(button_task, "beacon_button", 3072, NULL, 3, NULL);
}
