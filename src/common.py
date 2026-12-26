from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import time

APP_DIR = Path.home() / ".local" / "share" / "battwatch"
DB_PATH = APP_DIR / "history.db"
DAYS_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def find_battery_path():
    base = Path("/sys/class/power_supply")
    if not base.exists():
        return None
    for p in sorted(base.iterdir()):
        t_file = p / "type"
        if not t_file.exists():
            continue
        try:
            if t_file.read_text().strip() != "Battery":
                continue
            scope = p / "scope"
            if scope.exists() and scope.read_text().strip() == "Device":
                continue
            present = p / "present"
            if present.exists() and present.read_text().strip() == "0":
                continue
        except OSError:
            continue
        return p
    return None


def read_ac_online():
    base = Path("/sys/class/power_supply")
    if not base.exists():
        return 0
    for p in base.iterdir():
        try:
            if (p / "type").read_text().strip() == "Mains":
                if (p / "online").read_text().strip() == "1":
                    return 1
        except OSError:
            continue
    return 0


def _r_str(path):
    try:
        val = path.read_text().strip()
        return val if val else None
    except OSError:
        return None


def _r_int(path):
    val = _r_str(path)
    if val is None:
        return None
    try:
        return int(val)
    except ValueError:
        return None


def read_battery():
    bat = find_battery_path()
    if bat is None:
        return None

    v_now = _r_int(bat / "voltage_now")
    v_design = _r_int(bat / "voltage_min_design")
    v_now_v = v_now / 1_000_000 if v_now else None
    v_design_v = v_design / 1_000_000 if v_design else None
    v_nom = v_design_v or v_now_v

    e_now = _r_int(bat / "energy_now")
    e_full = _r_int(bat / "energy_full")
    e_design = _r_int(bat / "energy_full_design")
    p_now = _r_int(bat / "power_now")

    if e_full is not None:
        energy_now_wh = (e_now / 1_000_000) if e_now is not None else None
        energy_full_wh = e_full / 1_000_000
        energy_design_wh = (e_design / 1_000_000) if e_design else None
        power_w = (p_now / 1_000_000) if p_now is not None else None
    else:
        c_now = _r_int(bat / "charge_now")
        c_full = _r_int(bat / "charge_full")
        c_design = _r_int(bat / "charge_full_design")
        i_now = _r_int(bat / "current_now")
        if c_full is not None and v_nom:
            energy_now_wh = (c_now / 1_000_000) * v_nom if c_now is not None else None
            energy_full_wh = (c_full / 1_000_000) * v_nom
            energy_design_wh = (c_design / 1_000_000) * v_nom if c_design else None
            power_w = (i_now / 1_000_000) * (v_now_v or v_nom) if i_now is not None else None
        else:
            energy_now_wh = energy_full_wh = energy_design_wh = power_w = None

    cap = _r_int(bat / "capacity")
    if cap is None and energy_now_wh is not None and energy_full_wh:
        cap = int(round(min(100.0, max(0.0, energy_now_wh / energy_full_wh * 100.0))))

    health_pct = None
    if energy_full_wh and energy_design_wh:
        health_pct = (energy_full_wh / energy_design_wh) * 100.0

    raw_cycles = _r_int(bat / "cycle_count")
    cycle_count = raw_cycles if (raw_cycles is not None and raw_cycles > 0) else None

    raw_temp = _r_int(bat / "temp")
    temp_c = None
    if raw_temp is not None:
        t = raw_temp / 10.0
        if 0 < t < 100:
            temp_c = t

    return {
        "name": bat.name,
        "capacity": cap if cap is not None else 0,
        "status": _r_str(bat / "status") or "Unknown",
        "energy_now_wh": energy_now_wh,
        "energy_full_wh": energy_full_wh,
        "energy_design_wh": energy_design_wh,
        "power_w": abs(power_w) if power_w is not None else None,
        "voltage_v": v_now_v,
        "voltage_design_v": v_design_v,
        "health_pct": health_pct,
        "cycle_count": cycle_count,
        "temp_c": temp_c,
        "technology": _r_str(bat / "technology") or "Н/Д",
        "manufacturer": _r_str(bat / "manufacturer") or "Н/Д",
        "model_name": _r_str(bat / "model_name") or "Н/Д",
        "serial_number": _r_str(bat / "serial_number") or "Н/Д",
        "ac_online": read_ac_online(),
    }


def open_db():
    APP_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=3.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS samples (
            ts INTEGER PRIMARY KEY,
            capacity INTEGER,
            status TEXT,
            energy_now REAL,
            energy_full REAL,
            energy_design REAL,
            power_w REAL,
            voltage_v REAL,
            health_pct REAL,
            screen_on INTEGER,
            ac_online INTEGER,
            temp_c REAL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS daily_health (
            day TEXT PRIMARY KEY,
            energy_full REAL,
            energy_design REAL,
            health_pct REAL,
            screen_on_sec INTEGER DEFAULT 0,
            screen_bat_sec INTEGER DEFAULT 0,
            discharge_wh REAL DEFAULT 0.0
        )
    """)
    return conn


def fmt_duration(hours):
    if hours is None or hours < 0 or hours > 99:
        return "—"
    mins = int(round(hours * 60))
    if mins == 0:
        return "меньше 1 мин"
    h, m = divmod(mins, 60)
    if h > 0:
        return f"{h} ч {m:02d} мин"
    return f"{m} мин"


def load_dashboard_data(bat):
    now_ts = int(time.time())
    today = datetime.now().date()
    today_str = today.isoformat()

    conn = open_db()
    try:
        day_rows = conn.execute(
            "SELECT ts, capacity, status, power_w, screen_on, ac_online "
            "FROM samples WHERE ts >= ? ORDER BY ts ASC",
            (now_ts - 86400,),
        ).fetchall()

        dh_rows = conn.execute(
            "SELECT day, energy_full, energy_design, health_pct, "
            "screen_on_sec, screen_bat_sec, discharge_wh "
            "FROM daily_health ORDER BY day ASC"
        ).fetchall()
        dh_map = {r[0]: r for r in dh_rows}

        week_stats = []
        for i in range(6, -1, -1):
            d = today - timedelta(days=i)
            ds = d.isoformat()
            row = dh_map.get(ds)
            week_stats.append({
                "day": ds,
                "label": DAYS_RU[d.weekday()],
                "screen_on_h": (row[4] / 3600.0) if row else 0.0,
                "screen_bat_h": (row[5] / 3600.0) if row else 0.0,
                "discharge_wh": row[6] if row else 0.0,
            })

        health_hist = [
            {"day": r[0], "energy_full": r[1], "energy_design": r[2], "health_pct": r[3]}
            for r in dh_rows[-30:]
            if r[1] is not None
        ]

        today_row = dh_map.get(today_str)
        screen_today_h = (today_row[4] / 3600.0) if today_row else 0.0
        screen_bat_today_h = (today_row[5] / 3600.0) if today_row else 0.0

        total_discharge_wh = sum(r[6] or 0.0 for r in dh_rows)
        eq_cycles = None
        if bat and bat.get("energy_design_wh"):
            eq_cycles = total_discharge_wh / bat["energy_design_wh"]

        # Сглаженная мощность для стабильного ETA
        eta_h = None
        avg_power_w = None
        if bat:
            pw_rows = conn.execute(
                "SELECT power_w FROM samples WHERE ts >= ? AND status = ? "
                "AND power_w >= 0.3 AND power_w <= 200 ORDER BY ts DESC LIMIT 3",
                (now_ts - 600, bat["status"]),
            ).fetchall()
            vals = [r[0] for r in pw_rows]
            live_pw = bat.get("power_w")
            if live_pw is not None and 0.3 <= live_pw <= 200:
                vals.append(live_pw)
            if vals:
                avg_power_w = sum(vals) / len(vals)
                en = bat.get("energy_now_wh")
                ef = bat.get("energy_full_wh")
                if bat["status"] == "Discharging" and en is not None:
                    eta_h = en / avg_power_w
                elif bat["status"] == "Charging" and en is not None and ef is not None:
                    eta_h = max(0.0, ef - en) / avg_power_w

        # Оценка полного цикла экрана (100% заряда -> 0%)
        scr_rows = conn.execute(
            "SELECT ts, status, power_w, energy_now, screen_on "
            "FROM samples WHERE ts >= ? ORDER BY ts ASC",
            (now_ts - 7 * 86400,),
        ).fetchall()
        scr_sec = 0
        scr_wh = 0.0
        for i in range(1, len(scr_rows)):
            p_ts, p_st, p_pw, p_en, p_sc = scr_rows[i - 1]
            c_ts, c_st, c_pw, c_en, c_sc = scr_rows[i]
            dt = c_ts - p_ts
            if 0 < dt <= 600 and p_st == "Discharging" and c_st == "Discharging" and c_sc == 1:
                scr_sec += dt
                if p_en is not None and c_en is not None and p_en >= c_en:
                    scr_wh += (p_en - c_en)
                elif c_pw is not None and 0.3 <= c_pw <= 200:
                    scr_wh += c_pw * (dt / 3600.0)

        est_full_screen_h = None
        est_source = ""
        if bat and bat.get("energy_full_wh"):
            if scr_sec >= 600 and scr_wh >= 1.0:
                avg_scr_w = scr_wh / (scr_sec / 3600.0)
                if avg_scr_w >= 0.5:
                    est_full_screen_h = bat["energy_full_wh"] / avg_scr_w
                    est_source = "по статистике 7 дней"
            if est_full_screen_h is None and bat["status"] == "Discharging" and avg_power_w:
                est_full_screen_h = bat["energy_full_wh"] / avg_power_w
                est_source = "по текущему расходу"

        total_samples = conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]

        return {
            "day_rows": day_rows,
            "week_stats": week_stats,
            "health_hist": health_hist,
            "screen_today_h": screen_today_h,
            "screen_bat_today_h": screen_bat_today_h,
            "est_full_screen_h": est_full_screen_h,
            "est_source": est_source,
            "eta_h": eta_h,
            "avg_power_w": avg_power_w,
            "eq_cycles": eq_cycles,
            "total_samples": total_samples,
        }
    finally:
        conn.close()
