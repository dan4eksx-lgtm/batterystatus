#!/usr/bin/env python3
from __future__ import annotations
import os, sys, time
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path: sys.path.insert(0, str(HERE))
import common

def maybe_notify(info: dict[str, Any], dgpu_on: bool, top_app: tuple[str, float] | None, dt: float) -> None:
    if not common.load_settings().get("notifications", True): return
    now = time.time()
    ns = common.load_json(common.NOTIFY_STATE, {"low": False, "high": False, "dg_n": 0, "dg_ts": 0.0, "c_app": "", "c_n": 0, "c_ts": 0.0})
    pct, st, ac = float(info["percent"]), str(info["status"]), bool(info["ac_online"])
    dis = (st == "Discharging" and not ac)

    if dis and pct <= 20 and not ns["low"]:
        common.notify(f"Низкий заряд: {pct:.0f}%", "Включи «Эконом» в BattWatch или подключи зарядку.", "critical")
        ns["low"] = True
    elif pct >= 25 or ac: ns["low"] = False

    if st == "Charging" and pct >= 80 and not ns["high"]:
        common.notify(f"Заряд {pct:.0f}%", "Можно отключить кабель для снижения износа АКБ.")
        ns["high"] = True
    elif pct <= 74 or dis: ns["high"] = False

    if dis and dgpu_on:
        ns["dg_n"] = int(ns["dg_n"]) + 1
        if ns["dg_n"] >= 3 and now - float(ns["dg_ts"]) > 3600:
            common.notify("NVIDIA активна от АКБ", "Дискретная видеокарта не в D3cold — ускоряет разряд.")
            ns["dg_ts"] = now
    else: ns["dg_n"] = 0

    if dis and top_app and dt >= 15 and top_app[1] / dt >= 0.70:
        ns["c_n"] = (int(ns["c_n"]) + 1) if ns["c_app"] == top_app[0] else 1
        ns["c_app"] = top_app[0]
        if ns["c_n"] >= 4 and now - float(ns["c_ts"]) > 2700:
            common.notify(f"Расход CPU: {top_app[0]}", "Приложение нагружает процессор на батарее.")
            ns["c_ts"] = now
    else: ns["c_n"] = 0
    common.save_json(common.NOTIFY_STATE, ns)

def collect_once() -> None:
    common.ensure_dir()
    now_f, now_i = time.time(), int(time.time())
    info, bright = common.read_battery(), common.read_brightness()
    _, dgpu_on = common.read_gpu_passive()
    scr_on, idle_sec = common.read_screen_state()

    con = common.connect_db()
    try:
        con.execute(
            "INSERT OR REPLACE INTO bw_samples("
            "ts,percent,status,ac_online,power_w,voltage_v,current_a,energy_wh,full_wh,design_wh,"
            "temp_c,cycle_count,brightness_pct,dgpu_active,screen_on,idle_sec"
            ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (now_i, info["percent"], info["status"], 1 if info["ac_online"] else 0, info["power_w"],
             info["voltage_v"], info["current_a"], info["energy_wh"], info["full_wh"], info["design_wh"],
             info["temp_c"], info["cycle_count"], bright, 1 if dgpu_on else 0, scr_on, idle_sec),
        )
        if info["full_wh"] and info["design_wh"] and info["health_pct"]:
            day = datetime.fromtimestamp(now_i).strftime("%Y-%m-%d")
            t = info["temp_c"]
            prev_d = con.execute("SELECT avg_full_wh, min_temp_c, max_temp_c FROM bw_health_daily WHERE day=?", (day,)).fetchone()
            if prev_d is None:
                con.execute("INSERT INTO bw_health_daily VALUES (?,?,?,?,?,?,?)",
                            (day, info["full_wh"], info["design_wh"], info["health_pct"], info["cycle_count"], t, t))
            else:
                nf = prev_d[0] * 0.85 + info["full_wh"] * 0.15
                mn = t if prev_d[1] is None else (min(prev_d[1], t) if t is not None else prev_d[1])
                mx = t if prev_d[2] is None else (max(prev_d[2], t) if t is not None else prev_d[2])
                con.execute("UPDATE bw_health_daily SET avg_full_wh=?, design_wh=?, health_pct=?, cycle_count=?, min_temp_c=?, max_temp_c=? WHERE day=?",
                            (nf, info["design_wh"], nf / info["design_wh"] * 100.0, info["cycle_count"], mn, mx, day))

        clk = float(os.sysconf("SC_CLK_TCK"))
        procs = common.read_procs()
        prev = common.load_json(common.PROC_STATE, {})
        top_real, dt = None, 0.0

        if "ts" in prev:
            dt = now_f - float(prev["ts"])
            if 600 <= dt <= 72 * 3600 and prev.get("percent") is not None and not prev.get("ac_online") and not info["ac_online"]:
                dr = max(0.0, float(prev["percent"]) - info["percent"])
                con.execute("INSERT INTO bw_sleep_events(start_ts,end_ts,duration_min,start_pct,end_pct,drain_pct,drain_pct_per_h) VALUES (?,?,?,?,?,?,?)",
                            (int(prev["ts"]), now_i, dt / 60.0, float(prev["percent"]), info["percent"], dr, dr / (dt / 3600.0)))
            old_p = prev.get("procs", {})
            if 1.0 <= dt <= 900.0 and isinstance(old_p, dict):
                grp: dict[str, dict[str, Any]] = {}
                for pid, pd in procs.items():
                    op = old_p.get(pid)
                    cs = (max(0, pd["ticks"] - op["ticks"]) / clk) if (op and op.get("start") == pd["start"]) else 0.0
                    io = (max(0, pd["io"] - op["io"]) / (1024**2)) if (op and op.get("start") == pd["start"]) else 0.0
                    g = grp.setdefault(pd["app"], {"icon": pd["icon"], "cpu": 0.0, "io": 0.0, "rss": 0.0, "n": 0})
                    g["cpu"] += cs; g["io"] += io; g["rss"] += pd["rss_mb"]; g["n"] += 1
                for g in grp.values(): g["score"] = g["cpu"] + g["io"] * 0.08
                tot = sum(g["score"] for g in grp.values())
                dis = 1 if (info["status"] == "Discharging" and not info["ac_online"]) else 0
                wh_i = 0.0
                if dis:
                    if info["power_w"] > 0.2: wh_i = info["power_w"] * dt / 3600.0
                    elif prev.get("energy_wh") is not None and info["energy_wh"] is not None:
                        de = float(prev["energy_wh"]) - info["energy_wh"]
                        if 0 < de < 5: wh_i = de
                sc_wh = dg_wh = 0.0
                ap_wh = wh_i
                if dis and wh_i > 0:
                    pw = max(info["power_w"], 1.0)
                    if scr_on == 1:
                        sw = (0.8 + 2.8 * (bright / 100.0)) if bright is not None else 1.8
                        sc_wh = wh_i * min(0.32, sw / pw)
                    if dgpu_on and pw > 10: dg_wh = wh_i * min(0.28, 5.5 / pw)
                    ap_wh = max(0.0, wh_i - sc_wh - dg_wh)
                top = sorted(grp.items(), key=lambda kv: (kv[1]["score"], kv[1]["rss"]), reverse=True)[:22]
                real = [kv for kv in top if kv[0] not in common.PROTECTED]
                if real: top_real = (real[0][0], float(real[0][1]["cpu"]))
                rows = []
                for nm, g in top:
                    if g["score"] <= 0.001 and len(rows) >= 8: continue
                    ew = (ap_wh * g["score"] / tot) if (tot > 1e-6 and ap_wh > 0) else 0.0
                    rows.append((now_i, dt, nm, g["icon"], g["cpu"], g["io"], g["rss"], g["n"], g["score"], ew, dis, scr_on))
                if dis and sc_wh > 0: rows.append((now_i, dt, "Экран (подсветка)", "video-display", 0.0, 0.0, 0.0, 0, 0.0, sc_wh, 1, scr_on))
                if dis and dg_wh > 0: rows.append((now_i, dt, "NVIDIA dGPU (активна)", "video-card", 0.0, 0.0, 0.0, 0, 0.0, dg_wh, 1, scr_on))
                if rows:
                    con.executemany(
                        "INSERT INTO bw_app_usage(ts,dt_sec,app_name,icon_name,cpu_sec,io_mb,rss_mb,pid_count,score,est_wh,is_discharging,screen_on) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        rows,
                    )

        lp = con.execute("SELECT value FROM bw_meta WHERE key='last_prune'").fetchone()
        if now_i - (int(lp[0]) if lp else 0) > 3600:
            con.execute("DELETE FROM bw_samples WHERE ts<?", (now_i - 45 * 86400,))
            con.execute("DELETE FROM bw_app_usage WHERE ts<?", (now_i - 14 * 86400,))
            con.execute("DELETE FROM bw_sleep_events WHERE end_ts<?", (now_i - 45 * 86400,))
            con.execute("INSERT OR REPLACE INTO bw_meta VALUES('last_prune',?)", (str(now_i),))
        con.commit()
        common.save_json(common.PROC_STATE, {"ts": now_f, "percent": info["percent"], "ac_online": info["ac_online"], "energy_wh": info["energy_wh"], "procs": procs})
        maybe_notify(info, dgpu_on, top_real, dt)
    finally: con.close()

if __name__ == "__main__": collect_once()
