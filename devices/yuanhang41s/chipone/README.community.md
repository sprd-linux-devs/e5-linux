# ZTE 远航 41S (ZTE 7546N / yuanhang41s) Chipone ICNL9911C 触摸驱动适配包

本适配包用于修复中兴远航 41S（`yuanhang41s`）搭载 **同兴达（Tongxingda）** 或 **易快（Easyquick）** 二供屏（`Chipone ICNL9911C` SPI TDDI）在 OpenWrt（`6.18.54-yuanhang41s-bringup1`）下缺少触摸驱动、导致无直触输入设备并触发“屏幕状态同步失败”的问题。

---

## 一、问题原因

当前设备树节点 `spi1.0`（`zte-ts@0`）已包含 `compatible = "sitronix_ts", "chipone-tddi", "gcore,touchscreen"` 及对应的 `chipone,irq-gpio` / `chipone,rst-gpio` / 分辨率属性，但系统镜像中仅内置了 Sitronix（`st7123.ko`）驱动。

当机器实际屏幕为 `lcd_chipone_icnl9911c2_tongxingda_mipi_hdplus`（Chipone `ICNL9911C`，`hwid: 0x991110`，`fwid: 0x9954`）时，`st7123` 探测失败，内核没有注册 `INPUT_PROP_DIRECT` 触摸输入设备，导致 `/usr/libexec/t551m-screen-power` 报错 `screen-power devices: No such device`，前端提示“屏幕状态同步失败”。

---

## 二、目录结构

```text
yuanhang41s-chipone-touch-driver/
├── README.md                          # 本说明文档
├── chipone_tddi.ko                    # 已编译好的内核模块（适配 6.18.54-yuanhang41s-bringup1, aarch64, 含 BTF）
├── 62-chipone-tddi                    # OpenWrt 开机自动加载配置 (/etc/modules.d/)
├── chipone_firmware_tongxingda.bin    # 同兴达屏原厂触摸 SRAM 固件 (65392 字节, ver 0x020A)
├── chipone_firmware_easyquick.bin     # 易快屏原厂触摸 SRAM 固件 (65456 字节, ver 0x0233)
└── src/                               # 适配 Linux 6.18 的完整驱动源码与 Makefile/Kbuild
```

> 固件说明：两份 `.bin` 触摸固件提取自中兴远航 41S 原厂 Android `vendor_a` 分区，驱动在加载时会根据 `/chosen` 的 `bootargs`（`lcd_name`）自动选择对应供应商的固件（含 `easyquick` 时加载 `chipone_firmware_easyquick.bin`，否则默认加载 `chipone_firmware_tongxingda.bin`）。

---

## 三、用户快速安装（适用于 6.18.54-yuanhang41s-bringup1）

将本目录中的文件上传到 OpenWrt 设备（例如 `/tmp/`）后，在设备终端执行：

```sh
# 1. 安装原厂触摸固件
mkdir -p /lib/firmware
cp /tmp/chipone_firmware_tongxingda.bin /lib/firmware/
cp /tmp/chipone_firmware_easyquick.bin /lib/firmware/
chmod 644 /lib/firmware/chipone_firmware_*.bin

# 2. 安装内核模块与开机自启配置
cp /tmp/chipone_tddi.ko /lib/modules/6.18.54-yuanhang41s-bringup1/chipone_tddi.ko
chmod 644 /lib/modules/6.18.54-yuanhang41s-bringup1/chipone_tddi.ko
cp /tmp/62-chipone-tddi /etc/modules.d/62-chipone-tddi
chmod 644 /etc/modules.d/62-chipone-tddi

# 3. 立即加载模块并重启屏幕服务
/sbin/kmodloader
sleep 2
/etc/init.d/t551m-screen-power restart
/etc/init.d/e5-infoscreen restart
```

---

## 四、开发者集成说明（合入固件 / 源码编译）

驱动基于 Motorola 开源的 `chipone_tddi_mmi` 移植至 **Linux 6.18 (aarch64 / Clang+LLD)**，主要适配与修复如下：

1. **Linux 6.18 内核 API 适配**
   - 头文件 `<asm/unaligned.h>` 迁移为 `<linux/unaligned.h>`，移除与内核冲突的 `get_unaligned_le24/be24`、`put_unaligned_be24` 重复定义。
   - GPIO 从已移除的旧 `of_get_named_gpio` 全面迁移至 `gpiod` 接口（`devm_gpiod_get` / `gpiod_to_irq` / `gpiod_set_value_cansleep` / `gpiod_get_value_cansleep`）。
   - `struct spi_driver::remove` 签名适配为返回 `void`，卸载前先 `cancel_delayed_work_sync` / `cancel_work_sync`，避免竞态。
   - 移除 `struct spi_transfer` 中已废弃的 `.delay_usecs` 字段，SPI DMA 缓冲区增加 `____cacheline_aligned`。
   - 补充 `MODULE_DEVICE_TABLE(spi, cts_device_id_table)` 以支持热插拔与自动匹配。

2. **OpenWrt `libudev-zero` / `libinput` / `cage` 触控识别修复（关键）**
   - 与仓库内 `0028-tlsc6x-single-touch-axes.patch` 原理一致：OpenWrt 使用 `libudev-zero`，仅当设备同时声明单指坐标轴 `ABS_X` 和 `ABS_Y` 时才会标记 `ID_INPUT_TOUCHSCREEN=1`；原厂驱动只声明了 `ABS_MT_POSITION_X/Y`，会导致 `seatd`/`cage` 直接忽略 `/dev/input/eventX`。
   - 已在 `cts_platform.c` 中补齐 `ABS_X` / `ABS_Y` 范围声明、`input_mt_init_slots(..., INPUT_MT_DIRECT)` 以及 `input_mt_sync_frame()`。
   - 关闭了原厂 `CFG_CTS_FORCE_UP`（100ms 静止强制抬手超时），修复长按或慢速滑动断触问题。

3. **固件加载、SRAM 启动与 DRM 休眠唤醒兼容**
   - 移除 `filp_open` / `kernel_read` / `kern_path` 及 `MODULE_IMPORT_NS(VFS_internal_...)`，完全使用标准 `request_firmware()` 从 `/lib/firmware/` 加载。
   - 读取 `/chosen/bootargs` 自动区分同兴达与易快屏固件。
   - 将 `icnl9911c_sfctrl.xchg_sram_base` 修正为 `64 * 1024u`，并将 `cts_update_firmware()` 中进入 normal mode 的长度判断改为 `<= cts_dev->hwdata->sram_size`，解决原厂 `65392`/`65456` 字节固件因超过旧阈值 `(64 - 1) * 1024` 而不触发 `cts_enter_normal_mode()` 的问题。
   - 缩短 `fw_upgrade_work` 延迟至 `100ms`，修复 SRAM 内已存在同版本固件时跳过 `cts_start_device()` 的问题；并增加 `input_dev->open` 自检回调，兼容新版 DRM 息屏断电后 uninhibit 唤醒时自动重载 TDDI SRAM 固件。

4. **外部编译方式**
   在已准备好内核构建树与 Clang/LLVM 的环境中执行：
   ```sh
   make -C <kernel_build_dir> M=$(pwd)/src LLVM=1 modules
   ```
   （源码目录内的 `src/Makefile` 与 `src/Kbuild` 可直接用于树外编译，也可直接合入内核 `drivers/input/touchscreen/`。）

---

## 五、实机验证记录

- **测试设备**：ZTE 7546N (`yuanhang41s`)，面板 `lcd_chipone_icnl9911c2_tongxingda_mipi_hdplus`
- **测试内核**：`Linux 6.18.54-yuanhang41s-bringup1` (`aarch64`)
- **验证结果**：
  - `dmesg` 成功探测 `ICNL9911C`（`fwid: 9954`，`ver: 020a`，分辨率 `719x1599`），写入 `65392` 字节 SRAM 固件并 CRC 校验通过，进入 `SRAM-BOOT` 正常模式并 `Start device successfully`。
  - 注册直触输入节点 `chipone-tddi`（`PROP=2`，同时具备 `ABS_X`/`ABS_Y` 与 `ABS_MT_*`），确认 `seatd` 与 `cage` 均已正常打开对应 `/dev/input/eventX` 文件句柄。
  - `/usr/libexec/t551m-screen-power set 0` 返回 `0`，背光 `0`、`input4/inhibited=1`。
  - `/usr/libexec/t551m-screen-power set 120` 返回 `0`，背光 `120`、`input4/inhibited=0`。
  - 重启 `t551m-screen-power` 与 `e5-infoscreen` 后界面正常加载，日志无 `No such device` 及屏幕状态同步失败报错。
