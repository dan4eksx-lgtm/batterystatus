#!/usr/bin/env python3
from __future__ import annotations
import json, os, re, shutil, signal, sqlite3, subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

APP_NAME = "BattWatch"
APP_VERSION = "2.2.0"

DATA_DIR = Path.home() / ".local" / "share" / "battwatch"
DB_PATH = DATA_DIR / "history.db"
PROC_STATE = DATA_DIR / "proc_state.json"
SETTINGS_PATH = DATA_DIR / "settings.json"
NOTIFY_STATE = DATA_DIR / "notify_state.json"
LOCK_PATH = DATA_DIR / "app.lock"
PID_PATH = DATA_DIR / "app.pid"
AUTOSTART_PATH = Path.home() / ".config" / "autostart" / "battwatch.desktop"

SYS_POWER = Path("/sys/class/power_supply")
SYS_HWMON = Path("/sys/class/hwmon")
SYS_THERMAL = Path("/sys/class/thermal")
SYS_BL = Path("/sys/class/backlight")
SYS_DRM = Path("/sys/class/drm")

PROTECTED = {
    "BattWatch", "GNOME Shell", "Система (Linux)", "Дисплей (Xwayland)",
    "Аудио (PipeWire)", "Сеть", "Обновления системы",
    "Экран (подсветка)", "NVIDIA dGPU (активна)",
}

DEF_SETTINGS: dict[str, Any] = {
    "theme": "auto", "range_key": "24h", "app_metric": "pct",
    "tray_enabled": True, "notifications": True,
    "lp_active": False, "lp_prev_profile": None, "lp_prev_bright": None,
}

def ensure_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

def session_env() -> dict[str, str]:
    env = dict(os.environ)
    bus = Path(f"/run/user/{os.getuid()}/bus")
    if "DBUS_SESSION_BUS_ADDRESS" not in env and bus.exists():
        env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    return env

def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    out = dict(default)
    try:
        if path.exists():
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict): out.update(raw)
    except Exception: pass
    return out

def save_json(path: Path, data: dict[str, Any]) -> None:
    ensure_dir()
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except Exception: pass

def load_settings() -> dict[str, Any]: return load_json(SETTINGS_PATH, DEF_SETTINGS)
def save_settings(d: dict[str, Any]) -> None: save_json(SETTINGS_PATH, d)

def rtxt(p: Path) -> str | None:
    try: return p.read_text(encoding="utf-8", errors="ignore").strip()
    except Exception: return None

def rint(p: Path) -> int | None:
    v = rtxt(p)
    try: return int(v) if v is not None else None
    except ValueError: return None

def rflt(p: Path) -> float | None:
    v = rtxt(p)
    try: return float(v) if v is not None else None
    except ValueError: return None

def run_cmd(cmd: list[str], timeout: float = 1.2, use_bus: bool = False) -> str | None:
    try:
        return subprocess.check_output(
            cmd, stderr=subprocess.DEVNULL, timeout=timeout, text=True,
            env=(session_env() if use_bus else None),
        ).strip()
    except Exception:
        return None

def laptop_model() -> str:
    v = rtxt(Path("/sys/class/dmi/id/sys_vendor")) or ""
    p = rtxt(Path("/sys/class/dmi/id/product_name")) or ""
    s = re.sub(r"\s+", " ", f"{v} {p}".strip())
    return s[:42] if s and s.lower() not in {"to be filled by o.e.m.", "default string"} else "Linux Laptop"

def is_sys_dark() -> bool:
    if shutil.which("gsettings"):
        cs = (run_cmd(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"], use_bus=True) or "").lower()
        if "prefer-dark" in cs: return True
        gt = (run_cmd(["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"], use_bus=True) or "").lower()
        if "dark" in gt: return True
        if cs: return False
    return True

def autostart_on() -> bool: return AUTOSTART_PATH.exists()

def set_autostart(on: bool) -> None:
    if on:
        AUTOSTART_PATH.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART_PATH.write_text(
            "[Desktop Entry]\nType=Application\nName=BattWatch\n"
            "Exec=/usr/bin/battwatch --tray\nIcon=battwatch\n"
            "Terminal=false\nX-GNOME-Autostart-enabled=true\n",
            encoding="utf-8",
        )
    else:
        AUTOSTART_PATH.unlink(missing_ok=True)

def notify(title: str, body: str, urgency: str = "normal") -> None:
    if not shutil.which("notify-send"): return
    try:
        subprocess.Popen(["notify-send", "-a", APP_NAME, "-i", "battwatch", "-u", urgency, title, body],
                         env=session_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception: pass

def fmt_dur(m: float | None, compact: bool = False) -> str:
    if m is None or m < 0: return "—"
    t = int(round(m))
    if t < 1: return "<1м" if compact else "< 1 мин"
    if t < 60: return f"{t}м" if compact else f"{t} мин"
    h, mm = divmod(t, 60)
    if compact: return f"{h}ч" if mm == 0 else f"{h}ч{mm:02d}м"
    return f"{h} ч" if mm == 0 else f"{h} ч {mm} мин"

def fmt_cpu(s: float) -> str:
    if s < 60: return f"{s:.1f} с"
    m, ss = divmod(int(s), 60)
    if m < 60: return f"{m}м {ss}с"
    h, mm = divmod(m, 60)
    return f"{h}ч {mm}м"

def read_screen_state() -> tuple[int, int | None]:
    """Return (screen_on 1/0, idle_sec or None) without root or waking dGPU."""
    if SYS_BL.exists():
        for e in sorted(SYS_BL.iterdir()):
            cur = rint(e / "brightness")
            blp = rint(e / "bl_power")
            if cur is not None and cur == 0:
                return 0, None
            if blp is not None and blp != 0:
                return 0, None

    idle_sec: int | None = None
    if shutil.which("gdbus"):
        lock_out = (run_cmd([
            "gdbus", "call", "--session",
            "--dest", "org.gnome.ScreenSaver",
            "--object-path", "/org/gnome/ScreenSaver",
            "--method", "org.gnome.ScreenSaver.GetActive",
        ], timeout=1.0, use_bus=True) or "").lower()
        if "true" in lock_out:
            return 0, None

        idle_out = run_cmd([
            "gdbus", "call", "--session",
            "--dest", "org.gnome.Mutter.IdleMonitor",
            "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
            "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime",
        ], timeout=1.0, use_bus=True) or ""
        m = re.search(r"(\d+)", idle_out)
        if m:
            idle_sec = int(m.group(1)) // 1000
            idle_delay = 300
            if shutil.which("gsettings"):
                d_out = run_cmd(["gsettings", "get", "org.gnome.desktop.session", "idle-delay"], timeout=1.0, use_bus=True) or ""
                dm = re.search(r"(\d+)", d_out)
                if dm:
                    idle_delay = int(dm.group(1))
            if idle_delay > 0 and idle_sec >= max(60, idle_delay):
                return 0, idle_sec
    return 1, idle_sec

def find_bat() -> Path | None:
    if not SYS_POWER.exists(): return None
    cands = [e for e in sorted(SYS_POWER.iterdir())
             if e.is_dir() and rtxt(e / "type") == "Battery" and rtxt(e / "scope") != "Device"]
    for c in cands:
        if c.name.upper().startswith("BAT"): return c
    return cands[0] if cands else None

def ac_online() -> bool:
    if not SYS_POWER.exists(): return False
    return any(e.is_dir() and rtxt(e / "type") == "Mains" and rint(e / "online") == 1 for e in SYS_POWER.iterdir())

def read_peripherals() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not SYS_POWER.exists(): return out
    for e in sorted(SYS_POWER.iterdir()):
        if e.is_dir() and rtxt(e / "scope") == "Device":
            cap = rint(e / "capacity")
            if cap is not None:
                out.append({"name": rtxt(e / "model_name") or e.name, "percent": cap, "status": rtxt(e / "status") or "—"})
    return out

def read_battery() -> dict[str, Any]:
    bat, ac = find_bat(), ac_online()
    if bat is None:
        return {"present": False, "name": "—", "percent": 0.0, "status": "Unknown", "ac_online": ac,
                "power_w": 0.0, "voltage_v": None, "current_a": None, "energy_wh": None,
                "full_wh": None, "design_wh": None, "full_mah": None, "design_mah": None,
                "health_pct": None, "wear_pct": None, "cycle_count": None, "temp_c": None,
                "to_empty": None, "to_full": None, "mfg": "—", "model": "—", "serial": "—",
                "tech": "—", "limit_end": None, "peripherals": read_peripherals()}
    status = rtxt(bat / "status") or "Unknown"
    v_now = (rflt(bat / "voltage_now") or 0.0) / 1e6 or None
    v_des = (rflt(bat / "voltage_min_design") or 0.0) / 1e6 or v_now
    v_ref = v_des or v_now or 11.4
    e_now, e_full, e_des, p_now = rflt(bat / "energy_now"), rflt(bat / "energy_full"), rflt(bat / "energy_full_design"), rflt(bat / "power_now")
    c_now, c_full, c_des, i_now = rflt(bat / "charge_now"), rflt(bat / "charge_full"), rflt(bat / "charge_full_design"), rflt(bat / "current_now")

    en_wh = fl_wh = ds_wh = fl_mah = ds_mah = None
    if e_now is not None and e_full is not None:
        en_wh, fl_wh = e_now / 1e6, e_full / 1e6
        ds_wh = e_des / 1e6 if e_des else None
        fl_mah = fl_wh / v_ref * 1000.0
        ds_mah = ds_wh / v_ref * 1000.0 if ds_wh else None
    elif c_now is not None and c_full is not None:
        fl_mah, ds_mah = c_full / 1000.0, (c_des / 1000.0 if c_des else None)
        en_wh, fl_wh = (c_now / 1e6) * v_ref, (c_full / 1e6) * v_ref
        ds_wh = (c_des / 1e6) * v_ref if c_des else None

    cur_a = abs(i_now) / 1e6 if i_now is not None else None
    pwr_w = abs(p_now) / 1e6 if p_now is not None else ((cur_a * v_now) if (cur_a and v_now) else 0.0)
    if cur_a is None and pwr_w > 0 and v_now: cur_a = pwr_w / v_now

    cap_sys = rflt(bat / "capacity")
    pct = max(0.0, min(100.0, cap_sys if cap_sys is not None else ((en_wh / fl_wh * 100.0) if (en_wh is not None and fl_wh) else 0.0)))
    hp = (fl_wh / ds_wh * 100.0) if (fl_wh and ds_wh) else None
    wear = max(0.0, 100.0 - hp) if hp is not None else None
    to_e = (en_wh / pwr_w * 60.0) if (status == "Discharging" and pwr_w > 0.3 and en_wh is not None) else None
    if to_e is not None and not (0 < to_e < 2880): to_e = None
    to_f = (max(0.0, fl_wh - en_wh) / pwr_w * 60.0) if (status == "Charging" and pwr_w > 0.3 and en_wh is not None and fl_wh) else None
    if to_f is not None and not (0 < to_f < 1440): to_f = None
    rt = rflt(bat / "temp")
    temp_c = (rt / 10.0) if (rt is not None and -20 < rt / 10.0 < 110) else None
    cyc = rint(bat / "cycle_count")
    if cyc is not None and cyc < 0: cyc = None

    return {
        "present": True, "name": bat.name, "percent": pct, "status": status, "ac_online": ac,
        "power_w": pwr_w, "voltage_v": v_now, "current_a": cur_a,
        "energy_wh": en_wh, "full_wh": fl_wh, "design_wh": ds_wh, "full_mah": fl_mah, "design_mah": ds_mah,
        "health_pct": hp, "wear_pct": wear, "cycle_count": cyc, "temp_c": temp_c,
        "to_empty": to_e, "to_full": to_f,
        "mfg": rtxt(bat / "manufacturer") or "—", "model": rtxt(bat / "model_name") or "—",
        "serial": rtxt(bat / "serial_number") or "—", "tech": rtxt(bat / "technology") or "—",
        "limit_end": rint(bat / "charge_control_end_threshold"), "peripherals": read_peripherals(),
    }

def read_thermals() -> list[dict[str, Any]]:
    out, seen = [], set()
    if SYS_HWMON.exists():
        for hm in sorted(SYS_HWMON.iterdir()):
            if not hm.is_dir(): continue
            chip = rtxt(hm / "name") or hm.name
            for tf in sorted(hm.glob("temp*_input")):
                raw = rflt(tf)
                if raw is None: continue
                tc = raw / 1000.0
                if not (-10 < tc < 130): continue
                lbl = rtxt(tf.with_name(tf.name.replace("_input", "_label"))) or tf.stem.replace("_input", "")
                name = f"{chip} — {lbl}"
                if name not in seen:
                    seen.add(name); out.append({"label": name, "temp_c": tc})
    if not out and SYS_THERMAL.exists():
        for tz in sorted(SYS_THERMAL.glob("thermal_zone*")):
            raw = rflt(tz / "temp")
            if raw is not None and -10 < raw / 1000.0 < 130:
                out.append({"label": rtxt(tz / "type") or tz.name, "temp_c": raw / 1000.0})
    return out[:14]

def read_fans() -> list[dict[str, Any]]:
    out = []
    if SYS_HWMON.exists():
        for hm in sorted(SYS_HWMON.iterdir()):
            if not hm.is_dir(): continue
            chip = rtxt(hm / "name") or hm.name
            for ff in sorted(hm.glob("fan*_input")):
                rpm = rint(ff)
                if rpm is not None and 0 <= rpm <= 15000:
                    lbl = rtxt(ff.with_name(ff.name.replace("_input", "_label"))) or ff.stem.replace("_input", "")
                    out.append({"label": f"{chip} — {lbl}", "rpm": rpm})
    return out[:6]

def read_cpu_ghz() -> float | None:
    vals = [rflt(p) / 1e6 for p in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/cpufreq/scaling_cur_freq") if (rflt(p) or 0) > 0]
    return sum(vals) / len(vals) if vals else None

def read_mem() -> tuple[float, float]:
    d: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            p = line.split()
            if len(p) >= 2: d[p[0].rstrip(":")] = int(p[1])
        tot = d.get("MemTotal", 0) / (1024**2)
        return max(0.0, tot - d.get("MemAvailable", 0) / (1024**2)), tot
    except Exception: return 0.0, 0.0

def read_brightness() -> int | None:
    if not SYS_BL.exists(): return None
    for e in sorted(SYS_BL.iterdir()):
        cur, mx = rflt(e / "brightness"), rflt(e / "max_brightness")
        if cur is not None and mx and mx > 0: return int(round(cur / mx * 100))
    return None

def set_brightness(pct: int) -> bool:
    if not shutil.which("brightnessctl"): return False
    try:
        subprocess.check_call(["brightnessctl", "set", f"{max(10, min(100, int(pct)))}%"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2.0)
        return True
    except Exception: return False

def read_refresh_hz() -> str:
    mxml = Path.home() / ".config" / "monitors.xml"
    if mxml.exists():
        txt = rtxt(mxml) or ""
        m = re.search(r"<rate>([\d.]+)</rate>", txt)
        if m: return f"{float(m.group(1)):.0f} Гц"
    if os.environ.get("DISPLAY") and shutil.which("xrandr"):
        out = run_cmd(["xrandr", "--current"], 1.0) or ""
        m = re.search(r"\b(\d+(?:\.\d+)?)\*", out)
        if m: return f"{float(m.group(1)):.0f} Гц"
    return "—"

def read_gpu_passive() -> tuple[str, bool]:
    if not SYS_DRM.exists(): return "—", False
    st, active = [], False
    for c in sorted(SYS_DRM.glob("card[0-9]")):
        dev = c / "device"
        v = rtxt(dev / "vendor")
        ps = rtxt(dev / "power" / "runtime_status") or rtxt(dev / "power_state")
        if v == "0x10de":
            if ps in {"suspended", "D3cold"}: st.append("NVIDIA: спит (D3cold)")
            else: active = True; st.append(f"NVIDIA: активна ({ps or 'D0'})")
        elif v == "0x8086": st.append("Intel iGPU")
        elif v == "0x1002": st.append("AMD iGPU")
    return (" • ".join(dict.fromkeys(st)) if st else "—"), active

def query_nvidia() -> str | None:
    if not shutil.which("nvidia-smi"): return None
    out = run_cmd(["nvidia-smi", "--query-gpu=name,temperature.gpu,power.draw,utilization.gpu,memory.used,memory.total",
                   "--format=csv,noheader,nounits"], 2.5)
    if not out: return None
    p = [x.strip() for x in out.splitlines()[0].split(",")]
    return f"{p[0]} • {p[1]}°C • {p[2]} Вт • {p[3]}% • VRAM {p[4]}/{p[5]} МиБ" if len(p) >= 6 else out.splitlines()[0]

def get_prime() -> str:
    cfg = Path("/etc/prime-discrete")
    if cfg.exists():
        v = (rtxt(cfg) or "").lower()
        if v == "on": return "nvidia"
        if v == "off": return "intel"
        if "on-demand" in v: return "on-demand"
    return (run_cmd(["prime-select", "query"]) or "—") if shutil.which("prime-select") else "—"

def get_autocpu() -> str:
    if not shutil.which("auto-cpufreq"): return "не уст."
    return "активен" if run_cmd(["systemctl", "is-active", "auto-cpufreq"]) == "active" else "неактивен"

def get_profile() -> str | None:
    if not shutil.which("powerprofilesctl"): return None
    v = run_cmd(["powerprofilesctl", "get"])
    return v if v in {"power-saver", "balanced", "performance"} else None

def set_profile(prof: str) -> bool:
    if prof not in {"power-saver", "balanced", "performance"} or not shutil.which("powerprofilesctl"): return False
    try:
        subprocess.check_call(["powerprofilesctl", "set", prof], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2.0)
        return True
    except Exception: return False

def read_sensors() -> dict[str, Any]:
    mu, mt = read_mem()
    dk = shutil.disk_usage("/")
    gpu, dgpu_on = read_gpu_passive()
    try: l1, l5, _ = os.getloadavg()
    except Exception: l1 = l5 = 0.0
    try: up_m = float(Path("/proc/uptime").read_text().split()[0]) / 60.0
    except Exception: up_m = 0.0
    return {
        "thermals": read_thermals(), "fans": read_fans(), "cpu_ghz": read_cpu_ghz(),
        "cpus": os.cpu_count() or 1, "load1": l1, "load5": l5, "mem_u": mu, "mem_t": mt,
        "disk_u": dk.used / (1024**3), "disk_t": dk.total / (1024**3),
        "bright": read_brightness(), "hz": read_refresh_hz(), "gpu": gpu, "dgpu_on": dgpu_on,
        "prime": get_prime(), "autocpu": get_autocpu(), "profile": get_profile(),
        "kernel": os.uname().release, "uptime_m": up_m,
    }

APP_RULES = [
    (re.compile(r"google-chrome|chrome_crashpad|/opt/google/chrome|^chrome$", re.I), "Google Chrome", "google-chrome"),
    (re.compile(r"chromium", re.I), "Chromium", "chromium"),
    (re.compile(r"brave", re.I), "Brave", "brave-browser"),
    (re.compile(r"firefox|mozilla|isolated web co|webextensions|rdd process|privileged cont", re.I), "Firefox", "firefox"),
    (re.compile(r"msedge|microsoft-edge", re.I), "Edge", "microsoft-edge"),
    (re.compile(r"yandex[-_]browser", re.I), "Яндекс Браузер", "yandex-browser"),
    (re.compile(r"/usr/share/code|code-oss|^code$", re.I), "VS Code", "code"),
    (re.compile(r"pycharm", re.I), "PyCharm", "pycharm"),
    (re.compile(r"telegram", re.I), "Telegram", "telegram"),
    (re.compile(r"discord", re.I), "Discord", "discord"),
    (re.compile(r"spotify", re.I), "Spotify", "spotify"),
    (re.compile(r"steam", re.I), "Steam", "steam"),
    (re.compile(r"battwatch", re.I), "BattWatch", "battwatch"),
    (re.compile(r"gnome-shell", re.I), "GNOME Shell", "desktop"),
    (re.compile(r"gnome-terminal|ptyxis|kgx|alacritty|kitty|konsole|xterm", re.I), "Терминал", "utilities-terminal"),
    (re.compile(r"nautilus", re.I), "Файлы", "system-file-manager"),
    (re.compile(r"libreoffice|soffice\.bin", re.I), "LibreOffice", "libreoffice-writer"),
    (re.compile(r"\bvlc\b", re.I), "VLC", "vlc"),
    (re.compile(r"\bobs\b|obs-studio", re.I), "OBS Studio", "com.obsproject.Studio"),
    (re.compile(r"gimp", re.I), "GIMP", "gimp"),
    (re.compile(r"xwayland|^xorg$", re.I), "Дисплей (Xwayland)", "video-display"),
    (re.compile(r"pipewire|wireplumber|pulseaudio", re.I), "Аудио (PipeWire)", "audio-x-generic"),
    (re.compile(r"snapd|packagekitd|unattended-upgr|apt-get|^apt$|^dpkg$", re.I), "Обновления системы", "system-software-update"),
    (re.compile(r"networkmanager|wpa_supplicant|systemd-resolve", re.I), "Сеть", "network-wireless"),
    (re.compile(r"systemd|dbus-daemon|dbus-broker|journald|logind|gvfs", re.I), "Система (Linux)", "applications-system"),
    (re.compile(r"dockerd|containerd", re.I), "Docker", "docker"),
    (re.compile(r"node|electron", re.I), "Node / Electron", "applications-development"),
]

def classify(comm: str, cmd: str) -> tuple[str, str]:
    probe = f"{comm} {cmd}"
    for rx, lbl, ico in APP_RULES:
        if rx.search(probe): return lbl, ico
    if comm.startswith("python"):
        for part in cmd.split()[1:]:
            if not part.startswith("-") and part.endswith(".py"):
                return f"Python ({os.path.basename(part)})", "text-x-python"
        return "Python", "text-x-python"
    c = (comm.strip().rstrip("-_") or "Процесс")[:22]
    return (c[0].upper() + c[1:] if len(c) > 1 else c.upper()), c.lower()

def read_procs() -> dict[str, dict[str, Any]]:
    snap, ps = {}, os.sysconf("SC_PAGE_SIZE")
    for e in Path("/proc").iterdir():
        if not e.name.isdigit(): continue
        try:
            uid = e.stat().st_uid
            raw = (e / "stat").read_text(encoding="utf-8", errors="ignore")
            lp, rp = raw.find("("), raw.rfind(")")
            if lp < 0 or rp < lp: continue
            comm, tail = raw[lp + 1 : rp], raw[rp + 2 :].split()
            if len(tail) < 22: continue
            cmd = ""
            try: cmd = (e / "cmdline").read_bytes()[:240].replace(b"\x00", b" ").decode("utf-8", "ignore").strip()
            except Exception: pass
            io_b = 0
            try:
                for line in (e / "io").read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.startswith(("read_bytes:", "write_bytes:")): io_b += int(line.split()[1])
            except Exception: pass
            app, ico = classify(comm, cmd)
            snap[e.name] = {"start": int(tail[19]), "ticks": int(tail[11]) + int(tail[12]),
                            "io": io_b, "rss_mb": int(tail[21]) * ps / (1024**2),
                            "app": app, "icon": ico, "uid": uid}
        except Exception: continue
    return snap

def kill_app(app_name: str) -> tuple[int, int]:
    if app_name in PROTECTED: return 0, 0
    me_uid, me_pid, ok, skip = os.getuid(), os.getpid(), 0, 0
    for pid_s, p in read_procs().items():
        if p["app"] != app_name or int(pid_s) == me_pid: continue
        if p["uid"] != me_uid: skip += 1; continue
        try: os.kill(int(pid_s), signal.SIGTERM); ok += 1
        except Exception: skip += 1
    return ok, skip

def connect_db() -> sqlite3.Connection:
    ensure_dir()
    try:
        con = sqlite3.connect(str(DB_PATH), timeout=10.0)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL;")
        con.execute("PRAGMA busy_timeout=5000;")
        init_db(con)
        return con
    except sqlite3.DatabaseError:
        bad = DB_PATH.with_name(f"history.db.corrupt_{int(datetime.now().timestamp())}")
        if DB_PATH.exists(): os.replace(DB_PATH, bad)
        for ext in ("-wal", "-shm"):
            p = DB_PATH.with_name(DB_PATH.name + ext)
            if p.exists(): p.unlink(missing_ok=True)
        con = sqlite3.connect(str(DB_PATH), timeout=10.0)
        con.row_factory = sqlite3.Row
        init_db(con)
        return con

def init_db(con: sqlite3.Connection) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS bw_samples (
            ts INTEGER PRIMARY KEY, percent REAL, status TEXT, ac_online INTEGER,
            power_w REAL, voltage_v REAL, current_a REAL, energy_wh REAL,
            full_wh REAL, design_wh REAL, temp_c REAL, cycle_count INTEGER,
            brightness_pct INTEGER, dgpu_active INTEGER, screen_on INTEGER, idle_sec INTEGER
        );
        CREATE TABLE IF NOT EXISTS bw_app_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, dt_sec REAL,
            app_name TEXT, icon_name TEXT, cpu_sec REAL, io_mb REAL,
            rss_mb REAL, pid_count INTEGER, score REAL, est_wh REAL,
            is_discharging INTEGER, screen_on INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_bw_app_ts ON bw_app_usage(ts);
        CREATE TABLE IF NOT EXISTS bw_sleep_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, start_ts INTEGER, end_ts INTEGER,
            duration_min REAL, start_pct REAL, end_pct REAL, drain_pct REAL, drain_pct_per_h REAL
        );
        CREATE TABLE IF NOT EXISTS bw_health_daily (
            day TEXT PRIMARY KEY, avg_full_wh REAL, design_wh REAL, health_pct REAL,
            cycle_count INTEGER, min_temp_c REAL, max_temp_c REAL
        );
        CREATE TABLE IF NOT EXISTS bw_meta (key TEXT PRIMARY KEY, value TEXT);
    """)
    s_cols = {r[1] for r in con.execute("PRAGMA table_info(bw_samples)").fetchall()}
    for c in ("brightness_pct", "dgpu_active", "screen_on", "idle_sec"):
        if c not in s_cols:
            try: con.execute(f"ALTER TABLE bw_samples ADD COLUMN {c} INTEGER")
            except Exception: pass
    a_cols = {r[1] for r in con.execute("PRAGMA table_info(bw_app_usage)").fetchall()}
    if "screen_on" not in a_cols:
        try: con.execute("ALTER TABLE bw_app_usage ADD COLUMN screen_on INTEGER")
        except Exception: pass
    con.commit()

def _clock_after(minutes: float | None) -> str:
    if minutes is None or minutes <= 0 or minutes > 2880: return "—"
    return (datetime.now() + timedelta(minutes=minutes)).strftime("%H:%M")

def compute_estimates(bat: dict[str, Any], con: sqlite3.Connection, now_i: int) -> dict[str, Any]:
    st = bat.get("status", "Unknown")
    pct = float(bat.get("percent") or 0.0)
    pw_cur = float(bat.get("power_w") or 0.0)
    en_wh = bat.get("energy_wh")
    fl_wh = bat.get("full_wh")

    rec_rows = con.execute(
        "SELECT power_w FROM bw_samples WHERE ts>=? AND status=? AND power_w>0.3 ORDER BY ts DESC LIMIT 12",
        (now_i - 600, st),
    ).fetchall()
    if rec_rows:
        rec_avg = sum(float(r[0]) for r in rec_rows) / len(rec_rows)
        smooth_w = (0.4 * pw_cur + 0.6 * rec_avg) if pw_cur > 0.3 else rec_avg
        smooth_n = len(rec_rows)
    else:
        smooth_w = pw_cur
        smooth_n = 0

    h_row = con.execute(
        "SELECT AVG(power_w), COUNT(*) FROM bw_samples WHERE ts>=? AND status='Discharging' AND ac_online=0 AND power_w>0.4",
        (now_i - 7 * 86400,),
    ).fetchone()
    hist_avg_w = float(h_row[0]) if (h_row and h_row[0] and int(h_row[1]) >= 3) else None
    hist_n = int(h_row[1]) if (h_row and h_row[1]) else 0

    act_row = con.execute(
        "SELECT AVG(power_w), COUNT(*) FROM bw_samples WHERE ts>=? AND status='Discharging' AND ac_online=0 AND screen_on=1 AND power_w>0.4",
        (now_i - 7 * 86400,),
    ).fetchone()
    act_avg_w = float(act_row[0]) if (act_row and act_row[0] and int(act_row[1]) >= 3) else None

    eta_min = sec_min = None
    eta_kind = "idle"
    eta_title = "СОСТОЯНИЕ ПИТАНИЯ"
    eta_sub = ""
    sec_lbl = ""
    tray_eta = ""

    if st == "Discharging" and en_wh is not None and smooth_w > 0.4:
        eta_kind = "dis"
        eta_title = "ОСТАЛОСЬ ДО РАЗРЯДА"
        eta_min = en_wh / smooth_w * 60.0
        if eta_min > 2880: eta_min = None
        if eta_min is not None:
            eta_sub = f"к {_clock_after(eta_min)} • по сглаж. {smooth_w:.1f} Вт" + (f" ({smooth_n} зам.)" if smooth_n >= 2 else "")
            tray_eta = fmt_dur(eta_min, True)
        if pct > 20 and fl_wh:
            sec_min = max(0.0, en_wh - 0.2 * fl_wh) / smooth_w * 60.0
            sec_lbl = f"до 20%: ~{fmt_dur(sec_min)} (к {_clock_after(sec_min)})"
        else:
            sec_lbl = "критический уровень ≤ 20% — подключи зарядку"
    elif st == "Charging" and en_wh is not None and fl_wh and smooth_w > 0.4:
        eta_kind = "chg"
        eta_title = "ОСТАЛОСЬ ДО 100%"
        rem_wh = max(0.0, fl_wh - en_wh)
        eta_min = rem_wh / smooth_w * 60.0
        if eta_min > 1440: eta_min = None
        if eta_min is not None:
            eta_sub = f"к {_clock_after(eta_min)} • зарядка ~{smooth_w:.1f} Вт"
            tray_eta = f"до 100% {fmt_dur(eta_min, True)}"
        if pct < 80:
            sec_min = max(0.0, 0.8 * fl_wh - en_wh) / smooth_w * 60.0
            sec_lbl = f"до 80%: ~{fmt_dur(sec_min)} (к {_clock_after(sec_min)})"
        else:
            sec_lbl = "фаза дозарядки (после 80% ток снижается)"
    elif st == "Full" or (bat.get("ac_online") and pct >= 99):
        eta_kind = "full"
        eta_title = "ПОЛНОСТЬЮ ЗАРЯЖЕН"
        eta_sub = "питание напрямую от сети • АКБ не расходуется"
        tray_eta = "от сети"
    else:
        lim = bat.get("limit_end")
        eta_title = "ПИТАНИЕ ОТ СЕТИ" if bat.get("ac_online") else "ОЦЕНКА ВРЕМЕНИ"
        eta_sub = f"лимит заряда EC: {lim}%" if lim else "ожидание стабильного замера мощности"
        tray_eta = "от сети" if bat.get("ac_online") else ""

    end_now = (fl_wh / smooth_w * 60.0) if (st == "Discharging" and fl_wh and smooth_w > 0.4) else None
    end_hist = (fl_wh / hist_avg_w * 60.0) if (fl_wh and hist_avg_w and hist_avg_w > 0.4) else None
    end_act = (fl_wh / act_avg_w * 60.0) if (fl_wh and act_avg_w and act_avg_w > 0.4) else None
    end_base = end_now if end_now is not None else end_hist
    end_80 = (end_base * 0.8) if end_base is not None else None
    bmarks = [(w, (fl_wh / w * 60.0) if fl_wh else None) for w in (10.0, 18.0, 35.0)]

    # Last charge transition (end of charging -> discharging)
    lc = None
    tr = con.execute("SELECT ts, percent, status, ac_online FROM bw_samples WHERE ts>=? ORDER BY ts DESC LIMIT 800", (now_i - 10 * 86400,)).fetchall()
    prev_dis = False
    for r in tr:
        is_chg = (r[2] == "Charging" or r[2] == "Full" or int(r[3] or 0) == 1)
        if prev_dis and is_chg:
            lc = {"ts": int(r[0]), "pct": float(r[1])}
            break
        prev_dis = (not is_chg)

    return {
        "kind": eta_kind, "title": eta_title, "eta_min": eta_min, "eta_sub": eta_sub,
        "sec_lbl": sec_lbl, "tray_eta": tray_eta, "smooth_w": smooth_w,
        "end_now": end_now, "end_hist": end_hist, "end_act": end_act, "end_80": end_80,
        "hist_w": hist_avg_w, "hist_n": hist_n, "act_w": act_avg_w,
        "bmarks": bmarks, "last_charge": lc,
    }

def compute_screen_activity(con: sqlite3.Connection, since: int, now_i: int, nb: int, rk: str) -> dict[str, Any]:
    rows = con.execute(
        "SELECT ts, status, ac_online, power_w, screen_on FROM bw_samples WHERE ts>=? ORDER BY ts ASC",
        (since,),
    ).fetchall()
    span = max(60.0, float(now_i - since))
    bsize = span / nb
    bkts = [
        {"lbl": datetime.fromtimestamp(since + i * bsize).strftime("%H:%M" if rk == "24h" else "%d.%m"),
         "on_s": 0.0, "off_s": 0.0, "w_sum": 0.0, "w_n": 0}
        for i in range(nb)
    ]
    on_s = off_s = on_bat_s = on_ac_s = sleep_gap_s = tracked = 0.0
    midnight = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    td_on_s = td_off_s = 0.0
    has_screen = False

    for r in rows:
        if r[4] is not None:
            has_screen = True
            bi = min(nb - 1, max(0, int((int(r[0]) - since) / bsize)))
            bkts[bi]["w_sum"] += float(r[3] or 0.0)
            bkts[bi]["w_n"] += 1

    for i in range(1, len(rows)):
        p, c = rows[i - 1], rows[i]
        dt = float(int(c[0]) - int(p[0]))
        if dt <= 0: continue
        if dt > 180:
            if dt >= 300: sleep_gap_s += dt
            continue
        sc = c[4] if c[4] is not None else p[4]
        if sc is None: continue
        tracked += dt
        bi = min(nb - 1, max(0, int((int(c[0]) - since) / bsize)))
        is_on = (int(sc) == 1)
        is_bat = (c[1] == "Discharging" and int(c[2] or 0) == 0)
        if is_on:
            on_s += dt; bkts[bi]["on_s"] += dt
            if is_bat: on_bat_s += dt
            else: on_ac_s += dt
            if int(c[0]) >= midnight: td_on_s += dt
        else:
            off_s += dt; bkts[bi]["off_s"] += dt
            if int(c[0]) >= midnight: td_off_s += dt

    out_b = [
        {"lbl": b["lbl"], "on_m": b["on_s"] / 60.0, "off_m": b["off_s"] / 60.0,
         "w": (b["w_sum"] / b["w_n"]) if b["w_n"] else 0.0}
        for b in bkts
    ]
    sl_row = con.execute("SELECT SUM(duration_min) FROM bw_sleep_events WHERE end_ts>=?", (since,)).fetchone()
    sl_m = float(sl_row[0]) if (sl_row and sl_row[0]) else (sleep_gap_s / 60.0)
    return {
        "buckets": out_b, "on_m": on_s / 60.0, "off_m": off_s / 60.0,
        "on_bat_m": on_bat_s / 60.0, "on_ac_m": on_ac_s / 60.0, "sleep_m": sl_m,
        "td_on_m": td_on_s / 60.0, "td_off_m": td_off_s / 60.0,
        "has_data": has_screen and (tracked >= 30.0),
    }

def discharge_sessions(con: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = con.execute("SELECT ts, percent, status, ac_online, power_w FROM bw_samples ORDER BY ts ASC").fetchall()
    segs, cur = [], []
    for r in rows:
        if r["status"] == "Discharging" and int(r["ac_online"] or 0) == 0:
            if cur and int(r["ts"]) - int(cur[-1]["ts"]) > 900: segs.append(cur); cur = [r]
            else: cur.append(r)
        elif cur: segs.append(cur); cur = []
    if cur: segs.append(cur)
    out = []
    for s in reversed(segs):
        if len(s) < 2: continue
        t0, t1 = int(s[0]["ts"]), int(s[-1]["ts"])
        dur, drop = (t1 - t0) / 60.0, float(s[0]["percent"]) - float(s[-1]["percent"])
        if dur < 8 and drop < 3: continue
        top = con.execute(
            "SELECT app_name FROM bw_app_usage WHERE ts>=? AND ts<=? AND is_discharging=1 "
            "AND app_name NOT IN ('Экран (подсветка)','NVIDIA dGPU (активна)') "
            "GROUP BY app_name ORDER BY SUM(est_wh) DESC LIMIT 1", (t0, t1)
        ).fetchone()
        out.append({"t0": t0, "p0": float(s[0]["percent"]), "p1": float(s[-1]["percent"]),
                    "dur": dur, "avg_w": sum(float(x["power_w"] or 0) for x in s) / len(s),
                    "top": str(top[0]) if top else "—"})
        if len(out) >= 5: break
    return out

def weekly_compare(con: sqlite3.Connection, now_i: int) -> dict[str, Any]:
    w1, w2 = now_i - 7 * 86400, now_i - 14 * 86400
    r1 = con.execute("SELECT AVG(power_w) FROM bw_samples WHERE ts>=? AND status='Discharging' AND power_w>0.3", (w1,)).fetchone()
    r2 = con.execute("SELECT AVG(power_w) FROM bw_samples WHERE ts>=? AND ts<? AND status='Discharging' AND power_w>0.3", (w2, w1)).fetchone()
    return {"cur": float(r1[0]) if r1 and r1[0] else None, "prev": float(r2[0]) if r2 and r2[0] else None}
