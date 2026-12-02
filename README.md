# snapfxxker-os · 233 固件

**简体中文** · [English](README.en.md)

233 固件让你在 **Snapmaker U1** 上使用 **Anycubic ACE** 多料盒。你可以直接在 **233 Screen** 上选槽、进退料、换料和烘干，也可以用浏览器查看打印进度、摄像头和机身屏幕。四通 Hub 最多可接四台四槽 ACE，共 16 个槽位。

[项目介绍与界面预览](https://446599.github.io/snapfxxker-os/) · [下载固件](https://github.com/446599/snapfxxker-os/releases) · [四通道 Hub 硬件资料](docs/233/ace-hub/) · [反馈问题](https://github.com/446599/snapfxxker-os/issues)

## 当前进度

以下是 **2026-12-02** 核对的版本。

| 版本 | 目前进度 | 下载与记录 |
| --- | --- | --- |
| `2.1.2-233-1902.38` | 最新正式发布，系统测试和整包回读已通过 | [发布说明与下载](https://github.com/446599/snapfxxker-os/releases/tag/v2.1.2-233-1902.38) · [构建记录](https://github.com/446599/snapfxxker-os/actions/runs/46882229029) |
| `2.1.2-233-1902.28` | 先前的公开预发布 | [发布说明与下载](https://github.com/446599/snapfxxker-os/releases/tag/v2.1.2-233-1902.28) |
| `1902.37` 实机 | 一台 U1 已启动，Klipper 就绪，四台 ACE 在线。安装记录从较早的 `77ffd8b7` 整包开始 | [最初的 .37 构建](https://github.com/446599/snapfxxker-os/actions/runs/46833116430) |

先下载[整机固件](https://github.com/446599/snapfxxker-os/releases/download/v2.1.2-233-1902.38/U1_233_2.1.2-233-1902.38_upgrade.bin)和[校验清单](https://github.com/446599/snapfxxker-os/releases/download/v2.1.2-233-1902.38/SHA256SUMS.txt)。包里的 `SOURCE_COMMIT.txt` 记录源码提交，`SHA256SUMS.txt` 用于核对每个文件。

- **1902.35** 修正手动烘干时的状态和剩余时间。在一台 U1 上实测了 ACE 2 槽 1 的 45°C 烘干和料盘持续慢转，也确认了旋转开关能让料盘停下再转。
- **1902.36** 停止烘干后，屏幕会跟随 ACE 的状态显示“正在冷却”（英文为 “Cooling”）。散热结束后回到待机。
- **1902.37** 把常用设置集中到统一网页，修复进退料进度和批量操作，同时修正网页里的系统启动槽显示，并让手机屏幕上的长文件名能换行。开机时如果 ACE 较晚才上线，系统会在状态到达后重新核对已装料信息。这项修复通过了 9 个软件测试，带料重启和全部 16 槽的完整实机测试仍待验证。
- **1902.38** 将上述功能整合为正式发布，随包提供标准 ACE2K 固件。正式包已通过软件检查，实机启动与单槽旋转验证来自前面的版本。

## 能做什么

- **在机身屏幕管理耗材。**233 Screen 支持中英文。你可以按 ACE 或喷头找料，编辑材料和颜色，查看哪个槽正在给喷头供料，并一次选中多个槽做批量操作。
- **在浏览器看打印。**统一网页可以看进度、模型预览、摄像头和机身屏幕。切片文件提供对象数据时，可以点选要跳过的模型。设置里还可以调 MultiACE 参数、维护 U1，以及为单台 ACE 更新固件。
- **按需要退料。**可以把料从喷头退回 ACE 留着下次用，也可以彻底退出 ACE 来取下料盘。兼容的 ACE2K 料路可以在进料时记录回退位置。设备支持相应标签时，也可以读 RFID。
- **接入不同的 ACE。**项目提供 ACE Pro 和 ACE 2 Pro 的驱动，覆盖相应的原厂、OpenACE 和 ACE2K 固件。混用时请逐台确认型号、驱动和固件版本。能否完整退出或旋转烘干，取决于该台料盒和固件。

## 233 Screen 双语截图

以下截图来自 480 × 320 的 233 Screen 模拟器，使用 `1902.38` 沿用的 `1902.37` 屏幕源码。画面中的耗材和打印任务是模拟数据。点击可查看原图。

| 简体中文 | English |
| --- | --- |
| <a href="docs/233/screen-gallery/zh-home.png"><img src="docs/233/screen-gallery/zh-home.png" width="320" alt="首页与喷头状态"></a><br>首页与喷头状态 | <a href="docs/233/screen-gallery/en-home.png"><img src="docs/233/screen-gallery/en-home.png" width="320" alt="Home and toolhead status"></a><br>Home and toolhead status |
| <a href="docs/233/screen-gallery/zh-materials.png"><img src="docs/233/screen-gallery/zh-materials.png" width="320" alt="按 ACE 浏览耗材"></a><br>按 ACE 浏览耗材 | <a href="docs/233/screen-gallery/en-materials.png"><img src="docs/233/screen-gallery/en-materials.png" width="320" alt="Browse filament by ACE"></a><br>Browse filament by ACE |
| <a href="docs/233/screen-gallery/zh-materials-head.png"><img src="docs/233/screen-gallery/zh-materials-head.png" width="320" alt="按喷头浏览耗材"></a><br>按喷头浏览耗材 | <a href="docs/233/screen-gallery/en-materials-head.png"><img src="docs/233/screen-gallery/en-materials-head.png" width="320" alt="Browse filament by toolhead"></a><br>Browse filament by toolhead |
| <a href="docs/233/screen-gallery/zh-slot-menu.png"><img src="docs/233/screen-gallery/zh-slot-menu.png" width="320" alt="料槽快捷菜单"></a><br>料槽快捷菜单 | <a href="docs/233/screen-gallery/en-slot-menu.png"><img src="docs/233/screen-gallery/en-slot-menu.png" width="320" alt="Slot quick menu"></a><br>Slot quick menu |
| <a href="docs/233/screen-gallery/zh-slot-edit.png"><img src="docs/233/screen-gallery/zh-slot-edit.png" width="320" alt="编辑耗材"></a><br>编辑耗材 | <a href="docs/233/screen-gallery/en-slot-edit.png"><img src="docs/233/screen-gallery/en-slot-edit.png" width="320" alt="Edit filament"></a><br>Edit filament |
| <a href="docs/233/screen-gallery/zh-color-picker.png"><img src="docs/233/screen-gallery/zh-color-picker.png" width="320" alt="颜色设置"></a><br>颜色设置 | <a href="docs/233/screen-gallery/en-color-picker.png"><img src="docs/233/screen-gallery/en-color-picker.png" width="320" alt="Color picker"></a><br>Color picker |
| <a href="docs/233/screen-gallery/zh-swap.png"><img src="docs/233/screen-gallery/zh-swap.png" width="320" alt="换料确认"></a><br>换料确认 | <a href="docs/233/screen-gallery/en-swap.png"><img src="docs/233/screen-gallery/en-swap.png" width="320" alt="Filament swap confirmation"></a><br>Filament swap confirmation |
| <a href="docs/233/screen-gallery/zh-dryer.png"><img src="docs/233/screen-gallery/zh-dryer.png" width="320" alt="烘干预设与空槽旋转"></a><br>烘干预设与空槽旋转 | <a href="docs/233/screen-gallery/en-dryer.png"><img src="docs/233/screen-gallery/en-dryer.png" width="320" alt="Drying presets and empty-slot rotation"></a><br>Drying presets and empty-slot rotation |
| <a href="docs/233/screen-gallery/zh-print.png"><img src="docs/233/screen-gallery/zh-print.png" width="320" alt="打印进度与模型预览"></a><br>打印进度与模型预览 | <a href="docs/233/screen-gallery/en-print.png"><img src="docs/233/screen-gallery/en-print.png" width="320" alt="Print progress and model preview"></a><br>Print progress and model preview |
| <a href="docs/233/screen-gallery/zh-control-overview.png"><img src="docs/233/screen-gallery/zh-control-overview.png" width="320" alt="控制总览"></a><br>控制总览 | <a href="docs/233/screen-gallery/en-control-overview.png"><img src="docs/233/screen-gallery/en-control-overview.png" width="320" alt="Controls overview"></a><br>Controls overview |
| <a href="docs/233/screen-gallery/zh-motion.png"><img src="docs/233/screen-gallery/zh-motion.png" width="320" alt="点动与坐标"></a><br>点动与坐标 | <a href="docs/233/screen-gallery/en-motion.png"><img src="docs/233/screen-gallery/en-motion.png" width="320" alt="Jog and coordinates"></a><br>Jog and coordinates |
| <a href="docs/233/screen-gallery/zh-controls.png"><img src="docs/233/screen-gallery/zh-controls.png" width="320" alt="风扇和顶盖空气模式"></a><br>风扇和顶盖空气模式 | <a href="docs/233/screen-gallery/en-controls.png"><img src="docs/233/screen-gallery/en-controls.png" width="320" alt="Fans and chamber air controls"></a><br>Fans and chamber air controls |
| <a href="docs/233/screen-gallery/zh-settings.png"><img src="docs/233/screen-gallery/zh-settings.png" width="320" alt="设置主页"></a><br>设置主页 | <a href="docs/233/screen-gallery/en-settings.png"><img src="docs/233/screen-gallery/en-settings.png" width="320" alt="Settings overview"></a><br>Settings overview |
| <a href="docs/233/screen-gallery/zh-display.png"><img src="docs/233/screen-gallery/zh-display.png" width="320" alt="显示设置"></a><br>显示设置 | <a href="docs/233/screen-gallery/en-display.png"><img src="docs/233/screen-gallery/en-display.png" width="320" alt="Display settings"></a><br>Display settings |
| <a href="docs/233/screen-gallery/zh-language.png"><img src="docs/233/screen-gallery/zh-language.png" width="320" alt="语言与时间"></a><br>语言与时间 | <a href="docs/233/screen-gallery/en-language.png"><img src="docs/233/screen-gallery/en-language.png" width="320" alt="Language and time"></a><br>Language and time |

## 安装与首次配置

1. **先备份。**确认机器是 Snapmaker U1。等打印、进退料和烘干结束后，备份 `/home/lava/printer_data/config`。这里包括已有的 MultiACE 配置、耗材记录和屏幕设置，例如 `extended/multiace/ace_vars.cfg`、`extended/multiace/slot_overrides.json` 和 `extended/helixscreen/settings.json`。也留一份当前可用的整机固件，方便回退。
2. **校验下载的文件。**下载同一版本、同一次构建的 `U1_233_*_upgrade.bin` 和 `SHA256SUMS.txt`。Actions 下载是 ZIP，要先解压。如果只下载了整机 `.bin`，在 Linux 用 `sha256sum 文件名`，在 macOS 用 `shasum -a 256 文件名`，再跟清单中同名文件的值比对。清单里的文件都下载齐了，可以在该目录一次校验。

   ```sh
   # Linux
   sha256sum -c SHA256SUMS.txt
   # macOS
   shasum -a 256 -c SHA256SUMS.txt
   ```

3. **用 U 盘升级。**把校验过的整机 `.bin` 放到 FAT32 U 盘根目录，插入 U1。原厂屏幕打开 **设置 → 关于 → 固件版本 → 本地更新**。233 Screen 如果有 **设置 → 系统 → 本地固件升级**，也可以从这里选文件。核对目标版本再确认，等机器自动重启，期间保持供电。[U1 安装与回退指南](docs/install.md)
4. **重启后先检查。**看版本号是否正确，屏幕是否亮起，网页能否打开，Klipper 是否就绪。同一局域网里的电脑或手机可以打开 `http://<打印机 IP>/u1/`。支持网页升级的版本也可以从 **设置 → 固件更新、诊断与危险区 → U1 本地固件升级（.bin）** 选择 U 盘或 `/userdata/firmware` 中的文件，确认版本后点 **开始升级 U1**。这个入口更新 U1 系统及升级包里的 U1 MCU。ACE 固件按料盒单独更新。
5. **确认 MultiACE 已启用。**打开 `http://<打印机 IP>/firmware-config/`，在 **Snapmaker Components** 中查看 **multiACE Integration**。如果尚未启用，打开这个选项并按提示重启。如果机器以前用的是独立安装的 MultiACE，先备份配置并停用旧实例，再打开固件自带的集成。原生 MultiACE 网页仍可从 `http://<打印机 IP>/multiace/` 打开。[PAXX 托管集成说明](docs/multiace.md)
6. **接好 Hub，再试一个槽。**沿线确认每个 Hub 插口接的是哪台 ACE，每个槽通向哪个喷头。要让 J1–J4 固定显示为 ACE 1–4，可在配置中设置 `hub_port_order`。没接设备的插口会保留编号。请用本机实际的 `/dev/serial/by-path/` 路径，换到 U1 的另一个 USB 口后再核对一次。接好后先试一台 ACE 的一个槽，确认走的是预期料路。[Hub 端口编号指南](https://github.com/446599/snapfxxker-os/blob/9c4800ae4351dc1e70450bbdba182f3ce85a44b2/bundles/full-system-1902/1902.9-HUB.md)

要切换触屏语言，打开 **设置 → 系统 → 语言与时间**，选择简体中文或 English。

## 使用教学

下面用 `1902.38` 举例。较早的版本可能没有其中一些入口。

### 改颜色、装料和换料

1. 在屏幕打开 **耗材 → 按 ACE**，选好料盒和槽位。也可以点 **按喷头**，从要用的喷头找对应的槽。插料后，确认界面显示有料的是这个槽。
2. 打开槽位的编辑页，选好材料和颜色再保存。退出页面重新进去，看改动是否还在。料卷带有兼容的 RFID 标签时，设备也可以读取标签。进料后可在首页看喷头对应的颜色。
3. 点 **装载耗材**，看清目标喷头再确认。装料成功后，供料槽会高亮。如果喷头已经装了料，同一料路上的另一个槽可能会显示 **换料**。确认旧槽、新槽和目标喷头，机器会先退旧料，再装新料。
4. 想让机器在进料时自动测管长，可以在统一网页 **设置 → 多色与进退料** 打开 **自动测量 Bowden 管长**。等机器空闲时按提示重启 Klipper。第一次装料成功后，检查是否有测量记录，再试一次 **从喷头退出**，确认料尖回到了预期位置。要用后台换料，还需确认喷头停靠时能安全排料，并先测通一条料路。

### 退回 ACE，还是完全退出？

| 你想做什么 | 点哪个按钮 | 料最后停在哪里 |
| --- | --- | --- |
| 把料从喷头退出来，下次继续用 | 屏幕 **从喷头退出**，或网页 **退回 ACE** | 料尖退出喷头和共用料管，回到 ACE 盒内或该槽的独立支管。ACE 入口仍有料 |
| 拿下料盘 | **退出 ACE** | 料丝完全退出该槽入口，可以取下料盘 |

要一次处理多个槽，点耗材页右上角的 **多选**。先看预览里的槽位和动作，再确认。关掉进度页后，可从 **当前任务** 回去继续看。如果机器提示耗材来源不明、料尖位置不确定或动作失败，先核对是哪一槽以及料实际停在哪里，再按提示恢复。

### 烘干和空槽旋转

1. 打开 **耗材 → 按 ACE → 选择料盒 → 烘干**。按耗材推荐的温度和时间设置，再启动。`1902.38` 的界面上限是 **65°C**，料盒有更低上限时以料盒为准。
2. 想按湿度自动烘干，可在 **自动烘干** 里设置。要确认哪台还在烘干，选中对应 ACE 查看状态和剩余时间。点停止后会先关加热，风扇继续散热。屏幕显示“正在冷却”时，等它回到待机即可。
3. 如果料盒支持 **空槽旋转**，把料盘放到滚轮上，把料尖固定在入口外，确认料盘能自由转动。打开旋转开关，再开始烘干。支持持续旋转的固件会让料盘慢慢转。插料或停止烘干后，该槽会停转。网页里的 **烘干与 ACE 硬件** 也可以调整相关设置。

### 在网页看打印和跳过模型

1. 打开 `http://<打印机 IP>/u1/`。**总览** 可以看当前任务，也可以打开摄像头和机身屏幕。想看详细进度或模型预览，进入 **打印任务 → 当前打印**。摄像头和屏幕画面需要在对应服务开启后才会显示。
2. 想跳过某个模型时，在支持对象排除的打印任务上点 **跳过模型**，在预览里选中它再确认。切片文件需要带有对象数据。要把颜色同步到 Snapmaker Orca，先在机器上保存槽位颜色，核对喷头使用的是这卷料，再到切片器里同步耗材。

### 有需要时，单独升级一台 ACE 2 Pro

1. 在提供刷写工具的版本中，打开统一网页 **设置 → 烘干与 ACE 硬件**。先确认这台 ACE 空闲，再核对 Hub 插口、设备身份、当前版本和准备刷入的固件。
2. 选好对应固件并暂存，先点 **试运行检查 (Dry Run)**。确认识别到正确料盒、通信检查通过，再点 **开始单台烧写**。等料盒重新上线，读到新版本后，先测一个槽。
3. `0.17.0-r2` 是支持持续旋转的 ACE2K 测试版。有些 ACE 2 Pro 主板需要用 **1,000,000 baud**（1 Mbps）与 Bootloader 通信。刷写器如果停在握手阶段，先核对主板和刷写工具支持的速率。[ACE2K Bootloader 问题](https://github.com/tobecwb/ace2k/issues/25) · [MultiACE 刷写器报告](https://github.com/decay71/multiACE/issues/278)

## 排查与回退

| 遇到的问题 | 可以先看什么 |
| --- | --- |
| ACE 离线或编号错了 | 确认料盒有电，Hub 线接在预期插口，再对照驱动、端口顺序和设备身份 |
| 重启后看不到已装料 | 对照重启前后的槽位高亮，看看喷头是否还有料、对应 ACE 何时上线 |
| 材料或颜色保存后消失 | 重进耗材页，看屏幕和网页是否都少了这条修改 |
| 退料没到预期位置，或换料停住 | 记下按的是哪个按钮、耗材来自哪个槽，以及料尖停在哪里 |
| 停止烘干后风扇还在转 | 看加热目标和剩余时间是否已清零。处于“正在冷却”时，风扇会继续散热 |

整机需要回退时，可以用保留的可用 U1 整包，也可以按本地升级流程安装官方固件。要回退一台 ACE，使用此前在该台料盒验证过的 MCU 镜像。[Snapmaker 官方 U1 固件](https://wiki.snapmaker.com/en/snapmaker_u1/firmware/release_notes)

反馈问题时，请附 U1 版本、构建链接或提交号。涉及进退料时，再附 ACE 型号和固件版本、Hub 插口、槽位、喷头、操作步骤与报错时间。截图和日志里的密码、令牌及网络凭据请先删去。[提交问题](https://github.com/446599/snapfxxker-os/issues)

## 源码、构建与致谢

下面是 `1902.38` 使用的组件。233 把这些组件适配到 U1 的机身屏幕、网页和多料盒工作流程中。

| 组件 | 来源与版本 |
| --- | --- |
| U1 系统 | Snapmaker U1 原厂系统与 [PAXX Extended Firmware](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware) |
| MultiACE | [decay71/multiACE 1.94](https://github.com/decay71/multiACE/commit/a23fa7d8ce1277b9d69ebb572dcb8061f692c8f2)，233 运行包为 `1.94-233.20261202-paxx.38` |
| 233 Screen | 基于 [HelixScreen](https://github.com/prestonbrown/helixscreen) 为 U1 定制，屏幕包为 `1.2.0-233.20261202.1937` |
| ACE2K | [tobecwb/ace2k](https://github.com/tobecwb/ace2k)，持续旋转测试版 `0.17.0-r2` 基于上游 `0.17.0` |
| 其他参考 | [ACE2-Open 研究](https://github.com/Simon-CR/ace2-pro-firmware-research) · [Filament-approximation 许可](bundles/233-dev.2/licenses/Filament-approximation.txt) |

`1902.38` 在 `build/u1-1938-public-release` 分支构建，沿用已构建的 `1902.37` 屏幕程序。想了解固件是怎么打包的，可以从 Actions 工作流看起。整包里的 `composition.json` 记了组件版本，`screen-provenance.json` 记了屏幕来源，`rootfs-capacity.json` 记了镜像回读结果。[构建分支](https://github.com/446599/snapfxxker-os/tree/v2.1.2-233-1902.38) · [构建流程](https://github.com/446599/snapfxxker-os/blob/v2.1.2-233-1902.38/.github/workflows/u1_1938_public_release.yml)

谢谢各上游项目和测试用户的贡献。各组件保留原有版权和许可。[仓库许可证](LICENSE) · [MultiACE 许可](providers/multiACE/LICENSE) · [屏幕及依赖许可](bundles/native-ui/licenses/README.md) · [原生界面构建说明](docs/233/native-ui.md) · [上游 README](README.upstream.md)
