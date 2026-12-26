#!/usr/bin/env python3
from datetime import datetime
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common


def is_screen_active():
    """Проверяет, не заблокирован ли экран и не ушёл ли пользователь в простой >5 мин."""
    try:
        lock = subprocess.run(
            [
                "gdbus", "call", "--session",
                "--dest", "org.gnome.ScreenSaver",
                "--object-path", "/org/gnome/ScreenSaver",
                "--method", "org.gnome.ScreenSaver.GetActive",
            ],
            capture_output=True, text=True, timeout=0.5,
        )
        if lock.returncode == 0 and "true" in lock.stdout.lower():
            return 0

        idle = subprocess.run(
            [
                "gdbus", "call", "--session",
                "--dest", "org.gnome.Mutter.IdleMonitor",
                "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
                "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime",
            ],
            capture_output=True, text=True, timeout=0.5,
        )
        if idle.returncode == 0:
            m = re.search(r"(\d+)", idle.stdout)
            if m and int(m.group(1)) > 300_000:
                return 0
    except Exception:
        pass
    return 1


def collect_once():
    bat = common.read_battery()
    if bat is None:
        return False

    now_ts = int(time.time())
    today_str = datetime.fromtimestamp(now_ts).date().isoformat()
    screen_on = is_screen_active()

    conn = common.open_db()
    try:
        prev = conn.execute(
            "SELECT ts, status, energy_now FROM samples ORDER BY ts DESC LIMIT 1"
        ).fetchone()

        conn.execute(
            "INSERT OR REPLACE INTO samples "
            "(ts, capacity, status, energy_now, energy_full, energy_design, "
            "power_w, voltage_v, health_pct, screen_on, ac_online, temp_c) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                now_ts, bat["capacity"], bat["status"],
                bat["energy_now_wh"], bat["energy_full_wh"], bat["energy_design_wh"],
                bat["power_w"], bat["voltage_v"], bat["health_pct"],
                screen_on, bat["ac_online"], bat["temp_c"],
            ),
        )

        add_scr = 0
        add_scr_bat = 0
        add_dis_wh = 0.0
        if prev is not None:
            p_ts, p_st, p_en = prev
            dt = now_ts - p_ts
            prev_day = datetime.fromtimestamp(p_ts).date().isoformat()
            if 0 < dt <= 600 and prev_day == today_str:
                if screen_on == 1:
                    add_scr = dt
                    if bat["status"] == "Discharging":
                        add_scr_bat = dt
                if (
                    (p_st == "Discharging" or bat["status"] == "Discharging")
                    and p_en is not None
                    and bat["energy_now_wh"] is not None
                    and p_en > bat["energy_now_wh"]
                ):
                    add_dis_wh = p_en - bat["energy_now_wh"]

        cur_day = conn.execute(
            "SELECT screen_on_sec, screen_bat_sec, discharge_wh "
            "FROM daily_health WHERE day = ?",
            (today_str,),
        ).fetchone()
        if cur_day:
            conn.execute(
                "UPDATE daily_health SET energy_full=?, energy_design=?, health_pct=?, "
                "screen_on_sec=?, screen_bat_sec=?, discharge_wh=? WHERE day=?",
                (
                    bat["energy_full_wh"], bat["energy_design_wh"], bat["health_pct"],
                    cur_day[0] + add_scr, cur_day[1] + add_scr_bat,
                    cur_day[2] + add_dis_wh, today_str,
                ),
            )
        else:
            conn.execute(
                "INSERT INTO daily_health "
                "(day, energy_full, energy_design, health_pct, "
                "screen_on_sec, screen_bat_sec, discharge_wh) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    today_str, bat["energy_full_wh"], bat["energy_design_wh"],
                    bat["health_pct"], add_scr, add_scr_bat, add_dis_wh,
                ),
            )

        # Авточистка старых точек, чтобы БД всегда весила копейки
        conn.execute("DELETE FROM samples WHERE ts < ?", (now_ts - 35 * 86400,))
        conn.execute(
            "DELETE FROM daily_health WHERE day < ?",
            (datetime.fromtimestamp(now_ts - 365 * 86400).date().isoformat(),),
        )
        conn.commit()
    finally:
        conn.close()
    return True


if __name__ == "__main__":
    collect_once()
