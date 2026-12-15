# 233 固件 2.2.0-233-223.1 预发布版

适用于 Snapmaker U1。**原厂底包为 Snapmaker U1 2.2.0.262**，构建时间标识为 `20261207151246`。

| 组成 | 版本与来源 |
| --- | --- |
| 原厂整机底包 | `U1_2.2.0.262_20261207151246_upgrade.bin` |
| 原厂 SHA-256 | `6e892f47564f5b08a43d0ba4c90fa380e43f283fbfa12d1a2767418252dcdcb5` |
| 233 集成基线 | [222.1 预发布版](https://github.com/446599/233/releases/tag/v2.2.0-233-222.1)，保留原有 233 服务 |
| [PAXX 扩展](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware) | 从 [233 1902.47](https://github.com/446599/233/releases/tag/v2.1.2-233-1902.47) 移植，原扩展基于 2.1.2.159。2.2.0 适配由 233 项目完成 |
| [MultiACE](https://github.com/decay71/multiACE/tree/4f6d38da124223007faaad899846fdd4a195c307) | 上游 v2.00，提交 `4f6d38da` |
| 233 Screen | 223，基于 [HelixScreen](https://github.com/prestonbrown/helixscreen)，已集成到整机包 |

## 下载和安装

下载 **`U1_233_2.2.0-233-223.1_upgrade.bin`**，核对下方校验值，通过 U1 本地升级入口安装。请先备份打印机配置和校准数据。无需单独安装屏幕，GitHub 自动生成的源码压缩包不能用于刷机。

使用四口 Hub 时，首次启动会在缺少映射时补入默认 J1 至 J4 路径，保留已有的 hub.json。旧版 233 用户升级后请先核对 MultiACE 配置、料路长度和喷头映射，再进料或打印。新版配置位于 `extended/233-official-200/extended/ace.cfg`，旧版自定义参数请逐项核对。

## 相比 222.1 的变化

- **开机自动恢复数据订阅**。部分 U1 在开机时先发出 Klipper 就绪通知，随后查询仍显示启动中，导致屏幕没有实时温度和设备状态。屏幕现在会自动复查并重新订阅。正常就绪通知仍会立即触发检查。无需为了恢复数据显示反复重启屏幕。
- **电机共振校准入口固定显示**。在「设置 → 校准中心」选择「电机共振校准」。旁边的「振动补偿」是另一项功能。即使设备能力列表尚未加载，也可以打开共振校准页查看连接情况。只有在取得有效状态、设备空闲且符合原有操作条件时才允许校准。
- 重试只涉及读取状态和建立订阅，不会重发进退料或校准指令。若 Klipper 本身报错，请按故障信息处理。

## 范围与验证

沿用 222.1 的 Moonraker、Klipper、PAXX、MultiACE 和 233 服务。此包不会更新 ACE 料盒固件。PAXX 配置服务的原有内存限制保持不变。

用相同的模拟响应回放启动时序，222 未能建立订阅，223 自动恢复。另测了就绪通知丢失、超时、连接切换和校准状态缺失。38 项自动化测试和 6 组手势回放通过。整机包已回拆，启动镜像、分区表和三个 MCU 文件与原厂一致。通过 ARM64 隔离安装和 508 份界面文件核对。

**实机验证范围**　问题依据 U1 启动日志定位。223 尚未在实机上刷入并冷启动，未运行电机共振校准。

**整机 BIN SHA-256** `1d0fa937f96a40bbceb65d6a099143390d332451f511ef023f4c0f1eb3ae075c`

## English

This U1 pre-release uses **Snapmaker U1 2.2.0.262** (build `20261207151246`) and 233 version 222.1. Screen 223 retries device discovery and status subscriptions when a Klipper ready event arrives before Moonraker reports readiness. It never replays motion commands. Motor resonance calibration remains visible under Settings → Calibration Center even while capabilities are loading. Starting calibration still requires a valid idle state.

Back up settings and calibration, verify the SHA-256 and install the **upgrade.bin** asset through the U1 local update menu. Check the MultiACE configuration and filament paths before printing. No ACE firmware is flashed. The original PAXX configuration service memory limit remains unchanged.

The startup race was reproduced and fixed in a C++ replay. The image passed unpacking and isolated ARM64 installation checks. Screen 223 and this full BIN have not been cold-booted on a physical U1. Motor calibration was not run.
