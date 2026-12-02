"""MultiACE unified settings catalog/apply and custom ACE2K firmware catalog.

Pure Python helpers (stdlib + fastapi HTTPException only) so both main.py and
offline unit tests can exercise every schema check, G-code builder, ace.cfg
atomic patch, and custom firmware verification without Moonraker or hardware.
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any

try:
    from fastapi import HTTPException
except ImportError:  # pragma: no cover - stdlib-only offline contract runners
    class HTTPException(Exception):  # type: ignore[no-redef]
        def __init__(self, status_code: int, detail: Any = None):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

import ace2k_flasher

CUSTOM_FW_DIR = Path(__file__).resolve().parent / "custom_fw"
CUSTOM_FW_SOURCE_URL = (
    "https://github.com/446599/snapfxxker-os/tree/"
    "experiment/ace2k-empty-spool-rotation/bundles/ace2k-empty-rotation-experiment"
)

CUSTOM_FW_SPECS: dict[str, dict[str, Any]] = {
    "0.17.0-r2": {
        "version": "0.17.0-r2",
        "label": "0.17.0-r2（标准版 · 空槽持续旋转烘干）",
        "filename": "ace2k-0.17.0-r2.bin",
        "download_url": "/multiace/api/acefw/custom/ace2k-0.17.0-r2.bin",
        "source_url": CUSTOM_FW_SOURCE_URL,
        "hardware_target": "标准 ACE2K 硬件（原运行 0.17.0 的盒体，如 J1 / J2 / J3）",
        "summary": (
            "基于 ACE2K 0.17.0 自构建，支持空入口持续旋转烘干并保留堵转/断线保护，"
            "已于 J2 实机完成刷写与烘干验证。"
        ),
        "differences": [
            "支持空入口持续旋转烘干（使用电机 FG 限距，不依赖空槽编码器，带 64 位任务令牌）；",
            "入口插料或正常进退料/换料指令可瞬间抢占停止旋转，堵转与断线保护保持有效；",
            "不触碰出厂校准页，刷写工具会自动先备份出厂校准；",
            "注意：刷写后配置页烘干学习计数会清零，首次完整加热周期会重新学习升温速率。",
        ],
    },
    "0.17.0-jr2": {
        "version": "0.17.0-jr2",
        "label": "0.17.0-jr2（J3/E2 校准版 · 空槽持续旋转烘干）",
        "filename": "ace2k-0.17.0-jr2.bin",
        "download_url": "/multiace/api/acefw/custom/ace2k-0.17.0-jr2.bin",
        "source_url": CUSTOM_FW_SOURCE_URL,
        "hardware_target": "J3/E2 校准变体硬件（原运行 0.17.0-j3e2 的盒体，如 J4）",
        "summary": (
            "在 0.17.0-r2 全部空入口持续旋转烘干能力基础上，"
            "额外合入 j3e2-calibration.patch 以适配 J3/E2 硬件校准。"
        ),
        "differences": [
            "支持空入口持续旋转烘干（使用电机 FG 限距，不依赖空槽编码器，带 64 位任务令牌）；",
            "入口插料或正常进退料/换料指令可瞬间抢占停止旋转，堵转与断线保护保持有效；",
            "不触碰出厂校准页，刷写工具会自动先备份出厂校准；",
            "注意：刷写后配置页烘干学习计数会清零，首次完整加热周期会重新学习升温速率；",
            "0.17.0-jr2 在 0.17.0-r2 基础上额外包含 j3e2-calibration.patch（适配 J3/E2 硬件校准）。",
        ],
    },
}

CUSTOM_FW_BY_FILENAME: dict[str, str] = {
    spec["filename"]: ver for ver, spec in CUSTOM_FW_SPECS.items()
}

VERSION_COMPARISON: list[dict[str, Any]] = [
    {
        "version": "0.17.0",
        "title": "0.17.0（上游正式版）",
        "source": "上游 tobecwb/ace2k",
        "hardware_target": "标准 ACE2K 硬件（如 J1 / J2 / J3）",
        "empty_dry_rotation": False,
        "j3e2_calibration": False,
        "notes": "支持烘干升温速率学习；仅支持普通料道防粘连微转，不支持空入口持续旋转。",
    },
    {
        "version": "0.17.0-j3e2",
        "title": "0.17.0-j3e2（J3/E2 校准版）",
        "source": "上游 J3/E2 分支",
        "hardware_target": "J3/E2 校准变体硬件（如 J4）",
        "empty_dry_rotation": False,
        "j3e2_calibration": True,
        "notes": "包含 j3e2 硬件校准参数，不支持空入口持续旋转。",
    },
    {
        "version": "0.17.0-r2",
        "title": "0.17.0-r2（自构建空槽旋转版）",
        "source": "自构建（J2 实机已验证）",
        "hardware_target": "标准 ACE2K 硬件（原运行 0.17.0 的盒体，如 J1 / J2 / J3）",
        "empty_dry_rotation": True,
        "j3e2_calibration": False,
        "notes": "支持空入口 FG 限距持续旋转烘干，插料/进退料瞬间抢占，不改写出厂校准页。",
    },
    {
        "version": "0.17.0-jr2",
        "title": "0.17.0-jr2（自构建 J3/E2 空槽旋转版）",
        "source": "自构建（含 J3/E2 校准补丁）",
        "hardware_target": "J3/E2 校准变体硬件（原运行 0.17.0-j3e2 的盒体，如 J4）",
        "empty_dry_rotation": True,
        "j3e2_calibration": True,
        "notes": "包含 0.17.0-r2 全部空入口持续旋转特性，并额外合入 j3e2-calibration.patch。",
    },
]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def read_custom_fw_by_filename(filename: str) -> tuple[str, str, bytes, dict[str, Any]]:
    """Read and checksum-verify a whitelisted custom ACE2K firmware binary."""
    ver = CUSTOM_FW_BY_FILENAME.get(filename or "")
    if not ver:
        raise HTTPException(404, f"unknown custom firmware file: {filename}")
    return read_custom_fw_by_version(ver)


def read_custom_fw_by_version(version: str) -> tuple[str, str, bytes, dict[str, Any]]:
    """Read and checksum-verify a whitelisted custom ACE2K firmware by version."""
    ver = (version or "").strip()
    spec = CUSTOM_FW_SPECS.get(ver)
    entry = ace2k_flasher.KNOWN_ACE2K.get(ver)
    if spec is None or entry is None or not entry.get("custom"):
        raise HTTPException(400, f"unknown custom ace2k version: {ver or '?'}")
    filename = spec["filename"]
    path = CUSTOM_FW_DIR / filename
    if not path.is_file():
        raise HTTPException(404, f"custom firmware binary missing: {filename}")
    data = path.read_bytes()
    digest = _sha256_bytes(data)
    md5 = _md5_bytes(data)
    if digest != entry.get("sha256") or md5 != entry.get("md5"):
        raise HTTPException(500, f"custom firmware checksum mismatch for {filename}")
    return ver, filename, data, entry


def list_custom_builds() -> list[dict[str, Any]]:
    """Return metadata and disk verification status for bundled custom builds."""
    builds: list[dict[str, Any]] = []
    for ver, spec in CUSTOM_FW_SPECS.items():
        entry = ace2k_flasher.KNOWN_ACE2K.get(ver) or {}
        filename = spec["filename"]
        path = CUSTOM_FW_DIR / filename
        expected_sha = entry.get("sha256", "")
        expected_md5 = entry.get("md5", "")
        available = False
        size = 0
        if path.is_file():
            try:
                data = path.read_bytes()
                size = len(data)
                available = (
                    _sha256_bytes(data) == expected_sha
                    and _md5_bytes(data) == expected_md5
                )
            except OSError:
                available = False
        builds.append({
            "version": ver,
            "label": spec["label"],
            "filename": filename,
            "size": size,
            "sha256": expected_sha,
            "md5": expected_md5,
            "available_locally": available,
            "tested": entry.get("tested", ""),
            "download_url": spec["download_url"],
            "source_url": spec["source_url"],
            "hardware_target": spec["hardware_target"],
            "summary": spec["summary"],
            "differences": list(spec["differences"]),
        })
    return builds


def list_upstream_builds() -> list[dict[str, Any]]:
    """Return non-custom KNOWN_ACE2K entries."""
    out: list[dict[str, Any]] = []
    for ver, entry in sorted(ace2k_flasher.KNOWN_ACE2K.items(), reverse=True):
        if entry.get("custom"):
            continue
        out.append({
            "version": ver,
            "tag": f"v{ver}",
            "md5": entry.get("md5", ""),
            "sha256": entry.get("sha256", ""),
            "tested": entry.get("tested", ""),
            "download": ace2k_flasher.downloadable(ver),
        })
    return out


def build_acefw_catalog(
    parsed_state: dict[str, Any],
    raw_status: dict[str, Any] | None,
    acefw_state: dict[str, Any],
    calibrations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Assemble the GET /api/acefw/catalog response."""
    raw_ace = (raw_status or {}).get("ace") or {}
    raw_by_idx = {
        int(a.get("idx", n)): a
        for n, a in enumerate(raw_ace.get("aces") or [])
        if isinstance(a, dict)
    }
    units: list[dict[str, Any]] = []
    for n, u in enumerate(parsed_state.get("aces") or []):
        if not isinstance(u, dict):
            continue
        idx = int(u.get("idx", n))
        raw_u = raw_by_idx.get(idx, {})
        units.append({
            "idx": idx,
            "label": f"ACE {idx + 1}",
            "unit_key": str(u.get("unit_key") or raw_u.get("unit_key") or ""),
            "unit_name": str(u.get("unit_name") or raw_u.get("unit_name") or ""),
            "model": str(u.get("model") or raw_u.get("model") or ""),
            "protocol": str(u.get("protocol") or raw_u.get("protocol") or ""),
            "firmware": str(u.get("firmware") or raw_u.get("firmware") or ""),
            "flash_engine": str(u.get("flash_engine") or ""),
            "community_fw": str(u.get("community_fw") or raw_u.get("community_fw") or ""),
            "connected": bool(
                u["connected"] if u.get("connected") is not None else raw_u.get("connected", False)
            ),
            "serial_path": str(u.get("serial_path") or raw_u.get("serial_path") or ""),
            "has_dryer": bool(u.get("has_dryer", False)),
            "dry_rotation_supported": bool(
                u.get("dry_rotation_supported") or raw_u.get("dry_rotation_supported", False)
            ),
            "dry_rotation_enabled": bool(
                u.get("dry_rotation_enabled") or raw_u.get("dry_rotation_enabled", False)
            ),
            "fw_hold": bool(u.get("fw_hold") or raw_u.get("fw_hold", False)),
        })

    img = acefw_state.get("image") or {}
    ace2k_image = None
    if isinstance(img, dict) and img.get("kind") == "ace2k":
        ver = img.get("version") or ""
        entry = ace2k_flasher.KNOWN_ACE2K.get(ver)
        ace2k_image = {
            "version": ver,
            "known": entry is not None,
            "tested": (entry or {}).get("tested", ""),
            "custom": bool((entry or {}).get("custom", False)),
            "error": img.get("error", ""),
        }

    return {
        "units": units,
        "custom_builds": list_custom_builds(),
        "version_comparison": list(VERSION_COMPARISON),
        "upstream_builds": list_upstream_builds(),
        "staged": {
            "file": acefw_state.get("file", ""),
            "upload_id": acefw_state.get("upload_id", ""),
            "size": acefw_state.get("size", 0),
            "ace2k_image": ace2k_image,
        },
        "flash_status": {
            "state": acefw_state.get("state", "idle"),
            "pct": acefw_state.get("pct"),
            "msg": acefw_state.get("msg", ""),
            "error": acefw_state.get("error", ""),
            "ace": acefw_state.get("ace"),
            "calibration": acefw_state.get("calibration", ""),
            "result": acefw_state.get("result"),
            "log": acefw_state.get("log", []),
        },
        "calibrations": list(calibrations),
    }


# ---------------------------------------------------------------------------
# ace.cfg section parsing & atomic line-preserving patching
# ---------------------------------------------------------------------------

def cfg_sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def parse_cfg_sections(text: str) -> dict[str, Any]:
    """Parse [ace], [ace_bg_swap], and [ace N] options from ace.cfg text."""
    ace_main: dict[str, str] = {}
    bg_swap: dict[str, str] = {}
    per_ace: dict[int, dict[str, str]] = {}
    section: Any = None
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("[") and s.endswith("]"):
            head = s[1:-1].strip()
            if head == "ace":
                section = "ace"
            elif head == "ace_bg_swap":
                section = "ace_bg_swap"
            elif head.startswith("ace ") or head.startswith("ace\t"):
                try:
                    section = int(head.split(None, 1)[1])
                except (IndexError, ValueError):
                    section = None
            else:
                section = None
            continue
        if section is None:
            continue
        sep_idx = None
        for ch in (":", "="):
            pos = s.find(ch)
            if pos != -1 and (sep_idx is None or pos < sep_idx):
                sep_idx = pos
        if sep_idx is None:
            continue
        key = s[:sep_idx].strip()
        val = s[sep_idx + 1:].strip()
        if section == "ace":
            ace_main[key] = val
        elif section == "ace_bg_swap":
            bg_swap[key] = val
        elif isinstance(section, int):
            per_ace.setdefault(section, {})[key] = val
    return {"ace": ace_main, "ace_bg_swap": bg_swap, "per_ace": per_ace}


def _match_option_name(candidate: str, option: str) -> bool:
    if not candidate.startswith(option):
        return False
    rest = candidate[len(option):].lstrip()
    return rest[:1] in (":", "=")


def patch_cfg_text(text: str, section_updates: dict[str, dict[str, str]]) -> str:
    """Update or insert options in named INI sections, preserving comments and EOL."""
    if not section_updates:
        return text
    eol = "\r\n" if "\r\n" in text else "\n"
    trailing_eol = text.endswith("\n") or text.endswith("\r")
    lines = text.replace("\r\n", "\n").split("\n")
    if trailing_eol and lines and lines[-1] == "":
        lines.pop()

    for section_name, kv_map in section_updates.items():
        if not kv_map:
            continue
        header = f"[{section_name}]"
        sec_start = None
        sec_end = len(lines)
        for i, line in enumerate(lines):
            s = line.strip()
            if sec_start is None:
                if s == header:
                    sec_start = i
                continue
            if s.startswith("[") and s.endswith("]"):
                sec_end = i
                break
        if sec_start is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(header)
            sec_start = len(lines) - 1
            sec_end = len(lines)

        for option, value_str in kv_map.items():
            new_line = f"{option}: {value_str}"
            hit = None
            for i in range(sec_start + 1, sec_end):
                s = lines[i].strip()
                if not s or s.startswith("#"):
                    continue
                if _match_option_name(s, option):
                    hit = i
                    break
            if hit is None:
                for i in range(sec_start + 1, sec_end):
                    s = lines[i].strip()
                    if not s.startswith("#"):
                        continue
                    if _match_option_name(s.lstrip("#").lstrip(), option):
                        hit = i
                        break
            if hit is not None:
                lines[hit] = new_line
            else:
                insert_at = sec_start + 1
                while insert_at < sec_end and lines[insert_at].strip().startswith("#"):
                    insert_at += 1
                lines.insert(insert_at, new_line)
                sec_end += 1

    out = eol.join(lines)
    if trailing_eol:
        out += eol
    return out


# ---------------------------------------------------------------------------
# Unified Settings Catalog Schema & Validation
# ---------------------------------------------------------------------------

SETTINGS_GROUPS: list[dict[str, str]] = [
    {
        "id": "mode_wiring",
        "title": "模式、驱动与界面",
        "description": "多色运行模式、各型硬件驱动开关、语言与防误触确认。",
    },
    {
        "id": "feed_safety",
        "title": "进退料与打印安全",
        "description": "空打检测、断料自动补料、取料擦嘴、脱机退料序列与摆动方案。",
    },
    {
        "id": "purge_swap",
        "title": "冲刷、换料与速度长度",
        "description": "换料冲刷倍率/上下限、进退料速度长度、V2 堵料检测与打印辅助。",
    },
    {
        "id": "bg_swap",
        "title": "后台预换料 [ace_bg_swap]",
        "description": "打印中后台退料/预进料策略、到达校验与调试日志。",
    },
    {
        "id": "dryer",
        "title": "烘干与温度保护",
        "description": "全局烘干上限、默认温度/时长、打印中自动烘干与空槽滚筒开关。",
    },
    {
        "id": "spools_rfid",
        "title": "料盘、Spoolman 与 RFID",
        "description": "料盘世界模式、PA 自动同步、标签写入格式与预检同色多槽复制。",
    },
    {
        "id": "diagnostics",
        "title": "诊断与系统日志",
        "description": "多 MCU 归位超时、状态/USB/FA 调试通道、流量采样与看门狗。",
    },
]


def _opt(value: Any, label: str) -> dict[str, Any]:
    return {"value": value, "label": label}


SETTINGS_SCHEMA: list[dict[str, Any]] = [
    # 1. mode_wiring
    {
        "key": "mode", "section": "live", "group": "mode_wiring",
        "label": "MultiACE 运行模式",
        "description": "normal（原厂单色）、multi（多盒并联多色）或 head（按喷头独立接线）。",
        "type": "select", "default": "normal",
        "options": [
            _opt("normal", "normal（原厂模式）"),
            _opt("multi", "multi（多盒并联）"),
            _opt("head", "head（按头独立分配）"),
        ],
        "effect": "live", "advanced": False,
    },
    {
        "key": "enable_ace2k", "section": "ace", "group": "mode_wiring",
        "label": "启用 ACE2K 驱动",
        "description": "允许识别并连接刷写 ACE2K 开源固件的 ACE 2 料盒。",
        "type": "bool", "default": False, "effect": "restart", "advanced": False,
    },
    {
        "key": "enable_ace_v2", "section": "ace", "group": "mode_wiring",
        "label": "启用 ACE 2 原厂/Open 驱动",
        "description": "允许识别原厂协议与 ACE2-Open 协议的 ACE 2 料盒。",
        "type": "bool", "default": False, "effect": "restart", "advanced": False,
    },
    {
        "key": "enable_ace_v1", "section": "ace", "group": "mode_wiring",
        "label": "启用 ACE Pro (V1) 驱动",
        "description": "允许识别一代 ACE Pro 料盒。",
        "type": "bool", "default": True, "effect": "restart", "advanced": True,
    },
    {
        "key": "enable_cfs", "section": "ace", "group": "mode_wiring",
        "label": "启用 Creality CFS Nano 驱动",
        "description": "实验性 CFS Nano 串口适配驱动。",
        "type": "bool", "default": False, "effect": "restart", "advanced": True,
    },
    {
        "key": "display_index_base", "section": "ace", "group": "mode_wiring",
        "label": "界面起始编号",
        "description": "界面与日志中料盒/槽位编号基准（1=从 1 开始，0=从 0 开始）。",
        "type": "select", "default": 0,
        "options": [_opt(1, "1（从 1 开始）"), _opt(0, "0（从 0 开始）")],
        "effect": "restart", "advanced": False,
    },
    {
        "key": "language", "section": "live", "group": "mode_wiring",
        "label": "Klipper 消息语言",
        "description": "MultiACE 控制台与提示信息的语言。",
        "type": "select", "default": "en",
        "options": [_opt("zh", "中文 (zh)"), _opt("en", "English (en)"), _opt("de", "Deutsch (de)")],
        "effect": "live", "advanced": False,
    },
    {
        "key": "macro_layout_enabled", "section": "ace", "group": "mode_wiring",
        "label": "管理 Fluidd/Mainsail 宏布局",
        "description": "自动整理 Web 界面的 MultiACE 快捷宏分组。",
        "type": "bool", "default": True, "effect": "restart", "advanced": True,
    },
    {
        "key": "confirm_commands", "section": "live", "group": "mode_wiring",
        "label": "进退料二次确认",
        "description": "网页点击进料/退料前弹出确认提示（不影响脚本与屏幕操作）。",
        "type": "bool", "default": False, "effect": "live", "advanced": False,
    },

    # 2. feed_safety
    {
        "key": "auto_bowden_length", "section": "ace", "group": "feed_safety",
        "label": "自动测量 Bowden 管长",
        "description": "结合编码器测量每条通道实际管路长度用于自动退料。",
        "type": "bool", "default": False, "effect": "restart", "advanced": False,
    },
    {
        "key": "resistance_pause", "section": "live", "group": "feed_safety",
        "label": "空打检测（Air-Print Detection）",
        "description": "连续检测到送料阻力异常或空打时自动暂停打印。",
        "type": "bool", "default": False, "effect": "live", "advanced": False,
    },
    {
        "key": "quad_replenish", "section": "live", "group": "feed_safety",
        "label": "同料自动续料（Quad Replenish）",
        "description": "断料后自动从同一申报身份的备用槽位续料并恢复打印。",
        "type": "bool", "default": False, "effect": "live", "advanced": False,
    },
    {
        "key": "quad_first", "section": "live", "group": "feed_safety",
        "label": "优先耗尽本头同料槽位",
        "description": "开启时先切同料槽位再切备用喷头；关闭时优先原厂跨喷头续料。",
        "type": "bool", "default": True, "effect": "live", "advanced": True,
    },
    {
        "key": "pickup_cleaning", "section": "live", "group": "feed_safety",
        "label": "裸取料后擦嘴（Pickup-Cleaning）",
        "description": "同色切换无冲刷直接取料后执行一次废料口擦嘴。",
        "type": "bool", "default": False, "effect": "live", "advanced": False,
    },
    {
        "key": "stock_pull_table", "section": "live", "group": "feed_safety",
        "label": "原厂成尖序列与料盒同步（Stock Pull Table）",
        "description": "退料成尖时按原厂动作序列逐段同步料盒回抽。",
        "type": "bool", "default": True, "effect": "live", "advanced": True,
    },
    {
        "key": "lean_flush", "section": "ace", "group": "feed_safety",
        "label": "精简冲刷（ACE_LEAN_FLUSH）",
        "description": "换料冲刷省略不必要降温与二次清扫，节省换料时间。",
        "type": "bool", "default": False, "effect": "restart", "advanced": True,
    },
    {
        "key": "seat_overshoot_length", "section": "ace", "group": "feed_safety",
        "label": "进料压入余量",
        "description": "料线触发传感器后继续热压进挤出齿轮的长度（0=关闭）。",
        "type": "int", "default": 0, "min": 0, "max": 100, "step": 1, "unit": "mm",
        "effect": "restart", "advanced": True,
    },
    {
        "key": "wiggle_scheme", "section": "ace", "group": "feed_safety",
        "label": "挤出验证摆动序列",
        "description": "仅允许字母 E（挤出机）与 A（含料盒助推），按重试顺序执行。",
        "type": "text", "default": "EAEAEAE",
        "effect": "restart", "advanced": True,
    },

    # 3. purge_swap
    {
        "key": "purge_matrix", "section": "live", "group": "purge_swap",
        "label": "启用切片冲刷矩阵",
        "description": "尊重切片后处理写入的逐对颜色冲刷量；关闭则统一按固定冲刷长度。",
        "type": "bool", "default": True, "effect": "live", "advanced": False,
    },
    {
        "key": "swap_purge_scale", "section": "live", "group": "purge_swap",
        "label": "全局冲刷比例",
        "description": "对每次换料冲刷量按百分比缩放（25%~200%，100% 为标准）。",
        "type": "int", "default": 100, "min": 25, "max": 200, "step": 5, "unit": "%",
        "effect": "live", "advanced": False,
    },
    {
        "key": "swap_purge_floor", "section": "live", "group": "purge_swap",
        "label": "冲刷下限",
        "description": "换料冲刷长度最小值（0=不限制）。",
        "type": "int", "default": 0, "min": 0, "max": 200, "step": 5, "unit": "mm",
        "effect": "live", "advanced": True,
    },
    {
        "key": "swap_purge_cap", "section": "live", "group": "purge_swap",
        "label": "冲刷上限",
        "description": "换料冲刷长度最大值（0=不限制）。",
        "type": "int", "default": 0, "min": 0, "max": 200, "step": 5, "unit": "mm",
        "effect": "live", "advanced": True,
    },
    {
        "key": "swap_purge_length", "section": "ace", "group": "purge_swap",
        "label": "默认固定冲刷长度",
        "description": "未命中冲刷矩阵时的基础冲刷长度（0=使用原厂默认 80mm）。",
        "type": "int", "default": 0, "min": 0, "max": 200, "step": 5, "unit": "mm",
        "effect": "restart", "advanced": True,
    },
    {
        "key": "swap_default_temp", "section": "ace", "group": "purge_swap",
        "label": "换料默认温度",
        "description": "打印与材料表均未给出温度时的换料加热目标。",
        "type": "int", "default": 250, "min": 180, "max": 300, "step": 5, "unit": "°C",
        "effect": "restart", "advanced": False,
    },
    {
        "key": "load_feed_temp_drop", "section": "ace", "group": "purge_swap",
        "label": "进料等待温降",
        "description": "料盒送料期间喷嘴低于进料温度等待的温差（0=保持进料温度）。",
        "type": "int", "default": 50, "min": 0, "max": 100, "step": 5, "unit": "°C",
        "effect": "restart", "advanced": True,
    },
    {
        "key": "swap_dwell_fan", "section": "ace", "group": "purge_swap",
        "label": "泊位等待模型风扇 PWM",
        "description": "换料等待期间打开模型散热风扇防止热浸润（0=关闭，最大 255）。",
        "type": "int", "default": 0, "min": 0, "max": 255, "step": 5, "unit": "PWM",
        "effect": "restart", "advanced": True,
    },
    {
        "key": "feed_speed", "section": "ace", "group": "purge_swap",
        "label": "进料速度",
        "description": "料盒向喷头送料速度（ACE 2 固件上限 100 mm/s）。",
        "type": "int", "default": 50, "min": 10, "max": 100, "step": 5, "unit": "mm/s",
        "effect": "restart", "advanced": False,
    },
    {
        "key": "retract_speed", "section": "ace", "group": "purge_swap",
        "label": "退料速度",
        "description": "料盒回抽速度（ACE 2 固件上限 100 mm/s）。",
        "type": "int", "default": 50, "min": 10, "max": 100, "step": 5, "unit": "mm/s",
        "effect": "restart", "advanced": False,
    },
    {
        "key": "load_length", "section": "ace", "group": "purge_swap",
        "label": "默认进料长度",
        "description": "从料盒送至喷头传感器的基准长度。",
        "type": "int", "default": 2000, "min": 100, "max": 5000, "step": 25, "unit": "mm",
        "effect": "restart", "advanced": False,
    },
    {
        "key": "retract_length", "section": "ace", "group": "purge_swap",
        "label": "完整退料长度",
        "description": "完全退出喷头并收回料盒的基准长度。",
        "type": "int", "default": 100, "min": 50, "max": 5000, "step": 25, "unit": "mm",
        "effect": "restart", "advanced": False,
    },
    {
        "key": "swap_retract_length", "section": "ace", "group": "purge_swap",
        "label": "换料回抽长度",
        "description": "换料时回抽至三通/汇聚器后的基准长度（0=使用完整退料长度）。",
        "type": "int", "default": 0, "min": 0, "max": 2000, "step": 25, "unit": "mm",
        "effect": "restart", "advanced": False,
    },
    {
        "key": "load_retry", "section": "ace", "group": "purge_swap",
        "label": "进料重试次数",
        "description": "未触发喷头传感器时的自动重送次数。",
        "type": "int", "default": 3, "min": 1, "max": 10, "step": 1,
        "effect": "restart", "advanced": True,
    },
    {
        "key": "unload_retry", "section": "ace", "group": "purge_swap",
        "label": "退料验证重试次数",
        "description": "退料后若仍检测到料线时的重试次数。",
        "type": "int", "default": 3, "min": 1, "max": 10, "step": 1,
        "effect": "restart", "advanced": True,
    },
    {
        "key": "extrusion_retry", "section": "ace", "group": "purge_swap",
        "label": "挤出验证重试次数",
        "description": "进料到达后挤出流动性检查的最大重试次数。",
        "type": "int", "default": 7, "min": 0, "max": 10, "step": 1,
        "effect": "restart", "advanced": True,
    },
    {
        "key": "v2_feed_check_check_length", "section": "ace", "group": "purge_swap",
        "label": "V2 堵料检测窗口长度",
        "description": "ACE 2 固件端堵料巡检距离阈值（3~254 mm）。",
        "type": "int", "default": 200, "min": 3, "max": 254, "step": 1, "unit": "mm",
        "effect": "restart", "advanced": True,
    },
    {
        "key": "v2_feed_check_error_length", "section": "ace", "group": "purge_swap",
        "label": "V2 堵料报错长度",
        "description": "ACE 2 固件端判定堵料的距离阈值（必须小于等于检测窗口长度）。",
        "type": "int", "default": 185, "min": 3, "max": 254, "step": 1, "unit": "mm",
        "effect": "restart", "advanced": True,
    },
    {
        "key": "v2_print_assist_mode", "section": "ace", "group": "purge_swap",
        "label": "V2 打印助推模式",
        "description": "constant（恒定柔推，推荐）或 tracked（按挤出速度实时追踪）。",
        "type": "select", "default": "constant",
        "options": [
            _opt("constant", "constant（恒定跟随，推荐）"),
            _opt("tracked", "tracked（速度追踪）"),
        ],
        "effect": "restart", "advanced": True,
    },
    {
        "key": "v2_constant_assist_speed", "section": "ace", "group": "purge_swap",
        "label": "V2 恒定助推速度",
        "description": "constant 模式下启动助推的固定速度（0=使用 ACE 固件默认）。",
        "type": "int", "default": 0, "min": 0, "max": 50, "step": 1, "unit": "mm/s",
        "effect": "restart", "advanced": True,
    },
    {
        "key": "v2_assist_confirm_time", "section": "ace", "group": "purge_swap",
        "label": "V2 反向回抽确认时间",
        "description": "恒定模式下持续回抽超过该时间才切反向，避免切片短回抽抖动。",
        "type": "float", "default": 0.5, "min": 0.0, "max": 5.0, "step": 0.1, "unit": "s",
        "effect": "restart", "advanced": True,
    },

    # 4. bg_swap
    {
        "key": "bg_mode", "section": "live", "group": "bg_swap",
        "label": "后台预换料模式",
        "description": "full（退料+进料+握持预挤出）、transport（退料+预送至传感器）或 unload（仅后台退料）。",
        "type": "select", "default": "full",
        "options": [
            _opt("full", "full（完整后台换料）"),
            _opt("transport", "transport（后台退料+预送至传感器）"),
            _opt("unload", "unload（仅后台退料）"),
        ],
        "effect": "live", "advanced": False,
    },
    {
        "key": "pick_gate", "section": "ace_bg_swap", "group": "bg_swap",
        "label": "切换喷头流量门控",
        "description": "后台已预挤出但取头后未检测到出料时，触发重试并可恢复暂停。",
        "type": "bool", "default": True, "effect": "restart", "advanced": True,
    },
    {
        "key": "arrival_check", "section": "ace_bg_swap", "group": "bg_swap",
        "label": "到达废料口二次检查",
        "description": "即使泊位预挤出已读到流量，到达时仍在废料口强制复测一次。",
        "type": "bool", "default": False, "effect": "restart", "advanced": True,
    },
    {
        "key": "arrival_wait", "section": "ace_bg_swap", "group": "bg_swap",
        "label": "换料前等待后台任务完成",
        "description": "切换至正在后台换料的喷头前先等待后台任务结束。",
        "type": "bool", "default": True, "effect": "restart", "advanced": True,
    },
    {
        "key": "pull_early_start", "section": "ace_bg_swap", "group": "bg_swap",
        "label": "提前启动冷拉温差",
        "description": "距目标拉丝温度差多少度时提前启动冷拉动作（0=等温度完全到达）。",
        "type": "float", "default": 0.0, "min": 0.0, "max": 30.0, "step": 1.0, "unit": "°C",
        "effect": "restart", "advanced": True,
    },
    {
        "key": "pull_push", "section": "ace_bg_swap", "group": "bg_swap",
        "label": "冷拉前推长度",
        "description": "内置冷拉表首段前推长度（0=使用标准 57mm）。",
        "type": "float", "default": 0.0, "min": 0.0, "max": 57.0, "step": 1.0, "unit": "mm",
        "effect": "restart", "advanced": True,
    },
    {
        "key": "swap_queue", "section": "ace_bg_swap", "group": "bg_swap",
        "label": "后台换料自动排队",
        "description": "若已有其他后台任务正在运行，则排队等待其结束后启动。",
        "type": "bool", "default": False, "effect": "restart", "advanced": True,
    },
    {
        "key": "bg_debug", "section": "ace_bg_swap", "cfg_option": "debug", "group": "bg_swap",
        "label": "后台换料调试输出",
        "description": "在控制台输出后台换料到达判定与耗时明细。",
        "type": "bool", "default": False, "effect": "restart", "advanced": True,
    },

    # 5. dryer
    {
        "key": "max_dryer_temperature", "section": "ace", "group": "dryer",
        "label": "烘干温度全局上限",
        "description": "所有手动与自动烘干允许设置的最高温度（硬限制 35~65°C）。",
        "type": "int", "default": 65, "min": 35, "max": 65, "step": 1, "unit": "°C",
        "effect": "restart", "advanced": False,
    },
    {
        "key": "dryer_temp", "section": "ace", "group": "dryer",
        "label": "默认烘干温度",
        "description": "ACED 快捷烘干宏使用的默认加热温度。",
        "type": "int", "default": 55, "min": 30, "max": 65, "step": 1, "unit": "°C",
        "effect": "restart", "advanced": False,
    },
    {
        "key": "dryer_duration", "section": "ace", "group": "dryer",
        "label": "默认烘干时长",
        "description": "ACED 快捷烘干宏使用的默认持续分钟数。",
        "type": "int", "default": 240, "min": 10, "max": 480, "step": 10, "unit": "min",
        "effect": "restart", "advanced": False,
    },
    {
        "key": "auto_dry_while_printing", "section": "ace", "group": "dryer",
        "label": "允许打印中自动烘干",
        "description": "允许自动湿度控制周期在打印进行中启动。",
        "type": "bool", "default": False, "effect": "restart", "advanced": False,
    },
    {
        "key": "dry_auto_roll", "section": "ace", "group": "dryer",
        "label": "原厂烘干微转（dry_auto_roll）",
        "description": "发给原厂 ACE 2 烘干命令的 roll 字段；仅当料盘全空时开启，防止把已插入料线退出特氟龙管。",
        "type": "bool", "default": False, "effect": "restart", "advanced": True,
    },
    {
        "key": "dry_exhaust_delay", "section": "ace", "group": "dryer",
        "label": "ACE 2 排气阀开启延迟",
        "description": "确认开始烘干后延迟多少秒打开 ACE 2 排气挡板（0=不操作）。",
        "type": "float", "default": 20.0, "min": 0.0, "max": 300.0, "step": 5.0, "unit": "s",
        "effect": "restart", "advanced": True,
    },

    # 6. spools_rfid
    {
        "key": "remember_filament", "section": "live", "group": "spools_rfid",
        "label": "空槽记忆上次耗材",
        "description": "抽出无芯片耗材后保留手工标签与料盘绑定；新刷入 RFID 芯片仍会覆盖。",
        "type": "bool", "default": False, "effect": "live", "advanced": False,
    },
    {
        "key": "pa_sync", "section": "live", "group": "spools_rfid",
        "label": "压力提前（PA）按料盘同步",
        "description": "自动采集流量校准 PA 到绑定料盘，并在换料切换时自动恢复。",
        "type": "bool", "default": True, "effect": "live", "advanced": False,
    },
    {
        "key": "spool_mode", "section": "live", "group": "spools_rfid",
        "label": "料盘数据源模式",
        "description": "local（本地表）、spoolman（MultiACE 同步并记重）或 spoollink（paxx SpoolLink 记重）。",
        "type": "select", "default": "local",
        "options": [
            _opt("local", "local（本地料盘库）"),
            _opt("spoolman", "spoolman（Spoolman 集成）"),
            _opt("spoollink", "spoollink（SpoolLink 解析器）"),
        ],
        "effect": "live", "advanced": False,
    },
    {
        "key": "spoolman_url", "section": "live", "group": "spools_rfid",
        "label": "Spoolman 服务地址",
        "description": "例如 http://192.168.1.100:7912；留空并配合 local 可停用。",
        "type": "text", "default": "", "effect": "live", "advanced": False,
    },
    {
        "key": "spoolman_auto_sync", "section": "live", "group": "spools_rfid",
        "label": "打印结束后自动同步 Spoolman",
        "description": "每次打印完成、取消或异常结束后自动同步余量。",
        "type": "bool", "default": False, "effect": "live", "advanced": False,
    },
    {
        "key": "tag_write_format", "section": "live", "group": "spools_rfid",
        "label": "RFID 默认写入格式",
        "description": "写卡弹窗默认采用的标签协议格式。",
        "type": "select", "default": "openspool",
        "options": [
            _opt("openspool", "OpenSpool (NDEF)"),
            _opt("anycubic", "Anycubic 原厂格式"),
        ],
        "effect": "live", "advanced": True,
    },
    {
        "key": "tag_write_uid_sku", "section": "live", "group": "spools_rfid",
        "label": "Anycubic 写卡使用卡 UID 作为 SKU",
        "description": "开启时写入卡片 UID 作为 SKU，关闭时使用料盘自身的 SKU。",
        "type": "bool", "default": True, "effect": "live", "advanced": True,
    },
    {
        "key": "preflight_max_copies", "section": "live", "group": "spools_rfid",
        "label": "预检同色最大副本槽位数",
        "description": "同一切片颜色允许分配到的不同喷头同色料盘上限（1~4，2+ 可减少换料）。",
        "type": "int", "default": 1, "min": 1, "max": 4, "step": 1,
        "effect": "live", "advanced": False,
    },
    {
        "key": "preflight_copies_strict", "section": "live", "group": "spools_rfid",
        "label": "同色副本严格 Hex 匹配",
        "description": "仅当颜色十六进制完全一致时才作为多喷头同色副本使用。",
        "type": "bool", "default": False, "effect": "live", "advanced": True,
    },

    # 7. diagnostics
    {
        "key": "trsync_timeout", "section": "ace", "group": "diagnostics",
        "label": "归位多 MCU 同步超时扩展",
        "description": "U1 多 MCU 归位通信容忍窗口（秒，0=原厂默认，仅调高）。",
        "type": "float", "default": 0.0, "min": 0.0, "max": 1.0, "step": 0.05, "unit": "s",
        "effect": "restart", "advanced": True,
    },
    {
        "key": "state_debug", "section": "live", "group": "diagnostics",
        "label": "状态审计调试日志",
        "description": "实时开关状态机与摆动遥测详细日志（ACE_DEBUG）。",
        "type": "bool", "default": False, "effect": "live", "advanced": True,
    },
    {
        "key": "usb_debug", "section": "live", "group": "diagnostics",
        "label": "USB 串口调试日志",
        "description": "实时开关串口帧级调试日志（ACE_USB_DEBUG）。",
        "type": "bool", "default": False, "effect": "live", "advanced": True,
    },
    {
        "key": "fa_debug", "section": "ace", "group": "diagnostics",
        "label": "Feed-Assist 调试日志",
        "description": "记录 ACE 打印助推（Feed Assist）详细状态变化。",
        "type": "bool", "default": False, "effect": "restart", "advanced": True,
    },
    {
        "key": "airlog", "section": "ace", "group": "diagnostics",
        "label": "空打线圈流量采样器",
        "description": "开启高频涡流传感器采样日志用于空打基线分析。",
        "type": "bool", "default": False, "effect": "restart", "advanced": True,
    },
    {
        "key": "stall_watchdog", "section": "ace", "group": "diagnostics",
        "label": "Reactor 卡顿看门狗",
        "description": "开启 Klipper reactor 阻塞耗时诊断日志。",
        "type": "bool", "default": False, "effect": "restart", "advanced": True,
    },
]

SCHEMA_BY_KEY: dict[str, dict[str, Any]] = {item["key"]: item for item in SETTINGS_SCHEMA}

KEY_ALIASES: dict[str, str] = {
    "stock_pull": "stock_pull_table",
    "purge_scale": "swap_purge_scale",
    "purge_min": "swap_purge_floor",
    "purge_max": "swap_purge_cap",
    "purge_default": "swap_purge_length",
    "airlog_enable": "airlog",
}


def _to_bool(val: Any, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    s = str(val).strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off"):
        return False
    return default


def _parse_typed(raw: Any, spec: dict[str, Any]) -> Any:
    if raw is None:
        return spec["default"]
    kind = spec["type"]
    if kind == "bool":
        return _to_bool(raw, bool(spec["default"]))
    if kind == "int":
        try:
            return int(float(str(raw).strip()))
        except (TypeError, ValueError):
            return spec["default"]
    if kind == "float":
        try:
            return float(str(raw).strip())
        except (TypeError, ValueError):
            return spec["default"]
    if kind == "select":
        opts = [o["value"] for o in (spec.get("options") or [])]
        if opts and isinstance(opts[0], int):
            try:
                v = int(float(str(raw).strip()))
                return v if v in opts else spec["default"]
            except (TypeError, ValueError):
                return spec["default"]
        s = str(raw).strip().lower()
        return s if s in opts else spec["default"]
    return str(raw).strip()


def validate_setting_value(key: str, raw: Any) -> tuple[str, dict[str, Any], Any]:
    """Validate and coerce an incoming setting update. Returns (canonical_key, spec, value)."""
    canonical = KEY_ALIASES.get(key, key)
    spec = SCHEMA_BY_KEY.get(canonical)
    if spec is None:
        raise HTTPException(400, f"unknown setting key: {key}")

    kind = spec["type"]
    if kind == "bool":
        if isinstance(raw, bool):
            val = raw
        elif isinstance(raw, int) and raw in (0, 1):
            val = bool(raw)
        elif isinstance(raw, str) and raw.strip().lower() in (
            "1", "0", "true", "false", "yes", "no", "on", "off"
        ):
            val = _to_bool(raw)
        else:
            raise HTTPException(400, f"{canonical} must be a boolean")
    elif kind == "int":
        if isinstance(raw, bool):
            raise HTTPException(400, f"{canonical} must be an integer")
        try:
            fval = float(raw)
            if not fval.is_integer():
                raise ValueError("non-integer")
            val = int(fval)
        except (TypeError, ValueError):
            raise HTTPException(400, f"{canonical} must be an integer")
        lo, hi = spec.get("min"), spec.get("max")
        if lo is not None and val < lo:
            raise HTTPException(400, f"{canonical} must be >= {lo} (got {val})")
        if hi is not None and val > hi:
            raise HTTPException(400, f"{canonical} must be <= {hi} (got {val})")
    elif kind == "float":
        if isinstance(raw, bool):
            raise HTTPException(400, f"{canonical} must be a number")
        try:
            val = float(raw)
        except (TypeError, ValueError):
            raise HTTPException(400, f"{canonical} must be a number")
        lo, hi = spec.get("min"), spec.get("max")
        if lo is not None and val < lo:
            raise HTTPException(400, f"{canonical} must be >= {lo} (got {val})")
        if hi is not None and val > hi:
            raise HTTPException(400, f"{canonical} must be <= {hi} (got {val})")
    elif kind == "select":
        opts = [o["value"] for o in (spec.get("options") or [])]
        if opts and isinstance(opts[0], int):
            try:
                val = int(raw)
            except (TypeError, ValueError):
                raise HTTPException(400, f"{canonical} must be one of {opts}")
        else:
            val = str(raw).strip().lower()
        if val not in opts:
            raise HTTPException(400, f"{canonical} must be one of {opts} (got {raw!r})")
    else:
        val = "" if raw is None else str(raw).strip()
        if canonical == "wiggle_scheme":
            val = val.upper()
            if not val or any(ch not in ("E", "A") for ch in val):
                raise HTTPException(400, "wiggle_scheme must contain only 'E' and 'A'")
    return canonical, spec, val


def format_cfg_value(spec: dict[str, Any], val: Any) -> str:
    if spec["type"] == "bool":
        return "true" if val else "false"
    if spec["type"] == "float":
        return f"{val:g}"
    return str(val)


def build_live_gcode_commands(
    live_updates: list[tuple[str, Any]],
    current_state: dict[str, Any] | None = None,
) -> list[str]:
    """Map validated live setting updates to exact Klipper G-code commands."""
    if not live_updates:
        return []
    values = {k: v for k, v in live_updates}
    cur = current_state or {}
    cmds: list[str] = []

    if "mode" in values:
        cmds.append(f"SET_ACE_MODE MODE={values['mode']}")
    if "language" in values:
        cmds.append(f"MULTIACE_SET_LANGUAGE LANG={values['language']}")
    if "confirm_commands" in values:
        cmds.append(f"ACE_SET_CONFIRM_COMMANDS ENABLE={int(bool(values['confirm_commands']))}")
    if "resistance_pause" in values:
        cmds.append(f"ACE_SET_AIRPRINT_DETECTION ENABLE={int(bool(values['resistance_pause']))}")
    if "quad_replenish" in values or "quad_first" in values:
        en = bool(
            values["quad_replenish"]
            if "quad_replenish" in values
            else cur.get("quad_replenish", False)
        )
        parts = [f"ENABLE={int(en)}"]
        if "quad_first" in values:
            parts.append(f"FIRST={int(bool(values['quad_first']))}")
        cmds.append("ACE_SET_QUAD_REPLENISH " + " ".join(parts))
    if "pickup_cleaning" in values:
        cmds.append(f"ACE_SET_PICKUP_CLEANING ENABLE={int(bool(values['pickup_cleaning']))}")
    if "stock_pull_table" in values:
        cmds.append(f"ACE_SET_STOCK_PULL TABLE={int(bool(values['stock_pull_table']))}")

    purge_parts: list[str] = []
    if "swap_purge_scale" in values:
        purge_parts.append(f"SCALE={int(values['swap_purge_scale'])}")
    if "swap_purge_floor" in values:
        purge_parts.append(f"FLOOR={int(values['swap_purge_floor'])}")
    if "swap_purge_cap" in values:
        purge_parts.append(f"CAP={int(values['swap_purge_cap'])}")
    if "purge_matrix" in values:
        purge_parts.append(f"MATRIX={int(bool(values['purge_matrix']))}")
    if purge_parts:
        cmds.append("ACE_SET_PURGE " + " ".join(purge_parts))

    if "bg_mode" in values:
        cmds.append(f"ACE_BG_SET_MODE MODE={values['bg_mode']}")
    if "remember_filament" in values:
        cmds.append(f"ACE_SET_REMEMBER_FILAMENT ENABLE={int(bool(values['remember_filament']))}")
    if "pa_sync" in values:
        cmds.append(f"ACE_SET_PA_SYNC ENABLE={int(bool(values['pa_sync']))}")

    sm_parts: list[str] = []
    if "spoolman_url" in values:
        sm_parts.append(f"URL={values['spoolman_url']}")
    if "spool_mode" in values:
        sm_parts.append(f"MODE={values['spool_mode']}")
    if "spoolman_auto_sync" in values:
        sm_parts.append(f"AUTO={int(bool(values['spoolman_auto_sync']))}")
    if sm_parts:
        cmds.append("ACE_SET_SPOOLMAN " + " ".join(sm_parts))

    tw_parts: list[str] = []
    if "tag_write_format" in values:
        tw_parts.append(f"FORMAT={values['tag_write_format']}")
    if "tag_write_uid_sku" in values:
        tw_parts.append(f"UID_SKU={int(bool(values['tag_write_uid_sku']))}")
    if tw_parts:
        cmds.append("ACE_SET_TAG_WRITE " + " ".join(tw_parts))

    pf_parts: list[str] = []
    if "preflight_max_copies" in values:
        pf_parts.append(f"MAX={int(values['preflight_max_copies'])}")
    if "preflight_copies_strict" in values:
        pf_parts.append(f"STRICT={int(bool(values['preflight_copies_strict']))}")
    if pf_parts:
        cmds.append("ACE_SET_PREFLIGHT_COPIES " + " ".join(pf_parts))

    if "state_debug" in values:
        cmds.append(f"ACE_DEBUG ENABLE={int(bool(values['state_debug']))}")
    if "usb_debug" in values:
        cmds.append(f"ACE_USB_DEBUG ENABLE={int(bool(values['usb_debug']))}")

    return cmds


def build_auto_dry_gcode(payload: dict[str, Any], unit_info: dict[str, Any] | None = None) -> str:
    """Build exact ACE_SET_AUTO_DRY command from structured payload."""
    if not isinstance(payload, dict) or "ace" not in payload:
        raise HTTPException(400, "auto_dry requires ace index (0..3)")
    try:
        ace_idx = int(payload["ace"])
    except (TypeError, ValueError):
        raise HTTPException(400, "auto_dry.ace must be an integer 0..3")
    if ace_idx < 0 or ace_idx > 3:
        raise HTTPException(400, "auto_dry.ace must be 0..3")

    max_temp = 65
    if unit_info and unit_info.get("dryer_max_temp") is not None:
        try:
            max_temp = min(65, int(unit_info["dryer_max_temp"]))
        except (TypeError, ValueError):
            max_temp = 65

    has_humidity = bool(unit_info.get("has_humidity")) if unit_info else None
    has_ext_rh = bool(unit_info.get("external_humidity_fresh")) if unit_info else False

    parts = [f"ACE={ace_idx}"]
    if payload.get("enabled") is not None:
        parts.append(f"ENABLE={int(_to_bool(payload['enabled']))}")

    rh_start = payload.get("rh_start")
    rh_end = payload.get("rh_end")
    master = payload.get("master")
    add_time = payload.get("add_time")

    if has_humidity is True:
        if master is not None and int(master) >= 0:
            raise HTTPException(400, f"ACE {ace_idx + 1} has its own humidity sensor and cannot use MASTER")
        master = None
        add_time = None
    elif has_humidity is False and not has_ext_rh and master is not None and int(master) >= 0:
        rh_start = None
        rh_end = None

    if rh_start is not None:
        v = float(rh_start)
        if v < 5.0 or v > 95.0:
            raise HTTPException(400, "auto_dry.rh_start must be 5..95")
        parts.append(f"RH_START={v:g}")
    if rh_end is not None:
        v = float(rh_end)
        if v < 1.0 or v > 94.0:
            raise HTTPException(400, "auto_dry.rh_end must be 1..94")
        parts.append(f"RH_END={v:g}")
    if rh_start is not None and rh_end is not None and float(rh_end) >= float(rh_start):
        raise HTTPException(400, "auto_dry.rh_end must be strictly less than rh_start")
    if payload.get("temp") is not None:
        t = int(payload["temp"])
        if t < 35 or t > max_temp:
            raise HTTPException(400, f"auto_dry.temp must be 35..{max_temp}")
        parts.append(f"TEMP={t}")
    if master is not None:
        m = int(master)
        if m < -1 or m > 3:
            raise HTTPException(400, "auto_dry.master must be -1..3")
        parts.append(f"MASTER={m}")
    if add_time is not None:
        a = int(add_time)
        if a < 0 or a > 600:
            raise HTTPException(400, "auto_dry.add_time must be 0..600")
        parts.append(f"ADD_TIME={a}")

    if len(parts) == 1:
        raise HTTPException(400, "auto_dry requires at least one parameter to set")
    return "ACE_SET_AUTO_DRY " + " ".join(parts)


def build_dry_rotation_gcode(payload: dict[str, Any]) -> str:
    """Build exact ACE_SET_DRY_ROTATION command from structured payload."""
    if not isinstance(payload, dict) or "ace" not in payload or "enabled" not in payload:
        raise HTTPException(400, "dry_rotation requires ace (0..3) and enabled (bool)")
    try:
        ace_idx = int(payload["ace"])
    except (TypeError, ValueError):
        raise HTTPException(400, "dry_rotation.ace must be an integer 0..3")
    if ace_idx < 0 or ace_idx > 3:
        raise HTTPException(400, "dry_rotation.ace must be 0..3")
    en = int(_to_bool(payload["enabled"]))
    return f"ACE_SET_DRY_ROTATION ACE={ace_idx} ENABLE={en}"


def build_bg_head_gcode(payload: dict[str, Any]) -> str:
    """Build exact ACE_BG_SET_HEAD command from structured payload."""
    if not isinstance(payload, dict) or "head" not in payload or "enabled" not in payload:
        raise HTTPException(400, "bg_head requires head (0..3) and enabled (bool)")
    try:
        head = int(payload["head"])
    except (TypeError, ValueError):
        raise HTTPException(400, "bg_head.head must be an integer 0..3")
    if head < 0 or head > 3:
        raise HTTPException(400, "bg_head.head must be 0..3")
    en = int(_to_bool(payload["enabled"]))
    return f"ACE_BG_SET_HEAD HEAD={head} ENABLE={en}"


def build_head_wiring_gcodes(
    payload: dict[str, Any],
    current_head: dict[str, Any] | None = None,
) -> list[str]:
    """Build exact ACE_SET_HEAD_* commands from structured head_wiring payload."""
    if not isinstance(payload, dict) or "head" not in payload or "kind" not in payload:
        raise HTTPException(400, "head_wiring requires head (0..3) and kind")
    try:
        head = int(payload["head"])
    except (TypeError, ValueError):
        raise HTTPException(400, "head_wiring.head must be an integer 0..3")
    if head < 0 or head > 3:
        raise HTTPException(400, "head_wiring.head must be 0..3")
    kind = str(payload["kind"]).strip().lower()
    if kind not in ("ace", "manual", "feeder"):
        raise HTTPException(400, "head_wiring.kind must be 'ace', 'manual', or 'feeder'")

    cmds: list[str] = []
    cur_manual = bool(current_head.get("manual")) if current_head is not None else None
    cur_feeder = bool(current_head.get("feeder")) if current_head is not None else None

    if kind == "manual":
        if cur_feeder is True:
            cmds.append(f"ACE_SET_HEAD_FEEDER HEAD={head} ENABLE=0")
        cmds.append(f"ACE_SET_HEAD_MANUAL HEAD={head} ENABLE=1")
    elif kind == "feeder":
        if cur_manual is True:
            cmds.append(f"ACE_SET_HEAD_MANUAL HEAD={head} ENABLE=0")
        cmds.append(f"ACE_SET_HEAD_FEEDER HEAD={head} ENABLE=1")
    else:
        if cur_manual is not False:
            cmds.append(f"ACE_SET_HEAD_MANUAL HEAD={head} ENABLE=0")
        if cur_feeder is not False:
            cmds.append(f"ACE_SET_HEAD_FEEDER HEAD={head} ENABLE=0")
        if payload.get("ace") is not None:
            try:
                ace_idx = int(payload["ace"])
            except (TypeError, ValueError):
                raise HTTPException(400, "head_wiring.ace must be an integer 0..3")
            if ace_idx < 0 or ace_idx > 3:
                raise HTTPException(400, "head_wiring.ace must be 0..3")
            cmds.append(f"ACE_SET_HEAD_ACE HEAD={head} ACE={ace_idx}")
    return cmds


def _resolve_setting_value(
    spec: dict[str, Any],
    parsed_state: dict[str, Any],
    raw_status: dict[str, Any] | None,
    cfg_sections: dict[str, Any],
) -> Any:
    key = spec["key"]
    sec = spec["section"]
    cfg_opt = spec.get("cfg_option", key)
    raw_ace = (raw_status or {}).get("ace") or {}
    ace_cfg = cfg_sections.get("ace") or {}
    bg_cfg = cfg_sections.get("ace_bg_swap") or {}

    if sec == "live":
        if key == "mode":
            return parsed_state.get("mode") or "normal"
        if key == "language":
            return parsed_state.get("language") or ace_cfg.get("language") or "en"
        if key == "confirm_commands":
            if "confirm_commands" in parsed_state:
                return bool(parsed_state["confirm_commands"])
            return _parse_typed(ace_cfg.get("confirm_commands"), spec)
        if key == "resistance_pause":
            if "airprint_detection" in parsed_state:
                return bool(parsed_state["airprint_detection"])
            return _parse_typed(ace_cfg.get("resistance_pause"), spec)
        if key == "quad_replenish":
            if "quad_replenish" in parsed_state:
                return bool(parsed_state["quad_replenish"])
            return _parse_typed(ace_cfg.get("quad_replenish"), spec)
        if key == "quad_first":
            if "quad_first" in parsed_state:
                return bool(parsed_state["quad_first"])
            return _parse_typed(ace_cfg.get("quad_first"), spec)
        if key == "pickup_cleaning":
            if "pickup_cleaning" in parsed_state:
                return bool(parsed_state["pickup_cleaning"])
            return _parse_typed(ace_cfg.get("pickup_cleaning"), spec)
        if key == "stock_pull_table":
            if "stock_pull_table" in raw_ace:
                return bool(raw_ace["stock_pull_table"])
            return _parse_typed(ace_cfg.get("stock_pull_table"), spec)
        if key == "purge_matrix":
            if "purge_matrix" in parsed_state:
                return bool(parsed_state["purge_matrix"])
            return _parse_typed(ace_cfg.get("purge_matrix"), spec)
        if key == "swap_purge_scale":
            if parsed_state.get("purge_scale") is not None:
                return int(parsed_state["purge_scale"])
            return _parse_typed(ace_cfg.get("swap_purge_scale"), spec)
        if key == "swap_purge_floor":
            if parsed_state.get("purge_floor") is not None:
                return int(parsed_state["purge_floor"])
            return _parse_typed(ace_cfg.get("swap_purge_floor"), spec)
        if key == "swap_purge_cap":
            if parsed_state.get("purge_cap") is not None:
                return int(parsed_state["purge_cap"])
            return _parse_typed(ace_cfg.get("swap_purge_cap"), spec)
        if key == "bg_mode":
            lm = ((parsed_state.get("bg_swap") or {}).get("load_mode") or "").lower()
            if lm in ("full", "transport"):
                return lm
            if lm == "none":
                return "unload"
            raw_le = (bg_cfg.get("load_enabled") or "").strip().lower()
            if raw_le == "transport":
                return "transport"
            if raw_le in ("0", "false", "no", "off"):
                return "unload"
            return "full"
        if key == "remember_filament":
            if "remember_filament" in parsed_state:
                return bool(parsed_state["remember_filament"])
            return _parse_typed(ace_cfg.get("remember_filament"), spec)
        if key == "pa_sync":
            if "pa_sync" in parsed_state:
                return bool(parsed_state["pa_sync"])
            return _parse_typed(ace_cfg.get("pa_sync"), spec)
        if key == "spool_mode":
            return parsed_state.get("spool_mode") or _parse_typed(ace_cfg.get("spool_mode"), spec)
        if key == "spoolman_url":
            if "spoolman_url" in parsed_state:
                return str(parsed_state.get("spoolman_url") or "")
            return str(ace_cfg.get("spoolman_url") or "")
        if key == "spoolman_auto_sync":
            if "spoolman_auto" in parsed_state:
                return bool(parsed_state["spoolman_auto"])
            return _parse_typed(ace_cfg.get("spoolman_auto_sync"), spec)
        if key == "tag_write_format":
            return parsed_state.get("tag_write_format") or _parse_typed(
                ace_cfg.get("tag_write_format"), spec
            )
        if key == "tag_write_uid_sku":
            if "tag_write_uid_sku" in parsed_state:
                return bool(parsed_state["tag_write_uid_sku"])
            return _parse_typed(ace_cfg.get("tag_write_uid_sku"), spec)
        if key == "preflight_max_copies":
            if parsed_state.get("preflight_max_copies") is not None:
                return int(parsed_state["preflight_max_copies"])
            return _parse_typed(ace_cfg.get("preflight_max_copies"), spec)
        if key == "preflight_copies_strict":
            if "preflight_copies_strict" in parsed_state:
                return bool(parsed_state["preflight_copies_strict"])
            return _parse_typed(ace_cfg.get("preflight_copies_strict"), spec)
        if key in ("state_debug", "usb_debug"):
            return _parse_typed(ace_cfg.get(cfg_opt), spec)

    source_map = bg_cfg if sec == "ace_bg_swap" else ace_cfg
    return _parse_typed(source_map.get(cfg_opt), spec)


def build_settings_catalog(
    cfg_text: str,
    parsed_state: dict[str, Any],
    raw_status: dict[str, Any] | None,
    summaries: dict[str, Any],
    klipper_connected: bool = True,
) -> dict[str, Any]:
    """Assemble the GET /api/settings/catalog response."""
    cfg_sections = parse_cfg_sections(cfg_text)
    raw_ace = (raw_status or {}).get("ace") or {}
    raw_aces_by_idx = {
        int(a.get("idx", n)): a
        for n, a in enumerate(raw_ace.get("aces") or [])
        if isinstance(a, dict)
    }
    raw_head_source = raw_ace.get("head_source") or {}
    raw_head_ace = raw_ace.get("head_ace") or parsed_state.get("head_ace") or {}
    bg_state = parsed_state.get("bg_swap") or {}
    bg_enabled_heads = set(int(h) for h in (bg_state.get("enabled_heads") or []))
    th_by_idx = {
        int(t.get("idx", n)): t
        for n, t in enumerate(parsed_state.get("toolheads") or [])
        if isinstance(t, dict)
    }

    heads: list[dict[str, Any]] = []
    for h in range(4):
        th = th_by_idx.get(h, {})
        ace_val = raw_head_ace.get(str(h), raw_head_ace.get(h, h))
        try:
            ace_idx = int(ace_val)
        except (TypeError, ValueError):
            ace_idx = h
        src = raw_head_source.get(str(h), raw_head_source.get(h))
        if src is None and th.get("ace") is not None and th.get("slot") is not None:
            src = {"ace_index": th.get("ace"), "slot": th.get("slot")}
        heads.append({
            "idx": h,
            "name": f"T{h}",
            "manual": bool(th.get("manual", False)),
            "feeder": bool(th.get("feeder", False)),
            "ace_index": ace_idx,
            "source": src,
            "bg_enabled": h in bg_enabled_heads,
        })

    per_ace_cfg = cfg_sections.get("per_ace") or {}
    parsed_aces_by_idx = {
        int(a.get("idx", n)): a
        for n, a in enumerate(parsed_state.get("aces") or [])
        if isinstance(a, dict)
    }
    max_temp_cfg = _parse_typed(
        (cfg_sections.get("ace") or {}).get("max_dryer_temperature"),
        SCHEMA_BY_KEY["max_dryer_temperature"],
    )
    aces: list[dict[str, Any]] = []
    ace_indices = sorted(set(parsed_aces_by_idx.keys()) | set(raw_aces_by_idx.keys()) | set(per_ace_cfg.keys()))
    if not ace_indices:
        ace_indices = [0]
    for idx in ace_indices:
        u = parsed_aces_by_idx.get(idx, {})
        raw_u = raw_aces_by_idx.get(idx, {})
        aces.append({
            "idx": idx,
            "label": f"ACE {idx + 1}",
            "unit_key": str(u.get("unit_key") or raw_u.get("unit_key") or ""),
            "model": str(u.get("model") or raw_u.get("model") or ""),
            "protocol": str(u.get("protocol") or raw_u.get("protocol") or ""),
            "firmware": str(u.get("firmware") or raw_u.get("firmware") or ""),
            "connected": bool(
                u["connected"] if u.get("connected") is not None else raw_u.get("connected", False)
            ),
            "has_dryer": bool(u.get("has_dryer", False)),
            "has_humidity": bool(u.get("has_humidity", False)),
            "dryer_max_temp": (
                u.get("dryer_max_temp")
                if u.get("dryer_max_temp") is not None
                else raw_u.get("dryer_max_temp", max_temp_cfg)
            ),
            "auto_dry": u.get("auto_dry") or raw_u.get("auto_dry") or {},
            "auto_dry_running": bool(u.get("auto_dry_running") or raw_u.get("auto_dry_running", False)),
            "dry_rotation_supported": bool(
                u.get("dry_rotation_supported") or raw_u.get("dry_rotation_supported", False)
            ),
            "dry_rotation_enabled": bool(
                u.get("dry_rotation_enabled") or raw_u.get("dry_rotation_enabled", False)
            ),
            "humidity": u.get("humidity") if u.get("humidity") is not None else raw_u.get("humidity"),
            "humidity_source": u.get("humidity_source") or raw_u.get("humidity_source"),
            "humidity_effective": (
                u.get("humidity_effective")
                if u.get("humidity_effective") is not None
                else raw_u.get("humidity_effective")
            ),
            "per_ace_cfg": dict(per_ace_cfg.get(idx) or {}),
        })

    items_by_group: dict[str, list[dict[str, Any]]] = {g["id"]: [] for g in SETTINGS_GROUPS}
    for spec in SETTINGS_SCHEMA:
        val = _resolve_setting_value(spec, parsed_state, raw_status, cfg_sections)
        item = {
            "key": spec["key"],
            "section": spec["section"],
            "group": spec["group"],
            "label": spec["label"],
            "description": spec["description"],
            "type": spec["type"],
            "value": val,
            "default": spec["default"],
            "min": spec.get("min"),
            "max": spec.get("max"),
            "step": spec.get("step"),
            "unit": spec.get("unit"),
            "options": spec.get("options"),
            "effect": spec["effect"],
            "advanced": bool(spec.get("advanced", False)),
        }
        items_by_group[spec["group"]].append(item)

    groups = [
        {
            "id": g["id"],
            "title": g["title"],
            "description": g["description"],
            "items": items_by_group[g["id"]],
        }
        for g in SETTINGS_GROUPS
    ]

    return {
        "sha1": cfg_sha1(cfg_text) if cfg_text else "",
        "klipper_connected": klipper_connected,
        "mode": parsed_state.get("mode") or "normal",
        "language": parsed_state.get("language") or (cfg_sections.get("ace") or {}).get("language") or "en",
        "heads": heads,
        "aces": aces,
        "groups": groups,
        "bg_swap": {
            "available": bool(bg_state.get("available", False)),
            "version": bg_state.get("version"),
            "mode": _resolve_setting_value(
                SCHEMA_BY_KEY["bg_mode"], parsed_state, raw_status, cfg_sections
            ),
            "enabled_heads": sorted(bg_enabled_heads),
        },
        "tipform": summaries.get("tipform", {"supported": False, "mode": "stock", "tables": {}}),
        "notify": summaries.get("notify", {"url": "", "level": "error"}),
        "spoolman": summaries.get("spoolman", {}),
        "orca": summaries.get("orca", {}),
        "preflight": summaries.get("preflight", {}),
        "debug_mode": summaries.get("debug_mode", {"enabled": False}),
        "snapshots": summaries.get("snapshots", {"items": [], "head_items": []}),
    }


def plan_settings_apply(
    updates: list[dict[str, Any]],
    cfg_text: str | None = None,
    current_state: dict[str, Any] | None = None,
    raw_status: dict[str, Any] | None = None,
    auto_dry: Any = None,
    dry_rotation: Any = None,
    head_wiring: Any = None,
    bg_head: Any = None,
) -> dict[str, Any]:
    """Validate updates & structured actions, returning G-code scripts and cfg patches."""
    live_pairs: list[tuple[str, Any]] = []
    cfg_patches: dict[str, dict[str, str]] = {}
    applied_cfg: list[dict[str, Any]] = []
    applied_live_keys: list[str] = []
    validated_cfg_values: dict[str, Any] = {}

    for upd in updates or []:
        if not isinstance(upd, dict) or "key" not in upd:
            raise HTTPException(400, "each update must be {key, value}")
        canonical, spec, val = validate_setting_value(str(upd["key"]), upd.get("value"))
        if spec["section"] == "live":
            live_pairs.append((canonical, val))
            applied_live_keys.append(canonical)
        else:
            sec = spec["section"]
            cfg_opt = spec.get("cfg_option", canonical)
            cfg_patches.setdefault(sec, {})[cfg_opt] = format_cfg_value(spec, val)
            validated_cfg_values[canonical] = val
            applied_cfg.append({"key": canonical, "section": sec, "option": cfg_opt, "value": val})

    # Cross-field validation for v2_feed_check_* and dryer_temp <= max_dryer_temperature.
    if cfg_text is not None or (
        "v2_feed_check_error_length" in validated_cfg_values
        or "v2_feed_check_check_length" in validated_cfg_values
    ):
        existing_ace = parse_cfg_sections(cfg_text or "").get("ace") or {}
        chk = validated_cfg_values.get(
            "v2_feed_check_check_length",
            _parse_typed(existing_ace.get("v2_feed_check_check_length"),
                         SCHEMA_BY_KEY["v2_feed_check_check_length"]),
        )
        err = validated_cfg_values.get(
            "v2_feed_check_error_length",
            _parse_typed(existing_ace.get("v2_feed_check_error_length"),
                         SCHEMA_BY_KEY["v2_feed_check_error_length"]),
        )
        if err > chk:
            raise HTTPException(
                400,
                f"v2_feed_check_error_length ({err}) must be <= v2_feed_check_check_length ({chk})",
            )
        max_dt = validated_cfg_values.get(
            "max_dryer_temperature",
            _parse_typed(existing_ace.get("max_dryer_temperature"),
                         SCHEMA_BY_KEY["max_dryer_temperature"]),
        )
        dt = validated_cfg_values.get("dryer_temp")
        if dt is not None and dt > max_dt:
            raise HTTPException(
                400,
                f"dryer_temp ({dt}) cannot exceed max_dryer_temperature ({max_dt})",
            )

    gcodes = build_live_gcode_commands(live_pairs, current_state=current_state)

    raw_ace = (raw_status or {}).get("ace") or {}
    raw_aces_by_idx = {
        int(a.get("idx", n)): a
        for n, a in enumerate(raw_ace.get("aces") or [])
        if isinstance(a, dict)
    }
    parsed_aces_by_idx = {
        int(a.get("idx", n)): a
        for n, a in enumerate((current_state or {}).get("aces") or [])
        if isinstance(a, dict)
    }
    th_by_idx = {
        int(t.get("idx", n)): t
        for n, t in enumerate((current_state or {}).get("toolheads") or [])
        if isinstance(t, dict)
    }

    def _as_list(val: Any) -> list[dict[str, Any]]:
        if val is None:
            return []
        return val if isinstance(val, list) else [val]

    for item in _as_list(auto_dry):
        idx = item.get("ace") if isinstance(item, dict) else None
        u_info = None
        if idx is not None:
            try:
                i = int(idx)
                u_info = dict(raw_aces_by_idx.get(i) or parsed_aces_by_idx.get(i) or {})
            except (TypeError, ValueError):
                pass
        gcodes.append(build_auto_dry_gcode(item, unit_info=u_info))
        applied_live_keys.append(f"auto_dry:{item.get('ace')}")

    for item in _as_list(dry_rotation):
        gcodes.append(build_dry_rotation_gcode(item))
        applied_live_keys.append(f"dry_rotation:{item.get('ace')}")

    for item in _as_list(head_wiring):
        h = item.get("head") if isinstance(item, dict) else None
        cur_h = None
        if h is not None:
            try:
                cur_h = th_by_idx.get(int(h))
            except (TypeError, ValueError):
                pass
        gcodes.extend(build_head_wiring_gcodes(item, current_head=cur_h))
        applied_live_keys.append(f"head_wiring:{item.get('head')}")

    for item in _as_list(bg_head):
        gcodes.append(build_bg_head_gcode(item))
        applied_live_keys.append(f"bg_head:{item.get('head')}")

    return {
        "gcodes": gcodes,
        "cfg_patches": cfg_patches,
        "applied_live": applied_live_keys,
        "applied_cfg": applied_cfg,
    }
