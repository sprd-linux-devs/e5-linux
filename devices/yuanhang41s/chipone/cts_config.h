#ifndef CTS_CONFIG_H
#define CTS_CONFIG_H

/** Driver version */
#define CFG_CTS_DRIVER_MAJOR_VERSION        1
#define CFG_CTS_DRIVER_MINOR_VERSION        2
#define CFG_CTS_DRIVER_PATCH_VERSION        8

#define CFG_CTS_DRIVER_VERSION              "v1.2.8-owrt"

/** Whether reset pin is used */
#define CFG_CTS_HAS_RESET_PIN

//#define CONFIG_CTS_I2C_HOST
#ifndef CONFIG_CTS_I2C_HOST
#ifndef CFG_CTS_HAS_RESET_PIN
#define CFG_CTS_HAS_RESET_PIN
#endif
#define CFG_CTS_SPI_SPEED_KHZ               6000
#endif

//#define CFG_CTS_FORCE_UP
#define CONFIG_GENERIC_HARDIRQS

/** Use firmware file in /lib/firmware via request_firmware() */
#define CFG_CTS_FIRMWARE_IN_FS
#ifdef CFG_CTS_FIRMWARE_IN_FS
#define CFG_CTS_FIRMWARE_FILENAME           "chipone_firmware_tongxingda.bin"
#define CFG_CTS_FIRMWARE_FILEPATH           "/lib/firmware/chipone_firmware_tongxingda.bin"
#endif /* CFG_CTS_FIRMWARE_IN_FS */

#define CFG_CTS_CHIP_NAME                   "ICNL9911C"

#define CFG_CTS_MAX_TOUCH_NUM               (10)

/* Use slot protocol (protocol B) */
#define CONFIG_CTS_SLOTPROTOCOL

#define CFG_CTS_UPDATE_CRCCHECK

/* Platform configurations */
#define CONFIG_CTS_PM_GENERIC

#define CFG_CTS_MAX_I2C_XFER_SIZE           (48u)
#define CFG_CTS_MAX_SPI_XFER_SIZE           (1400u)

#define CTS_FW_LOG_REDIRECT_SIGN            0x60
#define CTS_FW_LOG_BUF_LEN                  128

#define CFG_CTS_DEVICE_NAME                 "chipone-tddi"
#define CFG_CTS_DRIVER_NAME                 "chipone-tddi"

#ifdef CONFIG_OF
#define CONFIG_CTS_OF
#endif
#ifdef CONFIG_CTS_OF
#define CFG_CTS_OF_DEVICE_ID_NAME           "chipone-tddi"
#define CFG_CTS_OF_INT_GPIO_NAME            "chipone,irq-gpio"
#define CFG_CTS_OF_RST_GPIO_NAME            "chipone,rst-gpio"
#define CFG_CTS_OF_X_RESOLUTION_NAME        "chipone,x-res"
#define CFG_CTS_OF_Y_RESOLUTION_NAME        "chipone,y-res"
#endif /* CONFIG_CTS_OF */

#endif /* CTS_CONFIG_H */
