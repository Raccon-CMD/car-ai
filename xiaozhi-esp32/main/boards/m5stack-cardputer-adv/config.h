#ifndef _BOARD_CONFIG_H_
#define _BOARD_CONFIG_H_

// Stack Chan Board configuration (using xiaozhi firmware)
// MCU: ESP32-S3
// Display: 320x240 LCD
// Audio: AW88298 (Speaker) + ES7210 (ADC)

#include <driver/gpio.h>

// Audio settings
#define AUDIO_INPUT_SAMPLE_RATE  24000
#define AUDIO_OUTPUT_SAMPLE_RATE 24000

// I2S Audio pins (Stack Chan)
#define AUDIO_I2S_GPIO_MCLK GPIO_NUM_0
#define AUDIO_I2S_GPIO_BCLK GPIO_NUM_34
#define AUDIO_I2S_GPIO_WS   GPIO_NUM_33
#define AUDIO_I2S_GPIO_DOUT GPIO_NUM_13
#define AUDIO_I2S_GPIO_DIN  GPIO_NUM_14

// I2C pins (Codec control)
#define AUDIO_CODEC_I2C_SDA_PIN  GPIO_NUM_12
#define AUDIO_CODEC_I2C_SCL_PIN  GPIO_NUM_11
#define AUDIO_CODEC_ES8311_ADDR  ES8311_CODEC_DEFAULT_ADDR
#define AUDIO_CODEC_PA_PIN       GPIO_NUM_NC

// Button (Stack Chan has 1 button)
#define BOOT_BUTTON_GPIO        GPIO_NUM_0
#define BUILTIN_LED_GPIO        GPIO_NUM_NC
#define VOLUME_UP_BUTTON_GPIO   GPIO_NUM_NC
#define VOLUME_DOWN_BUTTON_GPIO GPIO_NUM_NC

// Display ILI9342 320x240 (SPI)
#define DISPLAY_WIDTH   320
#define DISPLAY_HEIGHT  240
#define DISPLAY_MIRROR_X true
#define DISPLAY_MIRROR_Y true
#define DISPLAY_SWAP_XY false

#define DISPLAY_OFFSET_X  0
#define DISPLAY_OFFSET_Y  0

#define DISPLAY_SPI_MOSI_PIN GPIO_NUM_37
#define DISPLAY_SPI_SCLK_PIN GPIO_NUM_36
#define DISPLAY_SPI_CS_PIN   GPIO_NUM_3
#define DISPLAY_DC_PIN       GPIO_NUM_35
#define DISPLAY_RST_PIN      GPIO_NUM_NC  // Controlled by AW9523
#define DISPLAY_BACKLIGHT_PIN GPIO_NUM_NC  // Controlled by AXP2101
#define DISPLAY_BACKLIGHT_OUTPUT_INVERT false

// I2C devices
#define AXP2101_ADDR 0x34  // PMIC (backlight)
#define AW9523_ADDR  0x58  // IO expander (reset)
#define FT6336_ADDR  0x38  // Touch

// Keyboard - disabled (Stack Chan has no keyboard)
#define KEYBOARD_TCA8418_ADDR 0x00
#define KEYBOARD_INT_PIN      GPIO_NUM_NC

// IMU - disabled
#define IMU_BMI270_ADDR 0x00

// Battery monitoring - disabled
#define BATTERY_ADC_UNIT        ADC_UNIT_1
#define BATTERY_ADC_CHANNEL     ADC_CHANNEL_0
#define BATTERY_UPPER_RESISTOR  100000.0f
#define BATTERY_LOWER_RESISTOR  100000.0f
#define BATTERY_CHARGING_PIN    GPIO_NUM_NC

#endif // _BOARD_CONFIG_H_
