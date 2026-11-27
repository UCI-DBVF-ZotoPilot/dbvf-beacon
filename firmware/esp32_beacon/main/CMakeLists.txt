idf_component_register(SRCS "beacon_main.c"
                    INCLUDE_DIRS "."
                    REQUIRES bt esp_driver_gpio esp_driver_rmt nvs_flash)
