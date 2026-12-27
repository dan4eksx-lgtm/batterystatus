#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import common  # noqa: E402


def load_prev_state() -> dict[str, Any] | None:
    try:
        if common.PROC_STATE_PATH.exists():
            return json.loads(common.PROC_STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


def save_state(state: dict[str, Any]) -> None:
    common.ensure_data_dir()
    tmp = common.PROC_STATE_PATH.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(tmp, common.PROC_STATE_PATH)
    except Exception:
        pass


def collect_once() -> None:
    common.ensure_data_dir()
    now_f = time.time()
    now_i = int(now_f)
    info = common.read_battery_info()

    conn = common.connect_db()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO bw_samples
            (ts, percent, status, ac_online, power_w, voltage_v, current_a, energy_wh, full_wh, design_wh, temp_c, cycle_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now_i,
                info["percent"],
                info["status"],
                1 if info["ac_online"] else 0,
                info["power_w"],
                info["voltage_v"],
                info["current_a"],
                info["energy_wh"],
                info["full_wh"],
                info["design_wh"],
                info["temp_c"],
                info["cycle_count"],
            ),
        )

        # Daily battery health tracking
        day_str = datetime.fromtimestamp(now_i).strftime("%Y-%m-%d")
        if info["full_wh"] and info["design_wh"] and info["health_pct"]:
            t = info["temp_c"]
            prev_day = conn.execute(
                "SELECT avg_full_wh, min_temp_c, max_temp_c FROM bw_health_daily WHERE day=?",
                (day_str,),
            ).fetchone()
            if prev_day is None:
                conn.execute(
                    """
                    INSERT INTO bw_health_daily(day, avg_full_wh, design_wh, health_pct, cycle_count, min_temp_c, max_temp_c)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (day_str, info["full_wh"], info["design_wh"], info["health_pct"], info["cycle_count"], t, t),
                )
            else:
                new_full = (prev_day["avg_full_wh"] * 0.85) + (info["full_wh"] * 0.15)
                min_t = prev_day["min_temp_c"]
                max_t = prev_day["max_temp_c"]
                if t is not None:
                    min_t = t if min_t is None else min(min_t, t)
                    max_t = t if max_t is None else max(max_t, t)
                conn.execute(
                    """
                    UPDATE bw_health_daily
                    SET avg_full_wh=?, design_wh=?, health_pct=?, cycle_count=?, min_temp_c=?, max_temp_c=?
                    WHERE day=?
                    """,
                    (new_full, info["design_wh"], (new_full / info["design_wh"]) * 100.0, info["cycle_count"], min_t, max_t, day_str),
                )

        # Per-process delta tracking
        clk_tck = float(os.sysconf("SC_CLK_TCK")) if hasattr(os, "sysconf") else 100.0
        cur_procs = common.read_proc_snapshot()
        prev_state = load_prev_state()

        if prev_state and isinstance(prev_state, dict):
            prev_ts = float(prev_state.get("ts", 0))
            prev_procs = prev_state.get("procs", {})
            prev_energy = prev_state.get("energy_wh")
            dt = now_f - prev_ts

            if 1.0 <= dt <= 900.0 and isinstance(prev_procs, dict):
                grouped: dict[str, dict[str, Any]] = {}
                for pid, pdata in cur_procs.items():
                    old = prev_procs.get(pid)
                    cpu_sec = 0.0
                    io_mb = 0.0
                    if old and old.get("start") == pdata["start"]:
                        d_ticks = max(0, int(pdata["ticks"]) - int(old["ticks"]))
                        d_io = max(0, int(pdata["io"]) - int(old["io"]))
                        cpu_sec = d_ticks / clk_tck
                        io_mb = d_io / (1024.0 * 1024.0)

                    app = pdata["app"]
                    g = grouped.get(app)
                    if g is None:
                        grouped[app] = {
                            "icon": pdata["icon"],
                            "cpu_sec": cpu_sec,
                            "io_mb": io_mb,
                            "rss_mb": pdata["rss_mb"],
                            "pid_count": 1,
                        }
                    else:
                        g["cpu_sec"] += cpu_sec
                        g["io_mb"] += io_mb
                        g["rss_mb"] += pdata["rss_mb"]
                        g["pid_count"] += 1

                for g in grouped.values():
                    g["score"] = g["cpu_sec"] + (g["io_mb"] * 0.08)

                total_score = sum(g["score"] for g in grouped.values())
                is_discharging = 1 if (info["status"] == "Discharging" and not info["ac_online"]) else 0

                wh_interval = 0.0
                if is_discharging:
                    if info["power_w"] and info["power_w"] > 0.2:
                        wh_interval = info["power_w"] * (dt / 3600.0)
                    elif prev_energy is not None and info["energy_wh"] is not None:
                        d_e = float(prev_energy) - float(info["energy_wh"])
                        if 0.0 < d_e < 5.0:
                            wh_interval = d_e

                top_apps = sorted(grouped.items(), key=lambda kv: (kv[1]["score"], kv[1]["rss_mb"]), reverse=True)[:25]
                rows = []
                for app_name, g in top_apps:
                    if g["score"] <= 0.001 and len(rows) >= 8:
                        continue
                    est_wh = (wh_interval * (g["score"] / total_score)) if (total_score > 1e-6 and wh_interval > 0) else 0.0
                    rows.append(
                        (
                            now_i,
                            dt,
                            app_name,
                            g["icon"],
                            g["cpu_sec"],
                            g["io_mb"],
                            g["rss_mb"],
                            g["pid_count"],
                            g["score"],
                            est_wh,
                            is_discharging,
                        )
                    )
                if rows:
                    conn.executemany(
                        """
                        INSERT INTO bw_app_usage
                        (ts, dt_sec, app_name, icon_name, cpu_sec, io_mb, rss_mb, pid_count, score, est_wh, is_discharging)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        rows,
                    )

        # Keep DB tidy (~once per hour)
        last_prune_row = conn.execute("SELECT value FROM bw_meta WHERE key='last_prune'").fetchone()
        last_prune = int(last_prune_row[0]) if last_prune_row else 0
        if now_i - last_prune > 3600:
            conn.execute("DELETE FROM bw_samples WHERE ts < ?", (now_i - 35 * 86400,))
            conn.execute("DELETE FROM bw_app_usage WHERE ts < ?", (now_i - 14 * 86400,))
            conn.execute("INSERT OR REPLACE INTO bw_meta(key, value) VALUES('last_prune', ?)", (str(now_i),))

        conn.commit()
        save_state({"ts": now_f, "energy_wh": info["energy_wh"], "procs": cur_procs})
    finally:
        conn.close()


if __name__ == "__main__":
    collect_once()
