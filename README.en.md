# snapfxxker-os · 233 Firmware

[简体中文](README.md) · **English**

233 Firmware brings MultiACE, the custom 480×320 233 Screen, and a web dashboard to the **Snapmaker U1**. It builds on PAXX Extended Firmware and HelixScreen. With a four-port hub, one U1 can manage up to four Anycubic ACE units and 16 filament slots. Which features you can use depends on your ACE model, its firmware and driver, and how you run the filament tubes.

[Project site and UI preview](https://446599.github.io/snapfxxker-os/) · [Firmware releases](https://github.com/446599/snapfxxker-os/releases) · [Four-port Hub hardware](docs/233/ace-hub/) · [Report a problem](https://github.com/446599/snapfxxker-os/issues)

## Current versions

As of **December 2, 2026**:

| What | Version and testing | Download or details |
| --- | --- | --- |
| Latest release | `2.1.2-233-1902.38`. System tests and full-image readback passed | [Release notes and downloads](https://github.com/446599/snapfxxker-os/releases/tag/v2.1.2-233-1902.38) · [Build results](https://github.com/446599/snapfxxker-os/actions/runs/46882229029) |
| Previous public prerelease | `2.1.2-233-1902.28` | [Release notes and downloads](https://github.com/446599/snapfxxker-os/releases/tag/v2.1.2-233-1902.28) |
| Running on a printer | One test U1 is running `1902.37` with Klipper ready and all four ACE units online. Its installation started with the earlier build from commit `77ffd8b7`. | [Earlier .37 build](https://github.com/446599/snapfxxker-os/actions/runs/46833116430) |

Download the [full U1 firmware](https://github.com/446599/snapfxxker-os/releases/download/v2.1.2-233-1902.38/U1_233_2.1.2-233-1902.38_upgrade.bin) and its [checksum list](https://github.com/446599/snapfxxker-os/releases/download/v2.1.2-233-1902.38/SHA256SUMS.txt). The included `SOURCE_COMMIT.txt` identifies the source commit, and `SHA256SUMS.txt` lists the expected hash for each file.

- **1902.35** fixed the drying status and countdown on the touchscreen. Compatible ACE2K firmware can also turn a spool slowly and continuously while its slot inlet is empty. On a test printer, ACE 2 slot 1 dried at 45°C and the spool stopped and restarted as expected.
- **1902.36** shows **Cooling** (**正在冷却** in Chinese) when the ACE reports that it is cooling, then returns to standby.
- **1902.37** groups settings in one place, fixes progress reporting and batch material operations, and improves the display of the active boot slot and long filenames on phones. It can also restore the loaded indicator when an ACE reports its status late after startup. All nine software tests for that fix passed. A full printer restart with filament still loaded and a hands-on check of all 16 slots are still pending.
- **1902.38** brings these changes together in a public release with the standard ACE2K image. The release package passed software checks. Printer boot and single-slot spool rotation were checked on earlier builds.

## What you can do

- **On the touchscreen**, browse filament by ACE or toolhead in Chinese or English. See which slot is feeding a toolhead, load or unload one or more slots, swap filament, and start drying.
- **In the web dashboard**, follow a print, see the model preview, and check the camera and printer screen when available. You can skip individual models in jobs that support it. You can also adjust MultiACE settings, maintain the U1, and update an ACE.
- **In the filament controls**, send filament to a toolhead, pull it back into the ACE for reuse, or eject it completely. On supported ACE2K setups, the printer can learn where to park the filament during a normal load. Enter the material and color yourself or read a supported RFID tag.
- **With ACE Pro or ACE 2 Pro**, use the driver that matches the firmware on each unit, whether it runs stock firmware, OpenACE, or ACE2K. Check each unit separately in a mixed setup. Complete ejection and spool rotation are available on compatible hardware and firmware.

## 233 Screen gallery

These 480 × 320 screenshots come from the 233 Screen simulator, built from the `1902.37` screen source used in `1902.38`. Filament and print data are simulated. Click an image to see it at full size.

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

## Install and set up

1. **Prepare your U1.** Finish any print, loading or unloading operation, and drying cycle. Wait for the printer to finish moving. Back up `/home/lava/printer_data/config`, including `extended/multiace/ace_vars.cfg`, `extended/multiace/slot_overrides.json`, and `extended/helixscreen/settings.json` if they exist. Keep a U1 firmware file you know works.
2. **Download and check the files.** Get `U1_233_*_upgrade.bin` and `SHA256SUMS.txt` from the same build. Unzip any package downloaded from Actions. If you downloaded only the `.bin`, run `sha256sum <filename>` on Linux or `shasum -a 256 <filename>` on macOS and compare the result with that exact filename in the checksum list. To check all files at once, put them next to the checksum list and run:

   ```sh
   # Linux
   sha256sum -c SHA256SUMS.txt
   # macOS
   shasum -a 256 -c SHA256SUMS.txt
   ```

3. **Install from a USB drive.** Copy the checked `.bin` to the top level of a FAT32 drive and plug it into the U1. On the stock screen, go to **Settings → About → Firmware Version → Local Update**. On 233 Screen, open **Settings → System → Local firmware update** if that option is available. Confirm the version and keep the printer powered until it restarts. [U1 installation and rollback guide](docs/install.md)
4. **Check the installation.** Confirm the new version on the screen, then check that the web dashboard opens and Klipper is ready. On the same network, open `http://<printer-ip>/u1/`. If the dashboard includes local updates, go to **Settings (设置) → 固件更新、诊断与危险区 → U1 本地固件升级（.bin）**. Pick the file from USB or `/userdata/firmware`, confirm the version, and choose **开始升级 U1**. This updates the U1 system and applicable MCUs. Each ACE has its own firmware and update procedure.
5. **Set up MultiACE.** Open `http://<printer-ip>/firmware-config/` and look for **multiACE Integration** under **Snapmaker Components**. Enable it if needed and follow the reboot prompt. If you already run a standalone MultiACE service, save its configuration and stop that service before switching to the built-in integration. The original MultiACE web interface is still available at `http://<printer-ip>/multiace/`. [PAXX managed integration notes](docs/multiace.md)
6. **Check the hub and tubes.** Trace each hub cable to its ACE and each tube to the toolhead it feeds. If you set `hub_port_order`, J1 through J4 correspond to ACE 1 through ACE 4. Empty ports keep their numbers. Use your printer's own `/dev/serial/by-path/` entries and check them again if you move the hub to another USB port. Try one slot first. [Hub port numbering](https://github.com/446599/snapfxxker-os/blob/9c4800ae4351dc1e70450bbdba182f3ce85a44b2/bundles/full-system-1902/1902.9-HUB.md)

To switch languages on the touchscreen, go to **Settings → System → Language and time** and choose English or Simplified Chinese.

## How to use it

The steps below use `1902.38`. Older builds may have different menus.

### Save, load, and change filament

1. Open **Filament → By ACE** and choose the ACE and slot. To see the slots for a particular toolhead, switch to **By head**. Insert the filament and check that it appears in the slot you expect.
2. Open the slot's edit page, pick the material and color, and save. Close the page and open it again to check that your changes were saved. You can also scan a compatible RFID tag. Once the printer knows which slot is feeding the toolhead, the home screen can show its filament color.
3. Choose **Load filament**, check the target toolhead, and confirm. The slot lights up on the screen when loading completes. To switch filament on the same path, select the new slot and look for **Change filament**. Check the old slot, new slot, and toolhead before confirming. The printer pulls back the old filament, then loads the new one.
4. On compatible MultiACE setups, open **Settings (设置) → 多色与进退料** in the web dashboard and enable **自动测量 Bowden 管长** to measure the tube length automatically. Follow the prompt to restart Klipper when the printer is idle. After the first load, check that it saved the path. Then use **Unload head** to make sure the filament returns to the expected spot. Before trying a background swap during a print, make sure the parked toolhead can purge and test one filament path.

### Unload filament or remove a spool

| If you want to… | Choose | What you should see |
| --- | --- | --- |
| Keep the spool in the ACE for the next print | **Unload head** (web **退回 ACE**) | The filament tip clears the toolhead and any shared section of tubing, then stops inside the ACE or its dedicated tube. The ACE inlet still detects filament. |
| Take the spool out | **Exit ACE** (退出 ACE) | The filament clears the slot inlet so you can remove the spool. |

To work on several slots, tap **Multi** at the top right of the filament page. Check the slots and the preview before confirming. You can leave the progress page and return to it with **Active task**. If the printer cannot confirm the source or park position, or the filament stops moving, check where the tip actually is before continuing.

### Dry and rotate a spool

1. Open **Filament → By ACE → select a unit → Dry**. Set the temperature and time for your material, then start. The U1 accepts drying temperatures up to **65°C** in this build. The ACE may set a lower limit.
2. Open **Auto dry** to set up automatic drying for that ACE. You can also see its current status and remaining time. After drying stops, the fans may continue to run while the unit cools. The screen can show **Cooling** before it goes back to standby.
3. If your ACE firmware supports **Rotate empty slots**, turn it on before drying. Put the spool on the rollers and secure the filament tip outside the inlet so the spool can turn freely. Inserting filament or ending the drying cycle stops rotation for that slot. You can find the related settings on the web under **烘干与 ACE 硬件**.

### Follow a print and skip a model

1. At `http://<printer-ip>/u1/`, open **Overview (总览)** to see the current job alongside the camera and printer screen if those services are enabled. Go to **Print Jobs (打印任务) → 当前打印** for more detail and any available preview.
2. To skip an individual model, the sliced file must include object data. Open **Skip model (跳过模型)**, pick the model in the preview, and confirm. To sync filament colors to Snapmaker Orca, first check the saved colors and the slot each toolhead is using, then sync from the slicer.

### Optional: Update one ACE 2 Pro

1. In a build with the ACE update tool, open **Settings (设置) → 烘干与 ACE 硬件**. Wait until the ACE is idle. Check its hub port, device identity, current firmware, and the file you intend to install.
2. Select and stage the image. Run **试运行检查 (Dry Run)** and check that it detects the intended ACE. If the check passes, choose **开始单台烧写**. Wait for the ACE to reconnect, verify the firmware version, and test one slot.
3. The standard ACE2K test build for continuous spool rotation is `0.17.0-r2`. If the flasher cannot connect to the bootloader, check your board, firmware, and flasher. Some ACE 2 Pro bootloaders require 1,000,000 baud. [ACE2K bootloader issue](https://github.com/tobecwb/ace2k/issues/25) · [MultiACE flasher report](https://github.com/decay71/multiACE/issues/278)

## Troubleshooting and rollback

| If you see… | Check | Include when reporting |
| --- | --- | --- |
| An ACE is offline or numbered incorrectly | Power, hub cables, driver, port order, and the device on each port | U1 version, model and firmware of each ACE, and hub port |
| The loaded indicator is gone after a restart | Whether the slot was highlighted before restart, whether the toolhead still contains filament, and when the ACE reconnects | Toolhead, ACE and slot, steps to reproduce, timestamps, and Klipper logs |
| A saved material or color disappears | Reopen the slot and compare the web and touchscreen values | Where you edited it, which slot, what you saved, and what you see |
| Filament stops in the wrong place or a swap stalls | The action you chose, the actual source slot, where the tip stopped, and what the task reports | Source, target, exact error, time, and relevant logs |
| The fan keeps running after drying ends | Whether the ACE is cooling, along with its target temperature and remaining time | ACE firmware, time you stopped drying, and a screenshot |

To roll back your U1, use local update to install a U1 image you have verified or the [official Snapmaker U1 firmware](https://wiki.snapmaker.com/en/snapmaker_u1/firmware/release_notes). If you need to roll back an ACE, use an image verified for that unit. When you report a problem, include the build link or commit and remove passwords, tokens, and network credentials from any logs. [Open an issue](https://github.com/446599/snapfxxker-os/issues)

## Source, builds, and credits

| Component | What `1902.38` uses |
| --- | --- |
| U1 system | Snapmaker U1 stock firmware and [PAXX Extended Firmware](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware) |
| MultiACE | [decay71/multiACE 1.94](https://github.com/decay71/multiACE/commit/a23fa7d8ce1277b9d69ebb572dcb8061f692c8f2) with 233 changes, package `1.94-233.20261202-paxx.38` |
| 233 Screen | [HelixScreen](https://github.com/prestonbrown/helixscreen) adapted for the U1 touchscreen, package `1.2.0-233.20261202.1937` |
| ACE2K | [tobecwb/ace2k](https://github.com/tobecwb/ace2k) with 233 spool rotation support in `0.17.0-r2` |
| Other references | [ACE2-Open research](https://github.com/Simon-CR/ace2-pro-firmware-research) · [Filament-approximation license](bundles/233-dev.2/licenses/Filament-approximation.txt) |

The `1902.38` release reuses the `1902.37` touchscreen build. [Release source](https://github.com/446599/snapfxxker-os/tree/v2.1.2-233-1902.38) The [build workflow](https://github.com/446599/snapfxxker-os/blob/v2.1.2-233-1902.38/.github/workflows/u1_1938_public_release.yml) assembles the system from `bundles/full-system-1902/`, `providers/multiACE-1.94/`, `bundles/unified-web/`, and the touchscreen patches. To check exactly what went into a build, open `composition.json`, `screen-provenance.json`, and `rootfs-capacity.json` in the download. For earlier work, see the [native UI guide](docs/233/native-ui.md) and [upstream README](README.upstream.md).

Upstream copyright and licenses are preserved. [Repository license](LICENSE) · [MultiACE license](providers/multiACE/LICENSE) · [Screen and dependency licenses](bundles/native-ui/licenses/README.md)
