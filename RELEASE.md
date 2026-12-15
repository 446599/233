# 233 固件 2.2.0-233-222.1 预发布版

适用于 Snapmaker U1。**原厂底包为 Snapmaker U1 2.2.0.262**，构建时间标识为 `20261207151246`。

| 组成 | 版本与来源 |
| --- | --- |
| 原厂整机底包 | `U1_2.2.0.262_20261207151246_upgrade.bin` |
| 原厂 SHA-256 | `6e892f47564f5b08a43d0ba4c90fa380e43f283fbfa12d1a2767418252dcdcb5` |
| 233 集成基线 | [221.1 稳定版](https://github.com/446599/233/releases/tag/v2.2.0-233-221.1)，保留原有 233 服务 |
| [PAXX 扩展](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware) | 从 [233 1902.47](https://github.com/446599/233/releases/tag/v2.1.2-233-1902.47) 移植，原扩展基于 2.1.2.159。2.2.0 适配由 233 项目完成 |
| [MultiACE](https://github.com/decay71/multiACE/tree/4f6d38da124223007faaad899846fdd4a195c307) | 上游 v2.00，提交 `4f6d38da` |
| 233 Screen | 222，基于 [HelixScreen](https://github.com/prestonbrown/helixscreen)，已集成到整机包 |

## 下载和安装

下载 **`U1_233_2.2.0-233-222.1_upgrade.bin`**，核对下方校验值，通过 U1 本地升级入口安装。请先备份打印机配置和校准数据。无需单独安装屏幕，GitHub 自动生成的源码压缩包不能用于刷机。

使用四口 Hub 时，首次启动会在缺少映射时补入默认 J1 至 J4 路径，保留已有的 hub.json。旧版 233 用户升级后请先核对 MultiACE 配置、料路长度和喷头映射，再进料或打印。新版配置位于 `extended/233-official-200/extended/ace.cfg`，旧版自定义参数请逐项核对。

## 相比 221.1 的变化

- **顶盖控制** 在「控制 → 风扇」查看顶盖。识别后可选择循环、排风或关闭并调节转速。未识别时会提示检查供电和连接。
- **滑动防误触** 在列表上滑动后，抬手时不再触发沿途选项。手指从滑条开始纵向滚动时保留原数值，沿滑条拖动仍可调节。
- **原装送料器配色** 在「总览 → 喷头 → 耗材」点选色块或输入六位 HEX，核对材料后保存。仅适用于使用原装送料器的喷头。耗材页切换到「按喷头」可查看配置色，总览仅在确认到料后显示颜色。此操作不会改变供料来源。
- **放回当前喷头** 已挂载喷头的控制页新增放回选项。确认后工具头会移动，操作前请确保路径畅通。其他喷头仍可单独激活。

## 范围与验证

本次仅更新屏幕及版本信息。MultiACE、PAXX 和 233 服务沿用 221.1。此包不会更新 ACE 料盒固件，也不含针对个别料盒的编码器修正。PAXX 配置服务原有内存限制保持不变，已知的高负载下配置页连接失败问题仍可能出现。

整包已回拆，原厂启动镜像、分区表与三个 MCU 文件均比对一致。ARM64 隔离安装、Hub 映射初始化和保留检查、37 项自动化测试、6 组手势回放通过。屏幕程序与 508 份界面文件已核对。

在运行 207.1 的 U1 上单独部署了相同的 222 屏幕，验证了耗材色块、顶盖未识别提示、已挂载喷头的放回确认与取消，以及其他喷头的激活入口。**尚未实刷本次整机 BIN**。未实际移动喷头、驱动顶盖风扇或在原装送料器与 ACE 混用时实测改色。手势测试使用模拟输入。

**整机 BIN SHA-256** `1aa4ce9cbe162913a7b2f699bf0996281e3c719dcbfd1c68d4a2c83c27da9e5c`

## English

This U1 pre-release is based on **Snapmaker U1 2.2.0.262** (build `20261207151246`) and 233 stable 221.1. Screen 222 restores lid controls, reduces accidental taps and slider changes while scrolling, adds color editing for stock feeder nozzles and lets you confirm parking the mounted nozzle. MultiACE 2.00, PAXX and the 233 service are unchanged. This image does not flash ACE units. The existing PAXX settings service memory limit still applies.

Back up your configuration and calibration, verify the SHA-256 and install the **upgrade.bin** asset using the U1 local update menu. Check filament paths and nozzle assignments before printing.

The image passed unpacking and isolated ARM64 installation checks. The same screen was tested separately on a U1. A full flash and reboot of this BIN, physical parking, lid fan operation and mixed stock feeder color editing have not been tested.
