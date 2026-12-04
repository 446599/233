#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SNMK format/data map follow tools/upfile by @paxx12 and @james-coder (2025).
"""Loopback companion for the U1 native screen. Uses existing multiACE and U1 installers."""

from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from idle_checks import require_idle, require_machine_idle

DECODE = bytes.fromhex(
    "00a2e90ede64ee12463be779a5805533323c0b7ececc5937019b4ec1ab1872119c5be58de80d699729d9c5af4a617a6339c6bcd092ae7fdd6c073ab991f7c7453440b52844e6cb4d3d9e942b60d22f3e67d652d3a8d4f81adaec707ca01d064f6e2db836f04322bdb4829deba45676e425159871c350497708fb4723aa8a20fcf68c85301ec962ba530ff257517b131f96c0357387dbb7a3ed905f9adce3e10a1b17ea41fe5826cd05c202886a9f9374e22a09ac815c1cf38bfa84a1d75dbe7538e0a62c2e6686ef5468b6a9f50cf9b3bf14b2fdbbd504f4a748f16d6b997d4bb0ad2195d1cfc424ca8eb18316df1910274c6f313f5a6578c8d803895e8f42ff"
)
ENCODE = bytes(DECODE.index(i) for i in range(256))
ROOTS = [Path(p) for p in ("/media", "/mnt", "/run/media", "/userdata/firmware")]
STORE = Path("/userdata/u1-interface/firmware")
INSTALLER = Path("/home/lava/bin/systemUpgrade.sh")
LOCK = threading.Lock()
STATE_LOCK = threading.RLock()
STATE = {"state": "idle", "pct": 0, "msg": "请选择本地固件", "error": ""}
PREPARED = {}
ACTIVE_PROCESS = None
BUSY = {"validating", "flashing", "reboot_pending", "recovery_required"}
# Local printer APIs must never inherit HTTP(S)_PROXY from the service environment.
# Keep this opener private so unrelated HTTP clients retain their proxy settings.
LOCAL_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
KLIPPY_SOCKET = Path("/home/lava/printer_data/comms/klippy.sock")
UPGRADE_HANDSHAKE = Path("/run/u1-native-upgrade")
CONTROL_SERVICES = {
    "moonraker": (Path("/etc/init.d/S61moonraker"), Path("/var/run/moonraker.pid"),
                  "/home/lava/moonraker/moonraker/moonraker.py"),
    "klipper": (Path("/etc/init.d/S60klipper"), Path("/var/run/klipper.pid"),
                "/home/lava/klipper/klippy/klippy.py"),
    "multiace": (Path("/etc/init.d/S98multiace-web"), Path("/tmp/multiace_web.pid"),
                 "uvicorn"),
}
UPGRADE_SCOPE = {
    "id": "u1-all",
    "installer_target": "all",
    "components": ["soc", "main_mcu", "toolhead_mcu_0", "toolhead_mcu_1",
                   "toolhead_mcu_2", "toolhead_mcu_3"],
    "description": "U1 主机系统、主控 MCU 及四个工具头 MCU；不更新 ACE 固件",
}


# The installed PAXX server is authoritative for available settings and values.
# These tables only arrange and translate the native screen's presentation.
PAXX_GROUPS = {
    "printing": "打印与调平",
    "materials": "耗材与识别",
    "camera": "摄像与录像",
    "motion": "运动与电机",
    "remote": "网络与远程",
    "interface": "界面与扩展",
    "maintenance": "维护与诊断",
    "updates": "固件更新",
}
PAXX_SOURCE_GROUPS = {
    "print_preferences": "printing",
    "camera": "camera",
    "tweaks": "motion",
    "remote_access": "remote",
    "web": "interface",
    "snapmaker_components": "interface",
    "troubleshooting": "maintenance",
    "monitoring_debugging": "maintenance",
}
PAXX_LABELS = {
    "bed_leveling_force": ("printing", "每次打印前调平"),
    "timelapse_force": ("printing", "强制延时摄影"),
    "object_processing": ("printing", "模型对象处理"),
    "rfid": ("materials", "耗材标签识别"),
    "spoolman": ("materials", "Spoolman 耗材库"),
    "spoolman_tag_store": ("materials", "耗材标签关联方式"),
    "filament_feeders": ("materials", "送料器配置"),
    "afc": ("materials", "AFC Lite 耗材管理"),
    "ace": ("materials", "multiACE 集成"),
    "multiace-upgrade": ("materials", "更新 multiACE 组件"),
    "camera-internal": ("camera", "内置摄像头"),
    "camera-internal-resolution": ("camera", "内置摄像头帧率"),
    "camera-usb": ("camera", "USB 摄像头"),
    "camera-usb-resolution": ("camera", "USB 摄像头画质"),
    "camera-rtsp": ("camera", "RTSP 视频流"),
    "max_speed": ("motion", "运动速度上限"),
    "tmc_autotune": ("motion", "TMC 驱动调优"),
    "tmc_reduce_current": ("motion", "降低 XY 电机电流"),
    "ssh": ("remote", "SSH 访问"),
    "vpn": ("remote", "Tailscale 远程连接"),
    "cloud": ("remote", "云端远程访问"),
    "remote-screen": ("remote", "远程屏幕"),
    "authorization": ("remote", "网页登录验证"),
    "web-frontend": ("interface", "网页界面"),
    "gui": ("interface", "触摸屏界面"),
    "firmware-config": ("interface", "PAXX 配置服务"),
    "chamber_heater": ("interface", "外接舱温加热器"),
    "klipper-metrics": ("maintenance", "运行指标导出"),
    "firmware-upgrade-channel": ("updates", "固件更新通道"),
    **{"toolhead%d" % i: ("maintenance", "工具头 %d 故障处理" % i)
       for i in range(1, 5)},
}
PAXX_OPTION_LABELS = {
    "Enabled": "启用", "Disabled": "关闭", "None": "关闭", "Normal": "正常",
    "External": "外部读卡器", "Snapmaker": "Snapmaker 原厂",
    "Paxx12": "Paxx12 驱动", "Fluidd": "Fluidd", "Mainsail": "Mainsail",
    "Tailscale": "Tailscale", "OctoEverywhere": "OctoEverywhere",
    "Force Full Mesh": "每次全床调平", "Force Adaptive Mesh": "每次自适应调平",
    "OpenRFID": "OpenRFID",
    "OpenRFID (force generic vendor)": "OpenRFID（通用品牌）",
    "Enabled (Force Generic Vendor)": "启用（通用品牌）",
    "Balanced": "均衡（实验）", "Aggressive": "激进（实验）",
    "Default": "默认送料器", "Stable (recommended)": "稳定版",
    "Testing (pre-releases)": "测试版", "Develop (bleeding edge)": "开发版",
    "Bypass Thermistor": "隔离故障温度传感器",
    "Bypass MCU (Disconnected)": "隔离断开的工具头主板",
    "Panda Breath": "Panda Breath（自动模式）",
    "Panda Breath (Manual mode)": "Panda Breath（手动模式）",
    "DragonBreath (Recommended)": "DragonBreath（推荐）",
    "BIQU PopStation mini": "BIQU PopStation mini（2000 mm 长料管）",
    "Card UIDs": "标签 UID 字段", "Spoolman native tags": "Spoolman 原生标签",
    "Native tags": "Spoolman 原生标签",
    "1920x1080 @ 30fps": "1080p · 30 fps", "1920x1080 @ 25fps": "1080p · 25 fps",
    "1920x1080 @ 15fps": "1080p · 15 fps", "1920x1080 @ 5fps": "1080p · 5 fps",
    "1280x720 @ 30fps": "720p · 30 fps", "1280x720 @ 25fps": "720p · 25 fps",
    "1280x720 @ 15fps": "720p · 15 fps", "1280x720 @ 5fps": "720p · 5 fps",
    "640x480 @ 30fps": "480p · 30 fps", "640x480 @ 25fps": "480p · 25 fps",
    "640x480 @ 15fps": "480p · 15 fps", "640x480 @ 5fps": "480p · 5 fps",
    "640x360 @ 30fps": "360p · 30 fps", "640x360 @ 25fps": "360p · 25 fps",
    "640x360 @ 15fps": "360p · 15 fps", "640x360 @ 5fps": "360p · 5 fps",
    # Raw value fallbacks
    "paxx12": "Paxx12 驱动", "snapmaker": "Snapmaker 原厂",
    "helixscreen": "233 原生界面", "fluidd": "Fluidd", "mainsail": "Mainsail",
    "octoeverywhere": "OctoEverywhere", "tailscale": "Tailscale",
    "popstation_mini": "BIQU PopStation mini（2000 mm 长料管）",
    "multiace": "启用 multiACE",
    "1080p30": "1080p · 30 fps", "1080p25": "1080p · 25 fps",
    "1080p15": "1080p · 15 fps", "1080p5": "1080p · 5 fps",
    "720p30": "720p · 30 fps", "720p25": "720p · 25 fps",
    "720p15": "720p · 15 fps", "720p5": "720p · 5 fps",
    "480p30": "480p · 30 fps", "480p25": "480p · 25 fps",
    "480p15": "480p · 15 fps", "480p5": "480p · 5 fps",
    "360p30": "360p · 30 fps", "360p25": "360p · 25 fps",
    "360p15": "360p · 15 fps", "360p5": "360p · 5 fps",
    "openrfid": "OpenRFID", "openrfid-generic": "OpenRFID（通用品牌）",
    "auto": "Panda Breath（自动模式）", "manual": "Panda Breath（手动模式）",
    "dragonbreath": "DragonBreath（推荐）", "force_generic": "启用（通用品牌）",
    "bypass_thermistor": "隔离故障温度传感器",
    "bypass_mcu": "隔离断开的工具头主板",
    "none": "关闭", "stock": "原厂默认", "enabled": "启用", "disabled": "关闭",
    "true": "启用", "false": "关闭", "default": "默认送料器",
    "external": "外部读卡器", "force": "每次全床调平", "adaptive": "每次自适应调平",
    "balanced": "均衡（实验）", "aggressive": "激进（实验）",
    "stable": "稳定版", "testing": "测试版", "develop": "开发版",
    "card_uids": "标签 UID 字段", "native": "Spoolman 原生标签",
}
PAXX_DESCRIPTIONS = {
    "bed_leveling_force": "控制是否在每次打印开始前强制执行热床网格调平。",
    "timelapse_force": "忽略原厂延时摄影开关，由切片调用 TIMELAPSE_* 宏强制录制。",
    "object_processing": "开启 Moonraker 对象预处理以支持自适应调平（大文件上传可能变慢，建议优先在切片中启用排除对象）。",
    "rfid": "设置耗材 RFID 标签的识别方式与读卡驱动。",
    "spoolman": "连接 Spoolman 服务以跟踪耗材消耗并管理料盘信息。",
    "spoolman_tag_store": "设置 SpoolLink 保存 RFID 标签与料盘关联关系的存储位置。",
    "filament_feeders": "选择送料器硬件方案，以匹配不同的预送料管路长度。",
    "afc": "启用 AFC Lite 多通道耗材管理宏（CHANGE_TOOL / LANE_UNLOAD）。",
    "ace": "启用或停用固件托管的 Anycubic ACE Pro / ACE 2 Pro multiACE 多色支持。",
    "multiace-upgrade": "将 multiACE 组件更新到当前固件绑定的版本。",
    "camera-internal": "选择内置 MIPI 摄像头的驱动程序。",
    "camera-internal-resolution": "设置内置摄像头的视频流帧率（分辨率固定为 1080p）。",
    "camera-usb": "启用或关闭外接 USB 摄像头视频流。",
    "camera-usb-resolution": "设置 USB 摄像头的分辨率与帧率（仅 paxx12 驱动支持）。",
    "camera-rtsp": "为内置摄像头开启 RTSP 推流（仅 paxx12 驱动支持）。",
    "max_speed": "实验性提高 XY 运动与换头速度上限（需先完成整机校准）。",
    "tmc_autotune": "优化 TMC2240 步进驱动参数，降低运行噪音并提升性能。",
    "tmc_reduce_current": "将 X/Y 电机运行电流从 1.2A 降至 1.0A，降低噪音与发热。",
    "ssh": "允许通过 SSH 远程登录打印机系统终端。",
    "vpn": "通过 Tailscale VPN 从外部网络安全连接打印机。",
    "cloud": "启用第三方云端远程访问服务（如 OctoEverywhere）。",
    "remote-screen": "允许通过浏览器实时查看并操作打印机触摸屏。",
    "authorization": "通过 Moonraker 账号密码保护 Fluidd 与固件配置页面。",
    "web-frontend": "在 Fluidd 与 Mainsail 之间选择默认网页控制台界面。",
    "gui": "选择 U1 触屏界面（233 原生界面或 Snapmaker 原厂界面）。",
    "firmware-config": "开启或关闭 PAXX 网页高级配置接口。",
    "chamber_heater": "集成 BIQU Panda Breath 舱温加热器或 DragonBreath 开源固件。",
    "klipper-metrics": "导出 Klipper 运行指标供 Prometheus 采集监控。",
    "firmware-upgrade-channel": "设置 PAXX 扩展固件在线更新通道（需使用 Snapmaker 云服务）。",
    **{
        "toolhead%d" % i: "当工具头 %d 故障时，临时隔离其热敏电阻或断开主板以便其余喷头继续使用。" % i
        for i in range(1, 5)
    },
}
PAXX_CONFIRM_TRANSLATIONS = {
    "Disabling will remove access to this page. Re-enabling requires editing extended2.cfg manually.":
        "关闭后将无法访问 PAXX 配置网页；如需重新开启，必须手动编辑 extended2.cfg。",
    "Enable authentication? A new admin user with random password will be created. You will need to log in to access Fluidd and Firmware Config. Note: This is experimental and only works with Fluidd. Mainsail does not support this feature.":
        "启用网页登录验证？系统将创建带随机密码的 admin 用户，后续访问 Fluidd 与固件配置均需登录。注意：此为实验性功能，仅支持 Fluidd，Mainsail 暂不支持。",
    "Disable authentication? Anyone on your network will be able to access the printer.":
        "关闭网页登录验证？关闭后同一网络下的任意设备均可直接访问打印机。",
    "Please read the relevant documentation for this feature. Bambu Lab and Creality spools are not enabled by default.":
        "启用前请先阅读相关说明文档。默认不会启用 Bambu Lab 和 Creality 料盘识别。",
    "Changing the firmware upgrade channel requires a reboot. Reboot now?":
        "更改固件更新通道需要重启设备。是否立即重启？",
    "Enable AFC Lite component? This adds support for multi-lane filament management with CHANGE_TOOL and LANE_UNLOAD macros. See documentation for details.":
        "启用 AFC Lite 组件？启用后将增加 CHANGE_TOOL 与 LANE_UNLOAD 多通道耗材管理宏，详情请查阅文档。",
    "Enable Spoolman integration? Enter the Spoolman server URL below.\n\nSpoolman tracks filament usage and lets you manage spool metadata from your web frontend.":
        "启用 Spoolman 集成？请在下方输入 Spoolman 服务器地址，用于记录耗材消耗与管理料盘元数据。",
    "Enable Spoolman integration with Force Generic Vendor? Enter the Spoolman server URL below.\n\nNon-Snapmaker filament vendors will be exposed to the U1 as Generic while Spoolman metadata and tracking remain unchanged.":
        "启用 Spoolman（强制通用品牌）？请在下方输入 Spoolman 服务器地址。非 Snapmaker 品牌将统一按通用耗材提供给 U1，Spoolman 数据与统计保持不变。",
    "Store card links in the card_uids spool field?\n\nWorks with every Spoolman version and every SpoolLink app. Links stored as Spoolman native tags are moved into card_uids and unlinked from Spoolman's Tags. Moonraker restarts.":
        "将 RFID 卡片关联保存在料盘的 card_uids 字段？兼容所有 Spoolman 版本，原原生标签中的关联会迁移到 card_uids，并重启 Moonraker。",
    "Store card links as Spoolman native NFC/RFID tags?\n\nNeeds Spoolman v0.27.0 or newer. Every card_uids link is moved to a native tag and cleared from card_uids, so apps that only read card_uids stop finding those spools: check the apps table in the Spoolman docs first. Moonraker restarts.":
        "将 RFID 卡片关联保存为 Spoolman 原生 NFC/RFID 标签？需要 Spoolman v0.27.0 或更高版本，迁移后会清空 card_uids 并重启 Moonraker。",
    "Set filament feeders to BIQU PopStation mini? This sets the preload length to 2000 mm on both feeders. Only use this if your feeders are installed in a PopStation mini. On a stock setup, filament may be pushed hard into the toolhead.":
        "确认将送料器设为 BIQU PopStation mini？这会将双侧预送料长度改为 2000 mm。仅在安装 PopStation mini 时使用，原装结构下可能导致耗材过度顶入喷头。",
    "Disable the managed Anycubic ACE integration? The package will be removed, the stock Klipper files will be restored on reboot, and persistent ACE configuration will be kept.":
        "停用固件托管的 Anycubic ACE 集成？系统将移除运行包并在重启后恢复原厂 Klipper 路径，同时保留持久化 ACE 配置。",
    "Enable experimental multiACE support? This requires ACE Pro or ACE 2 Pro hardware. PAXX will download and verify the provider version pinned to this firmware build, preserve stock Klipper files, and reboot to activate. Remove any standalone multiACE installation first to avoid conflicts.":
        "启用实验性 multiACE 支持？需连接 ACE Pro 或 ACE 2 Pro 硬件，设备将激活固件绑定的组件版本并重启生效。请先移除独立安装的 multiACE 以避免冲突。",
    "Force full bed mesh calibration before every print?":
        "确定在每次打印前强制执行全床网格调平吗？",
    "Force adaptive bed mesh calibration before every print? Falls back to full mesh when exclude_object is not active. Make sure to enable 'Exclude Object' in your slicer so Klipper receives object boundary data — without it, adaptive mesh always falls back to a full mesh.":
        "确定在每次打印前强制执行自适应调平吗？未启用切片“排除对象”时将自动回退为全床调平。",
    "Enable Moonraker object processing? Note: Enabling 'Exclude Object' in your slicer settings is preferred over this option. This can cause long processing times for large gcode files (> 100MB), delays when uploading files, and extended time stuck at 100% in Snapmaker Orca. Only enable if your slicer doesn't support exclude object.":
        "启用 Moonraker 对象预处理？注意：推荐在切片软件中开启“排除对象”。开启后处理 >100MB 的大型 G-code 耗时较长，可能导致上传延迟。",
    "Allow TIMELAPSE_START to bypass the Snapmaker timelapse preference? Your slicer must call TIMELAPSE_START, TIMELAPSE_TAKE_FRAME, and TIMELAPSE_STOP.":
        "允许 TIMELAPSE_START 绕过原厂延时摄影开关？切片中必须显式调用 TIMELAPSE_START、TIMELAPSE_TAKE_FRAME 和 TIMELAPSE_STOP。",
    "WARNING: EXPERIMENTAL. Raises XY velocity to 600 mm/s (stock 500), tool changes to 550 mm/s and dock grab to 30 mm/s.\nThis runs the printer past its rated limits. It increases wear on your printer and can cause print problems such as Z skipping, layer shifts, and ringing.\nOnly enable on a fully calibrated printer with tool changes already reliable at stock speeds. Set this back to Disabled if prints degrade.":
        "警告：实验性功能。将 XY 速度上限提升至 600 mm/s（原厂 500）、换头 550 mm/s、取放速度 30 mm/s。超出额定上限会加速磨损并可能引起丢步、错层或振纹，仅建议在充分校准的机器上开启。",
    "WARNING: EXPERIMENTAL — highest tier. Raises XY velocity to 750 mm/s (stock 500), tool changes to 700 mm/s and dock grab to 50 mm/s.\nThis runs the printer well past its rated limits. It increases wear on your printer and can cause print problems such as Z skipping, layer shifts, and ringing.\nOnly enable on a fully calibrated printer with tool changes already reliable at stock speeds. Drop back if prints degrade.":
        "警告：实验性最高档位。将 XY 速度上限提升至 750 mm/s（原厂 500）、换头 700 mm/s、取放速度 50 mm/s。远超额定限制，可能引发丢步、错层或振纹，请仅在完全校准的机器上谨慎启用。",
    "Enable TMC AutoTune? This optimizes TMC2240 driver settings for quieter operation and better performance. Monitor motor temperatures, print quality, and skipped steps during first use.":
        "启用 TMC AutoTune？该功能会优化 TMC2240 驱动以降低噪音与改善性能。首次使用请留意电机温升、打印质量与是否丢步。",
    "Enable TMC Reduced Current? This lowers X/Y motor current from 1.2A to 1.0A for quieter operation and less heat. Monitor motor temperatures and print quality after enabling.":
        "启用 TMC 降流模式？该模式会将 X/Y 电机电流从 1.2A 降至 1.0A 以减少发热和噪音，开启后请注意观察打印稳定性。",
}
PAXX_INPUT_LABELS = {
    "SPOOLMAN_URL": "Spoolman 服务器地址",
    "PANDA_BREATH_IP": "Panda Breath IP 地址",
    "DRAGONBREATH_IP": "DragonBreath 设备 IP 地址",
    "ACKNOWLEDGED": "输入 I UNDERSTAND 确认已阅读说明并理解风险",
}
PAXX_STATUS_TITLES = {
    "System Information": "系统信息",
    "WLAN Network": "无线网络",
    "Ethernet Network": "有线网络",
    "eMMC & Performance": "存储与性能",
    "Tailscale Network": "Tailscale 网络",
}
PAXX_STATUS_ITEM_LABELS = {
    "Base": "基础固件",
    "Version": "扩展版本",
    "Profile": "构建配置",
    "Active Firmware": "当前启动槽位",
    "Device Name": "设备名称",
    "SSID": "Wi-Fi 名称",
    "BSSID": "BSSID",
    "Signal": "信号强度",
    "IP": "IP 地址",
    "IP Address": "IP 地址",
    "MAC": "MAC 地址",
    "Speed": "速率",
    "Link": "连接状态",
    "Uptime": "运行时间",
    "Load Avg": "系统负载",
    "CPU Freq": "CPU 频率",
    "CPU Temp": "CPU 温度",
    "eMMC Pre-EOL": "eMMC 寿命预警",
    "eMMC Life Time": "eMMC 磨损度",
    "Status": "连接状态",
    "Hostname": "主机名",
}
PAXX_ACTION_CATEGORIES = {
    "troubleshooting": "诊断与排障",
    "recovery": "恢复与启动槽",
    "services": "后台服务",
    "system": "系统电源",
}
PAXX_ACTIONS_META = {
    "restart-klipper": {
        "label": "重启 Klipper 服务",
        "description": "重启 Klipper 运动控制固件服务。",
        "confirm": "确定要重启 Klipper 服务吗？当前打印或加热将被中断。",
        "requires_idle": True,
        "danger": False,
    },
    "restart-moonraker": {
        "label": "重启 Moonraker 服务",
        "description": "重启 Moonraker API 服务（网页与控制界面会短暂重连）。",
        "confirm": "确定要重启 Moonraker 服务吗？网页连接将短暂断开。",
        "requires_idle": False,
        "danger": False,
    },
    "reboot-system": {
        "label": "重启打印机系统",
        "description": "安全重启 U1 主机操作系统。",
        "confirm": "确定要重启打印机系统吗？请确保当前没有打印或加热任务。",
        "requires_idle": True,
        "danger": True,
    },
    "show-status": {
        "label": "检查 MCU 与系统版本状态",
        "description": "读取主控及各工具头 MCU 的固件版本与连接状态。",
        "confirm": "",
        "requires_idle": False,
        "danger": False,
    },
    "collect-logs": {
        "label": "收集系统诊断日志",
        "description": "打包生成系统诊断日志归档以便排查问题。",
        "confirm": "收集系统日志可能需要几分钟，且日志可能包含序列号与 Wi-Fi 名称等敏感信息，请勿公开分享。确定继续吗？",
        "requires_idle": False,
        "danger": False,
    },
    "tailscale-status": {
        "label": "查看 Tailscale 连接状态",
        "description": "显示当前 Tailscale 远程网络在线状态与分配 IP。",
        "confirm": "",
        "requires_idle": False,
        "danger": False,
    },
    "reset-extended-to-defaults": {
        "label": "重置扩展配置为默认值",
        "description": "清除全部 PAXX 扩展设置并重启恢复到默认配置状态。",
        "confirm": "危险操作：确定重置全部扩展设置为默认值并立即重启打印机吗？",
        "requires_idle": True,
        "danger": True,
    },
    "reset-to-backup-firmware": {
        "label": "恢复出厂/备份固件",
        "description": "清除扩展设置、切换至备份系统槽位并重启。",
        "confirm": "危险操作：确定清除扩展配置、切换回备份固件槽位并立即重启吗？",
        "requires_idle": True,
        "danger": True,
    },
    "switch-to-backup-firmware": {
        "label": "切换至备用系统启动槽",
        "description": "下次启动时从备用系统固件槽位引导。",
        "confirm": "危险操作：确定切换至备用系统启动槽并立即重启打印机吗？",
        "requires_idle": True,
        "danger": True,
    },
    "spoollink-retry-migration": {
        "label": "重试 Spoolman 标签迁移",
        "description": "将遗留的耗材标签关联迁移至当前所选 Spoolman 存储位置（将重启 Moonraker）。",
        "confirm": "确定迁移遗留的标签关联并重启 Moonraker 吗？",
        "requires_idle": True,
        "danger": False,
    },
}


def translate_option_label(raw_label, raw_value):
    if raw_label in PAXX_OPTION_LABELS:
        return PAXX_OPTION_LABELS[raw_label]
    if raw_value in PAXX_OPTION_LABELS:
        return PAXX_OPTION_LABELS[raw_value]
    return raw_label


def translate_confirm(raw_confirm):
    if not raw_confirm:
        return ""
    if raw_confirm in PAXX_CONFIRM_TRANSLATIONS:
        return PAXX_CONFIRM_TRANSLATIONS[raw_confirm]
    stripped = raw_confirm.strip()
    if stripped in PAXX_CONFIRM_TRANSLATIONS:
        return PAXX_CONFIRM_TRANSLATIONS[stripped]
    match = re.match(
        r"^Apply the faulty toolhead bypass to Toolhead (\d+)\?", stripped
    )
    if match:
        idx = match.group(1)
        return (
            f"确定对工具头 {idx} 启用热敏故障旁路？启用后将屏蔽该喷头的温度报错以便其余喷头继续运行，"
            "切勿对故障喷头进行加热或打印。"
        )
    match = re.match(
        r"^Apply the MCU bypass to Toolhead (\d+)\?", stripped
    )
    if match:
        idx = match.group(1)
        return (
            f"确定对工具头 {idx} 启用主板隔离？仅在该喷头主板损坏或线缆断开时使用。"
            "隔离后该喷头步进与加热完全失效，但打印机可正常开机使用其余喷头。"
        )
    if stripped.startswith("WARNING: Panda Breath significantly raises sustained enclosure temperatures"):
        mode = "手动" if "manual mode" in stripped.lower() else "自动"
        return (
            f"警告：启用 Panda Breath（{mode}模式）会显著提高腔体持续温度，加速电子元件和电机老化（通常不在保修范围内）。"
            "请务必先按文档加装主板主动散热、升级固件至 v1.0.3、为打印机与 Panda Breath 配置静态 DHCP，并在下方输入 I UNDERSTAND 与设备 IP。"
        )
    if stripped.startswith("WARNING: A chamber heater raises sustained enclosure temperatures"):
        return (
            "警告：启用 DragonBreath 开源固件会显著提高腔体温度，加速电子元件和电机老化且存在市电加热安全风险（无保修、切勿无人值守运行）。"
            "请先加装主板主动散热、完成设备刷写与静态 DHCP 配置，并在下方输入 I UNDERSTAND 与设备 IP。"
        )
    return raw_confirm


def paxx_auth_headers():
    headers = {}
    if os.environ.get("U1_PAXX_API_KEY"):
        headers["X-Api-Key"] = os.environ["U1_PAXX_API_KEY"]
    if os.environ.get("U1_PAXX_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["U1_PAXX_TOKEN"]
    return headers


def paxx_request(path, payload=None):
    """Use the authenticated nginx route, never the private 9091 backend."""
    base = os.environ.get(
        "U1_PAXX_API_URL", "http://127.0.0.1/firmware-config/api"
    ).rstrip("/")
    parsed = urlsplit(base)
    if (parsed.scheme not in ("http", "https")
            or parsed.hostname not in ("127.0.0.1", "localhost", "::1")
            or parsed.path != "/firmware-config/api"
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise ValueError("PAXX 地址必须是本机 nginx 的 /firmware-config/api")
    headers = {"Accept": "application/json", **paxx_auth_headers()}
    if payload is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        base + "/" + path,
        data=None if payload is None else json.dumps(payload).encode(),
        headers=headers,
        method="GET" if payload is None else "POST",
    )
    try:
        with LOCAL_HTTP.open(request, timeout=20 if payload is None else 180) as response:
            body = response.read().decode("utf-8", errors="replace")
            if payload is not None:
                return body
            try:
                return json.loads(body)
            except ValueError as exc:
                raise ValueError("PAXX 返回了无效数据，请检查高级模式与登录状态") from exc
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise ValueError("PAXX 需要登录，请配置有效的 API Key 或访问令牌") from exc
        raise ValueError("PAXX 请求失败（HTTP %d）" % exc.code) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ConnectionError("无法连接 PAXX，请确认高级模式、配置服务与网络状态") from exc


def firmware_settings():
    upstream = paxx_request("settings")
    if not isinstance(upstream, dict):
        raise ValueError("PAXX 设置数据格式不正确")
    settings = []
    used_groups = set()
    for source_group, source in upstream.items():
        if not isinstance(source, dict) or not isinstance(source.get("items"), list):
            raise ValueError("PAXX 设置分组格式不正确")
        for item in source["items"]:
            if not isinstance(item, dict) or not isinstance(item.get("options"), dict):
                raise ValueError("PAXX 设置选项格式不正确")
            setting_id = item.get("id")
            if not isinstance(setting_id, str):
                raise ValueError("PAXX 设置缺少标识")
            group, label = PAXX_LABELS.get(setting_id, (
                PAXX_SOURCE_GROUPS.get(source_group, "interface"),
                item.get("label", setting_id),
            ))
            options = []
            for value, raw_option in item["options"].items():
                if not isinstance(raw_option, dict):
                    raise ValueError("PAXX 设置选项格式不正确")
                raw_label = raw_option.get("label", str(value))
                inputs = []
                for raw_input in raw_option.get("inputs", []):
                    field = dict(raw_input)
                    field.setdefault("type", "text")
                    field.setdefault("required", True)
                    field["source_label"] = field.get("label", field.get("name", ""))
                    field["label"] = PAXX_INPUT_LABELS.get(field.get("name"), field["source_label"])
                    inputs.append(field)
                raw_confirm = raw_option.get("confirm") or ""
                options.append({
                    **raw_option,
                    "value": str(value),
                    "source_label": raw_label,
                    "label": translate_option_label(raw_label, str(value)),
                    "source_confirm": raw_confirm,
                    "confirm": translate_confirm(raw_confirm),
                    "hidden": bool(raw_option.get("hidden", False)),
                    "inputs": inputs,
                })
            raw_description = item.get("description") or ""
            settings.append({
                "id": setting_id, "group": group, "source_group": source_group,
                "label": label, "source_label": item.get("label", setting_id),
                "description": PAXX_DESCRIPTIONS.get(setting_id, raw_description),
                "source_description": raw_description,
                "help_url": item.get("help_url") or "",
                "current": str(item.get("current", "")),
                "hidden": bool(item.get("hidden", False)),
                # PAXX does not expose restart impact in its settings schema.
                "requires_idle": True, "options": options,
            })
            if not item.get("hidden", False):
                used_groups.add(group)
    return {
        "available": True, "source": "paxx",
        "groups": [{"id": group, "label": label}
                   for group, label in PAXX_GROUPS.items() if group in used_groups],
        "settings": settings,
    }


def firmware_setting(data, setting_id):
    return next((item for item in data["settings"] if item["id"] == setting_id), None)


def update_firmware_setting(payload):
    if not isinstance(payload, dict):
        raise ValueError("设置请求必须为 JSON 对象")
    if not LOCK.acquire(blocking=False):
        raise ValueError("另一项设备操作正在进行，请等待完成")
    try:
        if STATE["state"] in BUSY:
            raise ValueError("固件升级正在进行")
        setting = firmware_setting(firmware_settings(), payload.get("id"))
        if setting is None or setting["hidden"]:
            raise ValueError("当前固件没有开放此设置，请刷新页面")
        selected = next((option for option in setting["options"]
                         if option["value"] == payload.get("value") and not option["hidden"]), None)
        if selected is None:
            raise ValueError("当前固件不支持此选项，请刷新页面")
        if selected["confirm"] and payload.get("confirm") is not True:
            raise ValueError("请先阅读并确认此选项的说明")
        inputs = payload.get("inputs", {})
        if not isinstance(inputs, dict):
            raise ValueError("额外设置必须为 JSON 对象")
        field_names = {field["name"] for field in selected["inputs"]}
        if set(inputs) - field_names:
            raise ValueError("包含此选项不接受的输入字段")
        for field in selected["inputs"]:
            value = inputs.get(field["name"], "")
            if not isinstance(value, str) or not value:
                raise ValueError("请填写：" + field["label"])
            if field.get("regex") and not re.match(field["regex"], value):
                raise ValueError("输入格式不正确：" + field["label"])
        machine_idle()
        path = "settings/%s/%s" % (quote(setting["id"], safe=""), quote(selected["value"], safe=""))
        try:
            output = paxx_request(path, inputs)
        except ConnectionError:
            return {"ok": False, "state": "unverified", "id": setting["id"],
                    "message": "连接已中断，尚未确认设置结果；请重连后刷新，勿重复提交",
                    "output": ""}
        errors = [line.strip() for line in output.splitlines()
                  if re.match(r"\s*(?:ERROR\b|Error:|Traceback \(most recent call last\))", line)]
        if errors:
            return {"ok": False, "state": "failed", "id": setting["id"],
                    "error": errors[-1], "message": "PAXX 未能应用此设置", "output": output}
        if "SUCCESS: Setting updated successfully" not in output.splitlines():
            return {"ok": False, "state": "unverified", "id": setting["id"],
                    "message": "PAXX 未返回完成结果，请刷新确认当前设置", "output": output}
        try:
            updated = firmware_setting(firmware_settings(), setting["id"])
        except (ConnectionError, ValueError):
            updated = None
        if updated is None or updated["current"] != selected["value"]:
            return {"ok": False, "state": "unverified", "id": setting["id"],
                    "current": updated["current"] if updated else None,
                    "message": "操作已返回，等待重连后确认实际生效值", "output": output}
        return {"ok": True, "state": "applied", "id": setting["id"],
                "current": updated["current"], "setting": updated,
                "message": "设置已应用并读回确认", "output": output}
    finally:
        LOCK.release()


def json_request(url, data=None, method=None, headers=None, timeout=20):
    req = urllib.request.Request(
        url,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json", **(headers or {})},
        method=method,
    )
    try:
        with LOCAL_HTTP.open(req, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("detail", str(exc))
        except (ValueError, AttributeError):
            detail = str(exc)
        raise ValueError(str(detail)) from exc


def web(path, data=None, method=None, timeout=20):
    return json_request("http://127.0.0.1:7126/api/" + path, data, method, timeout=timeout)


def moonraker_request(path, data=None, method=None, timeout=5):
    return json_request(
        "http://127.0.0.1:7125/" + path.lstrip("/"),
        data=data,
        method=method,
        headers=paxx_auth_headers(),
        timeout=timeout,
    )


def moonraker_gcode(script, timeout=10):
    return moonraker_request(
        "printer/gcode/script",
        data={"script": script},
        method="POST",
        timeout=timeout,
    )


MATERIAL_PROGRESS_LOCK = threading.Lock()
MATERIAL_PROGRESS_TTL = 0.35
MATERIAL_PROGRESS_CACHE = {"ts": 0.0, "data": None}


def _is_lower_hex(value, size):
    return (
        isinstance(value, str)
        and len(value) == size
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _invalidate_material_progress_cache():
    with MATERIAL_PROGRESS_LOCK:
        MATERIAL_PROGRESS_CACHE["ts"] = 0.0
        MATERIAL_PROGRESS_CACHE["data"] = None


def _synthesize_dryers(web_state, mr_ace):
    existing = web_state.get("dryers") if isinstance(web_state, dict) else None
    if isinstance(existing, list):
        return [dict(row) for row in existing if isinstance(row, dict)]
    mr_existing = mr_ace.get("dryers") if isinstance(mr_ace, dict) else None
    if isinstance(mr_existing, list):
        return [dict(row) for row in mr_existing if isinstance(row, dict)]

    units = []
    if isinstance(mr_ace, dict) and isinstance(mr_ace.get("aces"), list):
        units = mr_ace["aces"]
    elif isinstance(web_state, dict) and isinstance(web_state.get("aces"), list):
        units = web_state["aces"]
    if not units:
        top_dryer = None
        active_idx = 0
        if isinstance(mr_ace, dict) and isinstance(mr_ace.get("dryer_status"), dict):
            top_dryer = mr_ace["dryer_status"]
            active_idx = mr_ace.get("active_device", 0)
        elif isinstance(web_state, dict) and isinstance(web_state.get("dryer"), dict):
            top_dryer = web_state["dryer"]
            active_idx = web_state.get("active_device", 0)
        if top_dryer is not None:
            units = [{"idx": active_idx, "dryer_status": top_dryer}]

    rows = []
    for pos, unit in enumerate(units):
        if not isinstance(unit, dict):
            continue
        ace_idx = unit.get("idx", pos)
        if not isinstance(ace_idx, int) or isinstance(ace_idx, bool) or not 0 <= ace_idx <= 3:
            continue
        dryer = unit.get("dryer_status") if isinstance(unit.get("dryer_status"), dict) else unit.get("dryer")
        if not isinstance(dryer, dict):
            continue
        d_status = str(dryer.get("status") or "").strip().lower()
        if d_status in ("stop", "idle", ""):
            continue
        raw_state = str(dryer.get("state") or d_status).strip().lower()
        if raw_state in ("starting", "warming", "drying", "venting", "stopping", "error", "unknown"):
            phase = raw_state
        elif raw_state in ("heating", "heat", "preheating"):
            phase = "warming"
        elif dryer.get("fault"):
            phase = "error"
        else:
            phase = "drying"
        cycle_id = dryer.get("cycle_id")
        if not _is_lower_hex(cycle_id, 32):
            cycle_id = hashlib.md5(("ace-dryer-%d" % ace_idx).encode()).hexdigest()
        msg = str(dryer.get("message") or "").strip()
        if not msg:
            fault = str(dryer.get("fault") or "").strip()
            if fault:
                msg = fault
            else:
                parts = []
                try:
                    target_temp = int(float(dryer.get("target_temp") or 0))
                    if target_temp > 0:
                        parts.append("目标 %d°C" % target_temp)
                except (TypeError, ValueError):
                    pass
                try:
                    remain_s = int(float(dryer.get("remain_time") or 0))
                    if remain_s > 0:
                        parts.append("剩余 %d 分钟" % max(1, (remain_s + 59) // 60))
                except (TypeError, ValueError):
                    pass
                msg = " · ".join(parts) if parts else "正在烘干"
        rows.append({
            "ace": ace_idx,
            "cycle_id": cycle_id,
            "phase": phase,
            "message": msg,
        })
    return rows


def _synthesize_calibration(web_state, mr_ace, cal_state=None):
    for source in (web_state, mr_ace):
        if isinstance(source, dict) and isinstance(source.get("path_calibration"), dict):
            return dict(source["path_calibration"])
    cal = None
    for candidate in (
        cal_state,
        web_state.get("calibration") if isinstance(web_state, dict) else None,
        mr_ace.get("calibration") if isinstance(mr_ace, dict) else None,
    ):
        if isinstance(candidate, dict) and candidate:
            cal = candidate
            break
    if not isinstance(cal, dict):
        return {}
    state_name = str(cal.get("stage") or cal.get("state") or "").strip().lower()
    if state_name in ("", "idle", "complete", "cancelled", "error"):
        return {}
    task_id = cal.get("task_id")
    if not task_id and cal.get("session_id"):
        task_id = "cal-%s" % cal["session_id"]
    if not task_id:
        return {}
    version = cal.get("version")
    if version is None:
        version = cal.get("session_id", 0)
    try:
        version = int(version)
    except (TypeError, ValueError):
        version = 0
    return {
        "task_id": str(task_id),
        "version": version,
        "stage": str(cal.get("stage") or cal.get("state") or "running"),
        "active": bool(cal.get("active", True)),
        "message": str(cal.get("error") or cal.get("message") or cal.get("state") or "料管校准进行中"),
    }


def _build_material_progress():
    web_state = {}
    mr_ace = {}
    cal_state = None
    try:
        candidate = web("state", timeout=1.5)
        if isinstance(candidate, dict) and "error" not in candidate and candidate.get("klippy") != "disconnected":
            web_state = candidate
    except Exception:
        web_state = {}

    # Always query Moonraker ace status if multiACE state is missing/disconnected
    # or lacks per-unit dryer_status/slot_action details.
    need_mr = (
        not web_state
        or "slot_action" not in web_state
        or not isinstance(web_state.get("aces"), list)
    )
    if need_mr:
        try:
            mr = moonraker_request("printer/objects/query?ace", timeout=1.5)
            candidate_ace = mr.get("result", {}).get("status", {}).get("ace")
            if isinstance(candidate_ace, dict):
                mr_ace = candidate_ace
        except Exception:
            mr_ace = {}

    if (
        not isinstance(web_state.get("path_calibration"), dict)
        and not (isinstance(web_state.get("calibration"), dict) and web_state["calibration"])
        and not (isinstance(mr_ace.get("calibration"), dict) and mr_ace["calibration"])
    ):
        try:
            candidate_cal = web("calibration", timeout=1.5)
            if isinstance(candidate_cal, dict):
                cal_state = candidate_cal
        except Exception:
            cal_state = None

    primary = web_state or mr_ace

    raw_slot_action = None
    for source in (web_state, mr_ace):
        if isinstance(source.get("slot_action"), dict) and source["slot_action"]:
            raw_slot_action = dict(source["slot_action"])
            break
    slot_action = raw_slot_action if isinstance(raw_slot_action, dict) else {}

    raw_tag_op = None
    for source in (web_state, mr_ace):
        if isinstance(source.get("tag_op"), dict) and source["tag_op"]:
            raw_tag_op = dict(source["tag_op"])
            break
    tag_op = raw_tag_op if isinstance(raw_tag_op, dict) else {}
    if tag_op.get("busy") and isinstance(tag_op.get("tasks"), list) and tag_op["tasks"]:
        first_task = tag_op["tasks"][0]
        if isinstance(first_task, dict):
            tag_op.setdefault("ace", first_task.get("ace", -1))
            tag_op.setdefault("slot", first_task.get("slot", -1))
            if not tag_op.get("seq"):
                tag_op["seq"] = first_task.get("seq", 1) or 1

    # material_operation.cpp requires a 16-char lowercase hex slot_action.epoch
    # whenever slot_action or tag_op carries an actionable operation.
    has_slot_task = (
        slot_action.get("kind") in ("insert", "eject", "recover")
        and isinstance(slot_action.get("seq"), int)
        and slot_action.get("seq", 0) > 0
    )
    has_tag_task = (
        tag_op.get("kind") in ("read", "insert")
        and isinstance(tag_op.get("seq"), int)
        and tag_op.get("seq", 0) > 0
        and (
            bool(tag_op.get("busy"))
            or (
                isinstance(tag_op.get("result"), dict)
                and tag_op["result"].get("seq") == tag_op.get("seq")
            )
        )
    )
    if (has_slot_task or has_tag_task) and not _is_lower_hex(slot_action.get("epoch"), 16):
        slot_action["epoch"] = "0000000000000001"

    feeds = []
    for source in (web_state, mr_ace):
        if isinstance(source.get("feeds"), list):
            feeds = [dict(f) for f in source["feeds"] if isinstance(f, dict)]
            break

    paths = []
    for source in (web_state, mr_ace):
        if isinstance(source.get("paths"), list):
            paths = [dict(p) for p in source["paths"] if isinstance(p, dict)]
            break

    unload_all = {}
    for source in (web_state, mr_ace):
        if isinstance(source.get("unload_all"), dict):
            unload_all = dict(source["unload_all"])
            break

    unload_all_active = bool(
        web_state.get("unload_all_active")
        if "unload_all_active" in web_state
        else mr_ace.get("unload_all_active", False)
    )
    swap_in_progress = bool(
        web_state.get("swap_in_progress")
        if "swap_in_progress" in web_state
        else mr_ace.get("swap_in_progress", False)
    )

    return {
        "slot_action": slot_action,
        "tag_op": tag_op,
        "path_calibration": _synthesize_calibration(web_state, mr_ace, cal_state),
        "dryers": _synthesize_dryers(web_state, mr_ace),
        "feeds": feeds,
        "paths": paths,
        "unload_all": unload_all,
        "unload_all_active": unload_all_active,
        "swap_in_progress": swap_in_progress,
        "available": bool(primary),
    }


def material_progress():
    now = time.monotonic()
    with MATERIAL_PROGRESS_LOCK:
        cached = MATERIAL_PROGRESS_CACHE["data"]
        if cached is not None and (now - MATERIAL_PROGRESS_CACHE["ts"]) < MATERIAL_PROGRESS_TTL:
            return json.loads(json.dumps(cached))
    fresh = _build_material_progress()
    with MATERIAL_PROGRESS_LOCK:
        MATERIAL_PROGRESS_CACHE["ts"] = time.monotonic()
        MATERIAL_PROGRESS_CACHE["data"] = fresh
    return json.loads(json.dumps(fresh))


def material_stop(payload):
    if not isinstance(payload, dict):
        raise ValueError("停止请求必须为 JSON 对象")
    kind = str(payload.get("kind") or "").strip().lower()
    if kind not in {"dry", "calibration", "unload_all", "insert", "eject", "recover", "rfid"}:
        raise ValueError("不支持的材料停止操作类型")
    _invalidate_material_progress_cache()

    try:
        if kind == "dry":
            ace = payload.get("ace")
            if isinstance(ace, bool) or not isinstance(ace, int) or not 0 <= ace <= 3:
                raise ValueError("ACE 编号无效")
            moonraker_gcode("ACE_STOP_DRYING ACE=%d" % ace)
            return {"cancelled": True, "message": "已发送停止 ACE %d 烘干指令" % (ace + 1)}

        if kind == "calibration":
            try:
                cal = web("calibration", timeout=2.0)
            except Exception:
                cal = {}
            if isinstance(cal, dict) and (cal.get("calibration_unload") or {}).get("active"):
                web("calibration/unload-cancel", {}, timeout=5.0)
                return {"cancelled": True, "message": "已发送取消料管校准预卸载指令"}
            try:
                web("calibration/action", {"action": "cancel"}, timeout=5.0)
                return {"cancelled": True, "message": "已发送取消料管校准指令"}
            except Exception:
                try:
                    web("calibration/unload-cancel", {}, timeout=5.0)
                    return {"cancelled": True, "message": "已发送取消料管校准预卸载指令"}
                except Exception:
                    moonraker_gcode("ACE_CALIBRATION_CANCEL")
                    return {"cancelled": True, "message": "已发送取消料管校准指令"}

        if kind == "unload_all":
            moonraker_gcode("ACE_UNLOAD_ALL_CANCEL")
            return {"cancelled": True, "message": "已请求在当前喷头完成后停止全部卸载"}

        task_id = payload.get("task_id") or payload.get("id")
        if isinstance(task_id, str) and task_id:
            try:
                res = web("material/batch/stop", {"task": task_id}, timeout=5.0)
                accepted = bool(isinstance(res, dict) and res.get("accepted", True))
                return {
                    "cancelled": accepted,
                    "message": "已请求停止料路任务" if accepted else "当前状态不可取消",
                }
            except Exception as exc:
                return {"cancelled": False, "message": str(exc)}

        if kind in ("insert", "eject", "recover"):
            try:
                moonraker_gcode("ACE_SLOT_EJECT_STOP")
                return {"cancelled": True, "message": "已发送停止槽位操作指令"}
            except Exception as exc:
                return {"cancelled": False, "message": str(exc)}

        # kind == "rfid"
        try:
            moonraker_gcode("ACE_TAG_READ_CANCEL")
            return {"cancelled": True, "message": "已请求取消 RFID 识别"}
        except Exception as exc:
            return {"cancelled": False, "message": str(exc)}
    except ValueError:
        raise
    except Exception as exc:
        return {"cancelled": False, "message": str(exc)}


def _read_text_if_exists(path, default=""):
    p = Path(path)
    try:
        return p.read_text().strip() if p.exists() else default
    except OSError:
        return default


def _cmdline_active_slot():
    cmdline = _read_text_if_exists("/proc/cmdline", "")
    match = re.search(r"(?:android_slotsufix|slot_suffix)=_([abAB])", cmdline)
    if match:
        return match.group(1).upper()
    return ""


def _parse_active_slot(raw_status):
    slot = _cmdline_active_slot()
    if slot:
        return slot
    version_items = (raw_status.get("version") or {}).get("items") or []
    for item in version_items:
        if isinstance(item, dict) and item.get("label") == "Active Firmware" and item.get("value"):
            return str(item["value"]).strip()
    return ""


def _parse_uptime(raw_status):
    mmc_items = (raw_status.get("mmc") or {}).get("items") or []
    for item in mmc_items:
        if isinstance(item, dict) and item.get("label") == "Uptime" and item.get("value"):
            return str(item["value"]).strip()
    raw_uptime = _read_text_if_exists("/proc/uptime", "")
    if raw_uptime:
        try:
            seconds = int(float(raw_uptime.split()[0]))
            days, rem = divmod(seconds, 86400)
            hours, rem = divmod(rem, 3600)
            minutes = rem // 60
            return "%dd %dh %dm" % (days, hours, minutes)
        except (ValueError, IndexError):
            pass
    return ""


def _translate_status_panels(raw_status, active_slot=""):
    translated = {}
    if not isinstance(raw_status, dict):
        return translated
    for key, section in raw_status.items():
        if not isinstance(section, dict):
            continue
        source_title = str(section.get("title") or key)
        items = []
        for item in section.get("items") or []:
            if not isinstance(item, dict):
                continue
            source_label = str(item.get("label") or "")
            value = item.get("value", "")
            if source_label == "Active Firmware" and active_slot:
                value = active_slot
            items.append({
                "label": PAXX_STATUS_ITEM_LABELS.get(source_label, source_label),
                "source_label": source_label,
                "value": value,
            })
        translated[key] = {
            "title": PAXX_STATUS_TITLES.get(source_title, source_title),
            "source_title": source_title,
            "hidden": bool(section.get("hidden", False)),
            "items": items,
        }
    return translated


def system_overview():
    available = True
    error = ""
    raw_status = {}
    try:
        upstream = paxx_request("status")
        if not isinstance(upstream, dict):
            raise ValueError("PAXX 状态数据格式不正确")
        raw_status = upstream
    except (ConnectionError, ValueError) as exc:
        available = False
        error = str(exc)

    current_version = _read_text_if_exists("/etc/FULLVERSION", "unknown") or "unknown"
    build_version = _read_text_if_exists("/etc/BUILD_VERSION", "")
    try:
        kernel = os.uname().release
    except Exception:
        kernel = ""

    slot = _parse_active_slot(raw_status)
    return {
        "available": available,
        "error": error,
        "current_version": current_version,
        "build_version": build_version,
        "active_slot": slot,
        "kernel": kernel,
        "uptime": _parse_uptime(raw_status),
        "status": _translate_status_panels(raw_status, active_slot=slot),
        "upgrade_status": status(),
    }


def system_actions():
    upstream = paxx_request("actions")
    if not isinstance(upstream, dict):
        raise ValueError("PAXX 系统动作数据格式不正确")
    categories = []
    actions = []
    for cat_id, group in upstream.items():
        if not isinstance(group, dict) or not isinstance(group.get("items"), list):
            raise ValueError("PAXX 系统动作分组格式不正确")
        source_cat_label = str(group.get("label") or cat_id)
        cat_label = PAXX_ACTION_CATEGORIES.get(cat_id, source_cat_label)
        has_visible = False
        for item in group["items"]:
            if not isinstance(item, dict):
                raise ValueError("PAXX 系统动作格式不正确")
            action_id = item.get("id")
            if not isinstance(action_id, str) or not action_id:
                raise ValueError("PAXX 系统动作缺少标识")
            meta = PAXX_ACTIONS_META.get(action_id, {})
            source_label = str(item.get("label") or action_id)
            source_desc = item.get("description") or ""
            raw_confirm = item.get("confirm", False)
            if isinstance(raw_confirm, str):
                source_confirm = raw_confirm
                confirm_text = meta.get("confirm") or translate_confirm(raw_confirm)
            elif raw_confirm is True:
                source_confirm = source_label
                confirm_text = meta.get("confirm") or ("确定要执行「%s」吗？" % meta.get("label", source_label))
            else:
                source_confirm = ""
                confirm_text = meta.get("confirm", "")
            danger = bool(meta.get("danger", False))
            requires_idle = bool(meta.get("requires_idle", danger))
            hidden = bool(item.get("hidden", False))
            if not hidden:
                has_visible = True
            actions.append({
                "id": action_id,
                "category": cat_id,
                "category_label": cat_label,
                "source_category_label": source_cat_label,
                "label": meta.get("label", source_label),
                "source_label": source_label,
                "description": meta.get("description") or source_desc,
                "source_description": source_desc,
                "confirm": confirm_text,
                "source_confirm": source_confirm,
                "danger": danger,
                "requires_idle": requires_idle,
                "background": bool(item.get("background", False)),
                "download_file": item.get("download_file"),
                "help_url": item.get("help_url") or "",
                "hidden": hidden,
            })
        if has_visible:
            categories.append({"id": cat_id, "label": cat_label, "source_label": source_cat_label})
    return {
        "available": True,
        "source": "paxx",
        "categories": categories,
        "actions": actions,
    }


def run_system_action(payload):
    if not isinstance(payload, dict):
        raise ValueError("操作请求必须为 JSON 对象")
    action_id = payload.get("id")
    if not isinstance(action_id, str) or not action_id:
        raise ValueError("缺少系统操作标识")
    if payload.get("confirm") is not True:
        raise ValueError("请先确认执行此系统操作")

    with device_operation():
        catalog = system_actions()
        action = next(
            (item for item in catalog["actions"] if item["id"] == action_id and not item["hidden"]),
            None,
        )
        if action is None:
            raise ValueError("当前固件不支持此系统操作，请刷新页面")
        if action["requires_idle"]:
            machine_idle()
        path = "action/" + quote(action_id, safe="")
        try:
            output = paxx_request(path, {})
        except ConnectionError:
            return {
                "ok": False,
                "state": "unverified",
                "id": action_id,
                "message": "操作已提交但连接已中断，请等待服务恢复后刷新确认",
                "output": "",
            }
        errors = [
            line.strip()
            for line in output.splitlines()
            if re.match(r"\s*(?:ERROR\b|Error:|Traceback \(most recent call last\))", line)
        ]
        if errors:
            return {
                "ok": False,
                "state": "failed",
                "id": action_id,
                "error": errors[-1],
                "message": "PAXX 未能完成此系统操作",
                "output": output,
            }
        if not any(line.strip().startswith("SUCCESS: Completed successfully") for line in output.splitlines()):
            return {
                "ok": False,
                "state": "unverified",
                "id": action_id,
                "message": "PAXX 未返回完成确认，请刷新检查结果",
                "output": output,
            }
        return {
            "ok": True,
            "state": "completed",
            "id": action_id,
            "message": "已完成：" + action["label"],
            "output": output,
            "download_file": action.get("download_file"),
        }


def scan_files(roots=ROOTS):
    files = []
    for root in roots:
        if not root.is_dir():
            continue
        base = root.resolve()
        for parent, dirs, names in os.walk(base, followlinks=False):
            dirs[:] = sorted(
                d
                for d in dirs
                if not d.startswith(".") and not (Path(parent) / d).is_symlink()
            )
            if len(Path(parent).relative_to(base).parts) >= 4:
                dirs[:] = []
            for name in sorted(names):
                path = Path(parent) / name
                if path.suffix.lower() != ".bin" or path.is_symlink():
                    continue
                try:
                    path.resolve().relative_to(base)
                    if path.is_file():
                        files.append(
                            {
                                "path": str(path),
                                "name": name,
                                "size": path.stat().st_size,
                            }
                        )
                except (OSError, ValueError):
                    continue
                if len(files) >= 128:
                    return files
    return files


def checked_block(raw, checksum_offset):
    if len(raw) < checksum_offset + 2:
        raise ValueError("固件头不完整")
    block = bytearray(raw.translate(DECODE))
    expected = struct.unpack_from(">H", block, checksum_offset)[0]
    block[checksum_offset : checksum_offset + 2] = b"\0\0"
    if sum(block) & 65535 != expected:
        raise ValueError("固件头校验失败")
    return block


def validate_u1(path):
    size = path.stat().st_size
    with path.open("rb") as stream:
        header = checked_block(stream.read(64), 6)
        if header[:4] != b"SNMK" or struct.unpack_from(">H", header, 4)[0] not in (
            1,
            2,
        ):
            raise ValueError("请选择 U1 完整升级 .bin 包")
        count = struct.unpack_from(">H", header, 46)[0]
        if count != 4:
            raise ValueError("U1 完整升级包需要四个标准分区")
        ranges = []
        for i in range(count):
            stream.seek(64 + 32 * i)
            entry = checked_block(stream.read(32), 2)
            kind, _, offset, length, expected = struct.unpack(">HHQI16s", entry)
            if (
                kind != i
                or length == 0
                or offset < 64 + 32 * count
                or offset + length > size
            ):
                raise ValueError("固件分区范围错误")
            ranges.append((offset, offset + length))
            stream.seek(offset)
            digest = hashlib.md5()
            remaining = length
            while remaining:
                chunk = stream.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise ValueError("固件文件不完整")
                digest.update(chunk)
                remaining -= len(chunk)
            if digest.digest() != expected:
                raise ValueError("固件分区 MD5 校验失败")
        ext_offset, ext_size = struct.unpack_from(">II", header, 48)
        if ext_offset or ext_size:
            if (
                ext_offset < 192
                or ext_size < 34
                or ext_size > 98
                or ext_offset + ext_size > size
            ):
                raise ValueError("扩展固件范围错误")
            stream.seek(ext_offset)
            ext = checked_block(stream.read(ext_size), 4)
            ver, length, _, kind, name_len, offset, length_data, expected = (
                struct.unpack_from(">HHHHHII16s", ext)
            )
            if (
                ver != 1
                or length != ext_size - 4
                or 34 + name_len != ext_size
                or offset < ext_offset + ext_size
                or offset + length_data > size
            ):
                raise ValueError("扩展固件头错误")
            stream.seek(offset)
            digest = hashlib.md5()
            remaining = length_data
            while remaining:
                chunk = stream.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise ValueError("扩展固件不完整")
                digest.update(chunk)
                remaining -= len(chunk)
            if digest.digest() != expected:
                raise ValueError("扩展固件 MD5 校验失败")
            ranges.append((ext_offset, offset + length_data))
        ordered = sorted(ranges)
        if any(a[1] > b[0] for a, b in zip(ordered, ordered[1:])):
            raise ValueError("固件分区重叠")
    return {
        "version": bytes(header[8:32]).split(b"\0")[0].decode("ascii").strip(),
        "size": size,
    }




def machine_idle(*, upgrade=False):
    # Discovery distinguishes an absent ACE from an omitted/stale status field.
    # Read heater names first, then query every relevant object in ONE snapshot.
    base = "http://127.0.0.1:7125/printer/objects/"
    headers = paxx_auth_headers()
    objects = json_request(base + "list", headers=headers).get("result", {}).get("objects")
    if not isinstance(objects, list) or not all(isinstance(name, str) for name in objects):
        raise ValueError("无法读取打印机对象列表")
    required = {"print_stats", "webhooks", "idle_timeout", "heaters"}
    if not required.issubset(objects):
        raise ValueError("打印机状态对象不完整")
    heater_status = json_request(base + "query?heaters", headers=headers)
    heaters = heater_status.get("result", {}).get("status", {}).get("heaters", {})
    heater_names = heaters.get("available_heaters")
    if (not isinstance(heater_names, list) or not heater_names
            or any(not isinstance(name, str) or name not in objects for name in heater_names)):
        raise ValueError("无法读取完整加热器列表")
    requested = required | set(heater_names) | {
        name for name in objects
        if name in ("ace", "ace_bg_swap", "ace_native_guard")
        or name.startswith("filament_feed ")
    }
    result = json_request(base + "query?" + "&".join(quote(name, safe="")
                          for name in sorted(requested)), headers=headers)
    snapshot = result.get("result", {}).get("status", {})
    if not isinstance(snapshot, dict) or not requested.issubset(snapshot):
        raise ValueError("打印机状态数据不完整，请刷新后重试")
    require_machine_idle(snapshot, upgrade=upgrade)


@contextmanager
def device_operation():
    """Serialize all companion writes; a running installer retains the gate."""
    if not LOCK.acquire(blocking=False):
        raise ValueError("另一项设备操作正在进行，请等待完成")
    try:
        if STATE["state"] in BUSY or (
                ACTIVE_PROCESS is not None and ACTIVE_PROCESS.poll() is None):
            raise ValueError("固件升级正在进行")
        yield
    finally:
        LOCK.release()


def select_factory_screen(payload):
    if payload.get("confirm") is not True:
        raise ValueError("请先确认恢复原厂屏幕")
    with device_operation():
        config = Path("/oem/printer_data/config/extended/extended2.cfg")
        save_factory_gui(config, "/usr/local/bin/extended-config.py")
        return {"selected": "snapmaker"}


def save_factory_gui(config, tool):
    # Use the vendor writer on a copy so a failed update/readback leaves the live
    # configuration intact, including any PAXX comments and unrelated settings.
    config = config.resolve(strict=True)
    stat_before = config.stat()
    with tempfile.NamedTemporaryFile(dir=config.parent, delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        shutil.copy2(config, pending)
        subprocess.run([tool, "add", str(pending), "components", "gui", "snapmaker"], check=True)
        saved = subprocess.check_output([tool, "get", str(pending), "components", "gui", ""], text=True)
        if saved.strip() != "snapmaker":
            raise ValueError("无法确认原厂屏幕设置已保存")
        os.chown(pending, stat_before.st_uid, stat_before.st_gid)
        with pending.open("rb") as stream:
            os.fsync(stream.fileno())
        if config.stat().st_mtime_ns != stat_before.st_mtime_ns:
            raise ValueError("屏幕配置刚有变更，请重试")
        # A PAXX installation can already run HelixScreen before 233 has
        # completed its first-boot setup. Preserve an explicit stock selection.
        marker = config.parent / ".233-native-ui-initialized.json"
        if not marker.exists():
            with marker.open("x") as stream:
                json.dump({"selected_by_user": "snapmaker"}, stream)
        os.replace(pending, config)
    finally:
        pending.unlink(missing_ok=True)


def sync_spoolman(payload):
    with device_operation():
        return web("spoolman/sync", payload)



def process_identity(pid):
    """PID reuse is not an exit acknowledgement from the original process."""
    proc = Path("/proc") / str(pid)
    try:
        fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
        if fields[0] == "Z":
            return None
        return fields[19], (proc / "cmdline").read_bytes().replace(b"\0", b" ").decode()
    except FileNotFoundError:
        return None


def service_process(name, required=False):
    _, pidfile, marker = CONTROL_SERVICES[name]
    if not pidfile.exists():
        if required:
            raise ValueError("无法确认控制服务进程：" + name)
        return None
    try:
        pid = int(pidfile.read_text().strip())
    except ValueError as exc:
        raise ValueError("控制服务 PID 无效：" + name) from exc
    if pid <= 1:
        raise ValueError("控制服务 PID 无效：" + name)
    identity = process_identity(pid)
    if identity is None:
        if required:
            raise ValueError("控制服务没有运行：" + name)
        return None
    if marker not in identity[1].split():
        raise ValueError("控制服务进程与 PID 不匹配：" + name)
    return {"pid": pid, "identity": identity}


def wait_process_exit(process, timeout=20):
    deadline = time.monotonic() + timeout
    while process_identity(process["pid"]) == process["identity"]:
        if time.monotonic() >= deadline:
            raise ValueError("无法确认控制服务已退出")
        time.sleep(0.05)


def wait_service_start(name, timeout=5):
    # start-stop-daemon -b returns before the pidfile and exec command line
    # necessarily exist. Accept only the expected running process, with a
    # bounded wait; retain the last useful error if startup never completes.
    deadline = time.monotonic() + timeout
    last_error = None
    while True:
        try:
            process = service_process(name, required=True)
            if process is not None:
                return process
        except (ValueError, FileNotFoundError) as exc:
            last_error = exc
        if time.monotonic() >= deadline:
            if last_error is not None:
                raise last_error
            raise ValueError("无法确认控制服务进程：" + name)
        time.sleep(0.05)


def control_service(name, action):
    script = CONTROL_SERVICES[name][0]
    subprocess.run([str(script), action], check=True, timeout=45,
                   stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


def klippy_prepare(token):
    request = {"id": 1, "method": "u1_upgrade/prepare", "params": {"token": token}}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
        peer.settimeout(20)
        peer.connect(str(KLIPPY_SOCKET))
        peer.sendall(json.dumps(request).encode() + b"\x03")
        content = b""
        while len(content) <= 1024 * 1024:
            chunk = peer.recv(65536)
            if not chunk:
                # Atomic quiescence ends Klippy before a socket reply is sent.
                # The root-created, nonce-bound receipt is the acknowledgement.
                return
            content += chunk
            while b"\x03" in content:
                line, content = content.split(b"\x03", 1)
                reply = json.loads(line)
                if reply.get("id") != 1:
                    continue
                if "error" in reply:
                    raise ValueError(str(reply["error"].get("message", reply["error"])))
                return
    raise ValueError("Klipper 升级互斥响应无效")


def prepare_upgrade_request(token, pid):
    UPGRADE_HANDSHAKE.mkdir(mode=0o755, parents=True, exist_ok=True)
    directory = UPGRADE_HANDSHAKE.lstat()
    if not stat.S_ISDIR(directory.st_mode) or directory.st_uid != 0 or directory.st_mode & 0o022:
        raise ValueError("升级互斥目录权限不正确")
    owner = (Path("/proc") / str(pid)).stat()
    for name, mode, contents in (
            ("request.json", 0o644, {"token": token, "pid": pid}),
            ("receipt.json", 0o600, {})):
        fd = os.open(str(UPGRADE_HANDSHAKE / name),
                     os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("升级互斥文件无效")
            os.fchmod(fd, mode)
            os.fchown(fd, 0 if name == "request.json" else owner.st_uid,
                      0 if name == "request.json" else owner.st_gid)
            os.write(fd, json.dumps(contents).encode())
            os.fsync(fd)
        finally:
            os.close(fd)


class UpgradeControls:
    """Fence Moonraker writers, then ask Klippy to atomically check and exit.

    No MCU power is switched here: the stock installer must still read the MCU
    model before it runs its own stop/power/flash sequence.
    """
    def __init__(self):
        self.original = {}
        self.touched = []
        self.accepted = False
        self.request_created = False

    def quiesce(self):
        self.original["klipper"] = service_process("klipper", required=True)
        self.original["moonraker"] = service_process("moonraker", required=True)
        self.original["multiace"] = service_process("multiace")
        token = secrets.token_hex(24)
        pid = self.original["klipper"]["pid"]
        # Install the service-start lease BEFORE stopping writers. Init hooks
        # prevent PAXX or another supervisor from restarting control services.
        self.request_created = True
        prepare_upgrade_request(token, pid)
        self.touched.append("moonraker")
        control_service("moonraker", "stop")
        wait_process_exit(self.original["moonraker"])
        if service_process("moonraker") is not None:
            raise ValueError("Moonraker 已重新启动，升级已停止")
        # Mark before sending: an EOF/timeout can mean Klippy has already exited.
        self.touched.append("klipper")
        klippy_prepare(token)
        receipt = json.loads((UPGRADE_HANDSHAKE / "receipt.json").read_text())
        if receipt != {"accepted": True, "token": token, "pid": pid}:
            raise ValueError("未收到有效的 Klipper 升级互斥确认")
        self.accepted = True
        wait_process_exit(self.original["klipper"])
        if service_process("klipper") is not None:
            raise ValueError("Klipper 已重新启动，升级已停止")
        # ACE OTA owns a serial port only after ACE_FW_RELEASE sets fw_hold.
        # The atomic endpoint rejects fw_hold before exiting. With Moonraker
        # gone no new release can succeed, so only now may the web worker stop.
        if self.original["multiace"] is not None:
            self.touched.append("multiace")
            control_service("multiace", "stop")
            wait_process_exit(self.original["multiace"])
        for name in self.original:
            if service_process(name) is not None:
                raise ValueError("控制服务未停止，升级已取消：" + name)

    def restore(self):
        # This method is only called before Popen succeeds. Revoking the lease
        # lets the init hooks accept the explicit recovery starts below.
        if self.request_created:
            (UPGRADE_HANDSHAKE / "request.json").unlink(missing_ok=True)
        failures = []
        # Restore only services this attempt stopped, in dependency order.
        for name in ("klipper", "moonraker", "multiace"):
            if name not in self.touched or self.original.get(name) is None:
                continue
            try:
                if service_process(name) is None:
                    control_service(name, "start")
                    wait_service_start(name)
            except Exception as exc:
                failures.append(name + ": " + str(exc))
        if failures:
            raise ValueError("控制服务恢复失败：" + "; ".join(failures))

def set_state(**values):
    with STATE_LOCK:
        STATE.update(values)
        STORE.mkdir(parents=True, exist_ok=True)
        tmp = STORE / "status.tmp"
        tmp.write_text(json.dumps(STATE, ensure_ascii=False))
        os.replace(tmp, STORE / "status.json")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prepare(payload):
    with device_operation():
        if STATE["state"] in BUSY or (
            ACTIVE_PROCESS is not None and ACTIVE_PROCESS.poll() is None
        ):
            raise ValueError("升级任务正在进行")
        path = Path(payload.get("path", ""))
        if str(path) not in {f["path"] for f in scan_files()}:
            raise ValueError("文件已移除，请重新选择")
        target = payload.get("target")
        if target != "u1":
            raise ValueError("当前本地升级目标为 U1 打印机")
        set_state(state="validating", pct=0, msg="正在复制并校验本地文件", error="")
        PREPARED.clear()
        staged = STORE / "package.tmp"
        try:
            staged.unlink(missing_ok=True)
            size = path.stat().st_size
            if size == 0 or size > 2 * 1024**3:
                raise ValueError("固件大小无效")
            # Factory upfileUnpack extracts one payload set; updateEngine reads it
            # in place. An older service-owned package is replaced before unpack.
            previous = STORE / "package.bin"
            previous_stat = previous.stat() if previous.exists() else None
            reclaimable = previous_stat.st_blocks * 512 if previous_stat and previous_stat.st_nlink == 1 else 0
            if shutil.disk_usage(STORE).free < size + max(0, size - reclaimable) + 128 * 1024**2:
                raise ValueError("本地暂存空间不足")
            with path.open("rb") as source, staged.open("wb") as dest:
                shutil.copyfileobj(source, dest, 1024 * 1024)
                dest.flush()
                os.fsync(dest.fileno())
            sha = sha256_file(staged)
            info = validate_u1(staged)
            os.replace(staged, STORE / "package.bin")
            token = secrets.token_hex(24)
            PREPARED.update(
                target=target,
                path=str(STORE / "package.bin"),
                name=path.name,
                sha256=sha,
                token=token,
                scope=dict(UPGRADE_SCOPE),
            )
            PREPARED.update(info)
            PREPARED["size"] = (STORE / "package.bin").stat().st_size
            set_state(
                state="prepared",
                pct=100,
                msg="校验完成，请确认设备与目标版本",
                target=target,
                file=path.name,
                sha256=sha,
                boot_id=boot_id(),
                scope=dict(UPGRADE_SCOPE),
            )
            return dict(PREPARED)
        except Exception as exc:
            set_state(state="error", error=str(exc), msg="校验失败", boot_id=boot_id())
            raise
        finally:
            staged.unlink(missing_ok=True)


def run_u1(path):
    global ACTIVE_PROCESS
    with LOCK:
        controls = UpgradeControls()
        installer_started = False
        try:
            machine_idle(upgrade=True)
            set_state(state="validating", pct=None,
                      msg="写入前检查：正在停止控制服务", scope=dict(UPGRADE_SCOPE))
            controls.quiesce()
            # The installer owns its flash/reboot lifecycle. Never kill it.
            with (STORE / "upgrade.log").open("w") as log:
                proc = subprocess.Popen(
                    [str(INSTALLER), "upgrade", UPGRADE_SCOPE["installer_target"], str(path)],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, errors="replace", bufsize=1,
                )
                installer_started = True
                ACTIVE_PROCESS = proc
                set_state(state="flashing", msg="原厂升级程序已启动，请保持供电")
                reboot_seen = False
                for line in proc.stdout:
                    log.write(line)
                    log.flush()
                    if "upgrade soc finish, prepare to reboot" in line:
                        reboot_seen = True
                        set_state(state="reboot_pending", pct=100,
                                  msg="写入完成，等待重启后核对版本")
                    elif line.strip():
                        set_state(msg=line.strip()[-240:])
                code = proc.wait()
                proc.stdout.close()
            if code != 0:
                raise ValueError("系统升级脚本退出码 " + str(code))
            set_state(state="reboot_pending", pct=100,
                      msg="等待重启后核对版本" if reboot_seen
                      else "升级脚本已退出，请核对机器版本")
        except Exception as exc:
            if not installer_started:
                try:
                    controls.restore()
                except Exception as restore_exc:
                    set_state(state="recovery_required", error=str(restore_exc),
                              msg="升级未启动，控制服务需要人工恢复")
                    return
                set_state(state="error", error=str(exc), msg="升级未启动，请查看错误后重试")
            else:
                # The stock installer may have written some partitions. Do not
                # restart controls or permit another write until recovery/reboot.
                set_state(state="recovery_required", error=str(exc),
                          msg="升级失败，请保持供电并查看日志")


def start(payload):
    with device_operation():
        if (
            STATE["state"] != "prepared"
            or not PREPARED
            or payload.get("token") != PREPARED["token"]
        ):
            raise ValueError("请重新选择并校验固件")
        path = Path(PREPARED["path"])
        if sha256_file(path) != PREPARED["sha256"]:
            raise ValueError("暂存固件发生变化，请重新校验")
        if not INSTALLER.is_file() or not os.access(INSTALLER, os.X_OK):
            raise ValueError("当前系统缺少 U1 升级执行器")
        # Hashing a full package can take seconds: inspect live state afterwards.
        machine_idle(upgrade=True)
        set_state(state="validating", pct=0, msg="写入前检查：正在核对设备状态",
                  boot_id=boot_id(), scope=dict(UPGRADE_SCOPE))
        try:
            threading.Thread(target=run_u1, args=(path,), daemon=True).start()
        except Exception:
            set_state(state="error", msg="无法启动升级任务，请重新校验", error="升级线程启动失败")
            raise
        return {"ok": True}


def boot_id():
    path = Path("/proc/sys/kernel/random/boot_id")
    return path.read_text().strip() if path.exists() else "development"


def status():
    current_boot = boot_id()
    if (
        STATE.get("target") == "u1"
        and STATE["state"] in BUSY
        and STATE.get("boot_id")
        and STATE["boot_id"] != current_boot
    ):
        set_state(state="verify_version", msg="打印机已重启，请核对当前版本", pct=100)
    elif STATE.get("state") == "prepared" and (
        STATE.get("boot_id") != current_boot or not PREPARED
    ):
        set_state(
            state="idle",
            pct=0,
            msg="请选择本地固件",
            error="",
            file="",
            sha256="",
            target="",
        )
    elif (
        STATE.get("state") == "error"
        and STATE.get("boot_id")
        and STATE["boot_id"] != current_boot
    ):
        set_state(
            state="idle",
            pct=0,
            msg="请选择本地固件",
            error="",
            file="",
            sha256="",
            target="",
        )
    return dict(
        STATE,
        current_version=Path("/etc/FULLVERSION").read_text().strip()
        if Path("/etc/FULLVERSION").exists()
        else "unknown",
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if (
            getattr(self, "command", None) == "GET"
            and getattr(self, "path", "").split("?", 1)[0] == "/material/progress"
            and len(args) >= 2
            and str(args[1]) == "200"
        ):
            return
        super().log_message(fmt, *args)

    def handle_request(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            if (
                self.command == "POST"
                and self.headers.get("Content-Type", "")
                .split(";", 1)[0]
                .strip()
                .lower()
                != "application/json"
            ):
                raise ValueError("请求需要 application/json")
            if length < 0 or length > 65536:
                raise ValueError("请求过大")
            data = json.loads(self.rfile.read(length)) if length else {}
            route = self.path.split("?", 1)[0]
            if self.command == "GET" and route == "/firmware/files":
                result = {"files": scan_files()}
            elif self.command == "GET" and route == "/firmware/status":
                result = status()
            elif self.command == "GET" and route == "/firmware/settings":
                result = firmware_settings()
            elif self.command == "POST" and route == "/firmware/settings":
                result = update_firmware_setting(data)
            elif self.command == "POST" and route == "/firmware/prepare":
                result = prepare(data)
            elif self.command == "POST" and route == "/firmware/start":
                result = start(data)
            elif self.command == "POST" and route == "/system/stock-screen":
                result = select_factory_screen(data)
            elif self.command == "GET" and route == "/system/overview":
                result = system_overview()
            elif self.command == "GET" and route == "/system/actions":
                result = system_actions()
            elif self.command == "POST" and route == "/system/actions":
                result = run_system_action(data)
            elif self.command == "GET" and route == "/material/progress":
                result = material_progress()
            elif self.command == "POST" and route == "/material/stop":
                result = material_stop(data)
            elif self.command == "GET" and route == "/state":
                result = web("state")
            elif self.command == "POST" and route.startswith("/material/batch/"):
                operation = route[len("/material/batch/"):]
                if operation not in ("preview", "start", "status", "stop", "parking_preview"):
                    raise ValueError("Unknown material batch operation")
                result = web("material/batch/" + operation, data, "POST")
            elif self.command == "POST" and route == "/spoolman/sync":
                result = sync_spoolman(data)
            else:
                self.send_error(404)
                return
            body = json.dumps(result, ensure_ascii=False).encode()
            self.send_response(200)
        except Exception as exc:
            body = json.dumps({"error": str(exc)}, ensure_ascii=False).encode()
            self.send_response(400)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = handle_request
    do_POST = handle_request


if __name__ == "__main__":
    STORE.mkdir(parents=True, exist_ok=True)
    saved = STORE / "status.json"
    if saved.exists():
        STATE.update(json.loads(saved.read_text()))
        if STATE["state"] in BUSY:
            STATE.update(msg="正在核对上次升级任务，请保持供电")
    ThreadingHTTPServer(("127.0.0.1", 7136), Handler).serve_forever()
