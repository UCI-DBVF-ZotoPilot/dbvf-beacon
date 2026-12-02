#include <stdio.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "driver/gpio.h"
#include "esp_log.h"

#define LED_PIN GPIO_NUM_32

static void led_task(void* arg) {
	int period_ms = *((int*) arg);
	int delay_ms = period_ms / 2;

	while (1) {
		// On
		gpio_set_level(LED_PIN, 1);
		vTaskDelay(pdMS_TO_TICKS(delay_ms));
		ESP_LOGI("LED_TASK", "Turned LED On");

		// Off
		gpio_set_level(LED_PIN, 0);
		vTaskDelay(pdMS_TO_TICKS(delay_ms));
		ESP_LOGI("LED_TASK", "Turned LED Off");
		
	}
}

void app_main(void) {
	ESP_ERROR_CHECK(gpio_reset_pin(LED_PIN));
	ESP_ERROR_CHECK(gpio_set_direction(LED_PIN, GPIO_MODE_OUTPUT));

	static int period_ms = 1000;

	BaseType_t led_task_result = xTaskCreate (
		led_task,
		"mock_ir_led_control",
		4096,
		&period_ms,
		5,
		NULL
	);

	if (led_task_result != pdPASS) {
		ESP_LOGE("MAIN", "Failed to create LED Task!");
		abort();
	}
}
