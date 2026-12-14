# 233 固件 2.2.0-233-221.1 稳定版

适用于 Snapmaker U1。**原厂底包为 Snapmaker U1 2.2.0.262**，构建时间标识为 `20261207151246`。

| 组成 | 版本与来源 |
| --- | --- |
| 原厂整机底包 | `U1_2.2.0.262_20261207151246_upgrade.bin` |
| 原厂 SHA-256 | `6e892f47564f5b08a43d0ba4c90fa380e43f283fbfa12d1a2767418252dcdcb5` |
| 233 集成基线 | 2.2.0-233-207.1 移植，沿用 209.1 的配套 233 服务 |
| [PAXX 扩展](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware) | 从 [233 1902.47](https://github.com/446599/233/releases/tag/v2.1.2-233-1902.47) 移植，原扩展基于 2.1.2.159。2.2.0 适配由 233 项目完成 |
| [MultiACE](https://github.com/decay71/multiACE/tree/4f6d38da124223007faaad899846fdd4a195c307) | 上游 v2.00，提交 `4f6d38da` |
| 233 Screen | 221，基于 [HelixScreen](https://github.com/prestonbrown/helixscreen)，已集成到整机包 |

## 下载和安装

下载 **`U1_233_2.2.0-233-221.1_upgrade.bin`**，核对下方校验值，通过 U1 本地升级入口安装。请先备份打印机配置和校准数据。无需单独安装屏幕，GitHub 自动生成的源码压缩包不能用于刷机。

使用四口 Hub 时，首次启动会在缺少映射时补入默认 J1 至 J4 路径，保留已有的 hub.json。旧版 233 用户升级后请先核对 MultiACE 配置、料路长度和喷头映射，再进料或打印。新版配置位于 `extended/233-official-200/extended/ace.cfg`，旧版自定义参数请逐项核对。

## 本版变化

- 耗材页支持原页红框多选，底栏保留进料、从喷头退出、退出 ACE 和烘干。烘干按整盒设置。
- 多槽进退料一次确认，按 J 口、槽号依次执行。同一喷头选中多个进料槽时直接提示冲突，整批不会启动。执行期间请停留在耗材页。取消或离开会停止后续任务，已提交的动作仍由机器处理。
- 长度测量移到设置首页，常用微调键放到首屏。更新耗材颜色显示、烘干控制、风扇读数和电机共振校准入口。
- 只有在确认线头已回到 ACE 预装位且管内无残料时，才可清除已取消的测量记录。清除记录不会移动耗材。

## 验证范围

已回拆整机包，核对原厂启动镜像、分区表和三个 MCU 文件。通过 ARM64 隔离安装、首次补入 Hub 映射和保留已有映射测试。已在一台 U1 上验证相同的 221 屏幕程序，包括同喷头报错、跨四盒一次确认和取消。批量执行逻辑通过模拟回执测试。尚未在真机刷入并重启这个完整 BIN，也未实际执行多槽连续走料。

**整机 BIN SHA-256** `b59f37b1fb13bb31fbdc9f84c551eb5a5a5c9a3c70c3b6bfb1f9a745d56cdb56`

## English

**Stock base — Snapmaker U1 2.2.0.262**, build `20261207151246`. This community firmware ports the PAXX extensions from 233 1902.47 to the new stock base and includes upstream MultiACE v2.00 and HelixScreen-based 233 Screen 221.

Back up your settings and calibration. Verify and install the **upgrade.bin** asset through the U1 local update menu. Check the MultiACE settings, filament lengths and nozzle assignments before loading or printing. Existing Hub mappings are preserved.

Select slots in place and confirm once to process them in port and slot order. Loading multiple slots into one nozzle is rejected. Stay on the material page while the queue runs. Leaving or cancelling stops pending steps only.

The image passed unpacking and isolated ARM64 installation checks. The screen was tested on a U1 through the confirmation and cancellation steps. Physical batch feeding and a full flash and reboot of this exact BIN remain untested.
