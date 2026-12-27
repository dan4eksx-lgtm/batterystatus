#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

APP_NAME = "BattWatch"
APP_VERSION = "2.0.0"

DATA_DIR = Path.home() / ".local" / "share" / "battwatch"
DB_PATH = DATA_DIR / "history.db"
PROC_STATE_PATH = DATA_DIR / "proc_state.json"
SETTINGS_PATH = DATA_DIR / "settings.json"

SYS_POWER = Path("/sys/class/power_supply")
SYS_HWMON = Path("/sys/class/hwmon")
SYS_THERMAL = Path("/sys/class/thermal")
SYS_BACKLIGHT = Path("/sys/class/backlight")
SYS_DRM = Path("/sys/class/drm")

DEFAULT_SETTINGS: dict[str, Any] = {
    "theme": "dark",
    "range_key": "24h",
    "app_metric": "pct",
    "tray_enabled": True,
}


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_settings() -> dict[str, Any]:
    ensure_data_dir()
    data = dict(DEFAULT_SETTINGS)
    try:
        if SETTINGS_PATH.exists():
            raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data.update(raw)
    except Exception:
        pass
    return data


def save_settings(data: dict[str, Any]) -> None:
    ensure_data_dir()
    tmp = SETTINGS_PATH.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_PATH)
    except Exception:
        pass


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except Exception:
        return None


def read_int(path: Path) -> int | None:
    val = read_text(path)
    if val is None:
        return None
    try:
        return int(val)
    except ValueError:
        return None


def read_float(path: Path) -> float | None:
    val = read_text(path)
    if val is None:
        return None
    try:
        return float(val)
    except ValueError:
        return None


def get_laptop_model() -> str:
    vendor = read_text(Path("/sys/class/dmi/id/sys_vendor")) or ""
    product = read_text(Path("/sys/class/dmi/id/product_name")) or ""
    combined = f"{vendor} {product}".strip()
    combined = re.sub(r"\s+", " ", combined)
    if not combined or combined.lower() in {"to be filled by o.e.m.", "default string"}:
        return "Linux Laptop"
    return combined[:42]


def format_duration(minutes: float | None) -> str:
    if minutes is None or minutes < 0:
        return "—"
    total = int(round(minutes))
    if total < 1:
        return "< 1 мин"
    if total < 60:
        return f"{total} мин"
    hours = total // 60
    mins = total % 60
    if mins == 0:
        return f"{hours} ч"
    return f"{hours} ч {mins} мин"


def format_cpu_time(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f} с"
    mins = int(seconds // 60)
    secs = int(seconds % 60)
    if mins < 60:
        return f"{mins}м {secs}с"
    hrs = mins // 60
    mins = mins % 60
    return f"{hrs}ч {mins}м"


def find_primary_battery() -> Path | None:
    if not SYS_POWER.exists():
        return None
    candidates: list[Path] = []
    for entry in sorted(SYS_POWER.iterdir()):
        if not entry.is_dir():
            continue
        if read_text(entry / "type") != "Battery":
            continue
        if read_text(entry / "scope") == "Device":
            continue
        candidates.append(entry)
    for c in candidates:
        if c.name.upper().startswith("BAT"):
            return c
    return candidates[0] if candidates else None


def read_ac_online() -> bool:
    if not SYS_POWER.exists():
        return False
    for entry in SYS_POWER.iterdir():
        if not entry.is_dir():
            continue
        if read_text(entry / "type") == "Mains":
            if read_int(entry / "online") == 1:
                return True
    return False


def read_peripheral_batteries() -> list[dict[str, Any]]:
    devices: list[dict[str, Any]] = []
    if not SYS_POWER.exists():
        return devices
    for entry in sorted(SYS_POWER.iterdir()):
        if not entry.is_dir():
            continue
        if read_text(entry / "scope") == "Device":
            cap = read_int(entry / "capacity")
            if cap is None:
                continue
            model = read_text(entry / "model_name") or entry.name
            status = read_text(entry / "status") or "—"
            devices.append({"name": model, "percent": cap, "status": status})
    return devices


def read_battery_info() -> dict[str, Any]:
    bat = find_primary_battery()
    ac_online = read_ac_online()
    if bat is None:
        return {
            "present": False,
            "name": "—",
            "percent": 0.0,
            "status": "Unknown",
            "ac_online": ac_online,
            "power_w": 0.0,
            "voltage_v": None,
            "voltage_design_v": None,
            "current_a": None,
            "energy_wh": None,
            "full_wh": None,
            "design_wh": None,
            "full_mah": None,
            "design_mah": None,
            "health_pct": None,
            "wear_pct": None,
            "cycle_count": None,
            "temp_c": None,
            "time_to_empty_min": None,
            "time_to_full_min": None,
            "manufacturer": "—",
            "model": "—",
            "serial": "—",
            "technology": "—",
            "charge_control_end": None,
            "peripherals": read_peripheral_batteries(),
        }

    status = read_text(bat / "status") or "Unknown"
    volt_uv = read_float(bat / "voltage_now")
    volt_design_uv = read_float(bat / "voltage_min_design")
    voltage_v = volt_uv / 1e6 if volt_uv else None
    voltage_design_v = volt_design_uv / 1e6 if volt_design_uv else voltage_v

    e_now = read_float(bat / "energy_now")
    e_full = read_float(bat / "energy_full")
    e_design = read_float(bat / "energy_full_design")
    p_now = read_float(bat / "power_now")

    c_now = read_float(bat / "charge_now")
    c_full = read_float(bat / "charge_full")
    c_design = read_float(bat / "charge_full_design")
    i_now = read_float(bat / "current_now")

    v_ref = voltage_design_v or voltage_v or 11.4

    energy_wh: float | None = None
    full_wh: float | None = None
    design_wh: float | None = None
    full_mah: float | None = None
    design_mah: float | None = None

    if e_now is not None and e_full is not None:
        energy_wh = e_now / 1e6
        full_wh = e_full / 1e6
        design_wh = (e_design / 1e6) if e_design else None
        if v_ref > 0:
            full_mah = (full_wh / v_ref) * 1000.0
            design_mah = (design_wh / v_ref) * 1000.0 if design_wh else None
    elif c_now is not None and c_full is not None:
        full_mah = c_full / 1000.0
        design_mah = (c_design / 1000.0) if c_design else None
        energy_wh = (c_now / 1e6) * v_ref
        full_wh = (c_full / 1e6) * v_ref
        design_wh = ((c_design / 1e6) * v_ref) if c_design else None

    current_a: float | None = None
    if i_now is not None:
        current_a = abs(i_now) / 1e6

    power_w = 0.0
    if p_now is not None:
        power_w = abs(p_now) / 1e6
    elif current_a is not None and voltage_v is not None:
        power_w = current_a * voltage_v
    if current_a is None and power_w > 0 and voltage_v and voltage_v > 0:
        current_a = power_w / voltage_v

    cap_sys = read_float(bat / "capacity")
    if cap_sys is not None:
        percent = max(0.0, min(100.0, cap_sys))
    elif energy_wh is not None and full_wh and full_wh > 0:
        percent = max(0.0, min(100.0, (energy_wh / full_wh) * 100.0))
    else:
        percent = 0.0

    health_pct: float | None = None
    wear_pct: float | None = None
    if full_wh and design_wh and design_wh > 0:
        health_pct = (full_wh / design_wh) * 100.0
        wear_pct = max(0.0, 100.0 - health_pct)

    time_to_empty_min: float | None = None
    time_to_full_min: float | None = None
    if status == "Discharging" and power_w > 0.3 and energy_wh is not None:
        mins = (energy_wh / power_w) * 60.0
        if 0 < mins < 48 * 60:
            time_to_empty_min = mins
    elif status == "Charging" and power_w > 0.3 and energy_wh is not None and full_wh is not None:
        rem = max(0.0, full_wh - energy_wh)
        mins = (rem / power_w) * 60.0
        if 0 < mins < 24 * 60:
            time_to_full_min = mins

    raw_temp = read_float(bat / "temp")
    temp_c: float | None = None
    if raw_temp is not None:
        cand = raw_temp / 10.0
        if -20.0 < cand < 110.0:
            temp_c = cand

    cycle = read_int(bat / "cycle_count")
    if cycle is not None and cycle < 0:
        cycle = None

    return {
        "present": True,
        "name": bat.name,
        "percent": percent,
        "status": status,
        "ac_online": ac_online,
        "power_w": power_w,
        "voltage_v": voltage_v,
        "voltage_design_v": voltage_design_v,
        "current_a": current_a,
        "energy_wh": energy_wh,
        "full_wh": full_wh,
        "design_wh": design_wh,
        "full_mah": full_mah,
        "design_mah": design_mah,
        "health_pct": health_pct,
        "wear_pct": wear_pct,
        "cycle_count": cycle,
        "temp_c": temp_c,
        "time_to_empty_min": time_to_empty_min,
        "time_to_full_min": time_to_full_min,
        "manufacturer": read_text(bat / "manufacturer") or "—",
        "model": read_text(bat / "model_name") or "—",
        "serial": read_text(bat / "serial_number") or "—",
        "technology": read_text(bat / "technology") or "—",
        "charge_control_end": read_int(bat / "charge_control_end_threshold"),
        "peripherals": read_peripheral_batteries(),
    }


def read_thermal_sensors() -> list[dict[str, Any]]:
    sensors: list[dict[str, Any]] = []
    seen_labels: set[str] = set()
    if SYS_HWMON.exists():
        for hm in sorted(SYS_HWMON.iterdir()):
            if not hm.is_dir():
                continue
            chip = read_text(hm / "name") or hm.name
            for tf in sorted(hm.glob("temp*_input")):
                raw = read_float(tf)
                if raw is None:
                    continue
                temp_c = raw / 1000.0
                if not (-10.0 < temp_c < 130.0):
                    continue
                lbl_path = tf.with_name(tf.name.replace("_input", "_label"))
                lbl = read_text(lbl_path) or tf.stem.replace("_input", "")
                nice_name = f"{chip} — {lbl}"
                if nice_name in seen_labels:
                    continue
                seen_labels.add(nice_name)
                sensors.append({"group": chip, "label": nice_name, "temp_c": temp_c})
    if not sensors and SYS_THERMAL.exists():
        for tz in sorted(SYS_THERMAL.glob("thermal_zone*")):
            raw = read_float(tz / "temp")
            if raw is None:
                continue
            temp_c = raw / 1000.0
            if not (-10.0 < temp_c < 130.0):
                continue
            ztype = read_text(tz / "type") or tz.name
            sensors.append({"group": "thermal", "label": ztype, "temp_c": temp_c})
    return sensors[:16]


def read_cpu_freq_ghz() -> float | None:
    freqs: list[float] = []
    for p in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/cpufreq/scaling_cur_freq"):
        val = read_float(p)
        if val and val > 0:
            freqs.append(val / 1e6)
    if freqs:
        return sum(freqs) / len(freqs)
    return None


def read_memory_info() -> tuple[float, float]:
    mem: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2:
                mem[parts[0].rstrip(":")] = int(parts[1])
        total_gb = mem.get("MemTotal", 0) / (1024.0 * 1024.0)
        avail_gb = mem.get("MemAvailable", 0) / (1024.0 * 1024.0)
        return max(0.0, total_gb - avail_gb), total_gb
    except Exception:
        return 0.0, 0.0


def read_brightness_pct() -> int | None:
    if not SYS_BACKLIGHT.exists():
        return None
    for entry in sorted(SYS_BACKLIGHT.iterdir()):
        cur = read_float(entry / "brightness")
        mx = read_float(entry / "max_brightness")
        if cur is not None and mx and mx > 0:
            return int(round((cur / mx) * 100.0))
    return None


def read_gpu_passive_state() -> str:
    if not SYS_DRM.exists():
        return "—"
    states: list[str] = []
    for card in sorted(SYS_DRM.glob("card[0-9]")):
        dev = card / "device"
        vendor = read_text(dev / "vendor")
        pstate = read_text(dev / "power" / "runtime_status") or read_text(dev / "power_state")
        if vendor == "0x10de":
            label = "Спящий (D3cold)" if pstate in {"suspended", "D3cold"} else f"Активный ({pstate or 'D0'})"
            states.append(f"NVIDIA: {label}")
        elif vendor == "0x8086":
            states.append("Intel iGPU")
        elif vendor == "0x1002":
            states.append("AMD iGPU")
    return " • ".join(dict.fromkeys(states)) if states else "—"


def query_nvidia_smi() -> str | None:
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,temperature.gpu,power.draw,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            timeout=2.0,
            text=True,
        ).strip()
        if not out:
            return None
        line = out.splitlines()[0]
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 6:
            return f"{parts[0]} • {parts[1]}°C • {parts[2]} Вт • Загр. {parts[3]}% • VRAM {parts[4]}/{parts[5]} МиБ"
        return line
    except Exception:
        return None


def get_power_profile() -> str | None:
    if not shutil.which("powerprofilesctl"):
        return None
    try:
        out = subprocess.check_output(
            ["powerprofilesctl", "get"],
            stderr=subprocess.DEVNULL,
            timeout=1.5,
            text=True,
        ).strip()
        return out if out in {"power-saver", "balanced", "performance"} else None
    except Exception:
        return None


def set_power_profile(profile: str) -> bool:
    if profile not in {"power-saver", "balanced", "performance"}:
        return False
    if not shutil.which("powerprofilesctl"):
        return False
    try:
        subprocess.check_call(
            ["powerprofilesctl", "set", profile],
            stderr=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            timeout=2.0,
        )
        return True
    except Exception:
        return False


def read_system_sensors() -> dict[str, Any]:
    mem_used, mem_total = read_memory_info()
    disk = shutil.disk_usage("/")
    try:
        load1, load5, _ = os.getloadavg()
    except Exception:
        load1, load5 = 0.0, 0.0
    try:
        uptime_sec = float(Path("/proc/uptime").read_text(encoding="utf-8").split()[0])
    except Exception:
        uptime_sec = 0.0
    return {
        "thermals": read_thermal_sensors(),
        "cpu_freq_ghz": read_cpu_freq_ghz(),
        "cpu_count": os.cpu_count() or 1,
        "load1": load1,
        "load5": load5,
        "mem_used_gb": mem_used,
        "mem_total_gb": mem_total,
        "disk_used_gb": disk.used / (1024.0**3),
        "disk_total_gb": disk.total / (1024.0**3),
        "brightness_pct": read_brightness_pct(),
        "gpu_state": read_gpu_passive_state(),
        "power_profile": get_power_profile(),
        "kernel": os.uname().release,
        "uptime_min": uptime_sec / 60.0,
    }


APP_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"google-chrome|chrome_crashpad|/opt/google/chrome|^chrome$", re.I), "Google Chrome", "google-chrome"),
    (re.compile(r"chromium", re.I), "Chromium", "chromium"),
    (re.compile(r"brave-browser|/opt/brave|^brave$", re.I), "Brave", "brave-browser"),
    (re.compile(r"firefox|mozilla|isolated web co|webextensions|rdd process|privileged cont", re.I), "Firefox", "firefox"),
    (re.compile(r"microsoft-edge|msedge", re.I), "Edge", "microsoft-edge"),
    (re.compile(r"opera", re.I), "Opera", "opera"),
    (re.compile(r"yandex-browser|yandex_browser", re.I), "Яндекс Браузер", "yandex-browser"),
    (re.compile(r"/usr/share/code|\bcode-oss\b|^code$", re.I), "VS Code", "code"),
    (re.compile(r"pycharm", re.I), "PyCharm", "pycharm"),
    (re.compile(r"telegram-deskto|telegramdesktop|\btelegram\b", re.I), "Telegram", "telegram"),
    (re.compile(r"discord", re.I), "Discord", "discord"),
    (re.compile(r"spotify", re.I), "Spotify", "spotify"),
    (re.compile(r"steamwebhelper|/steam/|steam$", re.I), "Steam", "steam"),
    (re.compile(r"battwatch", re.I), "BattWatch", "battwatch"),
    (re.compile(r"gnome-shell", re.I), "GNOME Shell", "desktop"),
    (re.compile(r"gnome-terminal|ptyxis|kgx|tilix|alacritty|kitty|konsole|xterm", re.I), "Терминал", "utilities-terminal"),
    (re.compile(r"nautilus", re.I), "Файлы", "system-file-manager"),
    (re.compile(r"libreoffice|soffice\.bin", re.I), "LibreOffice", "libreoffice-writer"),
    (re.compile(r"\bvlc\b", re.I), "VLC", "vlc"),
    (re.compile(r"\bobs\b|obs-studio", re.I), "OBS Studio", "com.obsproject.Studio"),
    (re.compile(r"gimp", re.I), "GIMP", "gimp"),
    (re.compile(r"xwayland|^xorg$", re.I), "Дисплей (Xwayland)", "video-display"),
    (re.compile(r"pipewire|wireplumber|pulseaudio", re.I), "Аудио (PipeWire)", "audio-x-generic"),
    (re.compile(r"snapd|packagekitd|unattended-upgr|apt-get|^apt$|^dpkg$", re.I), "Обновления системы", "system-software-update"),
    (re.compile(r"gnome-software", re.I), "Магазин приложений", "system-software-install"),
    (re.compile(r"networkmanager|wpa_supplicant|systemd-resolve", re.I), "Сеть", "network-wireless"),
    (re.compile(r"systemd|dbus-daemon|dbus-broker|journald|logind|gvfs", re.I), "Система (Linux)", "applications-system"),
    (re.compile(r"dockerd|containerd", re.I), "Docker", "docker"),
    (re.compile(r"flatpak", re.I), "Flatpak", "applications-other"),
    (re.compile(r"node|electron", re.I), "Node / Electron", "applications-development"),
]


def classify_app(comm: str, cmdline: str) -> tuple[str, str]:
    probe = f"{comm} {cmdline}"
    for pattern, label, icon in APP_RULES:
        if pattern.search(probe):
            return label, icon
    if comm.startswith("python"):
        parts = cmdline.split()
        for part in parts[1:]:
            if part.startswith("-"):
                continue
            base = os.path.basename(part)
            if base and base.endswith(".py"):
                return f"Python ({base})", "text-x-python"
            break
        return "Python", "text-x-python"
    clean = comm.strip().rstrip("-_") or "Процесс"
    if len(clean) > 22:
        clean = clean[:22]
    return clean[0].upper() + clean[1:] if len(clean) > 1 else clean.upper(), clean.lower()


def read_proc_snapshot() -> dict[str, dict[str, Any]]:
    snap: dict[str, dict[str, Any]] = {}
    proc_root = Path("/proc")
    page_size = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
    for entry in proc_root.iterdir():
        name = entry.name
        if not name.isdigit():
            continue
        try:
            raw_stat = (entry / "stat").read_text(encoding="utf-8", errors="ignore")
            lparen = raw_stat.find("(")
            rparen = raw_stat.rfind(")")
            if lparen < 0 or rparen < lparen:
                continue
            comm = raw_stat[lparen + 1 : rparen]
            tail = raw_stat[rparen + 2 :].split()
            if len(tail) < 22:
                continue
            ticks = int(tail[11]) + int(tail[12])
            starttime = int(tail[19])
            rss_mb = (int(tail[21]) * page_size) / (1024.0 * 1024.0)

            cmdline = ""
            try:
                raw_cmd = (entry / "cmdline").read_bytes()[:280]
                cmdline = raw_cmd.replace(b"\x00", b" ").decode("utf-8", errors="ignore").strip()
            except Exception:
                pass

            io_bytes = 0
            try:
                for line in (entry / "io").read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.startswith("read_bytes:") or line.startswith("write_bytes:"):
                        io_bytes += int(line.split()[1])
            except Exception:
                pass

            app_name, icon_name = classify_app(comm, cmdline)
            snap[name] = {
                "start": starttime,
                "ticks": ticks,
                "io": io_bytes,
                "rss_mb": rss_mb,
                "app": app_name,
                "icon": icon_name,
            }
        except Exception:
            continue
    return snap


def connect_db() -> sqlite3.Connection:
    ensure_data_dir()
    conn = sqlite3.connect(str(DB_PATH), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    init_db(conn)
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS bw_samples (
            ts INTEGER PRIMARY KEY,
            percent REAL,
            status TEXT,
            ac_online INTEGER,
            power_w REAL,
            voltage_v REAL,
            current_a REAL,
            energy_wh REAL,
            full_wh REAL,
            design_wh REAL,
            temp_c REAL,
            cycle_count INTEGER
        );
        CREATE TABLE IF NOT EXISTS bw_app_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER,
            dt_sec REAL,
            app_name TEXT,
            icon_name TEXT,
            cpu_sec REAL,
            io_mb REAL,
            rss_mb REAL,
            pid_count INTEGER,
            score REAL,
            est_wh REAL,
            is_discharging INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_bw_app_ts ON bw_app_usage(ts);
        CREATE TABLE IF NOT EXISTS bw_health_daily (
            day TEXT PRIMARY KEY,
            avg_full_wh REAL,
            design_wh REAL,
            health_pct REAL,
            cycle_count INTEGER,
            min_temp_c REAL,
            max_temp_c REAL
        );
        CREATE TABLE IF NOT EXISTS bw_meta (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """
    )
    conn.commit()
    _maybe_migrate_v1(conn)


def _maybe_migrate_v1(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT value FROM bw_meta WHERE key='migrated_v1'").fetchone()
    if row is not None:
        return
    try:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'bw_%' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        for tbl in tables:
            cols_info = conn.execute(f'PRAGMA table_info("{tbl}")').fetchall()
            cols = {c[1].lower(): c[1] for c in cols_info}
            ts_col = next((cols[k] for k in ("ts", "timestamp", "time", "created_at") if k in cols), None)
            pct_col = next((cols[k] for k in ("percent", "pct", "capacity", "level") if k in cols), None)
            if not ts_col or not pct_col:
                continue
            status_col = next((cols[k] for k in ("status", "state") if k in cols), None)
            pwr_col = next((cols[k] for k in ("power_w", "power", "watts") if k in cols), None)
            volt_col = next((cols[k] for k in ("voltage_v", "voltage") if k in cols), None)
            full_col = next((cols[k] for k in ("full_wh", "energy_full_wh", "energy_full") if k in cols), None)
            des_col = next((cols[k] for k in ("design_wh", "energy_design_wh", "energy_full_design") if k in cols), None)
            temp_col = next((cols[k] for k in ("temp_c", "temperature", "temp") if k in cols), None)

            sel_parts = [
                f'"{ts_col}"',
                f'"{pct_col}"',
                f'"{status_col}"' if status_col else "'Unknown'",
                f'"{pwr_col}"' if pwr_col else "0.0",
                f'"{volt_col}"' if volt_col else "NULL",
                f'"{full_col}"' if full_col else "NULL",
                f'"{des_col}"' if des_col else "NULL",
                f'"{temp_col}"' if temp_col else "NULL",
            ]
            rows = conn.execute(f'SELECT {", ".join(sel_parts)} FROM "{tbl}"').fetchall()
            migrated = []
            for r in rows:
                try:
                    raw_ts = r[0]
                    if isinstance(raw_ts, str):
                        try:
                            ts_val = int(float(raw_ts))
                        except ValueError:
                            ts_val = int(datetime.fromisoformat(raw_ts.replace("Z", "")).timestamp())
                    else:
                        ts_val = int(raw_ts)
                    if ts_val > 10**12:
                        ts_val //= 1000
                    pct = float(r[1])
                    st = str(r[2] or "Unknown")
                    pwr = float(r[3] or 0.0)
                    volt = float(r[4]) if r[4] is not None else None
                    full_v = float(r[5]) if r[5] is not None else None
                    des_v = float(r[6]) if r[6] is not None else None
                    temp_v = float(r[7]) if r[7] is not None else None
                    ac = 1 if st in {"Charging", "Full", "Not charging"} else 0
                    migrated.append((ts_val, pct, st, ac, pwr, volt, None, None, full_v, des_v, temp_v, None))
                except Exception:
                    continue
            if migrated:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO bw_samples
                    (ts, percent, status, ac_online, power_w, voltage_v, current_a, energy_wh, full_wh, design_wh, temp_c, cycle_count)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    migrated,
                )
        conn.execute("INSERT OR REPLACE INTO bw_meta(key, value) VALUES('migrated_v1', '1')")
        conn.commit()
    except Exception:
        pass
