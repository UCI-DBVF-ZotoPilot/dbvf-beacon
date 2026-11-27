// Mock beacon v3: multi-LED coded beacon on the ESP32 RMT peripheral, with BLE control.
// (v1 vTaskDelay: ../legacy/v1_vtaskdelay.c; v2 LEDC single LED: ../legacy/v2_ledc.c; not built)
//
// Hardware (prototype, see dbvf_beacon_detect/docs/BEACON_TEMPLATE.md):
//   LED k (k = 0..4, outer ring A-E): GPIO 25, 26, 27, 32, 33, each through its own
//   resistor (~340 ohm) to its LED; LED 5 = inner-cluster group on GPIO 13 (drive several
//   LEDs from it only through a transistor/MOSFET). Unused LEDs can stay unconnected.
//
// Timing: each LED is one RMT TX channel at 1 MHz resolution. The pattern (one code
//   period) is written once and repeated by the RMT hardware in an infinite loop, so CPU
//   load and Bluetooth activity cannot disturb the timing (crystal accuracy, ~20 ppm).
//   Channels are started back to back (this ESP32 has no RMT start-sync): skew of a few
//   microseconds, negligible against 40 ms chips.
// Brightness: RMT carrier at 39 kHz on each channel, duty = level (100, 25, 6.25, 1.56,
//   0.39, 0.10 %); peak current unchanged, so brightness is linear in duty.
//
// Modes (all LEDs in phase unless noted):
//   off, steady, sq1 (1 Hz square), sq12 (12.3 Hz square),
//   mseq63 (shared m-sequence length 63 at <rate> chips/s, default 25),
//   manch31 (shared Manchester-coded m-sequence 31 -> 62 chips at <rate>),
//   gold (shared Gold code number <pad>, length 63, for pad identity),
//   goldper (each LED its own Gold code: k+2).
//   Optional: one LED held steady ("steady <k>") as a symmetry breaker.
//
// BLE: device name "DBVF-Beacon"; service UUID 0xFFB0
//   characteristic 0xFFB1 (write, UTF-8 text): commands, ';' separated, e.g.
//       mode mseq63; bright 2; mask 11111; rate 25; pad 3; steady 4; steady -1; save
//       bright <k> <level>   sets one LED's level (k = 0..5)
//   characteristic 0xFFB2 (read, notify): current state as one text line.
//   Any generic BLE app (e.g. Nordic nRF Connect) can write these.
// BOOT button: short press = next mode, long press (>= 1 s) = next brightness (all LEDs).
// Settings persist in NVS ("save" over BLE, or automatically after button changes).

#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <stdbool.h>
#include <ctype.h>
#include <math.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"

#include "driver/gpio.h"
#include "driver/rmt_tx.h"
#include "driver/rmt_encoder.h"
#include "esp_log.h"
#include "nvs.h"
#include "nvs_flash.h"

#include "host/ble_hs.h"
#include "host/ble_uuid.h"
#include "host/util/util.h"
#include "nimble/nimble_port.h"
#include "nimble/nimble_port_freertos.h"
#include "services/gap/ble_svc_gap.h"
#include "services/gatt/ble_svc_gatt.h"

static const char *TAG = "beacon3";

#define N_LED          6
#define RES_HZ         1000000          // RMT tick = 1 us
#define MAX_SYMBOLS    62               // per channel (64-word memory, keep room for the end marker)
#define BUTTON_PIN     GPIO_NUM_0
#define CARRIER_HZ     39062

static const gpio_num_t LED_PIN[N_LED] = {GPIO_NUM_25, GPIO_NUM_26, GPIO_NUM_27, GPIO_NUM_32, GPIO_NUM_33, GPIO_NUM_13};
static const float LEVEL_DUTY[] = {1.0f, 0.25f, 0.0625f, 0.015625f, 0.00390625f, 0.0009765625f};
#define N_LEVELS 6

typedef enum { M_OFF, M_STEADY, M_SQ1, M_SQ12, M_MSEQ63, M_MANCH31, M_GOLD, M_GOLDPER, N_MODES } mode_t_;
static const char *MODE_NAME[N_MODES] = {"off", "steady", "sq1", "sq12", "mseq63", "manch31", "gold", "goldper"};

typedef struct {
    uint8_t mode;
    uint8_t level[N_LED];
    uint8_t mask;          // bit k = LED k enabled
    int8_t steady_led;     // -1 = none
    uint8_t pad;           // Gold code index for M_GOLD
    float rate;            // chips/s for codes
} state_t;

static state_t S = {.mode = M_MSEQ63, .level = {0, 0, 0, 0, 0, 0}, .mask = 0x1F, .steady_led = -1, .pad = 2, .rate = 25.0f};
static SemaphoreHandle_t s_lock;
static rmt_channel_handle_t s_chan[N_LED];
static rmt_encoder_handle_t s_copy;
static bool s_enabled[N_LED];
static rmt_symbol_word_t s_sym[N_LED][MAX_SYMBOLS];
static uint16_t s_state_handle;
static uint16_t s_conn = BLE_HS_CONN_HANDLE_NONE;

// ------------------------------------------------------------------ codes
static void mseq(int n, const int *taps, int ntaps, uint8_t *out) {          // Fibonacci LFSR, seed 1
    int N = (1 << n) - 1;
    uint32_t reg = 1;
    for (int i = 0; i < N; i++) {
        out[i] = (reg >> (n - 1)) & 1;
        uint32_t fb = 0;
        for (int t = 0; t < ntaps; t++) fb ^= (reg >> (taps[t] - 1)) & 1;
        reg = ((reg << 1) | fb) & ((1u << n) - 1);
    }
}

static int build_chips(int led, int mode, uint8_t *chips, float *chip_rate) {
    static const int t6a[] = {6, 5}, t6b[] = {6, 5, 3, 2}, t5[] = {5, 3};
    uint8_t a[63], b[63];
    switch (mode) {
    case M_STEADY: chips[0] = 1; *chip_rate = 10.0f; return 1;
    case M_SQ1:    chips[0] = 1; chips[1] = 0; *chip_rate = 2.0f; return 2;
    case M_SQ12:   chips[0] = 1; chips[1] = 0; *chip_rate = 24.6f; return 2;
    case M_MSEQ63: mseq(6, t6a, 2, chips); *chip_rate = S.rate; return 63;
    case M_MANCH31: {
        uint8_t m[31];
        mseq(5, t5, 2, m);
        for (int i = 0; i < 31; i++) { chips[2 * i] = m[i]; chips[2 * i + 1] = 1 - m[i]; }
        *chip_rate = S.rate;
        return 62;
    }
    case M_GOLD:
    case M_GOLDPER: {
        int k = (mode == M_GOLD) ? S.pad : led + 2;
        mseq(6, t6a, 2, a);
        mseq(6, t6b, 2, b);
        // same definition as dbvf_beacon_detect/pipeline/codes.py gold(): a XOR roll(b, k-2),
        // where roll(b, s)[i] = b[(i - s) mod 63]
        for (int i = 0; i < 63; i++)
            chips[i] = (k == 0) ? a[i] : (k == 1) ? b[i] : (a[i] ^ b[((i - (k - 2)) % 63 + 63) % 63]);
        *chip_rate = S.rate;
        return 63;
    }
    default: return 0;
    }
}

// runs of equal chips -> RMT symbols (each symbol <= 65534 ticks, split evenly)
static int chips_to_symbols(const uint8_t *chips, int n, float chip_rate, rmt_symbol_word_t *sym) {
    double tick_per_chip = RES_HZ / chip_rate;
    int ns = 0;
    double t_acc = 0;
    long t_done = 0;
    int i = 0;
    while (i < n) {
        int j = i;
        while (j < n && chips[j] == chips[i]) j++;
        t_acc += (j - i) * tick_per_chip;
        long D = lround(t_acc) - t_done;            // exact total period, no rounding drift
        t_done += D;
        int k = (int)((D + 65533) / 65534);
        for (int s = 0; s < k; s++) {
            long d = D / k + (s < D % k ? 1 : 0);
            if (ns >= MAX_SYMBOLS) return -1;
            uint16_t h0 = (uint16_t)(d / 2), h1 = (uint16_t)(d - d / 2);
            if (h0 == 0) h0 = 1;
            sym[ns].level0 = chips[i]; sym[ns].duration0 = h0;
            sym[ns].level1 = chips[i]; sym[ns].duration1 = h1;
            ns++;
        }
        i = j;
    }
    return ns;
}

// ------------------------------------------------------------------ RMT control
static void apply_state(void) {
    xSemaphoreTake(s_lock, portMAX_DELAY);
    for (int k = 0; k < N_LED; k++) {
        if (s_enabled[k]) { rmt_disable(s_chan[k]); s_enabled[k] = false; }
    }
    int nsym[N_LED] = {0};
    for (int k = 0; k < N_LED; k++) {
        if (S.mode == M_OFF || !(S.mask & (1 << k))) continue;
        uint8_t chips[64];
        float rate = 25.0f;
        int n = build_chips(k, S.steady_led == k ? M_STEADY : S.mode, chips, &rate);
        nsym[k] = chips_to_symbols(chips, n, rate, s_sym[k]);
        if (nsym[k] <= 0) { ESP_LOGE(TAG, "LED %d: pattern does not fit", k); nsym[k] = 0; continue; }
        float duty = LEVEL_DUTY[S.level[k] < N_LEVELS ? S.level[k] : 0];
        rmt_carrier_config_t cc = {.frequency_hz = duty >= 0.999f ? 0 : CARRIER_HZ, .duty_cycle = duty};
        rmt_apply_carrier(s_chan[k], duty >= 0.999f ? NULL : &cc);
        ESP_ERROR_CHECK(rmt_enable(s_chan[k]));
        s_enabled[k] = true;
    }
    rmt_transmit_config_t tc = {.loop_count = -1};
    for (int k = 0; k < N_LED; k++)  // started back to back: few-us skew
        if (s_enabled[k]) ESP_ERROR_CHECK(rmt_transmit(s_chan[k], s_copy, s_sym[k], nsym[k] * sizeof(rmt_symbol_word_t), &tc));
    xSemaphoreGive(s_lock);
}

static void state_text(char *buf, size_t len) {
    int p = snprintf(buf, len, "mode=%s rate=%.2f pad=%u mask=", MODE_NAME[S.mode], S.rate, S.pad);
    for (int k = 0; k < N_LED; k++) p += snprintf(buf + p, len - p, "%d", (S.mask >> k) & 1);
    p += snprintf(buf + p, len - p, " steady=%d levels=", S.steady_led);
    for (int k = 0; k < N_LED; k++) p += snprintf(buf + p, len - p, "%u", S.level[k]);
}

static void save_state(void) {
    nvs_handle_t h;
    if (nvs_open("beacon3", NVS_READWRITE, &h) == ESP_OK) {
        nvs_set_blob(h, "state", &S, sizeof(S));
        nvs_commit(h);
        nvs_close(h);
    }
}

static void load_state(void) {
    nvs_handle_t h;
    size_t len = sizeof(S);
    state_t tmp;
    if (nvs_open("beacon3", NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_blob(h, "state", &tmp, &len) == ESP_OK && len == sizeof(S) && tmp.mode < N_MODES) S = tmp;
        nvs_close(h);
    }
}

static void announce(void) {
    char buf[160];
    state_text(buf, sizeof(buf));
    ESP_LOGI(TAG, "%s", buf);
    if (s_conn != BLE_HS_CONN_HANDLE_NONE) ble_gatts_notify(s_conn, s_state_handle);
}

// ------------------------------------------------------------------ commands
static void handle_command(char *cmd) {
    bool changed = false;
    for (char *tok = strtok(cmd, ";\n"); tok; tok = strtok(NULL, ";\n")) {
        while (isspace((unsigned char)*tok)) tok++;
        char word[16] = {0};
        int a = 0, b = 0;
        int n = sscanf(tok, "%15s %d %d", word, &a, &b);
        if (n <= 0) continue;
        if (!strcmp(word, "mode")) {
            char name[16] = {0};
            if (sscanf(tok, "%*s %15s", name) == 1)
                for (int m = 0; m < N_MODES; m++) if (!strcmp(name, MODE_NAME[m])) { S.mode = m; changed = true; }
        } else if (!strcmp(word, "bright") && n == 2 && a >= 0 && a < N_LEVELS) {
            for (int k = 0; k < N_LED; k++) S.level[k] = a;
            changed = true;
        } else if (!strcmp(word, "bright") && n == 3 && a >= 0 && a < N_LED && b >= 0 && b < N_LEVELS) {
            S.level[a] = b; changed = true;
        } else if (!strcmp(word, "mask")) {
            char bits[16] = {0};
            if (sscanf(tok, "%*s %15s", bits) == 1) {
                uint8_t m = 0;
                for (int k = 0; k < N_LED && bits[k]; k++) if (bits[k] == '1') m |= 1 << k;
                S.mask = m; changed = true;
            }
        } else if (!strcmp(word, "rate")) {
            float r = 0;
            if (sscanf(tok, "%*s %f", &r) == 1 && r >= 1.0f && r <= 50.0f) { S.rate = r; changed = true; }
        } else if (!strcmp(word, "pad") && n >= 2 && a >= 0 && a < 65) {
            S.pad = a; changed = true;
        } else if (!strcmp(word, "steady") && n >= 2 && a >= -1 && a < N_LED) {
            S.steady_led = a; changed = true;
        } else if (!strcmp(word, "save")) {
            save_state();
        }
    }
    if (changed) apply_state();
    announce();
}

// ------------------------------------------------------------------ BLE
static int chr_access(uint16_t conn, uint16_t attr, struct ble_gatt_access_ctxt *ctxt, void *arg) {
    if (ctxt->op == BLE_GATT_ACCESS_OP_WRITE_CHR) {
        char buf[128] = {0};
        uint16_t len = 0;
        ble_hs_mbuf_to_flat(ctxt->om, buf, sizeof(buf) - 1, &len);
        buf[len] = 0;
        handle_command(buf);
        return 0;
    }
    if (ctxt->op == BLE_GATT_ACCESS_OP_READ_CHR) {
        char buf[160];
        state_text(buf, sizeof(buf));
        return os_mbuf_append(ctxt->om, buf, strlen(buf)) == 0 ? 0 : BLE_ATT_ERR_INSUFFICIENT_RES;
    }
    return BLE_ATT_ERR_UNLIKELY;
}

static const ble_uuid16_t SVC_UUID = BLE_UUID16_INIT(0xFFB0);
static const ble_uuid16_t CMD_UUID = BLE_UUID16_INIT(0xFFB1);
static const ble_uuid16_t STATE_UUID = BLE_UUID16_INIT(0xFFB2);
static uint16_t s_cmd_handle;
static const struct ble_gatt_svc_def SVCS[] = {
    {.type = BLE_GATT_SVC_TYPE_PRIMARY,
     .uuid = &SVC_UUID.u,
     .characteristics = (struct ble_gatt_chr_def[]){
         {.uuid = &CMD_UUID.u, .access_cb = chr_access, .flags = BLE_GATT_CHR_F_WRITE, .val_handle = &s_cmd_handle},
         {.uuid = &STATE_UUID.u, .access_cb = chr_access, .flags = BLE_GATT_CHR_F_READ | BLE_GATT_CHR_F_NOTIFY,
          .val_handle = &s_state_handle},
         {0}}},
    {0}};

static uint8_t s_addr_type;
static void advertise(void);

static int gap_event(struct ble_gap_event *event, void *arg) {
    switch (event->type) {
    case BLE_GAP_EVENT_CONNECT:
        if (event->connect.status == 0) s_conn = event->connect.conn_handle; else advertise();
        ESP_LOGI(TAG, "BLE connect status %d", event->connect.status);
        break;
    case BLE_GAP_EVENT_DISCONNECT:
        s_conn = BLE_HS_CONN_HANDLE_NONE;
        ESP_LOGI(TAG, "BLE disconnect");
        advertise();
        break;
    case BLE_GAP_EVENT_ADV_COMPLETE:
        advertise();
        break;
    default:
        break;
    }
    return 0;
}

static void advertise(void) {
    struct ble_hs_adv_fields f = {0};
    const char *name = ble_svc_gap_device_name();
    f.flags = BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP;
    f.name = (uint8_t *)name;
    f.name_len = strlen(name);
    f.name_is_complete = 1;
    f.uuids16 = (ble_uuid16_t[]){BLE_UUID16_INIT(0xFFB0)};
    f.num_uuids16 = 1;
    f.uuids16_is_complete = 1;
    if (ble_gap_adv_set_fields(&f) != 0) { ESP_LOGE(TAG, "adv fields failed"); return; }
    struct ble_gap_adv_params p = {.conn_mode = BLE_GAP_CONN_MODE_UND, .disc_mode = BLE_GAP_DISC_MODE_GEN,
                                   .itvl_min = BLE_GAP_ADV_ITVL_MS(200), .itvl_max = BLE_GAP_ADV_ITVL_MS(250)};
    int rc = ble_gap_adv_start(s_addr_type, NULL, BLE_HS_FOREVER, &p, gap_event, NULL);
    if (rc != 0 && rc != BLE_HS_EALREADY) ESP_LOGE(TAG, "adv start failed %d", rc);
}

static void on_sync(void) {
    ble_hs_util_ensure_addr(0);
    ble_hs_id_infer_auto(0, &s_addr_type);
    advertise();
    ESP_LOGI(TAG, "BLE advertising as %s", ble_svc_gap_device_name());
}

static void on_reset(int reason) { ESP_LOGW(TAG, "BLE host reset, reason %d", reason); }

static void host_task(void *arg) {
    nimble_port_run();
    nimble_port_freertos_deinit();
}

static void ble_start(void) {
    ESP_ERROR_CHECK(nimble_port_init());
    ble_hs_cfg.sync_cb = on_sync;
    ble_hs_cfg.reset_cb = on_reset;
    ble_svc_gap_init();
    ble_svc_gatt_init();
    ble_svc_gap_device_name_set("DBVF-Beacon");
    ESP_ERROR_CHECK(ble_gatts_count_cfg(SVCS));
    ESP_ERROR_CHECK(ble_gatts_add_svcs(SVCS));
    nimble_port_freertos_init(host_task);
}

// ------------------------------------------------------------------ button
static void button_task(void *arg) {
    int held = 0;
    bool was = false;
    while (1) {
        bool down = gpio_get_level(BUTTON_PIN) == 0;
        if (down) held += 20;
        else if (was) {
            if (held >= 1000) {
                uint8_t lv = (S.level[0] + 1) % N_LEVELS;
                for (int k = 0; k < N_LED; k++) S.level[k] = lv;
            } else if (held >= 40) {
                S.mode = (S.mode + 1) % N_MODES;
            }
            if (held >= 40) { apply_state(); save_state(); announce(); }
            held = 0;
        }
        was = down;
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

// ------------------------------------------------------------------ main
void app_main(void) {
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    load_state();
    s_lock = xSemaphoreCreateMutex();

    rmt_copy_encoder_config_t ec = {};
    ESP_ERROR_CHECK(rmt_new_copy_encoder(&ec, &s_copy));
    for (int k = 0; k < N_LED; k++) {
        rmt_tx_channel_config_t cfg = {
            .gpio_num = LED_PIN[k],
            .clk_src = RMT_CLK_SRC_DEFAULT,
            .resolution_hz = RES_HZ,
            .mem_block_symbols = 64,
            .trans_queue_depth = 2,
        };
        ESP_ERROR_CHECK(rmt_new_tx_channel(&cfg, &s_chan[k]));
    }
    gpio_config_t bcfg = {.pin_bit_mask = 1ULL << BUTTON_PIN, .mode = GPIO_MODE_INPUT, .pull_up_en = GPIO_PULLUP_ENABLE};
    ESP_ERROR_CHECK(gpio_config(&bcfg));

    apply_state();
    announce();
    ble_start();
    xTaskCreate(button_task, "beacon_button", 3072, NULL, 3, NULL);
}
