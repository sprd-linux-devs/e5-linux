# 远航41S 新屏批次：Chipone ICNL9911C（2026-12-01）

## 来源与边界

用户提供 `yuanhang41s-chipone-touch-driver.zip`，归档摘要和原始源码／固件摘要见
`devices/yuanhang41s/chipone/ORIGIN.json`。社区说明保留在 `README.community.md`。
模块声明 GPL，底层源自 Chipone/Motorola 的 TDDI 驱动；保留芯片通信、SRAM 下载和
CRC 校验代码。本仓库未使用归档中的预编译 `.ko`，从源码重建本机型完整内核和模块。

社区记录的实机是同兴达 ICNL9911C，hwid 0x991110、fwid 0x9954、固件 0x020A。
易快固件也在归档中，但不能将同兴达记录视为易快已验收。本次没有连接／部署用户机器。

这是触摸控制器适配。显示面板继续使用这台机器的实际设备树、原生 DSI／面板驱动，
不修改 GPIO 数字、屏幕大小、缩放、射频、充电或整机 suspend 策略。

## 实现与交付

- 旧 ST7123 和新 Chipone 同时保留。原厂 DT 在同一 SPI 节点列出多个 compatible，
  根据 `/chosen/bootargs` 中实际 `lcd_name` 选择控制器／屏幕供应商；不凭兼容列表
  的第一个字符串认定硬件。Chipone 未知供应商不默认套用同兴达固件，也不走 ST7123。
  无 LK 标签时允许标准 DT `firmware-name` 明确指定新控制器固件。
- 原始 community open 中的异步 firmware work 改为同步 SRAM 恢复。IRQ、固件、
  显示状态全部准备好后才注册 input，避免用户态打开尚未初始化的输入设备。
  仅向 SRAM 下载，不自动编程触摸 Flash；没有新增后台轮询。
- 输入 open／close、原生面板事件和系统 PM 使用现有 `sprd_touch_display` 状态层。
  用户禁用输入时不因亮屏自动开启；面板和系统各自解除阻止后才恢复，失败保留关闭
  状态供下次请求重试。停设备等待线程 IRQ 完成，再释放触点／写 SRAM／卸载资源。
- 保留 `ABS_X/Y`、MT direct 和 slot 报告，适配现有 libudev-zero/libinput。
  GPIO 获取错误／provider 延迟原样返回，不用无条件 fallback 吞掉 EPROBE_DEFER。
- 优先加载这台设备提取的 `chipone_firmware_<supplier>.bin`。缺失时加载名称空间
  `yuanhang41s/chipone_firmware_<supplier>.bin` 下的社区同型号默认固件；两份默认固件
  通过本机型 `CONFIG_EXTRA_FIRMWARE` 编入 Image，在 initramfs 早期和后续输入恢复
  都可用，不依赖旧版本 device-files.tar 是否已经采集新文件。固件保留到卸载，
  不在每次唤醒时依赖根文件系统重新加载。
- 驱动、头文件、固件、Kconfig、module-order 和根系统自启均在受控准备／staging
  路径中。完整包、普通更新和 kernel OTA 带同一套 Image／模块，不只热部署。
  新默认固件属于可更新的内核镜像；用户数据和本机提取文件保持分离。
- PC／Android Magisk 安装及专用采集脚本按实际屏幕处理旧固件要求；新 Chipone
  不再因缺少 `sitronix_firmware_huaying.dump` 拒绝安装。旧屏依旧检查其本机固件。
  普通更新的两条设备文件保留路径也加入两份本机 Chipone 文件。

## 离线验证

| 轮次 | 检查与结果 |
| --- | --- |
| 1 | 实际面板选择 C 函数：旧屏、同兴达、易快、缺少标签、未知供应商、其他参数中的误导字符串均通过 |
| 2 | 实际 input／显示恢复回调：100 轮面板掉电／SRAM 丢失／重新打开，恢复完成后才开放 IRQ |
| 3 | 原生显示与系统 PM 的嵌套顺序：所有者尚未恢复时不启动，解除后只恢复一次 |
| 4 | SRAM 下载失败／启动失败：返回错误、保持关闭，下次请求可恢复；首次 input open 失败不保留已开启状态 |
| 5 | 用户关闭输入后跨息屏和系统 PM，输入保持关闭；旧 ST7123 的六轮／100 周期原生回调回归也通过 |
| 6 | 两线程并发运行 2000 组显示／系统事件，真实共享状态锁串行化，结束及关闭状态正确 |
| 7 | 真实准备器连续运行两次保持幂等；真实 Magisk converter 覆盖三种屏幕、本机新固件缺失、旧固件缺失，保留校准数据并按屏幕正确验证 |
| 8 | init 的早期模块／固件测试 9 项通过；普通更新两条实际文件保留循环通过，包含本机 Chipone 文件；修正旧测试夹具未注入现有 storage helper 的问题，未为测试改变生产存储逻辑 |
| 9 | 远航41S 完整 Image／模块编译及配套验证通过；检查实际 Image 含两份完整默认固件，实际模块和 early module-order 含 chipone_tddi |
| 10 | 实际 E5 ext4 差分生成器／执行器：首次引入和后续更新均携带内核／早期与根模块／自启；两轮通过真实 rollback CLI 恢复，Wi-Fi、缩放／壁纸配置保留，模拟 Android 分区不变 |

内核最终任务：`20261201-133829-yh41s-chipone-final-kernel-86018`。
差分最终任务：`20261201-134228-yh41s-chipone-ota-final-678`。
测试用普通临时文件模拟 boot，不读写块设备，也不把离线回归称为硬件验收。

## 新批次待验收

同兴达／易快各自的实际触控、长按／滑动、自动息屏及短按唤醒、屏幕服务重启、
缩放保持和长时间运行。社区报告作为来源证据，本仓库仍需新批次实机确认。
